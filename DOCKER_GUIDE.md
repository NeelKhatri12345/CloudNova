# Docker Guide for CloudNova

Complete guide to running CloudNova with Docker.

## 🐳 What's Containerized

CloudNova includes **4 services** running in Docker containers:

1. **PostgreSQL 15** - Primary database
2. **Redis 7** - Cache and session store
3. **FastAPI Backend** - Python API server
4. **React Frontend** - Vite development server

## 📦 Docker Files Overview

### Core Files

```
CloudNova/
├── docker-compose.yml           # Development orchestration
├── docker-compose.prod.yml      # Production orchestration
├── .env                         # Environment variables (created)
├── .env.example                 # Environment template
│
├── backend/
│   ├── Dockerfile              # Backend container image
│   └── .dockerignore           # Exclude files from image
│
└── frontend/
    ├── Dockerfile              # Frontend multi-stage image
    ├── .dockerignore           # Exclude files from image
    └── nginx.conf              # Production web server config
```

## 🚀 Quick Start

### Method 1: Using Startup Script (Recommended)

```powershell
# One command to rule them all
.\docker-start.ps1
```

This script will:
- ✅ Check Docker is running
- ✅ Create .env if missing
- ✅ Build all images
- ✅ Start all services
- ✅ Show service status
- ✅ Test health endpoints

### Method 2: Manual Commands

```powershell
# Build and start all services
docker-compose up --build -d

# View logs
docker-compose logs -f

# Stop services
docker-compose down
```

## 📋 Service Details

### 1. PostgreSQL Container

**Image**: `postgres:15-alpine`

**Configuration**:
```yaml
Port: 5432
User: cloudnova
Password: cloudnova_dev_password
Database: cloudnova
```

**Health Check**: `pg_isready` every 10 seconds

**Volume**: `postgres_data` - Persists database data

**Access from host**:
```bash
psql -h localhost -U cloudnova -d cloudnova
```

### 2. Redis Container

**Image**: `redis:7-alpine`

**Configuration**:
```yaml
Port: 6379
Persistence: AOF (Append Only File)
```

**Health Check**: `redis-cli ping` every 10 seconds

**Volume**: `redis_data` - Persists cache data

**Access from host**:
```bash
redis-cli -h localhost -p 6379
```

### 3. Backend Container (FastAPI)

**Base Image**: `python:3.11-slim`

**Build Process**:
1. Install system dependencies (gcc, postgresql-client, curl)
2. Install Python packages from requirements.txt
3. Copy application code
4. Create non-root user (appuser)

**Configuration**:
```yaml
Port: 8000
Hot Reload: Enabled (uvicorn --reload)
Volume: ./backend mounted to /app
```

**Health Check**: `curl http://localhost:8000/health`

**Startup Command**:
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

**Environment Variables**:
- `DATABASE_URL` - PostgreSQL connection string
- `REDIS_URL` - Redis connection string
- `SECRET_KEY` - JWT secret
- `ENVIRONMENT` - development/production
- `LOG_LEVEL` - Logging level
- `CORS_ORIGINS` - Allowed origins

### 4. Frontend Container (React)

**Base Image**: `node:20-alpine`

**Build Process** (Development):
1. Install Node.js packages
2. Copy source code
3. Start Vite dev server

**Build Process** (Production):
1. Build stage: Create optimized bundle
2. Production stage: Serve with Nginx

**Configuration**:
```yaml
Port: 3000 (dev) / 80 (prod)
Hot Reload: Enabled (Vite HMR)
Volume: ./frontend mounted to /app
Node Modules: Cached in anonymous volume
```

**Startup Command**:
```bash
npm run dev -- --host 0.0.0.0 --port 3000
```

**Environment Variables**:
- `VITE_API_URL` - Backend API URL

## 🔗 Service Dependencies

```
PostgreSQL (healthy)
     ↓
Redis (healthy)
     ↓
Backend (depends on postgres + redis)
     ↓
Frontend (depends on backend)
```

Docker Compose ensures services start in the correct order and wait for health checks.

## 🌐 Networking

All services run on a custom bridge network: `cloudnova-network`

**Internal Communication**:
- Frontend → Backend: `http://backend:8000`
- Backend → PostgreSQL: `postgres:5432`
- Backend → Redis: `redis:6379`

**External Access**:
- Frontend: `http://localhost:3000`
- Backend: `http://localhost:8000`
- PostgreSQL: `localhost:5432`
- Redis: `localhost:6379`

## 💾 Volumes

### Named Volumes (Persistent Data)

1. **postgres_data**
   - Stores PostgreSQL database files
   - Persists between container restarts
   - Location: Docker volume storage

2. **redis_data**
   - Stores Redis AOF/RDB files
   - Persists cache data
   - Location: Docker volume storage

3. **backend_cache**
   - Stores Python cache files
   - Speeds up rebuilds
   - Location: Docker volume storage

### Bind Mounts (Development)

1. **Backend Code**: `./backend` → `/app`
   - Hot reload on code changes
   - Changes reflect immediately

2. **Frontend Code**: `./frontend` → `/app`
   - Vite HMR (Hot Module Replacement)
   - Instant updates in browser

## 🏥 Health Checks

### Backend Health Check
```yaml
Endpoint: GET /health
Interval: 30 seconds
Timeout: 10 seconds
Retries: 3
Start Period: 40 seconds
```

**Response**:
```json
{
  "status": "healthy",
  "environment": "development",
  "version": "1.0.0",
  "timestamp": "2024-..."
}
```

### Readiness Check
```yaml
Endpoint: GET /health/ready
```

**Response**:
```json
{
  "status": "ready",
  "database": true,
  "cache": true,
  "timestamp": "2024-..."
}
```

## 🛠️ Common Commands

### Service Management

```bash
# Start all services
docker-compose up -d

# Start with build
docker-compose up --build -d

# Stop all services
docker-compose down

# Restart services
docker-compose restart

# Stop and remove volumes (clean slate)
docker-compose down -v
```

### Viewing Logs

```bash
# All services
docker-compose logs -f

# Specific service
docker-compose logs -f backend
docker-compose logs -f frontend
docker-compose logs -f postgres
docker-compose logs -f redis

# Last 100 lines
docker-compose logs --tail=100

# Since 1 hour ago
docker-compose logs --since 1h
```

### Service Status

```bash
# List running containers
docker-compose ps

# Detailed status
docker-compose ps -a

# Check health status
docker inspect cloudnova-backend --format='{{.State.Health.Status}}'
```

### Accessing Containers

```bash
# Backend shell
docker-compose exec backend bash

# Frontend shell
docker-compose exec frontend sh

# PostgreSQL shell
docker-compose exec postgres psql -U cloudnova -d cloudnova

# Redis CLI
docker-compose exec redis redis-cli
```

### Database Operations

```bash
# Run migrations (when you add them)
docker-compose exec backend alembic upgrade head

# Create database backup
docker-compose exec postgres pg_dump -U cloudnova cloudnova > backup.sql

# Restore database
docker-compose exec -T postgres psql -U cloudnova cloudnova < backup.sql

# Access database
docker-compose exec postgres psql -U cloudnova -d cloudnova
```

## 🔧 Troubleshooting

### Services Won't Start

```bash
# Check logs
docker-compose logs

# Remove old containers and volumes
docker-compose down -v

# Rebuild from scratch
docker-compose build --no-cache
docker-compose up -d
```

### Port Already in Use

```bash
# Find process using port 8000
netstat -ano | findstr :8000

# Kill process (Windows)
taskkill /PID <PID> /F

# Or change port in .env
BACKEND_PORT=8001
```

### Database Connection Errors

```bash
# Wait for PostgreSQL to initialize (first run takes ~30 seconds)
docker-compose logs postgres

# Check if PostgreSQL is healthy
docker-compose ps postgres

# Test connection
docker-compose exec postgres pg_isready -U cloudnova
```

### Frontend Not Loading

```bash
# Check Vite server logs
docker-compose logs frontend

# Rebuild node_modules
docker-compose down
docker-compose up --build frontend

# Clear browser cache
# Open DevTools → Application → Clear Storage
```

### Backend Import Errors

```bash
# Rebuild backend with fresh Python packages
docker-compose build --no-cache backend
docker-compose up -d backend
```

## 🧹 Cleaning Up

### Remove Everything

```bash
# Stop and remove containers, networks, volumes
docker-compose down -v

# Remove images
docker rmi cloudnova-backend cloudnova-frontend

# Prune unused Docker resources
docker system prune -a
```

### Selective Cleanup

```bash
# Remove containers only
docker-compose down

# Remove specific volume
docker volume rm cloudnova_postgres_data

# Rebuild specific service
docker-compose build backend
```

## 📊 Resource Usage

### Check Resource Consumption

```bash
# Real-time stats
docker stats

# Container resource limits (production)
docker-compose -f docker-compose.prod.yml config
```

### Typical Resource Usage

| Service | CPU | Memory | Disk |
|---------|-----|--------|------|
| PostgreSQL | ~5% | ~50MB | ~200MB |
| Redis | ~2% | ~30MB | ~50MB |
| Backend | ~10% | ~100MB | ~500MB |
| Frontend | ~5% | ~200MB | ~300MB |

## 🚀 Production Deployment

Use `docker-compose.prod.yml` for production:

```bash
# Build production images
docker-compose -f docker-compose.prod.yml build

# Start production services
docker-compose -f docker-compose.prod.yml up -d

# View logs
docker-compose -f docker-compose.prod.yml logs -f
```

**Production Changes**:
- ✅ Gunicorn + Uvicorn workers (backend)
- ✅ Nginx serving optimized React build
- ✅ No hot reload
- ✅ Reduced logging
- ✅ Resource limits
- ✅ Security hardening

## 🔐 Security Best Practices

### Development

- ✅ Services isolated in Docker network
- ✅ Non-root users in containers
- ✅ Read-only file systems where possible
- ✅ Health checks enabled

### Production

- ✅ Change default passwords in .env
- ✅ Use secrets management (Docker secrets, Vault)
- ✅ Don't expose database ports
- ✅ Use reverse proxy (Nginx)
- ✅ Enable SSL/TLS
- ✅ Scan images for vulnerabilities
- ✅ Keep images updated

## 📚 Environment Variables

### Required Variables

```bash
# Database
POSTGRES_USER=cloudnova
POSTGRES_PASSWORD=<change-this>
POSTGRES_DB=cloudnova

# Backend
SECRET_KEY=<generate-secure-key>
DATABASE_URL=postgresql://...
REDIS_URL=redis://...

# Frontend
VITE_API_URL=http://localhost:8000
```

### Generate Secure Keys

```bash
# Python
python -c "import secrets; print(secrets.token_urlsafe(64))"

# PowerShell
[Convert]::ToBase64String((1..64 | ForEach-Object { Get-Random -Minimum 0 -Maximum 256 }))
```

## 🎯 Next Steps

1. **Verify Setup**: Run `.\docker-start.ps1`
2. **Check Services**: Visit http://localhost:3000
3. **View API Docs**: Visit http://localhost:8000/docs
4. **Start Coding**: Edit files, see changes instantly
5. **Add Features**: Follow ARCHITECTURE.md

## 📞 Support

- **Logs**: `docker-compose logs -f`
- **Status**: `docker-compose ps`
- **Health**: `curl http://localhost:8000/health/ready`
- **Docs**: See README.md, ARCHITECTURE.md

---

**Your Docker environment is ready!** 🐳🚀

Run `.\docker-start.ps1` to begin!
