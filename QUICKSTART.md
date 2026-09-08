# CloudNova Quick Start Guide

Get CloudNova up and running in under 5 minutes!

## Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) installed
- Basic command line knowledge

## 🚀 Quick Start (Docker)

### 1. Clone and Setup

```bash
# Clone the repository
git clone <repository-url>
cd CloudNova

# Copy environment file
cp .env.example .env
```

### 2. Start Everything

**Windows (PowerShell):**
```powershell
.\dev.ps1 up
```

**Linux/Mac:**
```bash
make up
# or
docker-compose up -d
```

### 3. Access Your Application

🎉 **That's it!** Your application is now running:

- 🌐 **Frontend**: http://localhost:3000
- 🚀 **Backend API**: http://localhost:8000
- 📚 **API Docs**: http://localhost:8000/docs
- ❤️ **Health Check**: http://localhost:8000/health

## 📝 What Just Happened?

Docker Compose started 4 services:

1. **PostgreSQL** - Your database (port 5432)
2. **Redis** - Your cache (port 6379)
3. **Backend** - FastAPI server (port 8000)
4. **Frontend** - React app (port 3000)

## 🛠️ Development Workflow

### View Logs

```bash
# All services
.\dev.ps1 logs        # Windows
make logs             # Linux/Mac

# Specific service
.\dev.ps1 logs-backend
.\dev.ps1 logs-frontend
```

### Stop Everything

```bash
.\dev.ps1 down        # Windows
make down             # Linux/Mac
```

### Restart Services

```bash
.\dev.ps1 restart     # Windows
make restart          # Linux/Mac
```

## 💻 Local Development (Without Docker)

### Backend Setup

```bash
cd backend

# Create virtual environment
python -m venv venv

# Activate it
venv\Scripts\activate     # Windows
source venv/bin/activate  # Linux/Mac

# Install dependencies
pip install -r requirements.txt

# Run server
uvicorn app.main:app --reload
```

Backend runs on: http://localhost:8000

### Frontend Setup

```bash
cd frontend

# Install dependencies
npm install

# Run development server
npm run dev
```

Frontend runs on: http://localhost:3000

## 🎯 Next Steps

### 1. Explore the API

Visit http://localhost:8000/docs for interactive API documentation.

### 2. Check Backend Structure

```
backend/app/
├── api/          # Add your API endpoints here
├── models/       # Add database models here
├── schemas/      # Add request/response schemas here
├── services/     # Add business logic here
└── repositories/ # Add data access here
```

### 3. Check Frontend Structure

```
frontend/src/
├── components/   # Add reusable components here
├── pages/        # Add page components here
├── services/     # Add API clients here
├── hooks/        # Add custom hooks here
└── types/        # Add TypeScript types here
```

### 4. Add Your First Feature

#### Backend (API Endpoint)

Create `backend/app/api/hello.py`:

```python
from fastapi import APIRouter

router = APIRouter()

@router.get("/hello/{name}")
async def hello(name: str):
    return {"message": f"Hello, {name}!"}
```

Register it in `backend/app/api/__init__.py`:

```python
from app.api import hello

api_router.include_router(hello.router, prefix="/hello", tags=["hello"])
```

#### Frontend (Component)

Create `frontend/src/components/Hello/Hello.tsx`:

```typescript
import React from 'react'

interface HelloProps {
  name: string
}

const Hello: React.FC<HelloProps> = ({ name }) => {
  return <h1>Hello, {name}!</h1>
}

export default Hello
```

## 🔧 Common Issues

### Port Already in Use

If you get port errors:

```bash
# Stop other services using these ports:
# 3000 (frontend), 8000 (backend), 5432 (postgres), 6379 (redis)

# Or change ports in .env file
FRONTEND_PORT=3001
BACKEND_PORT=8001
```

### Docker Issues

```bash
# Clean restart
.\dev.ps1 clean       # Windows
make clean            # Linux/Mac

# Then start again
.\dev.ps1 up
```

### Database Not Connecting

Wait 30 seconds after starting - PostgreSQL needs time to initialize on first run.

## 📚 Learn More

- [Full README](README.md) - Complete documentation
- [Contributing Guide](CONTRIBUTING.md) - How to contribute
- [Backend README](backend/README.md) - Backend details
- [Frontend README](frontend/README.md) - Frontend details

## 🆘 Need Help?

- Check [GitHub Issues](https://github.com/yourorg/cloudnova/issues)
- Read [CONTRIBUTING.md](CONTRIBUTING.md)
- Join discussions

## 🎊 You're Ready!

Start building your features! The architecture is set up with:

✅ Clean Architecture  
✅ Hot Reload (backend & frontend)  
✅ Type Safety (Pydantic & TypeScript)  
✅ Database & Cache  
✅ API Documentation  
✅ Health Checks  
✅ Structured Logging  

Happy coding! 🚀
