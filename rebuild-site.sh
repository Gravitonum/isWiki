#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${ROOT}/deploy/.env"
COMPOSE_FILE="${ROOT}/deploy/docker-compose.dev.yml"

if [ ! -f "${ENV_FILE}" ]; then
    echo "deploy/.env не найден. Создаю копию из deploy/.env.dev..."
    cp "${ROOT}/deploy/.env.dev" "${ENV_FILE}"
fi

echo "Пересборка сайта в volume site_dev..."
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" exec -T worker sh -c 'cd /app; python -c "from app.main import build_site; build_site()"'

echo "Готово: http://localhost:8080/ — обновите страницу."
