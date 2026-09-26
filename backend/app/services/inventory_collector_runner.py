"""
Multi-region inventory collection orchestration.

Regional collectors (EC2, RDS, Lambda, EBS) run once per enabled AWS region.
Global collectors (S3) run once per sync using the account's default region.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Type

from app.core.logging import get_logger
from app.integrations.aws.exceptions import AWSPermissionError
from app.integrations.aws import (
    AWSAssumeRoleConfig,
    AWSClientFactory,
    AWSSessionConfig,
    AWSSessionManager,
)
from app.integrations.aws.collectors import (
    ALL_COLLECTORS,
    GLOBAL_COLLECTORS,
)
from app.integrations.aws.collectors.base import BaseCollector
from app.integrations.aws.services.ec2 import EC2Service
from app.models.aws_account import AWSAccount
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)

_GLOBAL_COLLECTOR_TYPES: Set[Type[BaseCollector]] = set(GLOBAL_COLLECTORS)

DEFAULT_FALLBACK_REGIONS = [
    "us-east-1",
    "us-east-2",
    "us-west-1",
    "us-west-2",
    "ap-south-1",
    "ap-northeast-1",
    "ap-northeast-2",
    "ap-northeast-3",
    "ap-southeast-1",
    "ap-southeast-2",
    "ca-central-1",
    "eu-central-1",
    "eu-west-1",
    "eu-west-2",
    "eu-west-3",
    "eu-north-1",
    "sa-east-1",
]


@dataclass
class InventoryCollectionResult:
    """Outcome of a multi-region inventory collection run."""

    resources: List[InventoryResource] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    regions_scanned: List[str] = field(default_factory=list)
    default_region: str = "us-east-1"
    successful_regions_by_type: Dict[str, List[str]] = field(default_factory=dict)


def select_collector_classes(
    resource_types: Optional[List[ResourceType]] = None,
) -> List[Type[BaseCollector]]:
    if not resource_types:
        return list(ALL_COLLECTORS)
    return [cls for cls in ALL_COLLECTORS if cls.resource_type in resource_types]


def discover_enabled_regions(
    client_factory: AWSClientFactory,
    assume_cfg: AWSAssumeRoleConfig,
    default_region: str,
) -> tuple[List[str], List[str]]:
    """
    Discover AWS regions enabled for the account via ec2:DescribeRegions.

    Tries us-east-1 first for standard region discovery, then falls back to the
    default region, and finally falls back to a list of standard commercial regions.
    """
    errors: List[str] = []
    raw_regions = None

    # 1. Try us-east-1 first (always enabled, default global discovery endpoint)
    try:
        session_cfg = AWSSessionConfig(region_name="us-east-1")
        ec2_service = EC2Service(
            client_factory,
            assume_role_config=assume_cfg,
            session_config=session_cfg,
        )
        raw_regions = ec2_service.describe_regions()
    except Exception as exc1:
        logger.warning(
            "Region discovery in us-east-1 failed: %s. Trying default region %s.",
            exc1,
            default_region,
        )

        # 2. Try default region if us-east-1 fails
        try:
            session_cfg = AWSSessionConfig(region_name=default_region)
            ec2_service = EC2Service(
                client_factory,
                assume_role_config=assume_cfg,
                session_config=session_cfg,
            )
            raw_regions = ec2_service.describe_regions()
        except Exception as exc2:
            msg = (
                f"Region discovery failed in both us-east-1 and {default_region} ({exc2}); "
                f"falling back to list of standard regions."
            )
            logger.warning(msg)
            errors.append(msg)

    if raw_regions:
        enabled = [
            region["region_name"]
            for region in raw_regions
            if region.get("opt_in_status") != "not-opted-in"
        ]
        if enabled:
            return sorted(enabled), errors
        else:
            msg = (
                "DescribeRegions returned no enabled regions. "
                "Falling back to list of standard regions."
            )
            logger.warning(msg)
            errors.append(msg)

    # 3. Fallback to standard regions list if discovery failed or returned no regions
    fallback_regions = sorted(list(set(DEFAULT_FALLBACK_REGIONS + [default_region])))
    return fallback_regions, errors


def collect_account_inventory(
    account: AWSAccount,
    *,
    client_factory: Optional[AWSClientFactory] = None,
    session_manager: Optional[AWSSessionManager] = None,
    resource_types: Optional[List[ResourceType]] = None,
    region_override: Optional[str] = None,
) -> InventoryCollectionResult:
    """
    Collect inventory for an AWS account across all enabled regions.

    When ``region_override`` is set, only that single region is scanned
    (regional collectors) plus any global collectors.
    """
    session_manager = session_manager or AWSSessionManager()
    client_factory = client_factory or AWSClientFactory(session_manager)

    default_region = region_override or account.default_region
    assume_cfg = AWSAssumeRoleConfig(
        role_arn=account.role_arn,
        role_session_name=f"CloudNova-Inventory-{account.aws_account_id}",
    )

    collector_classes = select_collector_classes(resource_types)
    regional_classes = [cls for cls in collector_classes if cls not in _GLOBAL_COLLECTOR_TYPES]
    global_classes = [cls for cls in collector_classes if cls in _GLOBAL_COLLECTOR_TYPES]

    if region_override:
        regions = [region_override]
        discovery_errors: List[str] = []
    elif regional_classes:
        regions, discovery_errors = discover_enabled_regions(
            client_factory,
            assume_cfg,
            default_region,
        )
    else:
        regions = []
        discovery_errors = []

    all_resources: List[InventoryResource] = []
    errors: List[str] = list(discovery_errors)
    successful_regions_by_type: Dict[str, List[str]] = {}

    for cls in collector_classes:
        successful_regions_by_type[cls.resource_type.value] = []

    # Global collectors — once per sync (S3 lists all buckets account-wide).
    for cls in global_classes:
        session_cfg = AWSSessionConfig(region_name=default_region)
        collector = cls(
            client_factory,
            assume_role_config=assume_cfg,
            session_config=session_cfg,
        )
        try:
            items = collector.collect(default_region)
            all_resources.extend(items)
            successful_regions_by_type[cls.resource_type.value].append(default_region)
            logger.info(
                "%s collected %d global items for account %s",
                cls.__name__,
                len(items),
                account.aws_account_id,
            )
        except Exception as exc:
            msg = f"{cls.__name__} error: {exc}"
            logger.error(msg)
            errors.append(msg)

    # Warm up STS AssumeRole session credentials in the main thread before starting parallel
    # workers.
    # This prevents multiple threads from attempting to call STS concurrently and avoids potential
    # race conditions.
    try:
        session_manager.get_session(assume_role_config=assume_cfg)
    except Exception as exc:
        msg = f"Failed to warm up assumed role credentials: {exc}"
        logger.error(msg)
        errors.append(msg)

    # Regional collectors — run concurrently for all enabled regions.
    from concurrent.futures import ThreadPoolExecutor, as_completed

    def scan_region(
        region: str,
    ) -> tuple[List[InventoryResource], List[str], List[tuple[str, str]]]:
        region_resources = []
        region_errors = []
        region_successes = []

        session_cfg = AWSSessionConfig(region_name=region)
        for cls in regional_classes:
            collector = cls(
                client_factory,
                assume_role_config=assume_cfg,
                session_config=session_cfg,
            )
            try:
                items = collector.collect(region)
                region_resources.extend(items)
                region_successes.append((cls.resource_type.value, region))
                logger.info(
                    "%s collected %d items in %s for account %s",
                    cls.__name__,
                    len(items),
                    region,
                    account.aws_account_id,
                )
            except Exception as exc:
                if isinstance(exc, AWSPermissionError):
                    msg = (
                        f"{cls.__name__} permission denied in {region}: {exc}. "
                        f"Verify the cross-account IAM role includes required inventory "
                        f"permissions (see backend/docs/INVENTORY_IAM.md)."
                    )
                else:
                    msg = f"{cls.__name__} error in {region}: {exc}"
                logger.error(msg)
                region_errors.append(msg)
        return region_resources, region_errors, region_successes

    if regions:
        max_workers = min(len(regions), 10)
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(scan_region, r): r for r in regions}
            for future in as_completed(futures):
                region = futures[future]
                try:
                    reg_resources, reg_errors, reg_successes = future.result()
                    all_resources.extend(reg_resources)
                    errors.extend(reg_errors)
                    for rtype, r in reg_successes:
                        successful_regions_by_type[rtype].append(r)
                except Exception as exc:
                    msg = f"Unexpected error scanning region {region}: {exc}"
                    logger.error(msg)
                    errors.append(msg)

    logger.info(
        "Inventory collection for account %s complete: %d resources across %d region(s)",
        account.aws_account_id,
        len(all_resources),
        len(regions),
    )

    breakdown: Dict[str, int] = {}
    for resource in all_resources:
        breakdown[resource.resource_type.value] = breakdown.get(resource.resource_type.value, 0) + 1
    if breakdown:
        logger.info(
            "Inventory breakdown for account %s: %s",
            account.aws_account_id,
            breakdown,
        )
    if errors:
        logger.warning(
            "Inventory collection for account %s finished with %d non-fatal error(s)",
            account.aws_account_id,
            len(errors),
        )

    return InventoryCollectionResult(
        resources=all_resources,
        errors=errors,
        regions_scanned=regions,
        default_region=default_region,
        successful_regions_by_type=successful_regions_by_type,
    )
