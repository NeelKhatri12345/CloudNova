# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2024-07-31

### Added
- Initial project structure with monorepo setup
- FastAPI backend with clean architecture
  - Core configuration (database, cache, logging)
  - Health check endpoints
  - Base models, schemas, services, and repositories
  - Security utilities (password hashing, JWT)
  - Integration layer structure
- React + TypeScript + Vite frontend
  - Component structure
  - Service layer with API client
  - Custom hooks (useApi)
  - Type definitions
  - Routing setup
- Docker Compose configuration
  - PostgreSQL database service
  - Redis cache service
  - Backend service with hot reload
  - Frontend service with hot reload
- Development tooling
  - PowerShell dev script for Windows
  - Makefile for Linux/Mac
  - Environment configuration examples
  - ESLint and TypeScript configs
- Documentation
  - Comprehensive README
  - Backend and Frontend READMEs
  - Contributing guidelines
  - MIT License

### Infrastructure
- Docker multi-stage builds for production
- Nginx configuration for frontend production deployment
- Health check endpoints for monitoring
- Structured logging configuration
- CORS configuration

[1.0.0]: https://github.com/yourorg/cloudnova/releases/tag/v1.0.0
