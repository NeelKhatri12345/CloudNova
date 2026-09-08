"""
AWS STS (Security Token Service) integration.
"""
from typing import Dict, Optional

from app.integrations.aws.services.base import BaseAWSService


class STSService(BaseAWSService):
    """AWS STS service integration."""

    def get_caller_identity(self) -> Dict[str, str]:
        """
        Get the identity of the current AWS credentials.
        
        Returns:
            Dict with account, user_id, and arn
            
        Raises:
            AWSIntegrationError: If the operation fails
        """
        def _operation():
            client = self._get_client("sts")
            response = client.get_caller_identity()
            return {
                "account": response.get("Account", ""),
                "user_id": response.get("UserId", ""),
                "arn": response.get("Arn", ""),
            }

        return self._execute_with_error_handling(
            _operation,
            service="sts",
            operation="get_caller_identity",
            default_message="Failed to get caller identity",
        )

    def get_session_token(
        self,
        duration_seconds: int = 3600,
        serial_number: Optional[str] = None,
        token_code: Optional[str] = None,
    ) -> Dict[str, str]:
        """
        Get a session token for temporary credentials.
        
        Args:
            duration_seconds: Token validity duration (900-129600 seconds)
            serial_number: MFA device serial number
            token_code: MFA token code
            
        Returns:
            Dict with temporary credentials
            
        Raises:
            AWSIntegrationError: If the operation fails
        """
        def _operation():
            client = self._get_client("sts")
            
            params = {"DurationSeconds": duration_seconds}
            if serial_number and token_code:
                params.update({
                    "SerialNumber": serial_number,
                    "TokenCode": token_code,
                })
            
            response = client.get_session_token(**params)
            credentials = response["Credentials"]
            
            return {
                "access_key_id": credentials["AccessKeyId"],
                "secret_access_key": credentials["SecretAccessKey"],
                "session_token": credentials["SessionToken"],
                "expiration": credentials["Expiration"].isoformat(),
            }

        return self._execute_with_error_handling(
            _operation,
            service="sts",
            operation="get_session_token",
            default_message="Failed to get session token",
        )

    def decode_authorization_message(self, encoded_message: str) -> Dict[str, str]:
        """
        Decode an authorization failure message.
        
        Args:
            encoded_message: The encoded authorization message
            
        Returns:
            Dict with decoded message
            
        Raises:
            AWSIntegrationError: If the operation fails
        """
        def _operation():
            client = self._get_client("sts")
            response = client.decode_authorization_message(
                EncodedMessage=encoded_message
            )
            return {
                "decoded_message": response.get("DecodedMessage", ""),
            }

        return self._execute_with_error_handling(
            _operation,
            service="sts",
            operation="decode_authorization_message",
            default_message="Failed to decode authorization message",
        )