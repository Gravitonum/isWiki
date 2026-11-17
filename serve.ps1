# serve.ps1 — запуск локального сервера вики.
# Использование:  .\serve.ps1
# Остановка: Ctrl+C

$ErrorActionPreference = "Stop"
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"

if (-not (Test-Path $python)) {
    Write-Host "Виртуальное окружение не найдено: $python" -ForegroundColor Red
    Write-Host "Создать его можно так:" -ForegroundColor Yellow
    Write-Host "  py -m venv .venv"
    Write-Host "  .\.venv\Scripts\python.exe -m pip install -r requirements.txt"
    exit 1
}

Write-Host "Сервер: http://127.0.0.1:8000/" -ForegroundColor Green
& $python -m mkdocs serve --dev-addr 127.0.0.1:8000