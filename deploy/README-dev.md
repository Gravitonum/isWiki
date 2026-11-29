# isWiki — локальный dev-стенд (Docker Compose)

Полный стенд: **Caddy** (сайт + reverse proxy) + **API** (FastAPI) + **worker**
(merge правок, сборка MkDocs, RAG-индексация) + **PostgreSQL/pgvector** + **Redis**.
Всё поднимается одной командой, без установки Python/Node на хост.

> Стек рассчитан на Docker Desktop / Docker Engine 24+ и Compose v2.20+.
> Проверено на macOS (Apple Silicon) и Linux; на Windows — через PowerShell (см. ниже).

---

## 1. Требования

- Docker Desktop (или Docker Engine) с работающим демоном.
- `docker compose` v2.20+ (`docker compose version`).
- Свободные порты: **8080, 8443, 8000, 5433, 6380**.
- ~2–4 ГБ свободного места (образы + тома).
- Доступ в интернет для первой сборки (образы и PyPI).

Проверка:

```bash
docker --version
docker compose version
```

---

## 2. Быстрый старт (macOS / Linux, bash / zsh)

Выполнять из корня репозитория:

```bash
cd /path/to/isWiki
```

### 2.1. Создать `.env`

```bash
cp deploy/.env.dev deploy/.env
```

`.env` в `.gitignore`. В нём уже есть dev-секреты, `REDIS_URL`, `DOCS_ENABLED=true`,
`REPO_HOST_PATH=..`.

> Если `.env` уже есть и вы меняли `.env.dev` — пересоздайте его и перезапустите
> api/worker (см. §7).

### 2.2. Поднять стек

```bash
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml up -d --build
```

Первая сборка скачивает `python:3.12-slim`, `caddy:2.8-alpine`,
`pgvector/pgvector:pg16`, `redis:7-alpine` и ставит зависимости — это 2–5 минут.

Дождаться `healthy`:

```bash
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml ps
```

### 2.3. Применить миграции БД

```bash
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml exec -T api \
  sh -c "cd /app; PYTHONPATH=/app python -m alembic upgrade head"
```

Ожидаемо: `0005_audit_hash_chain (head)`.

### 2.4. Наполнить БД и индекс

```bash
# страницы из docs/ (idempotent)
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml exec -T api \
  sh -c "cd /app; python -m scripts.seed_pages"

# bootstrap-админ (admin@example.com / admin)
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml exec -T api \
  sh -c "cd /app; python -m scripts.seed_admin"

# векторный индекс RAG (может занять ~1 минуту)
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml exec -T api \
  sh -c "cd /app; python -m scripts.seed_rag_index"
```

### 2.5. Собрать сайт в volume `site_dev`

```bash
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml exec -T worker \
  sh -c "cd /app; python -c \"from app.main import build_site; build_site()\""
```

Без этого шага Caddy отдаёт 404, пока воркер не соберёт сайт (или пока не будет
одобрена первая правка).

### 2.6. Проверка

```bash
curl -s http://localhost:8000/healthz; echo          # {"status":"ok"}
curl -sI http://localhost:8080/ | head -1             # HTTP/1.1 200 OK
curl -sI http://localhost:8000/api/docs | head -1     # HTTP/1.1 200 OK
curl -s -o /dev/null -w "%{http_code}\n" \
  -X POST http://localhost:8000/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"admin@example.com","password":"admin"}'   # 200
```

Готово. Открывайте <http://localhost:8080/>.

---

## 3. Что где слушает

| Порт | Сервис | Назначение |
|---|---|---|
| 8080 | Caddy | сайт + `/api/*` + `/ui/*` + `/edit/*` + `/moderation/*` |
| 8443 | Caddy | HTTPS (dev, self-signed) |
| 8000 | API | прямой доступ к API (отладка, Swagger) |
| 5433 | Postgres | наружу (в контейнере 5432) |
| 6380 | Redis | наружу (в контейнере 6379) |

### Endpoints

- <http://localhost:8080/> — сайт
- <http://localhost:8080/ui/auth.html> — логин/регистрация
- <http://localhost:8080/ui/moderation.html> — модерация (роль moderator/admin)
- <http://localhost:8080/ui/edit/<slug>> — редактор (например, `энергия/водяное-колесо`)
- <http://localhost:8000/healthz> — liveness
- <http://localhost:8000/readyz> — readiness
- <http://localhost:8000/api/docs> — Swagger UI (только при `DOCS_ENABLED=true`)
- <http://localhost:8000/api/v1/openapi.json> — OpenAPI

Тестовый админ: **admin@example.com / admin**.

---

## 4. Windows (PowerShell)

Те же шаги, но:

```powershell
Copy-Item deploy/.env.dev deploy/.env
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml up -d --build
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml exec -T api sh -c "cd /app; PYTHONPATH=/app python -m alembic upgrade head"
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml exec -T api sh -c "cd /app; python -m scripts.seed_pages"
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml exec -T api sh -c "cd /app; python -m scripts.seed_admin"
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml exec -T api sh -c "cd /app; python -m scripts.seed_rag_index"
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml exec -T worker sh -c "cd /app; python -c `"from app.main import build_site; build_site()`""
```

Если Git Bash ругается на пути — добавляйте `MSYS_NO_PATHCONV=1` перед `docker compose`.

---

## 5. Как это устроено (кратко)

- **Caddy** (`deploy/caddy/Caddyfile.dev`) — статика из `site_dev`, reverse proxy для API/UI.
- **API** (`services/api`) — FastAPI, порт 8000, `--reload`, код монтируется с хоста.
- **worker** (`services/worker`) — polling `suggested_edits`, merge через `git worktree`,
  `mkdocs build --strict`, деплой в `site_dev`, переиндексация RAG.
- **Postgres** (`postgres_dev`) — users/pages/edits/audit/chunks.
- **Redis** (`redis_dev`) — общий rate-limit storage (`REDIS_URL`).

Тома: `pgdata_dev`, `site_dev`, `previews_dev`, `storage_dev`, `caddy_data_dev`, `caddy_config_dev`.
Код и `docs/` монтируются с хоста (`REPO_HOST_PATH=..`).

> **Важно:** `REPO_HOST_PATH=..` — это ваш рабочий репозиторий. Worker при merge
> делает в нём коммиты. Для изоляции укажите в `.env` путь к отдельному клону.

> Worker в dev запускается под `root` (`user: root` в `docker-compose.dev.yml`),
> чтобы писать в bind-mount на macOS/Windows. В прод-образе worker — non-root.

---

## 6. Полезные команды

```bash
# короткие алиасы (в zsh НЕ используйте имя dc — это калькулятор)
dcw() { docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml "$@"; }

dcw ps
dcw logs -f api worker caddy
dcw restart worker
dcw up -d --force-recreate api worker
dcw down            # остановить, тома сохранить
dcw down -v         # остановить + удалить тома (БД/сайт/previews)
```

Пересборка после правок Python/Dockerfile:

```bash
dcw up -d --build
```

Пересборка только сайта после правок `docs/`/`mkdocs.yml`:

```bash
dcw exec -T worker sh -c "cd /app; python -c \"from app.main import build_site; build_site()\""
```

---

## 7. Типовые проблемы

### `chown: ... Permission denied` на `/repo`
Это нормально для macOS/Windows: bind-mount нельзя `chown`. Шаг не нужен —
worker в dev уже `root`. Если запускаете на Linux без `user: root`, выполните:
```bash
dcw exec -T -u root worker chown -R worker:worker /site /repo /previews
```

### `zsh: no such file or directory: docker compose ...`
В zsh переменная с пробелами не разбивается на слова. Используйте функцию `dcw`
(§6) или массив:
```bash
DC=(docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml)
"${DC[@]}" ps
```

### `Fatal error: cannot open file: exec`
Вы вызвали системный `dc` (калькулятор) вместо функции. Переименуйте функцию
(например, `dcw`) и определяйте её в том же шелле.

### Сайт отдаёт 404
Соберите сайт (шаг 2.5). До первой сборки `site_dev` пуст.

### `/api/docs` → 404
`.env` устарел (нет `DOCS_ENABLED=true`). Пересоздайте и перезапустите api:
```bash
cp deploy/.env.dev deploy/.env
dcw up -d --force-recreate api
```

### Worker: `detected dubious ownership in repository at '/repo'`
Приложение само добавляет `safe.directory` на старте. Если ошибка осталась:
```bash
dcw exec -T worker git config --global --add safe.directory /repo
dcw restart worker
```

### Порты заняты
Проверьте `lsof -i :8080 -i :8000 -i :5433 -i :6380` и освободите их, либо
поменяйте маппинг в `docker-compose.dev.yml`.

### RAG отвечает заглушкой
Без `LLM_API_KEY`/`EMBEDDING_API_KEY` используются pseudo-эмбеддинги и fallback-
сводка. Для реального LLM заполните ключи в `.env` и перезапустите api/worker.

### `mkdocs build --strict` падает
В docs есть битые ссылки/якоря. Проверьте локально:
```bash
.venv/bin/python tools/checklinks3.py
```
(или запустите `mkdocs build --strict` в контейнере и читайте вывод).

---

## 8. Безопасность (dev-дефолты)

- Дефолтные секреты в `.env.dev` — **только для локальной разработки**. Не
  используйте их в проде.
- API при старте падает, если `SERVER_SECRET` / `PREVIEW_TOKEN_SECRET` /
  `SESSION_SECRET` пустые или дефолтные (`dev-secret`, `change-me`, ...).
- `ADMIN_PASSWORD=admin` — для dev; в проде задайте сильный пароль.
- Swagger включён только при `DOCS_ENABLED=true` (в dev — да, в проде — нет).
- Аудит (`audit_log`, `moderator_actions`) защищён hash-цепочкой; проверить:
  `curl -s http://localhost:8000/api/v1/admin/audit/verify` (нужна сессия админа).