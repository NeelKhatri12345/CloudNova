"""
CloudNova Backend - Main Application Entry Point
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.config_validator import validate_environment_config, ConfigurationError
from app.core.logging import setup_logging
from app.core.database import dispose_engine
from app.core.scheduler import start_scheduler, stop_scheduler
from app.core.cost_sync_scheduler import (
    start_cost_sync_scheduler,
    stop_cost_sync_scheduler,
)
from app.api import health, api_router

# Load and validate configuration
try:
    settings = validate_environment_config()
except ConfigurationError as e:
    print(f"❌ Configuration error: {e}")
    exit(1)

# Setup logging
logger = setup_logging()

# Create FastAPI application
app = FastAPI(
    title=settings.PROJECT_NAME,
    description=settings.DESCRIPTION,
    version=settings.VERSION,
    openapi_url=settings.OPENAPI_URL,
    docs_url=settings.DOCS_URL,
    redoc_url=settings.REDOC_URL,
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=settings.CORS_ALLOW_CREDENTIALS,
    allow_methods=settings.CORS_ALLOW_METHODS,
    allow_headers=settings.CORS_ALLOW_HEADERS,
)


@app.on_event("startup")
async def startup_event():
    """Application startup event handler"""
    logger.info(f"Starting {settings.PROJECT_NAME} in {settings.ENVIRONMENT} mode")
    logger.info(f"API Documentation available at: /docs")
    await start_scheduler()
    await start_cost_sync_scheduler()


@app.on_event("shutdown")
async def shutdown_event():
    """Application shutdown event handler"""
    await stop_scheduler()
    await stop_cost_sync_scheduler()
    await dispose_engine()
    logger.info(f"Shutting down {settings.PROJECT_NAME}")


# Include routers
app.include_router(health.router, tags=["Health"])
app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    """Global exception handler for unhandled exceptions"""
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error"},
    )


if __name__ == "__main__":
    import uvicorn
    
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.ENVIRONMENT == "development",
        log_level=settings.LOG_LEVEL.lower(),
    )
