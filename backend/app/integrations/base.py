"""
Base Integration Class
"""
import httpx
from typing import Optional, Dict, Any
from app.core.logging import get_logger

logger = get_logger(__name__)


class BaseIntegration:
    """
    Base integration class for external services
    
    Provides common functionality for HTTP-based integrations
    """
    
    def __init__(
        self,
        base_url: str,
        api_key: Optional[str] = None,
        timeout: float = 30.0,
    ):
        """
        Initialize integration
        
        Args:
            base_url: Base URL for the service
            api_key: API key for authentication
            timeout: Request timeout in seconds
        """
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self._client: Optional[httpx.AsyncClient] = None
    
    @property
    def client(self) -> httpx.AsyncClient:
        """Get or create HTTP client"""
        if self._client is None or self._client.is_closed:
            headers = self._get_headers()
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                headers=headers,
                timeout=self.timeout,
            )
        return self._client
    
    def _get_headers(self) -> Dict[str, str]:
        """
        Get request headers
        
        Returns:
            Headers dictionary
        """
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "CloudNova/1.0",
        }
        
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        
        return headers
    
    async def get(
        self,
        endpoint: str,
        params: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Make GET request
        
        Args:
            endpoint: API endpoint
            params: Query parameters
            
        Returns:
            Response data or None on error
        """
        try:
            response = await self.client.get(endpoint, params=params)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as e:
            logger.error(f"GET request failed: {e}")
            return None
    
    async def post(
        self,
        endpoint: str,
        data: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Make POST request
        
        Args:
            endpoint: API endpoint
            data: Request body data
            
        Returns:
            Response data or None on error
        """
        try:
            response = await self.client.post(endpoint, json=data)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as e:
            logger.error(f"POST request failed: {e}")
            return None
    
    async def put(
        self,
        endpoint: str,
        data: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Make PUT request
        
        Args:
            endpoint: API endpoint
            data: Request body data
            
        Returns:
            Response data or None on error
        """
        try:
            response = await self.client.put(endpoint, json=data)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as e:
            logger.error(f"PUT request failed: {e}")
            return None
    
    async def delete(self, endpoint: str) -> bool:
        """
        Make DELETE request
        
        Args:
            endpoint: API endpoint
            
        Returns:
            True if successful, False otherwise
        """
        try:
            response = await self.client.delete(endpoint)
            response.raise_for_status()
            return True
        except httpx.HTTPError as e:
            logger.error(f"DELETE request failed: {e}")
            return False
    
    async def close(self):
        """Close HTTP client"""
        if self._client and not self._client.is_closed:
            await self._client.aclose()
    
    async def __aenter__(self):
        """Async context manager entry"""
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit"""
        await self.close()
