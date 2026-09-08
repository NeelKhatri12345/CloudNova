# CloudNova Development Helper Script
param(
    [Parameter(Position=0)]
    [string]$Command = "help"
)

function Show-Help {
    Write-Host "CloudNova Monorepo Commands" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "Development:" -ForegroundColor Yellow
    Write-Host "  .\dev.ps1 install    - Install all dependencies"
    Write-Host "  .\dev.ps1 dev        - Start all services in development mode"
    Write-Host "  .\dev.ps1 up         - Start all Docker containers"
    Write-Host "  .\dev.ps1 down       - Stop all Docker containers"
    Write-Host "  .\dev.ps1 restart    - Restart all Docker containers"
    Write-Host ""
    Write-Host "Logs:" -ForegroundColor Yellow
    Write-Host "  .\dev.ps1 logs       - View all container logs"
    Write-Host "  .\dev.ps1 logs-backend  - View backend logs"
    Write-Host "  .\dev.ps1 logs-frontend - View frontend logs"
    Write-Host ""
    Write-Host "Individual services:" -ForegroundColor Yellow
    Write-Host "  .\dev.ps1 backend    - Start backend only"
    Write-Host "  .\dev.ps1 frontend   - Start frontend only"
    Write-Host ""
    Write-Host "Cleanup:" -ForegroundColor Yellow
    Write-Host "  .\dev.ps1 clean      - Remove all containers, volumes, and build artifacts"
}

function Install-Dependencies {
    Write-Host "Installing dependencies..." -ForegroundColor Green
    
    # Backend
    Write-Host "Setting up backend..." -ForegroundColor Cyan
    Set-Location backend
    python -m venv venv
    .\venv\Scripts\Activate.ps1
    pip install -r requirements.txt
    Set-Location ..
    
    # Frontend
    Write-Host "Setting up frontend..." -ForegroundColor Cyan
    Set-Location frontend
    npm install
    Set-Location ..
    
    Write-Host "Installation complete!" -ForegroundColor Green
}

function Start-Dev {
    docker-compose up
}

function Start-Up {
    docker-compose up -d
    Write-Host ""
    Write-Host "Services started!" -ForegroundColor Green
    Write-Host "Frontend: http://localhost:3000" -ForegroundColor Cyan
    Write-Host "Backend: http://localhost:8000" -ForegroundColor Cyan
    Write-Host "API Docs: http://localhost:8000/docs" -ForegroundColor Cyan
}

function Stop-Down {
    docker-compose down
}

function Restart-Services {
    docker-compose restart
}

function Show-Logs {
    docker-compose logs -f
}

function Show-BackendLogs {
    docker-compose logs -f backend
}

function Show-FrontendLogs {
    docker-compose logs -f frontend
}

function Start-Backend {
    Set-Location backend
    .\venv\Scripts\Activate.ps1
    uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
}

function Start-Frontend {
    Set-Location frontend
    npm run dev
}

function Clean-All {
    docker-compose down -v
    
    if (Test-Path "backend\__pycache__") { Remove-Item -Recurse -Force "backend\__pycache__" }
    if (Test-Path "backend\venv") { Remove-Item -Recurse -Force "backend\venv" }
    if (Test-Path "frontend\node_modules") { Remove-Item -Recurse -Force "frontend\node_modules" }
    if (Test-Path "frontend\dist") { Remove-Item -Recurse -Force "frontend\dist" }
    
    Write-Host "Cleanup complete!" -ForegroundColor Green
}

function Build-Services {
    docker-compose build
}

# Execute command
switch ($Command.ToLower()) {
    "help" { Show-Help }
    "install" { Install-Dependencies }
    "dev" { Start-Dev }
    "up" { Start-Up }
    "down" { Stop-Down }
    "restart" { Restart-Services }
    "logs" { Show-Logs }
    "logs-backend" { Show-BackendLogs }
    "logs-frontend" { Show-FrontendLogs }
    "backend" { Start-Backend }
    "frontend" { Start-Frontend }
    "clean" { Clean-All }
    "build" { Build-Services }
    default { 
        Write-Host "Unknown command: $Command" -ForegroundColor Red
        Write-Host ""
        Show-Help 
    }
}
