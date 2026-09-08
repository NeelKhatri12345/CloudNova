# Contributing to CloudNova

Thank you for considering contributing to CloudNova! This document provides guidelines and standards for contributing to this project.

## Development Setup

### Prerequisites
- Docker & Docker Compose
- Python 3.11+
- Node.js 18+
- Git

### Getting Started

1. **Clone the repository**
   ```bash
   git clone <repository-url>
   cd CloudNova
   ```

2. **Set up environment**
   ```bash
   # Copy environment files
   cp .env.example .env
   cp backend/.env.example backend/.env
   cp frontend/.env.example frontend/.env
   ```

3. **Start services**
   ```bash
   # Using PowerShell (Windows)
   .\dev.ps1 up
   
   # Using Make (Linux/Mac)
   make up
   
   # Or using Docker Compose directly
   docker-compose up -d
   ```

## Code Standards

### Backend (Python)

#### Style Guide
- Follow PEP 8 style guide
- Use type hints for all functions
- Maximum line length: 88 characters (Black default)
- Use docstrings for all public functions and classes

#### Architecture
```
API Layer → Service Layer → Repository Layer → Database
              ↓
         Integration Layer
```

- **API Layer**: Handle HTTP requests/responses only
- **Service Layer**: Business logic and orchestration
- **Repository Layer**: Database operations only
- **Integration Layer**: External service calls

#### Example Structure
```python
# api/users.py
@router.post("/users", response_model=UserResponse)
async def create_user(
    user_data: UserCreate,
    service: UserService = Depends(get_user_service),
):
    """Create a new user"""
    return await service.create_user(user_data)

# services/user_service.py
class UserService:
    async def create_user(self, user_data: UserCreate) -> User:
        """Business logic for creating a user"""
        # Validate
        # Hash password
        # Create user
        # Send welcome email
        pass

# repositories/user_repository.py
class UserRepository(BaseRepository[User]):
    async def get_by_email(self, email: str) -> Optional[User]:
        """Get user by email"""
        return self.db.query(User).filter(User.email == email).first()
```

### Frontend (TypeScript/React)

#### Style Guide
- Use TypeScript for all files
- Follow React best practices
- Use functional components with hooks
- Use named exports for components
- Maximum line length: 100 characters

#### Component Structure
```typescript
// Component.tsx
import React from 'react'
import './Component.css'

interface ComponentProps {
  title: string
  onAction?: () => void
}

const Component: React.FC<ComponentProps> = ({ title, onAction }) => {
  return (
    <div className="component">
      <h2>{title}</h2>
    </div>
  )
}

export default Component
```

#### Folder Structure
```
ComponentName/
├── ComponentName.tsx
├── ComponentName.css
├── ComponentName.test.tsx (when you add testing)
└── index.ts (optional re-export)
```

## Git Workflow

### Branch Naming
- `feature/description` - New features
- `bugfix/description` - Bug fixes
- `hotfix/description` - Urgent fixes
- `refactor/description` - Code refactoring
- `docs/description` - Documentation updates

### Commit Messages
Follow conventional commits:

```
type(scope): brief description

[optional body]

[optional footer]
```

Types:
- `feat`: New feature
- `fix`: Bug fix
- `docs`: Documentation
- `style`: Code style (formatting, missing semi-colons, etc)
- `refactor`: Code refactoring
- `test`: Adding tests
- `chore`: Maintenance tasks

Examples:
```
feat(api): add user authentication endpoint
fix(frontend): resolve navigation bug on mobile
docs(readme): update installation instructions
refactor(services): improve error handling
```

### Pull Request Process

1. **Create a feature branch**
   ```bash
   git checkout -b feature/my-feature
   ```

2. **Make your changes**
   - Write clean, documented code
   - Follow the style guides
   - Add tests if applicable

3. **Commit your changes**
   ```bash
   git add .
   git commit -m "feat(scope): description"
   ```

4. **Push to your branch**
   ```bash
   git push origin feature/my-feature
   ```

5. **Create a Pull Request**
   - Provide a clear description
   - Reference any related issues
   - Request reviews

6. **Address review feedback**
   - Make requested changes
   - Push additional commits
   - Re-request review

## Testing

### Backend Tests
```bash
cd backend
pytest
```

### Frontend Tests
```bash
cd frontend
npm test
```

## Code Review Guidelines

### As a Reviewer
- Be constructive and respectful
- Explain the "why" behind suggestions
- Approve when the code meets standards
- Request changes for issues that must be fixed

### As a Contributor
- Respond to all comments
- Ask questions if unclear
- Make requested changes promptly
- Thank reviewers for their time

## Questions?

If you have questions or need help:
1. Check existing documentation
2. Search for similar issues
3. Ask in team discussions
4. Create a new issue with the `question` label

## License

By contributing to CloudNova, you agree that your contributions will be licensed under the same license as the project.
