# rebuild-site.ps1 — пересобирает статику вики в dev-volume site_dev.
#
# Использование:  .\rebuild-site.ps1
#
# Dev-стенд раздаёт не docs/ напрямую, а готовую сборку из volume site_dev.
# После правок в docs/ или mkdocs.yml нужно пересобрать сайт — этот скрипт
# делает это одной командой. Стек должен быть запущен:
#   docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml up -d

$ErrorActionPreference = "Stop"

$root = $PSScriptRoot
$envFile = Join-Path $root "deploy/.env"
$composeFile = Join-Path $root "deploy/docker-compose.dev.yml"

if (-not (Test-Path $envFile)) {
    Write-Host "Не найден deploy/.env." -ForegroundColor Red
    Write-Host "Скопируйте:  cp deploy/.env.dev deploy/.env" -ForegroundColor Yellow
    exit 1
}

Write-Host "Пересборка сайта в volume site_dev..." -ForegroundColor Green

docker compose --env-file $envFile -f $composeFile exec -T worker sh -c 'cd /app; python -c "from app.main import build_site; build_site()"'

if ($LASTEXITCODE -ne 0) {
    Write-Host "Пересборка не удалась. Проверьте, что стек запущен:" -ForegroundColor Red
    Write-Host "  docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml up -d" -ForegroundColor Yellow
    exit $LASTEXITCODE
}

Write-Host "Готово: http://localhost:8080/ — обновите страницу (Ctrl+F5)." -ForegroundColor Green