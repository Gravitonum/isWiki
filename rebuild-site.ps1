# rebuild-site.ps1 - builds wiki static in volume site_dev
$ErrorActionPreference = "Stop"

$root = $PSScriptRoot
$envFile = Join-Path $root "deploy/.env"
$composeFile = Join-Path $root "deploy/docker-compose.dev.yml"

if (-not (Test-Path $envFile)) {
    Write-Host "deploy/.env not found." -ForegroundColor Red
    Write-Host "Run:  cp deploy/.env.dev deploy/.env" -ForegroundColor Yellow
    exit 1
}

Write-Host "Rebuilding site in volume site_dev..." -ForegroundColor Green

docker compose --env-file $envFile -f $composeFile exec -T worker python -c "from app.main import build_site; build_site()"

if ($LASTEXITCODE -ne 0) {
    Write-Host "Rebuild failed. Check docker stack: docker compose up -d" -ForegroundColor Red
    exit $LASTEXITCODE
}

Write-Host "Ready: http://localhost:8080/ (refresh with Ctrl+F5)." -ForegroundColor Green
