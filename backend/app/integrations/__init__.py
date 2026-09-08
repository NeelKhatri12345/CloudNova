"""
Integrations Package - External Service Integrations

This package contains integrations with external services and APIs.
Each integration should be isolated and provide a clean interface.

Responsibilities:
- External API clients
- Third-party service integrations
- Webhook handlers
- Message queue producers/consumers

Example:
    import httpx
    from app.core.config import settings
    from app.core.logging import get_logger
    
    logger = get_logger(__name__)
    
    class EmailServiceIntegration:
        def __init__(self):
            self.api_key = settings.EMAIL_API_KEY
            self.base_url = "https://api.emailservice.com"
            self.client = httpx.AsyncClient()
        
        async def send_email(self, to: str, subject: str, body: str) -> bool:
            try:
                response = await self.client.post(
                    f"{self.base_url}/send",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json={"to": to, "subject": subject, "body": body}
                )
                response.raise_for_status()
                logger.info(f"Email sent to: {to}")
                return True
            except Exception as e:
                logger.error(f"Failed to send email: {e}")
                return False
        
        async def close(self):
            await self.client.aclose()
"""
