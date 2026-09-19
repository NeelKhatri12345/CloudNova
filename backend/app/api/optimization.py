"""
Optimization API.

GET /optimization/findings — deterministic rule-based findings.
GET /optimization/capabilities — service capability matrix.
GET /optimization/rules — registered rule catalog.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.intelligence import CostDateRangeDep, MetricsTimeRangeDep
from app.core.auth_deps import ActiveUserDep, get_current_active_user
from app.core.dependencies import get_db_session
from app.schemas.optimization import FindingSeverity, OptimizationFindingsResponse
from app.services.optimization_engine import OptimizationEngine
from app.services.optimization.iam_permission_registry import get_capability_matrix, get_all_rules

router = APIRouter(
    prefix="/optimization",
    tags=["Optimization"],
    dependencies=[Depends(get_current_active_user)],
)


async def _get_optimization_engine(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> OptimizationEngine:
    return OptimizationEngine(session)


@router.get(
    "/findings",
    response_model=OptimizationFindingsResponse,
    status_code=status.HTTP_200_OK,
    summary="Optimization findings",
    description=(
        "Return deterministic, evidence-based optimization findings for an account.\n\n"
        "Services covered: EC2, EBS, S3, RDS, Aurora, Lambda, DynamoDB, NAT Gateway, "
        "Elastic IP, ELB/ALB/NLB, ECR, CloudWatch Logs, OpenSearch.\n\n"
        "Missing metrics or cost never produce false recommendations — findings "
        "use ``confidence: insufficient_data`` instead."
    ),
)
async def get_optimization_findings(
    current_user: ActiveUserDep,
    engine: Annotated[OptimizationEngine, Depends(_get_optimization_engine)],
    account_id: Annotated[int, Query(ge=1, description="Database ID of the AWS account.")],
    cost_date_range: CostDateRangeDep,
    metrics_time_range: MetricsTimeRangeDep,
    resource_type: Annotated[
        Optional[str],
        Query(description="Filter by resource type (e.g. ec2:instance, ebs:snapshot)."),
    ] = None,
    service_filter: Annotated[
        Optional[str],
        Query(alias="service", description="Filter by service label (e.g. ec2, rds, opensearch)."),
    ] = None,
    region: Annotated[
        Optional[str],
        Query(description="Filter by AWS region."),
    ] = None,
    severity: Annotated[
        Optional[FindingSeverity],
        Query(description="Filter by finding severity."),
    ] = None,
    rule_id: Annotated[
        Optional[str],
        Query(alias="rule_id", description="Filter by rule ID (e.g. ec2_idle_underutilized)."),
    ] = None,
) -> OptimizationFindingsResponse:
    cost_start, cost_end = cost_date_range
    metrics_start, metrics_end = metrics_time_range
    return await engine.get_findings(
        user_id=current_user.id,
        account_id=account_id,
        cost_start_date=cost_start,
        cost_end_date=cost_end,
        metrics_start_time=metrics_start,
        metrics_end_time=metrics_end,
        resource_type=resource_type,
        service=service_filter,
        region=region,
        severity=severity,
        rule_id=rule_id,
    )


@router.get(
    "/capabilities",
    status_code=status.HTTP_200_OK,
    summary="Service capability matrix",
    description=(
        "Returns the capability matrix describing which services/rules CloudNova supports, "
        "which have AWS API execution support, and what IAM permissions are required."
    ),
)
async def get_capabilities() -> Dict[str, Any]:
    """Return the full capability matrix for all registered rules."""
    matrix = get_capability_matrix()
    services: Dict[str, List[Dict]] = {}
    for entry in matrix:
        svc = entry["service"]
        if svc not in services:
            services[svc] = []
        services[svc].append(entry)
    return {
        "total_rules": len(matrix),
        "services": list(services.keys()),
        "rules": matrix,
        "services_detail": services,
    }


@router.get(
    "/rules",
    status_code=status.HTTP_200_OK,
    summary="Rule catalog",
    description="List all registered optimization rules with IAM metadata.",
)
async def get_rule_catalog() -> List[Dict[str, Any]]:
    """Return the rule catalog with IAM permission metadata."""
    return [
        {
            "rule_id": rule.rule_id,
            "service": rule.service,
            "display_name": rule.display_name,
            "description": rule.description,
            "remediation_supported": rule.remediation_supported,
            "remediation_action": rule.remediation_action,
            "required_read_permissions": rule.required_read_permissions,
            "required_mutation_permissions": rule.required_mutation_permissions,
        }
        for rule in get_all_rules()
    ]
