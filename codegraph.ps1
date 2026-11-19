# codegraph.ps1 — построение графа зависимостей Python-кода (CodeGraph).
# Использование:  .\codegraph.ps1
# Результат:       codegraph.html в корне проекта (откроется в браузере).

$ErrorActionPreference = "Stop"
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$codegraph = Join-Path $PSScriptRoot ".venv\Scripts\codegraph.exe"

if (-not (Test-Path $python)) {
    Write-Host "Виртуальное окружение не найдено: $python" -ForegroundColor Red
    Write-Host "Создать его можно так:" -ForegroundColor Yellow
    Write-Host "  py -m venv .venv"
    Write-Host "  .\.venv\Scripts\python.exe -m pip install -r requirements.txt"
    exit 1
}

if (-not (Test-Path $codegraph)) {
    Write-Host "CodeGraph не установлен в .venv. Установить так:" -ForegroundColor Yellow
    Write-Host "  .\.venv\Scripts\python.exe -m pip install codegraph" -ForegroundColor Yellow
    & $python -m pip install codegraph
}

# Без PYTHONUTF8=1 анализатор падает на UTF-8-файлах (дефолтная кодировка Windows — cp1251).
$env:PYTHONUTF8 = 1

Write-Host "Строю граф зависимостей: tools/ -> codegraph.html" -ForegroundColor Green
& $codegraph tools --output (Join-Path $PSScriptRoot "codegraph.html")