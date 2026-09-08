"""
Abstract base collector that every resource collector inherits from.
"""
from abc import ABC, abstractmethod
from typing import Any, List, Optional

from botocore.exceptions import BotoCoreError, ClientError

from app.core.logging import get_logger
from app.integrations.aws.client_factory import AWSClientFactory
from app.integrations.aws.config import AWSAssumeRoleConfig, AWSSessionConfig
from app.integrations.aws.exceptions import AWSIntegrationError
from app.schemas.inventory import InventoryResource, ResourceType

logger = get_logger(__name__)


class BaseCollector(ABC):
    """
    Contract every resource collector must satisfy.

    Sub-classes only need to implement ``service_name``, ``resource_type``,
    and ``collect``.  Pagination helpers and error handling live here.
    """

    service_name: str  # e.g. "ec2", "rds", "s3"
    resource_type: ResourceType

    def __init__(
        self,
        client_factory: AWSClientFactory,
        *,
        assume_role_config: Optional[AWSAssumeRoleConfig] = None,
        session_config: Optional[AWSSessionConfig] = None,
    ) -> None:
        self.client_factory = client_factory
        self.assume_role_config = assume_role_config
        self.session_config = session_config
        self._clients: dict = {}

    # ------------------------------------------------------------------
    # Client helpers
    # ------------------------------------------------------------------
    def _get_client(
        self,
        service_name: Optional[str] = None,
        region_name: Optional[str] = None,
    ) -> Any:
        svc = service_name or self.service_name
        cache_key = f"{svc}:{region_name or 'default'}"
        if cache_key not in self._clients:
            self._clients[cache_key] = self.client_factory.create_client(
                svc,
                assume_role_config=self.assume_role_config,
                session_config=self.session_config,
                region_name=region_name,
            )
        return self._clients[cache_key]

    # ------------------------------------------------------------------
    # Pagination helper
    # ------------------------------------------------------------------
    def _paginate(
        self,
        client: Any,
        method: str,
        result_key: str,
        **kwargs: Any,
    ) -> List[dict]:
        """Auto-paginate any AWS API that uses NextToken / Marker."""
        try:
            paginator = client.get_paginator(method)
            items: List[dict] = []
            for page in paginator.paginate(**kwargs):
                page_items = page.get(result_key, [])
                if isinstance(page_items, list):
                    items.extend(page_items)
                elif page_items:
                    logger.warning(
                        "%s paginator %s returned non-list for key %s",
                        self.__class__.__name__,
                        method,
                        result_key,
                    )
            return items
        except ClientError as exc:
            self.client_factory.handle_client_error(
                exc,
                service=self.service_name,
                operation=method,
                default_message=f"{self.__class__.__name__} API call failed",
            )
        except BotoCoreError as exc:
            self.client_factory.handle_boto_error(
                exc,
                service=self.service_name,
                operation=method,
                default_message=f"{self.__class__.__name__} API call failed",
            )

    # ------------------------------------------------------------------
    # Tag normalisation
    # ------------------------------------------------------------------
    @staticmethod
    def _tags_to_dict(
        tags: Optional[list],
        key_field: str = "Key",
        value_field: str = "Value",
    ) -> dict:
        if not tags:
            return {}
        return {t.get(key_field, ""): t.get(value_field, "") for t in tags}

    @staticmethod
    def _name_from_tags(tags: dict) -> Optional[str]:
        return tags.get("Name") or tags.get("name")

    # ------------------------------------------------------------------
    # Abstract interface
    # ------------------------------------------------------------------
    @abstractmethod
    def collect(self, region: str) -> List[InventoryResource]:
        """
        Return every resource of this type visible in *region*.

        Implementations MUST NOT raise; they should log errors and
        return a partial list so that one misbehaving collector never
        blocks the others.
        """
        ...
