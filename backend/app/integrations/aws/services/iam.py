"""
AWS IAM service integration.
"""

from typing import Dict, List, Optional

from app.integrations.aws.services.base import BaseAWSService


class IAMService(BaseAWSService):
    """AWS IAM service integration."""

    def list_account_aliases(self) -> List[str]:
        """
        List account aliases.

        Returns:
            List of account aliases (usually 0 or 1 alias)

        Raises:
            AWSIntegrationError: If the operation fails
        """

        def _operation():
            client = self._get_client("iam")
            response = client.list_account_aliases()
            return response.get("AccountAliases", [])

        return self._execute_with_error_handling(
            _operation,
            service="iam",
            operation="list_account_aliases",
            default_message="Failed to list account aliases",
        )

    def get_account_summary(self) -> Dict[str, int]:
        """
        Get account summary with resource counts and quotas.

        Returns:
            Dict with account summary information

        Raises:
            AWSIntegrationError: If the operation fails
        """

        def _operation():
            client = self._get_client("iam")
            response = client.get_account_summary()
            return response.get("SummaryMap", {})

        return self._execute_with_error_handling(
            _operation,
            service="iam",
            operation="get_account_summary",
            default_message="Failed to get account summary",
        )

    def list_users(
        self,
        path_prefix: Optional[str] = None,
        max_items: int = 100,
    ) -> List[Dict[str, any]]:
        """
        List IAM users.

        Args:
            path_prefix: Optional path prefix to filter users
            max_items: Maximum number of users to return

        Returns:
            List of user information dicts

        Raises:
            AWSIntegrationError: If the operation fails
        """

        def _operation():
            client = self._get_client("iam")

            params = {"MaxItems": max_items}
            if path_prefix:
                params["PathPrefix"] = path_prefix

            response = client.list_users(**params)

            return [
                {
                    "username": user.get("UserName", ""),
                    "user_id": user.get("UserId", ""),
                    "arn": user.get("Arn", ""),
                    "create_date": (
                        user.get("CreateDate", "").isoformat() if user.get("CreateDate") else ""
                    ),
                    "path": user.get("Path", ""),
                    "password_last_used": (
                        user.get("PasswordLastUsed", "").isoformat()
                        if user.get("PasswordLastUsed")
                        else ""
                    ),
                }
                for user in response.get("Users", [])
            ]

        return self._execute_with_error_handling(
            _operation,
            service="iam",
            operation="list_users",
            default_message="Failed to list users",
        )

    def list_roles(
        self,
        path_prefix: Optional[str] = None,
        max_items: int = 100,
    ) -> List[Dict[str, any]]:
        """
        List IAM roles.

        Args:
            path_prefix: Optional path prefix to filter roles
            max_items: Maximum number of roles to return

        Returns:
            List of role information dicts

        Raises:
            AWSIntegrationError: If the operation fails
        """

        def _operation():
            client = self._get_client("iam")

            params = {"MaxItems": max_items}
            if path_prefix:
                params["PathPrefix"] = path_prefix

            response = client.list_roles(**params)

            return [
                {
                    "role_name": role.get("RoleName", ""),
                    "role_id": role.get("RoleId", ""),
                    "arn": role.get("Arn", ""),
                    "create_date": (
                        role.get("CreateDate", "").isoformat() if role.get("CreateDate") else ""
                    ),
                    "path": role.get("Path", ""),
                    "description": role.get("Description", ""),
                    "max_session_duration": role.get("MaxSessionDuration", 0),
                }
                for role in response.get("Roles", [])
            ]

        return self._execute_with_error_handling(
            _operation,
            service="iam",
            operation="list_roles",
            default_message="Failed to list roles",
        )
