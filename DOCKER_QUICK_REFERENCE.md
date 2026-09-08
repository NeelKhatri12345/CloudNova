# 🐳 Docker Quick Reference

Quick commands for CloudNova Docker operations.

## 🚀 Start Here

```powershell
# Validate setup
.\validate-docker.ps1

# Start everything
.\docker-start.ps1

# Access your app
http://localhost:3000
```

## 📦 Service Management

```bash
# Start all services
docker-compose up -d

# Start with rebuild
docker-compose up --build -d

# Stop all services
docker-compose down

# Stop and remove volumes (clean slate)
docker-compose down -v

# Restart all services
docker-compose restart

# Restart specific service
docker-compose restart backend
```

## 📊 Monitoring

```bash
# View all logs (live)
docker-compose logs -f

# View specific service logs
docker-compose logs -f backend
docker-compose logs -f frontend
docker-compose logs -f postgres
docker-compose logs -f redis

# Check service status
docker-compose ps

# Check resource usage
docker stats

# Check health status
docker inspect cloudnova-backend --format='{{.State.Health.Status}}'
```

## 🔧 Debugging

```bash
# Enter backend container
docker-compose exec backend bash

# Enter frontend container
docker-compose exec frontend sh

# Access PostgreSQL
docker-compose exec postgres psql -U cloudnova -d cloudnova

# Access Redis CLI
docker-compose exec redis redis-cli

# View environment variables
docker-compose exec backend env
```

## 💾 Database Operations

```bash
# Create backup
docker-compose exec postgres pg_dump -U cloudnova cloudnova > backup.sql

# Restore backup
docker-compose exec -T postgres psql -U cloudnova cloudnova < backup.sql

# Access database shell
docker-compose exec postgres psql -U cloudnova -d cloudnova

# Run SQL query
docker-compose exec postgres psql -U cloudnova -d cloudnova -c "SELECT version();"
```

## 🔄 Rebuild Services

```bash
# Rebuild all services
docker-compose build --no-cache

# Rebuild specific service
docker-compose build --no-cache backend

# Rebuild and restart
docker-compose up -d --build backend
```

## 🧹 Cleanup

```bash
# Remove containers
docker-compose down

# Remove containers and volumes
docker-compose down -v

# Remove images
docker rmi cloudnova-backend cloudnova-frontend

# Full cleanup (careful!)
docker system prune -a
```

## 🏥 Health Checks

```bash
# Test backend health
curl http://localhost:8000/health

# Test backend readiness (includes DB & Redis)
curl http://localhost:8000/health/ready

# Test frontend
curl http://localhost:3000

# Test PostgreSQL
docker-compose exec postgres pg_isready -U cloudnova

# Test Redis
docker-compose exec redis redis-cli ping
```

## 🐛 Troubleshooting

```bash
# View recent errors
docker-compose logs --tail=50

# Check why a service failed
docker-compose logs backend

# Restart a stuck service
docker-compose restart backend

# Force recreate containers
docker-compose up -d --force-recreate

# Clean restart
docker-compose down -v && docker-compose up --build -d
```

## 📍 Access URLs

| Service | URL | Description |
|---------|-----|-------------|
| Frontend | http://localhost:3000 | Web application |
| Backend | http://localhost:8000 | REST API |
| API Docs | http://localhost:8000/docs | Swagger UI |
| ReDoc | http://localhost:8000/redoc | Alternative API docs |
| Health | http://localhost:8000/health | Health check |
| Readiness | http://localhost:8000/health/ready | Readiness check |

## 🔌 Database Connections

### PostgreSQL
```
Host: localhost
Port: 5432
User: cloudnova
Password: cloudnova_dev_password
Database: cloudnova

Connection String:
postgresql://cloudnova:cloudnova_dev_password@localhost:5432/cloudnova
```

### Redis
```
Host: localhost
Port: 6379
Database: 0

Connection String:
redis://localhost:6379/0
```

## 📝 Common Tasks

### Update Python Dependencies
```bash
# Edit backend/requirements.txt
# Then rebuild
docker-compose build --no-cache backend
docker-compose up -d backend
```

### Update Node Dependencies
```bash
# Edit frontend/package.json
# Then rebuild
docker-compose build --no-cache frontend
docker-compose up -d frontend
```

### View Container Logs Since Startup
```bash
docker-compose logs --tail=1000 backend
```

### Execute Command in Container
```bash
docker-compose exec backend python -m pytest
docker-compose exec frontend npm test
```

## 🎯 Quick Fixes

### Backend won't start
```bash
docker-compose logs backend
docker-compose restart postgres redis
docker-compose up -d backend
```

### Frontend won't load
```bash
docker-compose logs frontend
docker-compose build --no-cache frontend
docker-compose up -d frontend
```

### Database connection error
```bash
# Wait for PostgreSQL to fully start (30-60 seconds)
docker-compose logs postgres
docker-compose exec postgres pg_isready -U cloudnova
```

### Port already in use
```bash
# Check what's using the port
netstat -ano | findstr :8000

# Or change port in .env file
BACKEND_PORT=8001
```

## 🔐 Environment Variables

Edit `.env` file:

```bash
# Database
POSTGRES_USER=cloudnova
POSTGRES_PASSWORD=your_password_here
POSTGRES_DB=cloudnova

# Backend
SECRET_KEY=your_secret_key_here
ENVIRONMENT=development
LOG_LEVEL=info

# Frontend
VITE_API_URL=http://localhost:8000
```

After editing, restart services:
```bash
docker-compose down
docker-compose up -d
```

## 📚 Full Documentation

- **DOCKER_SUMMARY.md** - Complete overview
- **DOCKER_GUIDE.md** - Detailed guide
- **docker-start.ps1** - Automated startup
- **validate-docker.ps1** - Configuration validator

---

## 💡 Tips

1. **First time startup**: Wait 30-60 seconds for database initialization
2. **Code changes**: Automatically detected (hot reload)
3. **Database data**: Persisted in Docker volumes
4. **Clean restart**: Use `docker-compose down -v` to reset everything
5. **Check health**: Always check `/health/ready` for complete status

---

**Need more help?** Run `.\validate-docker.ps1` or check **DOCKER_GUIDE.md**
