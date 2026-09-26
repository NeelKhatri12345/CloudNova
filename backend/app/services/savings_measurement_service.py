"""
SavingsMeasurementService — realized savings from synced Cost Explorer data.

Compares baseline vs observation windows using existing cost correlation.
Never treats missing CE data as zero cost.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Set, Tuple

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.models.approval_request import ApprovalRequest
from app.models.enums import ApprovalStatus, SavingsMeasurementBasis, SavingsMeasurementStatus
from app.models.savings_measurement import SavingsMeasurement
from app.repositories.approval_repository import ApprovalRequestRepository
from app.repositories.aws_account_repository import AWSAccountRepository
from app.repositories.cost_record_repository import CostRecordRepository
from app.repositories.savings_measurement_repository import SavingsMeasurementRepository
from app.schemas.cost_correlation import CostAttributionLevel
from app.schemas.inventory import RESOURCE_TYPE_SERVICE_MAP
from app.schemas.savings import (
    SavingsMeasurementListResponse,
    SavingsMeasurementResponse,
    SavingsSummaryResponse,
)
from app.services.cost_correlation_mapper import (
    map_ce_service_to_inventory,
    regions_match,
)
from app.services.cost_correlation_service import CostCorrelationService

logger = get_logger(__name__)

_NOT_APPLICABLE_RULES = frozenset({"s3_lifecycle_opportunity"})
_EBS_DELETED_RULES = frozenset({"ebs_unattached"})
_MONTHLY_DAYS = Decimal("30")


@dataclass
class _WindowCost:
    cost: Optional[Decimal]
    currency: str
    basis: SavingsMeasurementBasis
    days_with_data: int
    window_days: int
    details: Dict[str, Any]


class SavingsMeasurementService:
    """Measure realized savings for executed, verified optimization approvals."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.settings = get_settings()
        self.accounts_repo = AWSAccountRepository(session)
        self.approval_repo = ApprovalRequestRepository(session)
        self.measurement_repo = SavingsMeasurementRepository(session)
        self.cost_repo = CostRecordRepository(session)
        self.correlation_service = CostCorrelationService(session)

    async def measure_for_approval(
        self,
        user_id: int,
        approval_request_id: int,
    ) -> SavingsMeasurementResponse:
        approval = await self._get_approval_for_user(user_id, approval_request_id)
        row = await self._compute_and_upsert(user_id, approval)
        return self._to_response(row)

    async def list_for_account(
        self,
        user_id: int,
        account_id: int,
        *,
        skip: int = 0,
        limit: int = 100,
        refresh: bool = False,
    ) -> SavingsMeasurementListResponse:
        account = await self.accounts_repo.get_by_id_for_user(account_id, user_id)
        if account is None or not account.is_active:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="AWS account not found or inactive.",
            )

        approvals = await self.approval_repo.list_by_account_id(
            account.id,
            status=ApprovalStatus.EXECUTED,
            skip=0,
            limit=500,
        )

        measurements: List[SavingsMeasurement] = []
        for approval in approvals:
            existing = await self.measurement_repo.get_by_approval_request_id(approval.id)
            if refresh or existing is None:
                row = await self._compute_and_upsert(user_id, approval)
            else:
                row = existing
            measurements.append(row)

        measurements.sort(key=lambda m: m.updated_at, reverse=True)
        page = measurements[skip : skip + limit]
        return SavingsMeasurementListResponse(
            measurements=[self._to_response(m) for m in page],
            total=len(measurements),
        )

    async def get_summary(
        self,
        user_id: int,
        account_id: int,
    ) -> SavingsSummaryResponse:
        listing = await self.list_for_account(
            user_id,
            account_id,
            skip=0,
            limit=500,
            refresh=True,
        )
        account = await self.accounts_repo.get_by_id_for_user(account_id, user_id)
        estimated_total = Decimal("0")
        realized_total = Decimal("0")
        measured_count = 0
        awaiting_count = 0
        insufficient_count = 0
        has_realized = False
        currency = "USD"

        for m in listing.measurements:
            currency = m.currency or currency
            if m.estimated_savings is not None:
                estimated_total += m.estimated_savings
            if m.measurement_status == SavingsMeasurementStatus.MEASURED:
                measured_count += 1
                if m.realized_savings_monthly is not None:
                    realized_total += m.realized_savings_monthly
                    has_realized = True
            elif m.measurement_status == SavingsMeasurementStatus.AWAITING_DATA:
                awaiting_count += 1
            elif m.measurement_status == SavingsMeasurementStatus.INSUFFICIENT_DATA:
                insufficient_count += 1

        return SavingsSummaryResponse(
            account_id=account.id,
            aws_account_id=account.aws_account_id,
            total_estimated_monthly_savings=estimated_total.quantize(Decimal("0.01")),
            total_realized_monthly_savings=(
                realized_total.quantize(Decimal("0.01")) if has_realized else None
            ),
            measured_count=measured_count,
            awaiting_data_count=awaiting_count,
            insufficient_data_count=insufficient_count,
            currency=currency,
        )

    async def _get_approval_for_user(
        self,
        user_id: int,
        approval_request_id: int,
    ) -> ApprovalRequest:
        approval = await self.approval_repo.get_by_id(approval_request_id)
        if approval is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Approval request not found.",
            )
        account = await self.accounts_repo.get_by_id_for_user(
            approval.aws_account_id,
            user_id,
        )
        if account is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: AWS account does not belong to the user.",
            )
        return approval

    async def _compute_and_upsert(
        self,
        user_id: int,
        approval: ApprovalRequest,
    ) -> SavingsMeasurement:
        service = RESOURCE_TYPE_SERVICE_MAP.get(
            approval.resource_type,
            approval.resource_type.split(":")[0],
        )
        payload = await self._build_measurement_payload(user_id, approval, service)
        return await self.measurement_repo.upsert(payload)

    async def _build_measurement_payload(
        self,
        user_id: int,
        approval: ApprovalRequest,
        service: str,
    ) -> dict:
        base = {
            "approval_request_id": approval.id,
            "aws_account_id": approval.aws_account_id,
            "rule_id": approval.rule_id,
            "resource_id": approval.resource_id,
            "resource_type": approval.resource_type,
            "service": service,
            "region": approval.region,
            "estimated_savings": approval.estimated_savings,
            "currency": approval.currency or "USD",
        }

        if approval.rule_id in _NOT_APPLICABLE_RULES:
            return {
                **base,
                "execution_at": self._parse_execution_at(approval),
                "measurement_status": SavingsMeasurementStatus.NOT_APPLICABLE,
                "measurement_basis": SavingsMeasurementBasis.NOT_APPLICABLE,
                "details": {
                    "reason": "rule_not_measurable_at_current_ce_granularity",
                    "rule_id": approval.rule_id,
                },
                "measured_at": datetime.now(timezone.utc),
            }

        eligibility = self._check_eligibility(approval)
        if eligibility is not None:
            return {**base, **eligibility}

        execution_at = self._parse_execution_at(approval)
        if execution_at is None:
            return {
                **base,
                "measurement_status": SavingsMeasurementStatus.FAILED,
                "measurement_basis": SavingsMeasurementBasis.INSUFFICIENT_DATA,
                "details": {"reason": "missing_execution_timestamp"},
                "measured_at": datetime.now(timezone.utc),
            }

        windows = self._compute_windows(execution_at.date())
        base.update(
            {
                "execution_at": execution_at,
                "baseline_start_date": windows["baseline_start"],
                "baseline_end_date": windows["baseline_end"],
                "observation_start_date": windows["observation_start"],
                "observation_end_date": windows["observation_end"],
            }
        )

        today = datetime.now(timezone.utc).date()
        if today < windows["observation_start"]:
            return {
                **base,
                "measurement_status": SavingsMeasurementStatus.AWAITING_DATA,
                "measurement_basis": SavingsMeasurementBasis.INSUFFICIENT_DATA,
                "details": {
                    "reason": "observation_window_not_started",
                    "ce_delay_days": self.settings.SAVINGS_CE_DELAY_DAYS,
                    "today": today.isoformat(),
                },
            }

        return await self._measure_with_cost_data(
            user_id,
            approval,
            service,
            base,
            windows,
            today,
        )

    async def _measure_with_cost_data(
        self,
        user_id: int,
        approval: ApprovalRequest,
        service: str,
        base: dict,
        windows: dict,
        today: date,
    ) -> dict:
        use_pool_observation = approval.rule_id in _EBS_DELETED_RULES
        baseline = await self._window_cost(
            user_id,
            approval,
            service,
            windows["baseline_start"],
            windows["baseline_end"],
            prefer_allocated=True,
        )
        observation = await self._window_cost(
            user_id,
            approval,
            service,
            windows["observation_start"],
            min(windows["observation_end"], today),
            prefer_allocated=not use_pool_observation,
            force_pool=use_pool_observation,
        )

        observation_window_complete = today > windows["observation_end"]
        min_days = self.settings.SAVINGS_MIN_OBSERVATION_DAYS

        details: Dict[str, Any] = {
            "baseline_days_with_data": baseline.days_with_data,
            "observation_days_with_data": observation.days_with_data,
            "baseline_window_days": baseline.window_days,
            "observation_window_days": observation.window_days,
            "min_observation_days_required": min_days,
            "observation_window_complete": observation_window_complete,
            "baseline_details": baseline.details,
            "observation_details": observation.details,
        }

        if not observation_window_complete:
            status = SavingsMeasurementStatus.MEASURING
            if observation.days_with_data == 0:
                status = SavingsMeasurementStatus.AWAITING_DATA
            return {
                **base,
                "baseline_cost": baseline.cost,
                "observation_cost": observation.cost,
                "measurement_status": status,
                "measurement_basis": self._combine_basis(baseline.basis, observation.basis),
                "details": details,
            }

        if (
            baseline.days_with_data == 0
            or observation.days_with_data < min_days
            or baseline.cost is None
            or observation.cost is None
        ):
            return {
                **base,
                "baseline_cost": baseline.cost,
                "observation_cost": observation.cost,
                "measurement_status": SavingsMeasurementStatus.INSUFFICIENT_DATA,
                "measurement_basis": SavingsMeasurementBasis.INSUFFICIENT_DATA,
                "details": {
                    **details,
                    "reason": "insufficient_ce_data_in_window",
                },
                "measured_at": datetime.now(timezone.utc),
            }

        realized = (baseline.cost - observation.cost).quantize(
            Decimal("0.0001"),
            rounding=ROUND_HALF_UP,
        )
        monthly = self._extrapolate_monthly(
            realized,
            windows["observation_start"],
            min(windows["observation_end"], today),
        )
        basis = self._combine_basis(baseline.basis, observation.basis)

        return {
            **base,
            "baseline_cost": baseline.cost,
            "observation_cost": observation.cost,
            "realized_savings": realized,
            "realized_savings_monthly": monthly,
            "measurement_status": SavingsMeasurementStatus.MEASURED,
            "measurement_basis": basis,
            "details": details,
            "measured_at": datetime.now(timezone.utc),
        }

    async def _window_cost(
        self,
        user_id: int,
        approval: ApprovalRequest,
        service: str,
        start_date: date,
        end_date: date,
        *,
        prefer_allocated: bool,
        force_pool: bool = False,
    ) -> _WindowCost:
        window_days = (end_date - start_date).days + 1
        if window_days <= 0:
            return _WindowCost(
                cost=None,
                currency=approval.currency or "USD",
                basis=SavingsMeasurementBasis.INSUFFICIENT_DATA,
                days_with_data=0,
                window_days=0,
                details={"reason": "invalid_window"},
            )

        cost_rows = await self.cost_repo.list_all_by_date_range(
            approval.aws_account_id,
            start_date,
            end_date,
        )
        days_with_data = self._count_days_with_pool_data(
            cost_rows,
            service,
            approval.region,
        )

        if force_pool:
            pool_total, currency = self._sum_service_region_pool(
                cost_rows,
                service,
                approval.region,
            )
            return _WindowCost(
                cost=pool_total if pool_total is not None else None,
                currency=currency,
                basis=SavingsMeasurementBasis.SERVICE_REGION_LEVEL,
                days_with_data=days_with_data,
                window_days=window_days,
                details={
                    "method": "service_region_pool_total",
                    "service": service,
                    "region": approval.region,
                },
            )

        if prefer_allocated:
            allocated = await self._allocated_resource_cost(
                user_id,
                approval,
                start_date,
                end_date,
            )
            if allocated is not None and allocated[0] is not None:
                return _WindowCost(
                    cost=allocated[0],
                    currency=allocated[1],
                    basis=SavingsMeasurementBasis.SERVICE_REGION_ALLOCATED,
                    days_with_data=days_with_data,
                    window_days=window_days,
                    details={
                        "method": "service_region_allocated",
                        "attribution": allocated[2],
                        "pool_service": allocated[3],
                        "pool_region": allocated[4],
                        "resources_in_pool": allocated[5],
                    },
                )

        pool_total, currency = self._sum_service_region_pool(
            cost_rows,
            service,
            approval.region,
        )
        return _WindowCost(
            cost=pool_total,
            currency=currency,
            basis=SavingsMeasurementBasis.SERVICE_REGION_LEVEL,
            days_with_data=days_with_data,
            window_days=window_days,
            details={
                "method": "service_region_pool_total_fallback",
                "service": service,
                "region": approval.region,
            },
        )

    async def _allocated_resource_cost(
        self,
        user_id: int,
        approval: ApprovalRequest,
        start_date: date,
        end_date: date,
    ) -> Optional[Tuple[Decimal, str, str, Optional[str], Optional[str], Optional[int]]]:
        try:
            correlation = await self.correlation_service.get_correlation(
                user_id,
                approval.aws_account_id,
                start_date,
                end_date,
            )
        except HTTPException:
            return None

        for resource in correlation.resources:
            if (
                resource.resource_id == approval.resource_id
                and resource.resource_type == approval.resource_type
            ):
                if resource.attribution != CostAttributionLevel.SERVICE_REGION_ALLOCATED:
                    return None
                if resource.cost is None:
                    return None
                return (
                    resource.cost,
                    resource.currency or approval.currency or "USD",
                    resource.attribution.value,
                    resource.pool_service,
                    resource.pool_region,
                    resource.resources_in_pool,
                )
        return None

    @staticmethod
    def _sum_service_region_pool(
        cost_rows,
        service: str,
        region: str,
    ) -> Tuple[Optional[Decimal], str]:
        total = Decimal("0")
        currency = "USD"
        matched = False
        for row in cost_rows:
            inv_service = map_ce_service_to_inventory(row.service_name)
            if inv_service != service:
                continue
            if not regions_match(row.region, region, service):
                continue
            total += Decimal(str(row.amount))
            currency = row.currency or currency
            matched = True
        if not matched:
            return None, currency
        return total.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP), currency

    @staticmethod
    def _count_days_with_pool_data(
        cost_rows,
        service: str,
        region: str,
    ) -> int:
        days: Set[date] = set()
        for row in cost_rows:
            inv_service = map_ce_service_to_inventory(row.service_name)
            if inv_service != service:
                continue
            if not regions_match(row.region, region, service):
                continue
            if Decimal(str(row.amount)) > 0:
                days.add(row.usage_date)
        return len(days)

    @staticmethod
    def _check_eligibility(approval: ApprovalRequest) -> Optional[dict]:
        if approval.status != ApprovalStatus.EXECUTED:
            return {
                "measurement_status": SavingsMeasurementStatus.NOT_APPLICABLE,
                "measurement_basis": SavingsMeasurementBasis.NOT_APPLICABLE,
                "details": {"reason": "approval_not_executed", "status": approval.status.value},
                "measured_at": datetime.now(timezone.utc),
            }

        exec_result = approval.execution_result or {}
        if exec_result.get("dry_run"):
            return {
                "measurement_status": SavingsMeasurementStatus.NOT_APPLICABLE,
                "measurement_basis": SavingsMeasurementBasis.NOT_APPLICABLE,
                "details": {"reason": "dry_run_execution"},
                "measured_at": datetime.now(timezone.utc),
            }

        if not exec_result.get("success"):
            return {
                "measurement_status": SavingsMeasurementStatus.FAILED,
                "measurement_basis": SavingsMeasurementBasis.INSUFFICIENT_DATA,
                "details": {"reason": "execution_failed"},
                "measured_at": datetime.now(timezone.utc),
            }

        verification = (exec_result.get("details") or {}).get("verification") or {}
        if verification and not verification.get("verified"):
            return {
                "measurement_status": SavingsMeasurementStatus.FAILED,
                "measurement_basis": SavingsMeasurementBasis.INSUFFICIENT_DATA,
                "details": {
                    "reason": "verification_failed",
                    "verification_status": verification.get("status"),
                },
                "measured_at": datetime.now(timezone.utc),
            }

        return None

    def _compute_windows(self, execution_date: date) -> dict:
        baseline_end = execution_date - timedelta(days=1)
        baseline_start = baseline_end - timedelta(
            days=self.settings.SAVINGS_BASELINE_DAYS - 1,
        )
        observation_start = execution_date + timedelta(
            days=self.settings.SAVINGS_CE_DELAY_DAYS,
        )
        observation_end = observation_start + timedelta(
            days=self.settings.SAVINGS_OBSERVATION_DAYS - 1,
        )
        return {
            "baseline_start": baseline_start,
            "baseline_end": baseline_end,
            "observation_start": observation_start,
            "observation_end": observation_end,
        }

    @staticmethod
    def _parse_execution_at(approval: ApprovalRequest) -> Optional[datetime]:
        exec_result = approval.execution_result or {}
        raw = exec_result.get("executed_at")
        if not raw:
            return None
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _extrapolate_monthly(
        window_savings: Decimal,
        start_date: date,
        end_date: date,
    ) -> Optional[Decimal]:
        days = (end_date - start_date).days + 1
        if days <= 0:
            return None
        monthly = (window_savings / Decimal(days)) * _MONTHLY_DAYS
        return monthly.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @staticmethod
    def _combine_basis(
        baseline: SavingsMeasurementBasis,
        observation: SavingsMeasurementBasis,
    ) -> SavingsMeasurementBasis:
        if (
            baseline == SavingsMeasurementBasis.SERVICE_REGION_LEVEL
            or observation == SavingsMeasurementBasis.SERVICE_REGION_LEVEL
        ):
            return SavingsMeasurementBasis.SERVICE_REGION_LEVEL
        if baseline == SavingsMeasurementBasis.SERVICE_REGION_ALLOCATED:
            return SavingsMeasurementBasis.SERVICE_REGION_ALLOCATED
        return SavingsMeasurementBasis.INSUFFICIENT_DATA

    @staticmethod
    def _to_response(row: SavingsMeasurement) -> SavingsMeasurementResponse:
        return SavingsMeasurementResponse.model_validate(row, from_attributes=True)
