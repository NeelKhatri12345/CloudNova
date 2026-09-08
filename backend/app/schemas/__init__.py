"""
Pydantic Schemas Package

Define request/response schemas here using Pydantic models.
Schemas are used for data validation and serialization.

Example:
    from pydantic import BaseModel, EmailStr, Field
    from datetime import datetime
    
    class UserBase(BaseModel):
        email: EmailStr
        username: str = Field(..., min_length=3, max_length=50)
    
    class UserCreate(UserBase):
        password: str = Field(..., min_length=8)
    
    class UserResponse(UserBase):
        id: int
        created_at: datetime
        
        class Config:
            from_attributes = True  # Pydantic v2 (was orm_mode in v1)
"""
