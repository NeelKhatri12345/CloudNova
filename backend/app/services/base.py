"""
Base Service Class
"""
from typing import Generic, TypeVar, Type
from sqlalchemy.orm import Session

from app.core.logging import get_logger

ModelType = TypeVar("ModelType")
RepositoryType = TypeVar("RepositoryType")

logger = get_logger(__name__)


class BaseService(Generic[ModelType, RepositoryType]):
    """
    Base service class with common service functionality
    
    Generic service that can be extended for specific entities.
    Contains common patterns for business logic operations.
    
    Example:
        class UserService(BaseService[User, UserRepository]):
            def __init__(self, db: Session):
                super().__init__(UserRepository(db))
    """
    
    def __init__(self, repository: RepositoryType):
        """
        Initialize service with repository
        
        Args:
            repository: Repository instance for data access
        """
        self.repository = repository
    
    async def validate_business_rules(self, data: dict) -> bool:
        """
        Override this method to implement business rule validation
        
        Args:
            data: Data to validate
            
        Returns:
            True if valid, False otherwise
        """
        return True
    
    def log_operation(self, operation: str, entity_id: int = None):
        """
        Log service operation
        
        Args:
            operation: Operation name
            entity_id: Entity ID if applicable
        """
        entity_info = f" (ID: {entity_id})" if entity_id else ""
        logger.info(f"{self.__class__.__name__}: {operation}{entity_info}")
