"""
Health Check Endpoints
"""
from fastapi import APIRouter, status
from pydantic import BaseModel
from datetime import datetime

from app.core.config import get_settings
from app.core.database import check_db_connection
from app.core.cache import cache_client
from app.core.logging import get_logger

logger = get_logger(__name__)

router = APIRouter()


class HealthResponse(BaseModel):
    """Health check response schema"""
    status: str
    environment: str
    version: str
    timestamp: datetime
    allow_approval_retest: bool


class ReadinessResponse(BaseModel):
    """Readiness check response schema"""
    status: str
    database: bool
    cache: bool
    timestamp: datetime


@router.get(
    "/health",
    response_model=HealthResponse,
    status_code=status.HTTP_200_OK,
    summary="Basic health check",
    description="Returns basic application health status",
)
async def health_check() -> HealthResponse:
    """
    Basic health check endpoint
    
    Returns:
        Health status information
    """
    settings = get_settings()
    return HealthResponse(
        status="healthy",
        environment=settings.ENVIRONMENT,
        version=settings.VERSION,
        timestamp=datetime.utcnow(),
        allow_approval_retest=settings.ALLOW_APPROVAL_RETEST,
    )


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    status_code=status.HTTP_200_OK,
    summary="Readiness check",
    description="Returns application readiness status including dependencies",
)
async def readiness_check() -> ReadinessResponse:
    """
    Readiness check endpoint
    
    Checks if the application and its dependencies are ready to serve requests
    
    Returns:
        Readiness status information
    """
    # Check database connection
    db_healthy = await check_db_connection()
    
    # Check Redis connection
    cache_healthy = cache_client.check_health()
    
    # Determine overall status
    overall_status = "ready" if (db_healthy and cache_healthy) else "not_ready"
    
    # Log if any service is unhealthy
    if not db_healthy:
        logger.warning("Database health check failed")
    if not cache_healthy:
        logger.warning("Cache health check failed")
    
    return ReadinessResponse(
        status=overall_status,
        database=db_healthy,
        cache=cache_healthy,
        timestamp=datetime.utcnow(),
    )
