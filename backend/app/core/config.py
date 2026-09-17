"""
Configuration Management with Environment-Specific Settings

Provides secure configuration loading with Pydantic Settings.
Supports multiple environments: development, testing, production.
"""
import os
import secrets
from functools import lru_cache
from typing import List, Optional, Any, Dict
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, EnvSettingsSource, PydanticBaseSettingsSource, SettingsConfigDict
from pydantic.fields import FieldInfo

# Fields whose values must reach field_validator as a raw string so the
# comma-split logic works.  EnvSettingsSource would otherwise call
# json.loads() on them first (because List[str] is a "complex" type),
# which fails for comma-separated values like "http://a,http://b".
_COMMA_SEPARATED_FIELDS = frozenset({"CORS_ORIGINS", "CORS_ALLOW_METHODS", "CORS_ALLOW_HEADERS"})


class _CommaSeparatedEnvSource(EnvSettingsSource):
    """Custom env source that skips JSON decoding for comma-separated list fields."""

    def prepare_field_value(
        self,
        field_name: str,
        field: FieldInfo,
        value: Any,
        value_is_complex: bool,
    ) -> Any:
        if field_name in _COMMA_SEPARATED_FIELDS and isinstance(value, str):
            # Return the raw string; field_validator(mode="before") will split it.
            return value
        return super().prepare_field_value(field_name, field, value, value_is_complex)


class BaseConfig(BaseSettings):
    """Base configuration with common settings"""
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore"
    )
    
    # Project Information
    PROJECT_NAME: str = "CloudNova"
    VERSION: str = "1.0.0"
    DESCRIPTION: str = "CloudNova - Production-Ready Monorepo"
    API_V1_PREFIX: str = "/api/v1"
    
    # Environment
    ENVIRONMENT: str = Field(default="development", description="Environment name")
    DEBUG: bool = Field(default=True, description="Debug mode")
    
    # Security
    SECRET_KEY: SecretStr = Field(description="Secret key for JWT tokens")
    ALGORITHM: str = Field(default="HS256", description="JWT algorithm")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=30, description="JWT access token expiry")
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(default=7, description="JWT refresh token expiry")
    
    # Database Configuration
    DATABASE_URL: SecretStr = Field(description="Database connection URL")
    DATABASE_POOL_SIZE: int = Field(default=20, description="Database connection pool size")
    DATABASE_MAX_OVERFLOW: int = Field(default=10, description="Database max overflow connections")
    DATABASE_ECHO: bool = Field(default=False, description="Echo SQL queries")
    
    # Redis Configuration
    REDIS_URL: SecretStr = Field(description="Redis connection URL")
    REDIS_MAX_CONNECTIONS: int = Field(default=10, description="Redis max connections")
    REDIS_SOCKET_TIMEOUT: int = Field(default=5, description="Redis socket timeout")
    REDIS_SOCKET_CONNECT_TIMEOUT: int = Field(default=5, description="Redis connection timeout")
    
    # Logging Configuration
    LOG_LEVEL: str = Field(default="INFO", description="Logging level")
    LOG_FORMAT: str = Field(default="json", description="Log format: json or text")
    LOG_FILE: Optional[str] = Field(default=None, description="Log file path")
    
    # CORS Configuration
    CORS_ORIGINS: List[str] = Field(
        default=["http://localhost:3000", "http://localhost:5173"],
        description="Allowed CORS origins"
    )
    CORS_ALLOW_CREDENTIALS: bool = Field(default=True, description="Allow CORS credentials")
    CORS_ALLOW_METHODS: List[str] = Field(default=["*"], description="Allowed CORS methods")
    CORS_ALLOW_HEADERS: List[str] = Field(default=["*"], description="Allowed CORS headers")
    
    # Rate Limiting
    RATE_LIMIT_PER_MINUTE: int = Field(default=60, description="Rate limit per minute")
    RATE_LIMIT_BURST: int = Field(default=100, description="Rate limit burst")
    
    # API Configuration
    OPENAPI_URL: Optional[str] = Field(default="/openapi.json", description="OpenAPI JSON URL")
    DOCS_URL: Optional[str] = Field(default="/docs", description="Swagger UI URL")
    REDOC_URL: Optional[str] = Field(default="/redoc", description="ReDoc URL")
    
    # Security Headers
    SECURE_HEADERS: bool = Field(default=True, description="Enable security headers")
    
    # AWS mutations flag for Phase 3 Step 3
    ENABLE_AWS_MUTATIONS: bool = Field(default=False, description="Enable live AWS optimization execution mutations")
    
    # Retest configuration for Phase 3 Step 6
    ALLOW_APPROVAL_RETEST: bool = Field(default=False, description="Allow creating a new approval request when the previous one is terminal")
    
    # Inventory Scheduler
    INVENTORY_SYNC_ENABLED: bool = Field(
        default=True,
        description="Enable background inventory sync",
    )
    INVENTORY_SYNC_INTERVAL_MINUTES: int = Field(
        default=60,
        ge=1,
        le=1440,
        description="Minutes between automatic inventory syncs",
    )
    INVENTORY_SYNC_MAX_RETRIES: int = Field(
        default=3,
        ge=0,
        le=10,
        description="Max retries for a failed sync job",
    )
    INVENTORY_SYNC_RETRY_DELAY_SECONDS: int = Field(
        default=30,
        ge=5,
        le=600,
        description="Seconds to wait before retrying a failed sync",
    )

    # Cost Sync Scheduler
    COST_SYNC_ENABLED: bool = Field(
        default=True,
        description="Enable background cost sync scheduler",
    )
    COST_SYNC_INTERVAL_MINUTES: int = Field(
        default=60,
        ge=1,
        le=1440,
        description="Minutes between automatic cost syncs (1 min – 24 h)",
    )
    COST_SYNC_MAX_RETRIES: int = Field(
        default=3,
        ge=0,
        le=10,
        description="Max retries for a failed cost sync job",
    )
    COST_SYNC_RETRY_DELAY_SECONDS: int = Field(
        default=60,
        ge=5,
        le=600,
        description="Seconds to wait before retrying a failed cost sync",
    )
    COST_SYNC_DAYS_LOOKBACK: int = Field(
        default=30,
        ge=1,
        le=365,
        description="Number of trailing days of cost data to fetch on each sync",
    )

    # Savings measurement
    SAVINGS_BASELINE_DAYS: int = Field(
        default=7,
        ge=1,
        le=90,
        description="Inclusive days before execution used for baseline cost window",
    )
    SAVINGS_OBSERVATION_DAYS: int = Field(
        default=14,
        ge=1,
        le=90,
        description="Inclusive days after CE delay used for post-execution observation",
    )
    SAVINGS_MIN_OBSERVATION_DAYS: int = Field(
        default=5,
        ge=1,
        le=90,
        description="Minimum distinct days with CE cost data required in observation window",
    )
    SAVINGS_CE_DELAY_DAYS: int = Field(
        default=2,
        ge=0,
        le=14,
        description="Days after execution before observation window starts (CE reporting lag)",
    )

    # Terraform/IaC (local source for change-generation preview; no GitHub in Phase 2A)
    TERRAFORM_LOCAL_SOURCE_BASE: Optional[str] = Field(
        default=None,
        description=(
            "Optional local filesystem root for Terraform source files. "
            "Binding terraform_root_path is appended. Not used for GitHub repos yet."
        ),
    )
    TERRAFORM_BINARY_PATH: str = Field(
        default="terraform",
        description="Terraform CLI executable name or path (not downloaded at runtime).",
    )
    TERRAFORM_INIT_TIMEOUT_SECONDS: int = Field(
        default=120,
        ge=10,
        le=3600,
        description="Timeout for terraform init in isolated plan workspaces.",
    )
    TERRAFORM_PLAN_TIMEOUT_SECONDS: int = Field(
        default=300,
        ge=10,
        le=3600,
        description="Timeout for terraform plan in isolated plan workspaces.",
    )
    TERRAFORM_SHOW_TIMEOUT_SECONDS: int = Field(
        default=120,
        ge=10,
        le=3600,
        description="Timeout for terraform show -json on plan files.",
    )

    # GitHub App (read-only Terraform source; private key from env only — never in DB)
    GITHUB_APP_ID: Optional[str] = Field(
        default=None,
        description="GitHub App ID for installation-scoped repository read access.",
    )
    GITHUB_APP_PRIVATE_KEY: Optional[SecretStr] = Field(
        default=None,
        description="PEM private key for the GitHub App (runtime secret only).",
    )
    GITHUB_API_BASE_URL: str = Field(
        default="https://api.github.com",
        description="GitHub REST API base URL.",
    )
    CLOUDNOVA_PUBLIC_API_URL: Optional[str] = Field(
        default=None,
        description=(
            "Public base URL of this CloudNova API (no trailing slash), used when "
            "dispatching GitHub Actions remediation apply workflows."
        ),
    )
    GITHUB_HTTP_TIMEOUT_SECONDS: int = Field(default=30, ge=5, le=120)
    GITHUB_SOURCE_MAX_TREE_ENTRIES: int = Field(
        default=5000,
        ge=100,
        le=50000,
        description="Max blob entries when walking a repository tree for Terraform source.",
    )
    GITHUB_SOURCE_MAX_FILE_BYTES: int = Field(
        default=512_000,
        ge=1024,
        le=5_000_000,
        description="Max size of a single Terraform source file fetched from GitHub.",
    )

    # External Services
    EMAIL_BACKEND: str = Field(default="console", description="Email backend type")
    EMAIL_HOST: Optional[str] = Field(default=None, description="SMTP host")
    EMAIL_PORT: Optional[int] = Field(default=587, description="SMTP port")
    EMAIL_USERNAME: Optional[str] = Field(default=None, description="SMTP username")
    EMAIL_PASSWORD: Optional[SecretStr] = Field(default=None, description="SMTP password")
    EMAIL_USE_TLS: bool = Field(default=True, description="Use TLS for email")
    
    @field_validator("CORS_ORIGINS", "CORS_ALLOW_METHODS", "CORS_ALLOW_HEADERS", mode="before")
    @classmethod
    def parse_cors_list_fields(cls, v: Any) -> List[str]:
        """Parse CORS list fields from comma-separated string or list.

        This validator receives the raw env-var string because
        _CommaSeparatedEnvSource skips JSON decoding for these fields.
        """
        if isinstance(v, str):
            return [item.strip() for item in v.split(",") if item.strip()]
        elif isinstance(v, list):
            return v
        return []

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type["BaseConfig"],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Replace the default EnvSettingsSource with one that does not
        JSON-decode comma-separated list fields before the validator runs."""
        return (
            init_settings,
            _CommaSeparatedEnvSource(settings_cls),
            dotenv_settings,
            file_secret_settings,
        )
    
    @field_validator("LOG_LEVEL", mode="before")
    @classmethod
    def validate_log_level(cls, v: str) -> str:
        """Validate log level"""
        valid_levels = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
        v = v.upper()
        if v not in valid_levels:
            raise ValueError(f"Invalid log level. Must be one of: {valid_levels}")
        return v
    
    @field_validator("ENVIRONMENT", mode="before")
    @classmethod
    def validate_environment(cls, v: str) -> str:
        """Validate environment name"""
        valid_envs = ["development", "testing", "staging", "production"]
        v = v.lower()
        if v not in valid_envs:
            raise ValueError(f"Invalid environment. Must be one of: {valid_envs}")
        return v
    
    def get_database_url(self) -> str:
        """Get database URL as string"""
        return self.DATABASE_URL.get_secret_value()
    
    def get_redis_url(self) -> str:
        """Get Redis URL as string"""
        return self.REDIS_URL.get_secret_value()
    
    def get_secret_key(self) -> str:
        """Get secret key as string"""
        return self.SECRET_KEY.get_secret_value()


class DevelopmentConfig(BaseConfig):
    """Development environment configuration"""
    
    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    LOG_LEVEL: str = "DEBUG"
    DATABASE_ECHO: bool = True
    
    # Development-specific defaults
    CORS_ORIGINS: List[str] = [
        "http://localhost:3000",
        "http://localhost:5173",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:5173"
    ]
    
    # Enable all docs in development
    OPENAPI_URL: str = "/openapi.json"
    DOCS_URL: str = "/docs"
    REDOC_URL: str = "/redoc"


class TestingConfig(BaseConfig):
    """Testing environment configuration"""
    
    ENVIRONMENT: str = "testing"
    DEBUG: bool = False
    LOG_LEVEL: str = "WARNING"
    DATABASE_ECHO: bool = False
    
    # Faster settings for tests
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 5
    DATABASE_POOL_SIZE: int = 5
    DATABASE_MAX_OVERFLOW: int = 5
    REDIS_MAX_CONNECTIONS: int = 5
    
    # Disable rate limiting in tests
    RATE_LIMIT_PER_MINUTE: int = 10000
    
    # Test-specific CORS
    CORS_ORIGINS: List[str] = ["http://testserver"]
    
    # Disable docs in testing
    OPENAPI_URL: Optional[str] = None
    DOCS_URL: Optional[str] = None
    REDOC_URL: Optional[str] = None


class StagingConfig(BaseConfig):
    """Staging environment configuration"""
    
    ENVIRONMENT: str = "staging"
    DEBUG: bool = False
    LOG_LEVEL: str = "INFO"
    DATABASE_ECHO: bool = False
    
    # Production-like settings but with docs enabled
    OPENAPI_URL: str = "/openapi.json"
    DOCS_URL: str = "/docs"
    REDOC_URL: str = "/redoc"
    
    # Tighter rate limits
    RATE_LIMIT_PER_MINUTE: int = 100


class ProductionConfig(BaseConfig):
    """Production environment configuration"""
    
    ENVIRONMENT: str = "production"
    DEBUG: bool = False
    LOG_LEVEL: str = "WARNING"
    DATABASE_ECHO: bool = False
    LOG_FORMAT: str = "json"
    
    # Disable docs in production
    OPENAPI_URL: Optional[str] = None
    DOCS_URL: Optional[str] = None
    REDOC_URL: Optional[str] = None
    
    # Production rate limits
    RATE_LIMIT_PER_MINUTE: int = 60
    RATE_LIMIT_BURST: int = 100
    
    # Stricter CORS in production
    CORS_ALLOW_METHODS: List[str] = ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
    CORS_ALLOW_HEADERS: List[str] = [
        "Accept",
        "Accept-Language",
        "Content-Language",
        "Content-Type",
        "Authorization"
    ]


# Configuration mapping
config_map: Dict[str, type[BaseConfig]] = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "staging": StagingConfig,
    "production": ProductionConfig,
}


@lru_cache()
def get_settings() -> BaseConfig:
    """
    Get application settings based on environment
    
    Returns:
        Configured settings instance for the current environment
    """
    environment = os.getenv("ENVIRONMENT", "development").lower()
    
    if environment not in config_map:
        raise ValueError(f"Invalid environment: {environment}. Must be one of: {list(config_map.keys())}")
    
    config_class = config_map[environment]
    return config_class()


def generate_secret_key() -> str:
    """
    Generate a secure secret key
    
    Returns:
        URL-safe base64-encoded secret key
    """
    return secrets.token_urlsafe(64)


def validate_config(settings: BaseConfig) -> None:
    """
    Validate configuration settings
    
    Args:
        settings: Configuration settings to validate
        
    Raises:
        ValueError: If configuration is invalid
    """
    # Validate required secrets are not default values
    secret_key = settings.get_secret_key()
    if not secret_key or len(secret_key) < 32:
        raise ValueError("SECRET_KEY must be at least 32 characters long")
    
    # Validate database URL
    db_url = settings.get_database_url()
    if not db_url:
        raise ValueError("DATABASE_URL is required")
    
    # Validate Redis URL
    redis_url = settings.get_redis_url()
    if not redis_url:
        raise ValueError("REDIS_URL is required")
    
    # Environment-specific validations
    if settings.ENVIRONMENT == "production":
        if settings.DEBUG:
            raise ValueError("DEBUG must be False in production")
        
        if settings.DOCS_URL or settings.REDOC_URL:
            raise ValueError("API docs should be disabled in production")
        
        if "localhost" in settings.CORS_ORIGINS:
            raise ValueError("localhost should not be in CORS origins for production")


# Global settings instance - will be loaded based on environment
settings = get_settings()
