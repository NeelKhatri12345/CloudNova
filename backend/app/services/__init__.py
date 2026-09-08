"""
Services Package - Business Logic Layer

Services contain business logic and orchestrate between repositories,
external integrations, and other services.

Responsibilities:
- Implement business rules and validation
- Orchestrate multiple repository calls
- Handle transactions
- Call external services via integrations
- Transform data between layers

Example:
    from app.repositories.user_repository import UserRepository
    from app.schemas.user import UserCreate
    from app.core.logging import get_logger
    
    logger = get_logger(__name__)
    
    class UserService:
        def __init__(self, user_repository: UserRepository):
            self.user_repository = user_repository
        
        async def create_user(self, user_data: UserCreate) -> User:
            # Business logic
            logger.info(f"Creating user: {user_data.email}")
            
            # Check if user exists
            existing_user = await self.user_repository.get_by_email(user_data.email)
            if existing_user:
                raise ValueError("User already exists")
            
            # Hash password
            hashed_password = hash_password(user_data.password)
            
            # Create user
            user = await self.user_repository.create({
                "email": user_data.email,
                "hashed_password": hashed_password,
            })
            
            # Send welcome email (via integration)
            await self.email_service.send_welcome_email(user.email)
            
            return user
"""
