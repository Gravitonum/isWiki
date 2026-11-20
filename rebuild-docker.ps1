# rebuild-docker.ps1 — пересобирает образы и перезапускает dev-контейнеры.
#
# Использование:
#   .\rebuild-docker.ps1           # пересобрать образы и поднять стек
#   .\rebuild-docker.ps1 -WithSite # то же + пересобрать статику сайта
#
# Для полного цикла после правок контента обычно достаточно:
#   .\rebuild-site.ps1
# Этот скрипт нужен, когда менялись services/ (Python-код, Dockerfile).

param(
    [switch]$WithSite
)

$ErrorActionPreference = "Stop"

$root = $PSScriptRoot
$envFile = Join-Path $root "deploy/.env"
$composeFile = Join-Path $root "deploy/docker-compose.dev.yml"

if (-not (Test-Path $envFile)) {
    Write-Host "Не найден deploy/.env." -ForegroundColor Red
    Write-Host "Скопируйте:  cp deploy/.env.dev deploy/.env" -ForegroundColor Yellow
    exit 1
}

Write-Host "Пересборка образов и перезапуск контейнеров..." -ForegroundColor Green

# --force-recreate обязателен: без него Compose может оставить старые
# контейнеры, даже если образ пересобран.
docker compose --env-file $envFile -f $composeFile up -d --build --force-recreate

if ($LASTEXITCODE -ne 0) {
    Write-Host "docker compose up --build завершился с ошибкой." -ForegroundColor Red
    exit $LASTEXITCODE
}

Write-Host ""
Write-Host "Контейнеры:" -ForegroundColor Green
docker compose --env-file $envFile -f $composeFile ps

if ($WithSite) {
    Write-Host ""
    & (Join-Path $root "rebuild-site.ps1")
} else {
    Write-Host ""
    Write-Host "Если менялся контент, пересоберите статику:  .\rebuild-site.ps1" -ForegroundColor Yellow
}