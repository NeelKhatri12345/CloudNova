"""
Configuration Validator

Validates configuration settings and provides utilities for configuration management.
"""
import os
import secrets
from typing import Dict, List, Optional
from pydantic import ValidationError

from app.core.config import BaseConfig, get_settings, validate_config
from app.core.logging import get_logger

logger = get_logger(__name__)


class ConfigurationError(Exception):
    """Configuration validation error"""
    pass


def validate_environment_config() -> BaseConfig:
    """
    Validate the current environment configuration
    
    Returns:
        Validated configuration settings
        
    Raises:
        ConfigurationError: If configuration is invalid
    """
    try:
        settings = get_settings()
        validate_config(settings)
        logger.info(f"Configuration validated successfully for environment: {settings.ENVIRONMENT}")
        return settings
    except ValidationError as e:
        error_msg = f"Configuration validation failed: {e}"
        logger.error(error_msg)
        raise ConfigurationError(error_msg) from e
    except ValueError as e:
        error_msg = f"Invalid configuration: {e}"
        logger.error(error_msg)
        raise ConfigurationError(error_msg) from e


def check_required_env_vars() -> Dict[str, bool]:
    """
    Check if required environment variables are set
    
    Returns:
        Dictionary mapping variable names to their availability
    """
    required_vars = [
        "SECRET_KEY",
        "DATABASE_URL", 
        "REDIS_URL"
    ]
    
    results = {}
    for var in required_vars:
        value = os.getenv(var)
        results[var] = bool(value and value.strip())
        
        if not results[var]:
            logger.warning(f"Required environment variable {var} is not set")
    
    return results


def generate_example_env() -> str:
    """
    Generate an example .env file with secure defaults
    
    Returns:
        Example .env file content
    """
    secret_key = secrets.token_urlsafe(64)
    
    return f"""# CloudNova Environment Configuration
# Copy this to .env and update with your actual values

# Environment (development, testing, staging, production)
ENVIRONMENT=development

# Security - IMPORTANT: Generate new secret key for each environment
SECRET_KEY={secret_key}

# Database Configuration
DATABASE_URL=postgresql://cloudnova:your_db_password@localhost:5432/cloudnova

# Redis Configuration
REDIS_URL=redis://localhost:6379/0

# Optional: API Configuration
CORS_ORIGINS=http://localhost:3000,http://localhost:5173

# Optional: Logging
LOG_LEVEL=INFO

# Optional: Rate Limiting
RATE_LIMIT_PER_MINUTE=60
"""


def load_config_from_file(file_path: str) -> Dict[str, str]:
    """
    Load configuration from an environment file
    
    Args:
        file_path: Path to the environment file
        
    Returns:
        Dictionary of environment variables
    """
    config = {}
    
    if not os.path.exists(file_path):
        logger.warning(f"Configuration file not found: {file_path}")
        return config
    
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            for line_num, line in enumerate(f, 1):
                line = line.strip()
                
                # Skip empty lines and comments
                if not line or line.startswith('#'):
                    continue
                
                # Parse key=value pairs
                if '=' in line:
                    key, value = line.split('=', 1)
                    key = key.strip()
                    value = value.strip()
                    
                    # Remove quotes from value
                    if value.startswith('"') and value.endswith('"'):
                        value = value[1:-1]
                    elif value.startswith("'") and value.endswith("'"):
                        value = value[1:-1]
                    
                    config[key] = value
                else:
                    logger.warning(f"Invalid line format in {file_path} at line {line_num}: {line}")
    
    except Exception as e:
        logger.error(f"Error reading configuration file {file_path}: {e}")
    
    return config


def compare_configs(env1: str, env2: str) -> Dict[str, Dict[str, Optional[str]]]:
    """
    Compare configuration between two environments
    
    Args:
        env1: First environment name
        env2: Second environment name
        
    Returns:
        Dictionary showing differences between configurations
    """
    config1_path = f"config/{env1}.env"
    config2_path = f"config/{env2}.env"
    
    config1 = load_config_from_file(config1_path)
    config2 = load_config_from_file(config2_path)
    
    all_keys = set(config1.keys()) | set(config2.keys())
    differences = {}
    
    for key in sorted(all_keys):
        val1 = config1.get(key)
        val2 = config2.get(key)
        
        if val1 != val2:
            differences[key] = {
                env1: val1,
                env2: val2
            }
    
    return differences


def get_sensitive_keys() -> List[str]:
    """
    Get list of sensitive configuration keys that should not be logged
    
    Returns:
        List of sensitive configuration keys
    """
    return [
        "SECRET_KEY",
        "DATABASE_URL",
        "REDIS_URL", 
        "EMAIL_PASSWORD",
        "API_KEY",
        "PRIVATE_KEY",
        "TOKEN"
    ]


def mask_sensitive_values(config: Dict[str, str]) -> Dict[str, str]:
    """
    Mask sensitive values in configuration for logging
    
    Args:
        config: Configuration dictionary
        
    Returns:
        Configuration with sensitive values masked
    """
    sensitive_keys = get_sensitive_keys()
    masked_config = config.copy()
    
    for key, value in masked_config.items():
        if any(sensitive_key.lower() in key.lower() for sensitive_key in sensitive_keys):
            if value:
                masked_config[key] = f"{value[:4]}***{value[-4:]}" if len(value) > 8 else "***"
            else:
                masked_config[key] = "***"
    
    return masked_config


def print_config_summary(settings: BaseConfig) -> None:
    """
    Print a summary of the current configuration
    
    Args:
        settings: Configuration settings
    """
    print(f"\n🔧 CloudNova Configuration Summary")
    print(f"{'=' * 40}")
    print(f"Environment: {settings.ENVIRONMENT}")
    print(f"Debug Mode: {settings.DEBUG}")
    print(f"Log Level: {settings.LOG_LEVEL}")
    print(f"API Prefix: {settings.API_V1_PREFIX}")
    
    # Database info (masked)
    db_url = settings.get_database_url()
    db_masked = f"{db_url[:12]}***" if len(db_url) > 12 else "***"
    print(f"Database: {db_masked}")
    
    # Redis info (masked)  
    redis_url = settings.get_redis_url()
    redis_masked = f"{redis_url[:8]}***" if len(redis_url) > 8 else "***"
    print(f"Redis: {redis_masked}")
    
    print(f"CORS Origins: {len(settings.CORS_ORIGINS)} configured")
    print(f"Rate Limit: {settings.RATE_LIMIT_PER_MINUTE}/min")
    
    if settings.DOCS_URL:
        print(f"API Docs: Enabled")
    else:
        print(f"API Docs: Disabled")
    
    print(f"{'=' * 40}\n")


def validate_production_config(settings: BaseConfig) -> List[str]:
    """
    Validate production-specific configuration requirements
    
    Args:
        settings: Configuration settings
        
    Returns:
        List of validation errors/warnings
    """
    issues = []
    
    if settings.ENVIRONMENT != "production":
        return issues
    
    # Check debug mode
    if settings.DEBUG:
        issues.append("DEBUG should be False in production")
    
    # Check API docs
    if settings.DOCS_URL or settings.REDOC_URL:
        issues.append("API documentation should be disabled in production")
    
    # Check CORS origins
    for origin in settings.CORS_ORIGINS:
        if "localhost" in origin or "127.0.0.1" in origin:
            issues.append(f"Localhost origin found in production CORS: {origin}")
    
    # Check secret key strength
    secret_key = settings.get_secret_key()
    if len(secret_key) < 64:
        issues.append("SECRET_KEY should be at least 64 characters in production")
    
    # Check if using default values
    if "dev-secret" in secret_key.lower() or "test" in secret_key.lower():
        issues.append("SECRET_KEY appears to be a default/test value")
    
    # Check database URL
    db_url = settings.get_database_url()
    if "localhost" in db_url or "127.0.0.1" in db_url:
        issues.append("Database URL should not use localhost in production")
    
    # Check Redis URL
    redis_url = settings.get_redis_url()
    if "localhost" in redis_url or "127.0.0.1" in redis_url:
        issues.append("Redis URL should not use localhost in production")
    
    return issues