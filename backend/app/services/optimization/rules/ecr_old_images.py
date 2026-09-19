"""
ECR repository old images rule.

Detects ECR repositories with old untagged images that may be consuming
storage unnecessarily.
"""
from __future__ import annotations

from datetime import date, timezone
from decimal import Decimal
from typing import Any, Dict, Optional

from app.schemas.inventory import ResourceType
from app.schemas.optimization import FindingConfidence, FindingSeverity, OptimizationFinding
from app.services.optimization.rules.base import build_inventory_finding

RULE_ID = "ecr_old_untagged_images"

# ECR storage cost: ~$0.10/GB/month
_ECR_STORAGE_COST_PER_GB_MONTH = Decimal("0.10")

# Flag repositories with untagged images
_MIN_UNTAGGED_IMAGES = 5

# Flag if oldest image is older than this many days
_IMAGE_AGE_THRESHOLD_DAYS = 90


class ECROldImagesRule:
    rule_id = RULE_ID

    def evaluate_inventory(
        self,
        *,
        account_id: int,
        aws_account_id: str,
        resource_id: str,
        region: str,
        status: Optional[str],
        metadata: Dict[str, Any],
    ) -> Optional[OptimizationFinding]:
        image_count = metadata.get("image_count", 0) or 0
        untagged_count = metadata.get("untagged_image_count", 0) or 0

        if image_count == 0:
            return None

        if untagged_count < _MIN_UNTAGGED_IMAGES:
            return None

        oldest_pushed = metadata.get("oldest_image_pushed_at")
        age_days = self._calculate_age_days(oldest_pushed)

        # Need both untagged images AND evidence that they're old
        if age_days is not None and age_days < _IMAGE_AGE_THRESHOLD_DAYS:
            return None

        severity = FindingSeverity.LOW
        if untagged_count >= 20:
            severity = FindingSeverity.MEDIUM

        return build_inventory_finding(
            account_id=account_id,
            aws_account_id=aws_account_id,
            resource_id=resource_id,
            resource_type=ResourceType.ECR_REPOSITORY.value,
            service="ecr",
            region=region,
            rule_id=RULE_ID,
            title="ECR repository with old untagged images",
            severity=severity,
            reason=(
                f"Repository has {untagged_count} untagged image(s) "
                f"(out of {image_count} total). "
                + (
                    f"Oldest image is {age_days} days old."
                    if age_days is not None
                    else "Image age could not be determined."
                )
            ),
            evidence={
                "total_image_count": image_count,
                "untagged_image_count": untagged_count,
                "oldest_image_pushed_at": oldest_pushed,
                "oldest_image_age_days": age_days,
                "age_threshold_days": _IMAGE_AGE_THRESHOLD_DAYS,
                "min_untagged_threshold": _MIN_UNTAGGED_IMAGES,
                "storage_cost_per_gb_month": str(_ECR_STORAGE_COST_PER_GB_MONTH),
            },
            confidence=FindingConfidence.MEDIUM,
            recommended_action=(
                "Configure an ECR lifecycle policy to automatically remove old untagged images. "
                "Review whether any untagged images are referenced by running containers "
                "before deleting them."
            ),
        )

    @staticmethod
    def _calculate_age_days(oldest_pushed: Any) -> Optional[int]:
        if not oldest_pushed:
            return None
        try:
            from datetime import datetime
            if isinstance(oldest_pushed, datetime):
                dt = oldest_pushed
            else:
                # Try ISO format
                raw = str(oldest_pushed).replace("Z", "+00:00")
                dt = datetime.fromisoformat(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            now = datetime.now(tz=timezone.utc)
            return (now - dt).days
        except Exception:
            return None
