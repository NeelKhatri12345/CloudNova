.PHONY: help install dev build up down logs clean restart backend frontend

help:
	@echo "CloudNova Monorepo Commands"
	@echo ""
	@echo "Development:"
	@echo "  make install    - Install all dependencies"
	@echo "  make dev        - Start all services in development mode"
	@echo "  make up         - Start all Docker containers"
	@echo "  make down       - Stop all Docker containers"
	@echo "  make restart    - Restart all Docker containers"
	@echo ""
	@echo "Logs:"
	@echo "  make logs       - View all container logs"
	@echo "  make logs-backend  - View backend logs"
	@echo "  make logs-frontend - View frontend logs"
	@echo ""
	@echo "Individual services:"
	@echo "  make backend    - Start backend only"
	@echo "  make frontend   - Start frontend only"
	@echo ""
	@echo "Cleanup:"
	@echo "  make clean      - Remove all containers, volumes, and build artifacts"

install:
	@echo "Installing dependencies..."
	cd backend && python -m venv venv && . venv/bin/activate && pip install -r requirements.txt
	cd frontend && npm install

dev:
	docker-compose up

up:
	docker-compose up -d
	@echo "Services started!"
	@echo "Frontend: http://localhost:3000"
	@echo "Backend: http://localhost:8000"
	@echo "API Docs: http://localhost:8000/docs"

down:
	docker-compose down

restart:
	docker-compose restart

logs:
	docker-compose logs -f

logs-backend:
	docker-compose logs -f backend

logs-frontend:
	docker-compose logs -f frontend

backend:
	cd backend && . venv/bin/activate && uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

frontend:
	cd frontend && npm run dev

clean:
	docker-compose down -v
	rm -rf backend/__pycache__ backend/**/__pycache__
	rm -rf frontend/node_modules frontend/dist
	rm -rf backend/venv

build:
	docker-compose build

test-backend:
	cd backend && . venv/bin/activate && pytest

test-frontend:
	cd frontend && npm test

lint-backend:
	cd backend && . venv/bin/activate && flake8 app/

lint-frontend:
	cd frontend && npm run lint

type-check:
	cd frontend && npm run type-check
