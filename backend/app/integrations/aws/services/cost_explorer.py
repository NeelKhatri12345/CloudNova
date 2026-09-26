"""
Low-level AWS Cost Explorer integration.

This module wraps the boto3 Cost Explorer API. It handles:
- AssumeRole via the shared AWSClientFactory / AWSSessionManager
- Pagination (NextPageToken loop)
- botocore retry (configured via AWSSessionConfig.retry_config)
- Mapping raw responses to typed dicts ready for the service layer

CE is a *global* service available only in us-east-1; the client is
always created against that region regardless of the assumed role's
default region.
"""

from __future__ import annotations

import time
from typing import Any, Dict, Iterator, List, Optional

from botocore.exceptions import BotoCoreError, ClientError

from app.core.logging import get_logger
from app.integrations.aws.services.base import BaseAWSService

logger = get_logger(__name__)

# Cost Explorer is only available in us-east-1
_CE_REGION = "us-east-1"

# CE error codes that are safe to retry (throttles / transient)
_RETRYABLE_CODES = frozenset(
    {
        "Throttling",
        "ThrottlingException",
        "RequestLimitExceeded",
        "ServiceUnavailable",
        "InternalServerError",
    }
)

# Maximum per-call retry attempts on top of botocore's own retry logic
_MAX_EXTRA_RETRIES = 2
_RETRY_BACKOFF_BASE = 1.5  # seconds


class CostExplorerIntegration(BaseAWSService):
    """Thin, typed wrapper around boto3's Cost Explorer (ce) client.

    Callers receive structured dicts; all pagination is handled internally.
    Use ``CostExplorerService`` (in ``app/services/``) for business-logic-level
    queries that return Pydantic DTOs.
    """

    # ------------------------------------------------------------------
    # Public integration methods
    # ------------------------------------------------------------------

    def get_cost_and_usage(
        self,
        *,
        start: str,
        end: str,
        granularity: str,
        metrics: List[str],
        group_by: Optional[List[Dict[str, str]]] = None,
        filter_expr: Optional[Dict[str, Any]] = None,
    ) -> List[Dict[str, Any]]:
        """Return all ``ResultsByTime`` records across pages.

        Args:
            start:       Start date string (YYYY-MM-DD, inclusive).
            end:         End date string (YYYY-MM-DD, exclusive).
            granularity: ``"DAILY"`` or ``"MONTHLY"``.
            metrics:     List of CE metric names, e.g. ``["UnblendedCost"]``.
            group_by:    Optional ``GroupBy`` list, e.g.
                         ``[{"Type": "DIMENSION", "Key": "SERVICE"}]``.
            filter_expr: Optional CE ``Filter`` expression dict.

        Returns:
            Flat list of ``ResultsByTime`` items from all pages.
        """
        base_params: Dict[str, Any] = {
            "TimePeriod": {"Start": start, "End": end},
            "Granularity": granularity,
            "Metrics": metrics,
        }
        if group_by:
            base_params["GroupBy"] = group_by
        if filter_expr:
            base_params["Filter"] = filter_expr

        results: List[Dict[str, Any]] = []
        for page in self._paginate_ce("get_cost_and_usage", base_params):
            results.extend(page.get("ResultsByTime", []))
        return results

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _get_ce_client(self):
        """Return a Cost Explorer client pinned to us-east-1."""
        return self._get_client("ce", region_name=_CE_REGION)

    def _paginate_ce(
        self,
        method: str,
        params: Dict[str, Any],
    ) -> Iterator[Dict[str, Any]]:
        """Yield pages from a CE paginated call.

        Handles ``NextPageToken`` continuation and per-page retries for
        transient throttling errors that botocore's own retry does not
        fully absorb.

        Args:
            method: boto3 client method name (e.g. ``"get_cost_and_usage"``).
            params: Base parameter dict; must NOT include ``NextPageToken``.

        Yields:
            One raw API response dict per page.
        """
        client = self._get_ce_client()
        call = getattr(client, method)
        current_params = dict(params)

        while True:
            response = self._call_with_retry(call, current_params, method)
            yield response

            next_token = response.get("NextPageToken")
            if not next_token:
                break
            current_params["NextPageToken"] = next_token

    def _call_with_retry(
        self,
        call,
        params: Dict[str, Any],
        operation: str,
    ) -> Dict[str, Any]:
        """Execute *call(params)* with bounded exponential back-off for
        throttle errors.  Botocore's adaptive retry handles most cases;
        this adds a safety net for any that slip through.
        """
        last_exc: Optional[Exception] = None

        for attempt in range(_MAX_EXTRA_RETRIES + 1):
            try:
                return call(**params)

            except ClientError as exc:
                error_code = exc.response.get("Error", {}).get("Code", "Unknown")
                if error_code in _RETRYABLE_CODES and attempt < _MAX_EXTRA_RETRIES:
                    delay = _RETRY_BACKOFF_BASE * (2**attempt)
                    logger.warning(
                        "CE %s throttled (attempt %d/%d) — retrying in %.1fs",
                        operation,
                        attempt + 1,
                        _MAX_EXTRA_RETRIES + 1,
                        delay,
                    )
                    time.sleep(delay)
                    last_exc = exc
                else:
                    # Non-retryable or retries exhausted → let base handle it
                    self.client_factory.handle_client_error(
                        exc,
                        service="ce",
                        operation=operation,
                        default_message=f"Cost Explorer {operation} failed",
                    )

            except BotoCoreError as exc:
                self.client_factory.handle_boto_error(
                    exc,
                    service="ce",
                    operation=operation,
                    default_message=f"Cost Explorer {operation} failed",
                )

        # Should be unreachable, but keeps type-checkers happy
        from app.integrations.aws.exceptions import AWSServiceUnavailableError

        raise AWSServiceUnavailableError(
            f"Cost Explorer {operation} failed after {_MAX_EXTRA_RETRIES + 1} attempts",
            service="ce",
            operation=operation,
        ) from last_exc


# Keep the public name the low-level integration exports (used by __init__)
CostExplorerService = CostExplorerIntegration
