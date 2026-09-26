"""
Top-level pytest configuration.

Stubs out environment variables required by ``app.core.config`` before any
application module is imported.  This lets unit tests run without a real
.env file, database, or Redis connection.
"""

import os

# Must be set BEFORE any app module imports fire.
os.environ.setdefault("ENVIRONMENT", "testing")
os.environ.setdefault("SECRET_KEY", "test-secret-key-that-is-long-enough-to-pass-validation")
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost:5432/test_db")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/0")
