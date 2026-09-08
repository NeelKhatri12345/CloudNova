#!/usr/bin/env pwsh
# Docker Configuration Validator

Write-Host "🔍 CloudNova Docker Configuration Validator" -ForegroundColor Cyan
Write-Host "============================================" -ForegroundColor Cyan
Write-Host ""

$errors = 0
$warnings = 0

function Test-File {
    param($Path, $Description)
    if (Test-Path $Path) {
        Write-Host "✅ $Description" -ForegroundColor Green
        return $true
    } else {
        Write-Host "❌ $Description - Missing!" -ForegroundColor Red
        $script:errors++
        return $false
    }
}

function Test-DockerCommand {
    try {
        docker --version | Out-Null
        Write-Host "✅ Docker CLI available" -ForegroundColor Green
        return $true
    } catch {
        Write-Host "❌ Docker CLI not found" -ForegroundColor Red
        $script:errors++
        return $false
    }
}

function Test-DockerCompose {
    try {
        docker-compose --version | Out-Null
        Write-Host "✅ Docker Compose available" -ForegroundColor Green
        return $true
    } catch {
        Write-Host "❌ Docker Compose not found" -ForegroundColor Red
        $script:errors++
        return $false
    }
}

function Test-DockerRunning {
    try {
        docker info | Out-Null
        Write-Host "✅ Docker daemon running" -ForegroundColor Green
        return $true
    } catch {
        Write-Host "⚠️  Docker daemon not running" -ForegroundColor Yellow
        $script:warnings++
        return $false
    }
}

# Check Docker Installation
Write-Host "📦 Checking Docker Installation..." -ForegroundColor Yellow
Write-Host ""
Test-DockerCommand
Test-DockerCompose
Test-DockerRunning
Write-Host ""

# Check Required Files
Write-Host "📄 Checking Required Files..." -ForegroundColor Yellow
Write-Host ""
Test-File "docker-compose.yml" "docker-compose.yml exists"
Test-File "docker-compose.prod.yml" "docker-compose.prod.yml exists"
Test-File ".env" ".env file exists"
Test-File "backend/Dockerfile" "Backend Dockerfile exists"
Test-File "frontend/Dockerfile" "Frontend Dockerfile exists"
Test-File "backend/.dockerignore" "Backend .dockerignore exists"
Test-File "frontend/.dockerignore" "Frontend .dockerignore exists"
Test-File "backend/requirements.txt" "Backend requirements.txt exists"
Test-File "frontend/package.json" "Frontend package.json exists"
Write-Host ""

# Check Backend Structure
Write-Host "🐍 Checking Backend Structure..." -ForegroundColor Yellow
Write-Host ""
Test-File "backend/app/main.py" "Backend main.py exists"
Test-File "backend/app/__init__.py" "Backend app package"
Test-File "backend/app/core/config.py" "Backend config"
Test-File "backend/app/core/database.py" "Backend database"
Test-File "backend/app/api/health.py" "Backend health endpoint"
Write-Host ""

# Check Frontend Structure
Write-Host "⚛️  Checking Frontend Structure..." -ForegroundColor Yellow
Write-Host ""
Test-File "frontend/src/main.tsx" "Frontend main.tsx exists"
Test-File "frontend/src/App.tsx" "Frontend App.tsx exists"
Test-File "frontend/index.html" "Frontend index.html exists"
Test-File "frontend/vite.config.ts" "Frontend Vite config exists"
Test-File "frontend/tsconfig.json" "Frontend TypeScript config exists"
Write-Host ""

# Validate docker-compose.yml
Write-Host "🐳 Validating docker-compose.yml..." -ForegroundColor Yellow
Write-Host ""
try {
    docker-compose config | Out-Null
    Write-Host "✅ docker-compose.yml is valid" -ForegroundColor Green
} catch {
    Write-Host "❌ docker-compose.yml has errors" -ForegroundColor Red
    $errors++
}
Write-Host ""

# Check Environment Variables
Write-Host "🔐 Checking Environment Variables..." -ForegroundColor Yellow
Write-Host ""
if (Test-Path ".env") {
    $envContent = Get-Content ".env" -Raw
    
    $requiredVars = @(
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "POSTGRES_DB",
        "SECRET_KEY",
        "VITE_API_URL"
    )
    
    foreach ($var in $requiredVars) {
        if ($envContent -match $var) {
            Write-Host "✅ $var is set" -ForegroundColor Green
        } else {
            Write-Host "⚠️  $var is missing" -ForegroundColor Yellow
            $warnings++
        }
    }
}
Write-Host ""

# Check Port Availability
Write-Host "🔌 Checking Port Availability..." -ForegroundColor Yellow
Write-Host ""

function Test-Port {
    param($Port, $Service)
    try {
        $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, $Port)
        $listener.Start()
        $listener.Stop()
        Write-Host "✅ Port $Port available for $Service" -ForegroundColor Green
        return $true
    } catch {
        Write-Host "⚠️  Port $Port in use (needed for $Service)" -ForegroundColor Yellow
        $script:warnings++
        return $false
    }
}

Test-Port 3000 "Frontend"
Test-Port 8000 "Backend"
Test-Port 5432 "PostgreSQL"
Test-Port 6379 "Redis"
Write-Host ""

# Summary
Write-Host "📊 Validation Summary" -ForegroundColor Cyan
Write-Host "=====================" -ForegroundColor Cyan
Write-Host ""

if ($errors -eq 0 -and $warnings -eq 0) {
    Write-Host "🎉 Perfect! All checks passed!" -ForegroundColor Green
    Write-Host ""
    Write-Host "✨ Your Docker setup is ready to go!" -ForegroundColor Green
    Write-Host ""
    Write-Host "🚀 Next Steps:" -ForegroundColor Cyan
    Write-Host "   1. Run: .\docker-start.ps1" -ForegroundColor White
    Write-Host "   2. Wait 30-60 seconds for services to start" -ForegroundColor White
    Write-Host "   3. Visit: http://localhost:3000" -ForegroundColor White
    Write-Host ""
    exit 0
} elseif ($errors -eq 0) {
    Write-Host "⚠️  Validation completed with $warnings warning(s)" -ForegroundColor Yellow
    Write-Host ""
    Write-Host "Your setup should work, but check the warnings above." -ForegroundColor Yellow
    Write-Host ""
    Write-Host "🚀 You can try starting with: .\docker-start.ps1" -ForegroundColor Cyan
    Write-Host ""
    exit 0
} else {
    Write-Host "❌ Validation failed with $errors error(s) and $warnings warning(s)" -ForegroundColor Red
    Write-Host ""
    Write-Host "Please fix the errors above before starting Docker." -ForegroundColor Red
    Write-Host ""
    exit 1
}
