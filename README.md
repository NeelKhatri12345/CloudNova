# CloudNova - Production-Ready Monorepo

A modern, scalable monorepo built with clean architecture principles.

## Architecture

### Backend
- **Framework**: FastAPI
- **Database**: PostgreSQL
- **Cache**: Redis
- **Architecture**: Clean Architecture with repository pattern

### Frontend
- **Framework**: React 18
- **Language**: TypeScript
- **Build Tool**: Vite
- **Styling**: CSS Modules (ready for your choice)

## Project Structure

```
CloudNova/
├── backend/              # FastAPI backend service
│   └── app/
│       ├── api/         # API routes and endpoints
│       ├── core/        # Core configuration, settings, dependencies
│       ├── models/      # SQLAlchemy models
│       ├── schemas/     # Pydantic schemas
│       ├── services/    # Business logic layer
│       ├── repositories/ # Data access layer
│       ├── integrations/ # External service integrations
│       └── utils/       # Utility functions
├── frontend/            # React + TypeScript frontend
│   └── src/
│       ├── components/  # Reusable UI components
│       ├── pages/       # Page components
│       ├── services/    # API clients and services
│       ├── hooks/       # Custom React hooks
│       ├── layouts/     # Layout components
│       └── types/       # TypeScript type definitions
└── docker-compose.yml   # Multi-service orchestration
```

## Getting Started

### Prerequisites
- Docker & Docker Compose
- Node.js 18+ (for local frontend development)
- Python 3.11+ (for local backend development)

### Quick Start with Docker

1. **Clone and setup environment**
   ```bash
   cp .env.example .env
   # Edit .env with your configuration
   ```

2. **Start all services**
   ```bash
   docker-compose up -d
   ```

3. **Access services**
   - Frontend: http://localhost:3000
   - Backend API: http://localhost:8000
   - API Documentation: http://localhost:8000/docs
   - Health Check: http://localhost:8000/health

### Local Development

#### Backend Setup

```bash
cd backend

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Run migrations (when you add them)
# alembic upgrade head

# Start development server
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

#### Frontend Setup

```bash
cd frontend

# Install dependencies
npm install

# Start development server
npm run dev
```

## Configuration Management

CloudNova uses **Pydantic Settings** for secure, environment-specific configuration.

### Quick Setup

1. **Copy environment file**
   ```bash
   cp .env.example .env
   ```

2. **Generate secret key**
   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(64))"
   ```

3. **Update .env with your values**
   ```bash
   SECRET_KEY=your-generated-secret-key
   DATABASE_URL=postgresql://user:pass@localhost:5432/cloudnova
   REDIS_URL=redis://localhost:6379/0
   ```

4. **Validate configuration**
   ```bash
   cd backend
   python scripts/config_manager.py validate
   ```

### Environment Variables

#### Required
- `SECRET_KEY`: JWT secret key (generate with secrets.token_urlsafe(64))
- `DATABASE_URL`: PostgreSQL connection string
- `REDIS_URL`: Redis connection string

#### Optional
- `ENVIRONMENT`: development/testing/staging/production (default: development)
- `LOG_LEVEL`: DEBUG/INFO/WARNING/ERROR (default: INFO)
- `CORS_ORIGINS`: Comma-separated allowed origins
- `RATE_LIMIT_PER_MINUTE`: API rate limit (default: 60)

### Environment-Specific Configuration

- **Development**: Debug enabled, verbose logging, API docs enabled
- **Testing**: Fast settings, memory backends, docs disabled
- **Production**: Secure settings, docs disabled, JSON logging

See [CONFIGURATION.md](CONFIGURATION.md) for detailed documentation.

## API Documentation

Once the backend is running, visit:
- **Swagger UI**: http://localhost:8000/docs
- **ReDoc**: http://localhost:8000/redoc

## Health Checks

The backend provides health check endpoints:
- `GET /health` - Basic health status
- `GET /health/ready` - Readiness check (includes DB, Redis)

## Docker Services

- **backend**: FastAPI application (port 8000)
- **frontend**: React application (port 3000)
- **postgres**: PostgreSQL database (port 5432)
- **redis**: Redis cache (port 6379)

## Development Workflow

1. Make changes to your code
2. Run linters and tests (add your testing setup)
3. Commit with clear messages
4. Push and create PR

## Production Deployment

1. Set environment variables securely
2. Use production-grade WSGI server (Gunicorn + Uvicorn workers)
3. Set up reverse proxy (Nginx)
4. Configure SSL certificates
5. Set up monitoring and logging
6. Configure auto-scaling policies

## Monitoring & Logging

- Structured logging with Python's logging module
- Log aggregation ready (configure your preferred solution)
- Health endpoints for monitoring systems

## Security Considerations

- Environment-based configuration
- CORS configured (update for production domains)
- SQL injection protection via SQLAlchemy ORM
- Input validation with Pydantic
- Password hashing (when implementing auth)

## Contributing

1. Follow clean architecture principles
2. Keep business logic in services layer
3. Use repositories for data access
4. Add type hints and docstrings
5. Write tests for new features

## License

[Your License Here]

## Support

[Your Support Information]
