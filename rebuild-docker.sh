#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="${ROOT}/deploy/.env"
COMPOSE_FILE="${ROOT}/deploy/docker-compose.dev.yml"

if [ ! -f "${ENV_FILE}" ]; then
    echo "deploy/.env не найден. Создаю копию из deploy/.env.dev..."
    cp "${ROOT}/deploy/.env.dev" "${ENV_FILE}"
fi

echo "Пересборка образов и перезапуск контейнеров..."
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" up -d --build --force-recreate

echo ""
echo "Контейнеры:"
docker compose --env-file "${ENV_FILE}" -f "${COMPOSE_FILE}" ps

if [ "${1:-}" = "-WithSite" ] || [ "${1:-}" = "--with-site" ]; then
    echo ""
    "${ROOT}/rebuild-site.sh"
else
    echo ""
    echo "Если менялся контент, пересоберите статику: ./rebuild-site.sh"
fi
