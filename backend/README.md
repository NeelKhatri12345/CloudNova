# CloudNova Backend

FastAPI backend with clean architecture.

## Features

- 🚀 FastAPI with async support
- 🐘 PostgreSQL with SQLAlchemy ORM
- ⚡ Redis for caching
- 🏗️ Clean architecture (layers: API, Services, Repositories)
- 📝 Structured logging
- 🔒 Security utilities (password hashing, JWT)
- 🏥 Health check endpoints
- 📚 Auto-generated API documentation

## Project Structure

```
app/
├── api/           # API routes and endpoints
├── core/          # Core configuration (database, cache, logging)
├── models/        # SQLAlchemy database models
├── schemas/       # Pydantic request/response schemas
├── services/      # Business logic layer
├── repositories/  # Data access layer
├── integrations/  # External service integrations
└── utils/         # Utility functions
```

## Architecture Layers

### API Layer (`app/api/`)
- Handles HTTP requests/responses
- Input validation
- Calls service layer

### Services Layer (`app/services/`)
- Contains business logic
- Orchestrates repositories and integrations
- Handles transactions

### Repository Layer (`app/repositories/`)
- Database operations (CRUD)
- Query construction
- Data access abstraction

### Models Layer (`app/models/`)
- SQLAlchemy ORM models
- Database table definitions

### Schemas Layer (`app/schemas/`)
- Pydantic models for validation
- Request/response serialization

## Getting Started

### Install Dependencies

```bash
# Create virtual environment
python -m venv venv

# Activate virtual environment
# Windows
venv\Scripts\activate
# Linux/Mac
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

### Environment Variables

Create a `.env` file:

```env
DATABASE_URL=postgresql://cloudnova:password@localhost:5432/cloudnova
REDIS_URL=redis://localhost:6379/0
SECRET_KEY=your-secret-key-here
ENVIRONMENT=development
LOG_LEVEL=INFO
```

### Run Development Server

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### API Documentation

Once running, visit:
- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc

## Health Endpoints

- `GET /health` - Basic health check
- `GET /health/ready` - Readiness check (includes DB and Redis)

## Database Migrations (Alembic + async SQLAlchemy)

Migrations use **asyncpg** via `postgresql+asyncpg://` (derived from `DATABASE_URL`).

```bash
cd backend

# Apply migrations
alembic upgrade head

# Create a new revision (after model changes)
alembic revision --autogenerate -m "describe change"

# Roll back one revision
alembic downgrade -1
```

With Docker Compose:

```bash
docker-compose exec backend alembic upgrade head
```

### Models

| Model | Table | Description |
|-------|--------|-------------|
| `User` | `users` | Application user |
| `AWSAccount` | `aws_accounts` | Linked AWS account (per user) |
| `CostRecord` | `cost_records` | Service cost for a date/granularity |
| `Recommendation` | `recommendations` | Cost optimization recommendation |

Repositories: `UserRepository`, `AWSAccountRepository`, `CostRecordRepository`, `RecommendationRepository` (async, no business logic).

## Code Organization

### Adding a New Feature

1. **Model** - Define database model in `models/`
2. **Schema** - Create Pydantic schemas in `schemas/`
3. **Repository** - Create repository in `repositories/`
4. **Service** - Implement business logic in `services/`
5. **API** - Create API endpoints in `api/`

### Example Flow

```
HTTP Request → API Router → Service → Repository → Database
                              ↓
                         Integration (if needed)
```

## Best Practices

- Use type hints everywhere
- Follow clean architecture principles
- Keep business logic in services
- Use repositories for all database access
- Handle errors gracefully
- Add docstrings to functions
- Use dependency injection

## Testing

(Add your testing framework)

```bash
pytest
```

## Production Deployment

Use Gunicorn with Uvicorn workers:

```bash
gunicorn app.main:app \
  --workers 4 \
  --worker-class uvicorn.workers.UvicornWorker \
  --bind 0.0.0.0:8000
```
