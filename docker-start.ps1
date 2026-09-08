#!/usr/bin/env pwsh
# CloudNova Docker Startup Script

Write-Host "🐳 CloudNova Docker Startup" -ForegroundColor Cyan
Write-Host "=====================================" -ForegroundColor Cyan
Write-Host ""

# Check if Docker is running
Write-Host "⏳ Checking Docker..." -ForegroundColor Yellow
try {
    docker info | Out-Null
    Write-Host "✅ Docker is running" -ForegroundColor Green
} catch {
    Write-Host "❌ Docker is not running. Please start Docker Desktop." -ForegroundColor Red
    exit 1
}

# Check if .env file exists
if (-not (Test-Path ".env")) {
    Write-Host "⚠️  .env file not found. Creating from .env.example..." -ForegroundColor Yellow
    Copy-Item ".env.example" ".env"
    Write-Host "✅ .env file created" -ForegroundColor Green
}

Write-Host ""
Write-Host "🏗️  Building and starting services..." -ForegroundColor Yellow
Write-Host ""

# Stop any existing containers
docker-compose down 2>$null

# Build and start services
docker-compose up --build -d

if ($LASTEXITCODE -eq 0) {
    Write-Host ""
    Write-Host "✅ All services started successfully!" -ForegroundColor Green
    Write-Host ""
    Write-Host "📊 Service Status:" -ForegroundColor Cyan
    Write-Host "==================" -ForegroundColor Cyan
    docker-compose ps
    Write-Host ""
    Write-Host "🌐 Access URLs:" -ForegroundColor Cyan
    Write-Host "==================" -ForegroundColor Cyan
    Write-Host "Frontend:     http://localhost:3000" -ForegroundColor White
    Write-Host "Backend API:  http://localhost:8000" -ForegroundColor White
    Write-Host "API Docs:     http://localhost:8000/docs" -ForegroundColor White
    Write-Host "Health Check: http://localhost:8000/health" -ForegroundColor White
    Write-Host ""
    Write-Host "📝 View Logs:" -ForegroundColor Cyan
    Write-Host "==================" -ForegroundColor Cyan
    Write-Host "All services:  docker-compose logs -f" -ForegroundColor White
    Write-Host "Backend only:  docker-compose logs -f backend" -ForegroundColor White
    Write-Host "Frontend only: docker-compose logs -f frontend" -ForegroundColor White
    Write-Host ""
    Write-Host "🛑 Stop Services:" -ForegroundColor Cyan
    Write-Host "==================" -ForegroundColor Cyan
    Write-Host "docker-compose down" -ForegroundColor White
    Write-Host ""
    
    # Wait for services to be healthy
    Write-Host "⏳ Waiting for services to be healthy..." -ForegroundColor Yellow
    Start-Sleep -Seconds 10
    
    # Test health endpoints
    Write-Host ""
    Write-Host "🏥 Testing Health Endpoints:" -ForegroundColor Cyan
    Write-Host "==================" -ForegroundColor Cyan
    
    try {
        $response = Invoke-WebRequest -Uri "http://localhost:8000/health" -UseBasicParsing -TimeoutSec 5
        if ($response.StatusCode -eq 200) {
            Write-Host "✅ Backend health check passed" -ForegroundColor Green
        }
    } catch {
        Write-Host "⚠️  Backend not ready yet (this is normal, give it a minute)" -ForegroundColor Yellow
    }
    
    try {
        $response = Invoke-WebRequest -Uri "http://localhost:3000" -UseBasicParsing -TimeoutSec 5
        if ($response.StatusCode -eq 200) {
            Write-Host "✅ Frontend health check passed" -ForegroundColor Green
        }
    } catch {
        Write-Host "⚠️  Frontend not ready yet (this is normal, give it a minute)" -ForegroundColor Yellow
    }
    
    Write-Host ""
    Write-Host "🚀 CloudNova is starting up!" -ForegroundColor Green
    Write-Host "   Wait 30-60 seconds for all services to be fully ready." -ForegroundColor Yellow
    Write-Host ""
    
} else {
    Write-Host ""
    Write-Host "❌ Failed to start services. Check the errors above." -ForegroundColor Red
    Write-Host ""
    Write-Host "📝 View detailed logs:" -ForegroundColor Yellow
    Write-Host "   docker-compose logs" -ForegroundColor White
    Write-Host ""
    exit 1
}
