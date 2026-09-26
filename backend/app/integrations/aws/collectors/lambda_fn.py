"""
Lambda function collector.
"""

from datetime import datetime
from typing import List, Optional

from app.core.logging import get_logger
from app.integrations.aws.collectors.base import BaseCollector
from app.integrations.aws.exceptions import AWSIntegrationError
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)


class LambdaCollector(BaseCollector):
    service_name = "lambda"
    resource_type = ResourceType.LAMBDA_FUNCTION

    def collect(self, region: str) -> List[InventoryResource]:
        resources: List[InventoryResource] = []
        client = self._get_client(region_name=region)
        functions = self._paginate(client, "list_functions", "Functions")

        logger.info(
            "Lambda list_functions returned %d function(s) in %s",
            len(functions),
            region,
        )

        processing_errors: List[str] = []
        for fn in functions:
            try:
                resources.append(self._normalize_function(fn, region, client))
            except Exception as exc:
                fn_name = fn.get("FunctionName", "<unknown>")
                msg = f"Failed to normalize Lambda function {fn_name} in {region}: {exc}"
                logger.error(msg)
                processing_errors.append(msg)

        if functions and not resources:
            raise AWSIntegrationError(
                f"Lambda collector listed {len(functions)} function(s) in {region} "
                f"but failed to record any of them. Details: {'; '.join(processing_errors[:3])}",
                service="lambda",
                operation="list_functions",
            )

        if processing_errors:
            logger.warning(
                "Lambda collector in %s recorded %d/%d functions (%d normalization error(s))",
                region,
                len(resources),
                len(functions),
                len(processing_errors),
            )

        return resources

    def _normalize_function(
        self,
        fn: dict,
        region: str,
        client,
    ) -> InventoryResource:
        function_name = fn.get("FunctionName")
        if not function_name:
            raise AWSIntegrationError(
                "Lambda function entry missing FunctionName",
                service="lambda",
                operation="list_functions",
            )

        fn_arn = fn.get("FunctionArn") or ""
        tags = self._get_function_tags(client, fn_arn) if fn_arn else {}
        last_modified = self._parse_lambda_timestamp(fn.get("LastModified"))

        return InventoryResource(
            resource_id=function_name,
            resource_type=self.resource_type,
            name=function_name,
            region=region,
            status=self._resolve_status(fn),
            arn=fn_arn or None,
            tags=tags,
            created_at=last_modified,
            extra={
                "runtime": fn.get("Runtime"),
                "handler": fn.get("Handler"),
                "memory_mb": fn.get("MemorySize"),
                "timeout_seconds": fn.get("Timeout"),
                "code_size_bytes": fn.get("CodeSize"),
                "description": fn.get("Description"),
                "architectures": fn.get("Architectures", []),
                "package_type": fn.get("PackageType"),
            },
        )

    @staticmethod
    def _resolve_status(fn: dict) -> str:
        """ListFunctions may omit State; treat missing state as Active."""
        state = fn.get("State")
        if isinstance(state, str) and state.strip():
            return state
        return "Active"

    @staticmethod
    def _get_function_tags(client, arn: str) -> dict:
        try:
            resp = client.list_tags(Resource=arn)
            return resp.get("Tags", {}) or {}
        except Exception as exc:
            logger.debug("Could not list tags for Lambda %s (non-fatal): %s", arn, exc)
            return {}

    @staticmethod
    def _parse_lambda_timestamp(raw: Optional[str]) -> Optional[datetime]:
        """Lambda returns e.g. '2024-01-15T10:30:00.000+0000' or '...Z'."""
        if not raw:
            return None
        normalized = raw.replace("+0000", "+00:00").replace("Z", "+00:00")
        try:
            return datetime.fromisoformat(normalized)
        except (ValueError, TypeError):
            return None
