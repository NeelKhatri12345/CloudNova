"""
Executor for rule: s3_lifecycle_opportunity

Dry-run action: apply a lifecycle policy to an S3 bucket.
Live action: fetch existing rules, append/merge auto-transition rule, put rules back.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from app.core.config import get_settings
from app.services.execution.base import OptimizationExecutor, get_aws_client
from app.services.execution.result import ExecutionResult

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession
    from app.models.approval_request import ApprovalRequest


CLOUDNOVA_LIFECYCLE_RULE_ID = "cloudnova-auto-transition"


class S3LifecycleExecutor(OptimizationExecutor):
    rule_id = "s3_lifecycle_opportunity"

    _DEFAULT_POLICY_TEMPLATE = {
        "Rules": [
            {
                "ID": CLOUDNOVA_LIFECYCLE_RULE_ID,
                "Status": "Enabled",
                "Filter": {"Prefix": ""},
                "Transitions": [
                    {"Days": 90, "StorageClass": "STANDARD_IA"},
                    {"Days": 180, "StorageClass": "GLACIER"},
                ],
            }
        ]
    }

    async def execute(
        self,
        session: AsyncSession,
        request: ApprovalRequest,
        *,
        dry_run: bool = True,
    ) -> ExecutionResult:
        settings = get_settings()
        is_dry_run = dry_run or not settings.ENABLE_AWS_MUTATIONS

        evidence = request.evidence or {}
        lifecycle_evidence_key = list(evidence.keys())[0] if evidence else "unknown"
        action = "s3:PutBucketLifecycleConfiguration"

        if is_dry_run:
            note = ""
            if not dry_run and not settings.ENABLE_AWS_MUTATIONS:
                note = (
                    " (Note: Live execution was requested but is disabled by "
                    "ENABLE_AWS_MUTATIONS=false settings)"
                )

            message = (
                f"[DRY RUN] Would apply a lifecycle policy to S3 bucket "
                f"'{request.resource_id}' in region '{request.region}'. "
                f"No API call was made. Review the policy template in 'details' "
                f"and adjust retention periods to match workload requirements.{note}"
            )

            return ExecutionResult(
                success=True,
                dry_run=True,
                action=action,
                rule_id=self.rule_id,
                resource_id=request.resource_id,
                resource_type=request.resource_type,
                region=request.region,
                message=message,
                details={
                    "bucket_name": request.resource_id,
                    "evidence_trigger": lifecycle_evidence_key,
                    "would_call": action,
                    "policy_template": self._DEFAULT_POLICY_TEMPLATE,
                    "dry_run_note": (
                        "The policy template above would be applied in live execution."
                    ),
                },
            )

        # Real AWS live mutation execution
        try:
            s3 = await get_aws_client(session, request, "s3")

            # 1. Fetch existing rules to merge, handling missing configurations gracefully
            existing_rules = []
            try:
                lifecycle_resp = s3.get_bucket_lifecycle_configuration(Bucket=request.resource_id)
                existing_rules = lifecycle_resp.get("Rules", [])
            except Exception as get_exc:
                # Handle ClientError dynamically without importing botocore.exceptions
                response = getattr(get_exc, "response", {})
                error_code = response.get("Error", {}).get("Code")
                if (
                    get_exc.__class__.__name__ == "ClientError"
                    and error_code == "NoSuchLifecycleConfiguration"
                ):
                    existing_rules = []
                else:
                    raise get_exc

            # 2. Merge rules: exclude previous instance of our own rule ID
            new_rule = self._DEFAULT_POLICY_TEMPLATE["Rules"][0]
            merged_rules = [r for r in existing_rules if r.get("ID") != "cloudnova-auto-transition"]
            merged_rules.append(new_rule)

            lifecycle_config = {"Rules": merged_rules}

            # 3. Write rules back
            put_resp = s3.put_bucket_lifecycle_configuration(
                Bucket=request.resource_id,
                LifecycleConfiguration=lifecycle_config,
            )

            message = (
                f"Successfully applied S3 lifecycle configuration to bucket "
                f"'{request.resource_id}' in region '{request.region}' "
                f"(Total rules: {len(merged_rules)})."
            )

            return ExecutionResult(
                success=True,
                dry_run=False,
                action=action,
                rule_id=self.rule_id,
                resource_id=request.resource_id,
                resource_type=request.resource_type,
                region=request.region,
                message=message,
                details={
                    "bucket_name": request.resource_id,
                    "applied_rules_count": len(merged_rules),
                    "new_rule": new_rule,
                    "request_id": put_resp.get("ResponseMetadata", {}).get("RequestId"),
                },
            )
        except Exception as exc:
            return ExecutionResult(
                success=False,
                dry_run=False,
                action=action,
                rule_id=self.rule_id,
                resource_id=request.resource_id,
                resource_type=request.resource_type,
                region=request.region,
                message=(
                    f"Failed to put S3 lifecycle configuration for bucket "
                    f"'{request.resource_id}': {exc}"
                ),
                error=str(exc),
                details={
                    "bucket_name": request.resource_id,
                },
            )
