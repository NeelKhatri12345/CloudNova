"""
Redis Cache Configuration
"""
import json
from typing import Any, Optional
from redis import Redis, ConnectionPool
from redis.exceptions import RedisError

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

# Get settings
settings = get_settings()


class CacheClient:
    """Redis cache client wrapper"""
    
    def __init__(self):
        """Initialize Redis connection pool"""
        self.pool = ConnectionPool.from_url(
            settings.get_redis_url(),
            max_connections=settings.REDIS_MAX_CONNECTIONS,
            socket_timeout=settings.REDIS_SOCKET_TIMEOUT,
            socket_connect_timeout=settings.REDIS_SOCKET_CONNECT_TIMEOUT,
            decode_responses=True,
        )
        self._client: Optional[Redis] = None
    
    @property
    def client(self) -> Redis:
        """Get or create Redis client"""
        if self._client is None:
            self._client = Redis(connection_pool=self.pool)
        return self._client
    
    async def get(self, key: str) -> Optional[Any]:
        """
        Get value from cache
        
        Args:
            key: Cache key
            
        Returns:
            Cached value or None if not found
        """
        try:
            value = self.client.get(key)
            if value:
                return json.loads(value)
            return None
        except RedisError as e:
            logger.error(f"Cache get error for key '{key}': {e}")
            return None
    
    async def set(
        self,
        key: str,
        value: Any,
        expire: Optional[int] = None,
    ) -> bool:
        """
        Set value in cache
        
        Args:
            key: Cache key
            value: Value to cache
            expire: Expiration time in seconds
            
        Returns:
            True if successful, False otherwise
        """
        try:
            serialized_value = json.dumps(value)
            if expire:
                self.client.setex(key, expire, serialized_value)
            else:
                self.client.set(key, serialized_value)
            return True
        except (RedisError, TypeError) as e:
            logger.error(f"Cache set error for key '{key}': {e}")
            return False
    
    async def delete(self, key: str) -> bool:
        """
        Delete value from cache
        
        Args:
            key: Cache key
            
        Returns:
            True if successful, False otherwise
        """
        try:
            self.client.delete(key)
            return True
        except RedisError as e:
            logger.error(f"Cache delete error for key '{key}': {e}")
            return False
    
    async def exists(self, key: str) -> bool:
        """
        Check if key exists in cache
        
        Args:
            key: Cache key
            
        Returns:
            True if key exists, False otherwise
        """
        try:
            return bool(self.client.exists(key))
        except RedisError as e:
            logger.error(f"Cache exists error for key '{key}': {e}")
            return False
    
    def check_health(self) -> bool:
        """
        Check Redis connection health
        
        Returns:
            True if connection is healthy, False otherwise
        """
        try:
            self.client.ping()
            return True
        except RedisError as e:
            logger.error(f"Redis health check failed: {e}")
            return False
    
    def close(self):
        """Close Redis connection"""
        if self._client:
            self._client.close()
            self._client = None


# Global cache client instance
cache_client = CacheClient()


def get_cache() -> CacheClient:
    """
    Get cache client dependency for FastAPI
    
    Returns:
        Cache client instance
    """
    return cache_client
