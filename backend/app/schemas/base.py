"""
Base Pydantic Schemas
"""
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict


class BaseSchema(BaseModel):
    """
    Base schema with common configuration
    
    Enables ORM mode for SQLAlchemy model conversion
    """
    model_config = ConfigDict(from_attributes=True)


class TimestampSchema(BaseSchema):
    """
    Schema with timestamp fields
    
    Use for responses that include creation and update timestamps
    """
    created_at: datetime
    updated_at: datetime


class IDSchema(BaseSchema):
    """
    Schema with ID field
    
    Use for responses that include an ID
    """
    id: int


class BaseResponseSchema(IDSchema, TimestampSchema):
    """
    Base response schema with ID and timestamps
    
    Most model responses should inherit from this
    """
    pass


class PaginationParams(BaseModel):
    """
    Pagination parameters for list endpoints
    """
    skip: int = 0
    limit: int = 100
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "skip": 0,
                "limit": 100,
            }
        }
    )


class PaginatedResponse(BaseModel):
    """
    Paginated response wrapper
    """
    total: int
    skip: int
    limit: int
    items: list
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "total": 100,
                "skip": 0,
                "limit": 10,
                "items": [],
            }
        }
    )
