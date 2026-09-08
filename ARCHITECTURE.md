# CloudNova Architecture

This document describes the architecture, design patterns, and technical decisions of CloudNova.

## Table of Contents

- [Overview](#overview)
- [System Architecture](#system-architecture)
- [Backend Architecture](#backend-architecture)
- [Frontend Architecture](#frontend-architecture)
- [Data Flow](#data-flow)
- [Design Patterns](#design-patterns)
- [Technology Stack](#technology-stack)
- [Scalability](#scalability)
- [Security](#security)

## Overview

CloudNova is a production-ready monorepo built with:
- **Clean Architecture** principles
- **Separation of Concerns**
- **SOLID principles**
- **Dependency Injection**
- **Type Safety**

## System Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                         Client Layer                         │
│                    (Browser / Mobile App)                    │
└──────────────────────────┬──────────────────────────────────┘
                           │ HTTPS
                           ▼
┌─────────────────────────────────────────────────────────────┐
│                    Frontend (React + TS)                     │
│  ┌──────────┬──────────┬──────────┬──────────┬──────────┐  │
│  │ Pages    │Components│ Services │  Hooks   │  Types   │  │
│  └──────────┴──────────┴──────────┴──────────┴──────────┘  │
└──────────────────────────┬──────────────────────────────────┘
                           │ REST API
                           ▼
┌─────────────────────────────────────────────────────────────┐
│                    Backend (FastAPI)                         │
│  ┌──────────────────────────────────────────────────────┐  │
│  │                    API Layer                          │  │
│  │  • Routes & Endpoints                                 │  │
│  │  • Request/Response Handling                          │  │
│  │  • Validation (Pydantic)                              │  │
│  └───────────────────┬──────────────────────────────────┘  │
│                      ▼                                       │
│  ┌──────────────────────────────────────────────────────┐  │
│  │                 Services Layer                        │  │
│  │  • Business Logic                                     │  │
│  │  • Orchestration                                      │  │
│  │  • Transaction Management                             │  │
│  └──────┬────────────────────┬─────────────────────┬────┘  │
│         ▼                    ▼                     ▼        │
│  ┌──────────┐       ┌──────────────┐      ┌──────────┐    │
│  │Repository│       │ Integrations │      │  Cache   │    │
│  │  Layer   │       │    Layer     │      │  Redis   │    │
│  └────┬─────┘       └──────────────┘      └──────────┘    │
│       ▼                                                     │
│  ┌──────────────────────────────────────────────────────┐  │
│  │              Database Layer                           │  │
│  │  • SQLAlchemy ORM                                     │  │
│  │  • Connection Pooling                                 │  │
│  └──────────────────────┬───────────────────────────────┘  │
└─────────────────────────┼───────────────────────────────────┘
                          ▼
                   ┌─────────────┐
                   │ PostgreSQL  │
                   │  Database   │
                   └─────────────┘
```

## Backend Architecture

### Clean Architecture Layers

CloudNova backend follows clean architecture with clear layer separation:

```
Presentation Layer (API)
         ↓
   Business Layer (Services)
         ↓
   Data Access Layer (Repositories)
         ↓
      Database
```

### Layer Responsibilities

#### 1. API Layer (`app/api/`)

**Purpose**: Handle HTTP communication

```python
@router.post("/users", response_model=UserResponse)
async def create_user(
    user_data: UserCreate,
    service: UserService = Depends(get_user_service),
):
    """
    API layer only handles:
    - Route definition
    - Request validation (via Pydantic)
    - Response formatting
    - HTTP-specific concerns
    """
    return await service.create_user(user_data)
```

**Responsibilities**:
- Define routes and endpoints
- Validate request data (Pydantic schemas)
- Handle HTTP errors
- Format responses
- **No business logic**

#### 2. Services Layer (`app/services/`)

**Purpose**: Implement business logic

```python
class UserService:
    def __init__(self, user_repo: UserRepository, email_integration: EmailService):
        self.user_repo = user_repo
        self.email = email_integration
    
    async def create_user(self, user_data: UserCreate) -> User:
        """
        Services layer handles:
        - Business rules
        - Orchestration
        - Transactions
        - External integrations
        """
        # Validate business rules
        if await self.user_repo.exists_by_email(user_data.email):
            raise ValueError("User already exists")
        
        # Create user
        user = await self.user_repo.create({
            "email": user_data.email,
            "hashed_password": hash_password(user_data.password),
        })
        
        # Send welcome email (integration)
        await self.email.send_welcome(user.email)
        
        return user
```

**Responsibilities**:
- Business logic implementation
- Orchestrate multiple repositories
- Call external services (integrations)
- Handle transactions
- **No database queries directly**

#### 3. Repository Layer (`app/repositories/`)

**Purpose**: Data access abstraction

```python
class UserRepository(BaseRepository[User]):
    def __init__(self, db: Session):
        super().__init__(User, db)
    
    async def get_by_email(self, email: str) -> Optional[User]:
        """
        Repositories handle:
        - Database queries
        - CRUD operations
        - Data filtering
        """
        return self.db.query(User).filter(User.email == email).first()
    
    async def exists_by_email(self, email: str) -> bool:
        return self.db.query(User).filter(User.email == email).first() is not None
```

**Responsibilities**:
- All database operations
- Query construction
- Data access patterns
- **No business logic**

#### 4. Integration Layer (`app/integrations/`)

**Purpose**: External service communication

```python
class EmailServiceIntegration(BaseIntegration):
    async def send_welcome(self, email: str) -> bool:
        """
        Integrations handle:
        - External API calls
        - Third-party services
        - Webhooks
        """
        return await self.post("/send", {
            "to": email,
            "template": "welcome"
        })
```

**Responsibilities**:
- External API clients
- Third-party integrations
- Webhook handlers
- **Isolated from business logic**

### Dependency Flow

```
API → Service → Repository → Database
       ↓
   Integration
```

Dependencies flow inward:
- Outer layers depend on inner layers
- Inner layers know nothing about outer layers
- Dependency Injection used throughout

## Frontend Architecture

### Component Architecture

```
src/
├── pages/          # Page-level components (routes)
│   └── HomePage/
│       ├── HomePage.tsx
│       └── HomePage.css
│
├── layouts/        # Layout components
│   └── MainLayout/
│       ├── MainLayout.tsx
│       └── MainLayout.css
│
├── components/     # Reusable UI components
│   └── Header/
│       ├── Header.tsx
│       └── Header.css
│
├── services/       # API clients and business logic
│   └── api.ts
│
├── hooks/          # Custom React hooks
│   └── useApi.ts
│
└── types/          # TypeScript definitions
    ├── api.ts
    └── common.ts
```

### Data Flow Pattern

```
User Interaction
      ↓
   Component
      ↓
  Custom Hook (useApi)
      ↓
  API Service
      ↓
   Backend API
      ↓
   Update State
      ↓
  Re-render Component
```

### Component Structure

```typescript
// Smart Component (Container)
const UserProfile: React.FC = () => {
  const { data, loading, error, execute } = useApi(apiClient.getUser)
  
  useEffect(() => {
    execute(userId)
  }, [])
  
  return <UserProfileView user={data} loading={loading} error={error} />
}

// Presentational Component
const UserProfileView: React.FC<Props> = ({ user, loading, error }) => {
  // Only renders UI, no logic
}
```

## Data Flow

### Request Flow

```
1. Client Request
   └─→ Frontend Component
       └─→ API Service (axios)
           └─→ Backend API Route
               └─→ Service Layer
                   ├─→ Repository (database)
                   └─→ Integration (external API)
                       └─→ Response
                           └─→ Frontend Update
```

### Example: Creating a User

```typescript
// 1. Frontend Component
const handleSubmit = async (data: UserCreate) => {
  await apiClient.createUser(data)
}

// 2. API Service
class ApiClient {
  async createUser(data: UserCreate) {
    return this.post('/api/v1/users', data)
  }
}

// 3. Backend API
@router.post("/users")
async def create_user(user_data: UserCreate, service: UserService = Depends()):
    return await service.create_user(user_data)

// 4. Service
class UserService:
    async def create_user(self, data: UserCreate):
        # Business logic
        user = await self.user_repo.create(data)
        await self.email.send_welcome(user.email)
        return user

// 5. Repository
class UserRepository:
    async def create(self, data: dict):
        # Database operation
        return self.db.add(User(**data))
```

## Design Patterns

### 1. Repository Pattern

Separates data access logic from business logic.

```python
# Bad - Service directly accessing database
class UserService:
    def get_user(self, id: int):
        return db.query(User).filter(User.id == id).first()

# Good - Using repository
class UserService:
    def __init__(self, user_repo: UserRepository):
        self.user_repo = user_repo
    
    def get_user(self, id: int):
        return self.user_repo.get(id)
```

### 2. Dependency Injection

Dependencies are injected, not created.

```python
# FastAPI's Depends() for DI
@router.get("/users/{id}")
async def get_user(
    id: int,
    service: UserService = Depends(get_user_service),
    db: Session = Depends(get_db),
):
    return service.get_user(id)
```

### 3. Factory Pattern

Creating complex objects.

```python
class ServiceFactory:
    @staticmethod
    def create_user_service(db: Session) -> UserService:
        user_repo = UserRepository(db)
        email_service = EmailService()
        return UserService(user_repo, email_service)
```

### 4. Singleton Pattern

Single instance for shared resources.

```python
# Cache client as singleton
cache_client = CacheClient()

def get_cache() -> CacheClient:
    return cache_client
```

## Technology Stack

### Backend

| Technology | Purpose | Version |
|------------|---------|---------|
| FastAPI | Web framework | 0.104+ |
| Python | Language | 3.11+ |
| SQLAlchemy | ORM | 2.0+ |
| PostgreSQL | Database | 15+ |
| Redis | Cache | 7+ |
| Pydantic | Validation | 2.5+ |
| Uvicorn | ASGI server | 0.24+ |

### Frontend

| Technology | Purpose | Version |
|------------|---------|---------|
| React | UI library | 18+ |
| TypeScript | Language | 5.2+ |
| Vite | Build tool | 5.0+ |
| Axios | HTTP client | 1.6+ |
| React Router | Routing | 6.20+ |

### Infrastructure

| Technology | Purpose |
|------------|---------|
| Docker | Containerization |
| Docker Compose | Orchestration |
| Nginx | Reverse proxy |
| GitHub Actions | CI/CD |

## Scalability

### Horizontal Scaling

```
Load Balancer
     ├─→ Backend Instance 1
     ├─→ Backend Instance 2
     └─→ Backend Instance N
           ↓
     Database (Primary + Replicas)
           ↓
     Redis Cluster
```

### Caching Strategy

```python
# Service with caching
class UserService:
    async def get_user(self, id: int):
        # Check cache
        cached = await self.cache.get(f"user:{id}")
        if cached:
            return cached
        
        # Get from database
        user = await self.user_repo.get(id)
        
        # Cache result
        await self.cache.set(f"user:{id}", user, expire=3600)
        
        return user
```

### Database Optimization

- Connection pooling (20 connections default)
- Read replicas for queries
- Write to primary database
- Indexes on frequently queried columns
- Query optimization

## Security

### Authentication Flow

```
1. User Login
   └─→ Verify credentials
       └─→ Generate JWT token
           └─→ Return token to client
               └─→ Client stores token
                   └─→ Subsequent requests include token
                       └─→ Backend validates token
```

### Security Layers

1. **Network Security**
   - HTTPS/TLS
   - Firewall rules
   - Private networks for databases

2. **Application Security**
   - Input validation (Pydantic)
   - SQL injection protection (SQLAlchemy)
   - CORS configuration
   - Rate limiting

3. **Authentication & Authorization**
   - JWT tokens
   - Password hashing (bcrypt)
   - Role-based access control (RBAC)

4. **Data Security**
   - Encrypted connections
   - Secure password storage
   - Data encryption at rest

## Best Practices

### Code Organization

✅ **Do**:
- Keep business logic in services
- Use repositories for all database access
- Use dependency injection
- Write type hints
- Add docstrings

❌ **Don't**:
- Put business logic in API routes
- Access database directly from services
- Use global state
- Skip type hints
- Write God objects

### Testing Strategy

```
Unit Tests → Integration Tests → E2E Tests
```

- **Unit Tests**: Test individual functions/methods
- **Integration Tests**: Test layer interactions
- **E2E Tests**: Test complete user flows

## Conclusion

CloudNova's architecture prioritizes:
- **Maintainability** - Clear separation of concerns
- **Testability** - Dependency injection throughout
- **Scalability** - Stateless services, caching
- **Security** - Multiple layers of protection
- **Developer Experience** - Type safety, hot reload

The architecture supports rapid development while maintaining production-ready quality.
