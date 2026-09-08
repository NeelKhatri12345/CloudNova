# Configuration Management

CloudNova uses **Pydantic Settings** for secure, environment-specific configuration management.

## 📁 Configuration Files

```
CloudNova/
├── .env                     # Development environment (active)
├── .env.example             # Template for new environments
├── .env.testing             # Testing environment
├── .env.production          # Production template
├── backend/config/
│   ├── development.env      # Development defaults
│   ├── testing.env          # Testing defaults
│   ├── staging.env          # Staging defaults
│   └── production.env       # Production defaults
└── backend/scripts/
    └── config_manager.py    # Configuration management CLI
```

## 🌍 Supported Environments

| Environment | Description | Configuration |
|-------------|-------------|---------------|
| **development** | Local development | Debug enabled, verbose logging, API docs enabled |
| **testing** | Automated tests | Fast settings, memory backends, docs disabled |
| **staging** | Pre-production testing | Production-like with docs enabled |
| **production** | Live deployment | Secure settings, docs disabled, optimized |

## 🔧 Configuration Structure

### Base Settings (All Environments)

```python
# Project Information
PROJECT_NAME: str = "CloudNova"
VERSION: str = "1.0.0"
DESCRIPTION: str = "CloudNova - Production-Ready Monorepo"

# Environment
ENVIRONMENT: str  # development|testing|staging|production
DEBUG: bool       # Enable debug mode

# Security
SECRET_KEY: SecretStr        # JWT secret key (required)
ALGORITHM: str = "HS256"     # JWT algorithm
ACCESS_TOKEN_EXPIRE_MINUTES: int = 30

# Database
DATABASE_URL: SecretStr      # PostgreSQL connection (required)
DATABASE_POOL_SIZE: int = 20
DATABASE_MAX_OVERFLOW: int = 10

# Redis
REDIS_URL: SecretStr         # Redis connection (required)
REDIS_MAX_CONNECTIONS: int = 10

# Logging
LOG_LEVEL: str = "INFO"      # DEBUG|INFO|WARNING|ERROR|CRITICAL
LOG_FORMAT: str = "text"     # text|json

# CORS
CORS_ORIGINS: List[str]      # Allowed origins
CORS_ALLOW_CREDENTIALS: bool = True

# Rate Limiting
RATE_LIMIT_PER_MINUTE: int = 60
RATE_LIMIT_BURST: int = 100
```

### Environment-Specific Overrides

#### Development
```python
DEBUG: bool = True
LOG_LEVEL: str = "DEBUG"
DATABASE_ECHO: bool = True   # Log SQL queries
DOCS_URL: str = "/docs"      # Enable API docs
```

#### Testing
```python
DEBUG: bool = False
LOG_LEVEL: str = "WARNING"
ACCESS_TOKEN_EXPIRE_MINUTES: int = 5  # Faster tests
RATE_LIMIT_PER_MINUTE: int = 10000    # No rate limiting
DOCS_URL: Optional[str] = None        # Disable docs
```

#### Production
```python
DEBUG: bool = False
LOG_LEVEL: str = "WARNING"
LOG_FORMAT: str = "json"
DOCS_URL: Optional[str] = None        # Disable docs
REDOC_URL: Optional[str] = None       # Disable docs
```

## 🔒 Security Features

### Secret Management
- All sensitive values use `SecretStr` (masked in logs)
- No hardcoded secrets in code
- Environment-specific secret generation
- Validation of secret strength

### Configuration Validation
- Required fields validation
- Environment-specific rules
- Production security checks
- Secret masking in logs

## 🚀 Quick Setup

### 1. Copy Environment File

```bash
# For development
cp .env.example .env

# For production
cp .env.production .env
```

### 2. Generate Secret Key

```bash
# Using Python
python -c "import secrets; print(secrets.token_urlsafe(64))"

# Using config manager
cd backend
python scripts/config_manager.py generate-key
```

### 3. Update Configuration

Edit `.env` with your values:

```bash
# Required values
SECRET_KEY=your-generated-secret-key-here
DATABASE_URL=postgresql://user:password@host:port/database
REDIS_URL=redis://host:port/database

# Optional customizations
ENVIRONMENT=development
LOG_LEVEL=INFO
CORS_ORIGINS=http://localhost:3000,https://yourdomain.com
```

### 4. Validate Configuration

```bash
cd backend
python scripts/config_manager.py validate
```

## 🛠️ Configuration Management CLI

The `config_manager.py` script provides utilities for managing configuration:

### Validate Configuration
```bash
python scripts/config_manager.py validate
```
- Checks all required variables
- Validates environment-specific rules
- Reports production security issues

### Generate Secret Key
```bash
python scripts/config_manager.py generate-key
python scripts/config_manager.py generate-key -o secret.txt
```

### Generate Environment File
```bash
python scripts/config_manager.py generate-env
python scripts/config_manager.py generate-env -o .env.new
```

### Compare Environments
```bash
python scripts/config_manager.py compare development production
```

### Show Current Configuration
```bash
python scripts/config_manager.py show
python scripts/config_manager.py show --verbose
```

### Check Environment Variables
```bash
python scripts/config_manager.py check-env
```

## 📋 Environment Variables Reference

### Required Variables

| Variable | Type | Description | Example |
|----------|------|-------------|---------|
| `SECRET_KEY` | SecretStr | JWT secret key | `abc123...` |
| `DATABASE_URL` | SecretStr | PostgreSQL connection | `postgresql://...` |
| `REDIS_URL` | SecretStr | Redis connection | `redis://...` |

### Optional Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `ENVIRONMENT` | development | Environment name |
| `DEBUG` | True | Enable debug mode |
| `LOG_LEVEL` | INFO | Logging level |
| `LOG_FORMAT` | text | Log format (text/json) |
| `DATABASE_POOL_SIZE` | 20 | DB connection pool size |
| `REDIS_MAX_CONNECTIONS` | 10 | Redis max connections |
| `CORS_ORIGINS` | localhost | Allowed CORS origins |
| `RATE_LIMIT_PER_MINUTE` | 60 | Rate limit threshold |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | 30 | JWT token expiry |

### Docker Compose Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `POSTGRES_USER` | cloudnova | Database username |
| `POSTGRES_PASSWORD` | - | Database password |
| `POSTGRES_DB` | cloudnova | Database name |
| `POSTGRES_PORT` | 5432 | Database port |
| `REDIS_PORT` | 6379 | Redis port |
| `BACKEND_PORT` | 8000 | Backend service port |
| `FRONTEND_PORT` | 3000 | Frontend service port |
| `VITE_API_URL` | http://localhost:8000 | Frontend API URL |

## 🔍 Loading Order

Configuration is loaded in this order (later values override earlier):

1. **Default values** (in Python code)
2. **Environment-specific defaults** (config/*.env files)
3. **Environment file** (.env, .env.testing, etc.)
4. **System environment variables**

## 🎯 Environment-Specific Usage

### Development
```bash
# Set environment
export ENVIRONMENT=development

# Or in .env file
ENVIRONMENT=development

# Auto-loaded settings:
# - Debug mode enabled
# - Verbose logging
# - API docs enabled
# - CORS for localhost
```

### Testing
```bash
# Use testing environment
export ENVIRONMENT=testing

# Or separate env file
cp .env.testing .env

# Auto-loaded settings:
# - Fast test settings
# - Memory backends
# - Docs disabled
# - No rate limiting
```

### Production
```bash
# Set environment
export ENVIRONMENT=production

# Or production env file
cp .env.production .env
# Update with actual production values

# Auto-loaded settings:
# - Debug disabled
# - Secure logging
# - Docs disabled
# - Strict CORS
```

## ⚡ Best Practices

### 1. Never Commit Secrets
```bash
# Add to .gitignore
.env
.env.local
.env.production
*.key
secrets/
```

### 2. Use Environment-Specific Files
```bash
# Development
.env

# Testing  
.env.testing

# Production
.env.production
```

### 3. Validate Before Deployment
```bash
# Always validate config
python scripts/config_manager.py validate

# Check production-specific issues
ENVIRONMENT=production python scripts/config_manager.py validate
```

### 4. Generate Strong Secrets
```bash
# Use crypto-strong generation
python scripts/config_manager.py generate-key

# Different key per environment
python scripts/config_manager.py generate-key > .env.production.key
```

### 5. Monitor Configuration
```bash
# Regular validation
python scripts/config_manager.py check-env

# Compare environments
python scripts/config_manager.py compare staging production
```

## 🐳 Docker Integration

### Development Docker Compose
```yaml
# Uses .env file automatically
backend:
  environment:
    DATABASE_URL: postgresql://${POSTGRES_USER}:${POSTGRES_PASSWORD}@postgres:5432/${POSTGRES_DB}
    REDIS_URL: redis://redis:6379/0
```

### Production Docker Compose
```yaml
# Set production environment
backend:
  environment:
    ENVIRONMENT: production
    SECRET_KEY: ${SECRET_KEY}
    DATABASE_URL: ${DATABASE_URL}
    REDIS_URL: ${REDIS_URL}
```

## 🔧 Troubleshooting

### Configuration Not Loading
```bash
# Check environment variable
echo $ENVIRONMENT

# Validate configuration
python scripts/config_manager.py validate

# Check file exists
ls -la .env
```

### Missing Environment Variables
```bash
# Check what's missing
python scripts/config_manager.py check-env

# Generate template
python scripts/config_manager.py generate-env -o .env
```

### Production Validation Errors
```bash
# Check production issues
ENVIRONMENT=production python scripts/config_manager.py validate

# Compare with working environment
python scripts/config_manager.py compare development production
```

### Secret Key Issues
```bash
# Generate new secret
python scripts/config_manager.py generate-key

# Check current secret (masked)
python scripts/config_manager.py show | grep SECRET_KEY
```

## 📚 Advanced Usage

### Custom Configuration Class
```python
from app.core.config import BaseConfig

class MyCustomConfig(BaseConfig):
    """Custom configuration with additional settings"""
    
    CUSTOM_API_KEY: SecretStr
    CUSTOM_TIMEOUT: int = 30
    
    class Config:
        env_prefix = "MY_APP_"
```

### Runtime Configuration Changes
```python
from app.core.config import get_settings

# Get fresh config (cached)
settings = get_settings()

# Force reload (bypass cache)
get_settings.cache_clear()
settings = get_settings()
```

### Programmatic Validation
```python
from app.core.config_validator import validate_environment_config

try:
    settings = validate_environment_config()
    print("✅ Configuration is valid")
except ConfigurationError as e:
    print(f"❌ Configuration error: {e}")
```

## 🎯 Configuration Examples

### Minimal Development
```bash
ENVIRONMENT=development
SECRET_KEY=dev-secret-key-here
DATABASE_URL=postgresql://cloudnova:password@localhost:5432/cloudnova
REDIS_URL=redis://localhost:6379/0
```

### Full Production
```bash
ENVIRONMENT=production
DEBUG=false
SECRET_KEY=prod-64-char-secret-key-generated-with-secrets-module
DATABASE_URL=postgresql://prod_user:secure_pass@prod-db:5432/cloudnova_prod
REDIS_URL=redis://prod_user:secure_pass@prod-redis:6379/0
LOG_LEVEL=WARNING
LOG_FORMAT=json
CORS_ORIGINS=https://yourdomain.com,https://www.yourdomain.com
RATE_LIMIT_PER_MINUTE=60
EMAIL_BACKEND=smtp
EMAIL_HOST=smtp.gmail.com
EMAIL_USERNAME=noreply@yourdomain.com
EMAIL_PASSWORD=app-specific-password
```

---

## 📞 Support

- **Validate config**: `python scripts/config_manager.py validate`
- **Check setup**: `python scripts/config_manager.py check-env`
- **Generate keys**: `python scripts/config_manager.py generate-key`
- **Compare envs**: `python scripts/config_manager.py compare dev prod`

**Your configuration is secure and environment-aware!** 🔒✨