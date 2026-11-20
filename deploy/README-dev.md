# deploy/README-dev.md — dev-стенд на Windows (Docker Compose)

## Быстрый старт (с нуля)

```powershell
# 1. скопировать dev-окружение
cp deploy/.env.dev deploy/.env

# 2. поднять стек (первый раз — соберёт образы)
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml up -d --build

# 3. дождаться healthy и применить миграции
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml exec -T api sh -c "cd /app; PYTHONPATH=/app python -m alembic upgrade head"

# 4. поправить права на volume (worker бежит под non-root)
#    ВАЖНО: в Git Bash отключить трансформацию путей
MSYS_NO_PATHCONV=1 docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml exec -T -u root worker chown -R worker:worker /site /repo /previews

# 5. наполнить индекс страниц (127 статей из docs/)
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml exec -T api sh -c "cd /app; python -m scripts.seed_pages"

# 6. создать админа (admin@example.com / admin)
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml exec -T api sh -c "cd /app; python -m scripts.seed_admin"

# 7. собрать сайт
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml exec -T worker sh -c "cd /app; python -c \"from app.main import build_site; build_site()\""
```

## Пересборка

После правок контента (`docs/`, `mkdocs.yml`) пересоберите статику в volume `site_dev`:

```powershell
.\rebuild-site.ps1
```

После правок Python-кода или Dockerfile пересоберите образы и контейнеры:

```powershell
.\rebuild-docker.ps1            # только контейнеры
.\rebuild-docker.ps1 -WithSite  # контейнеры + статику
```

## Что где слушает

| Порт | Сервис | Назначение |
|---|---|---|
| 8080 | Caddy | основной сайт + API (`/api/v1/...`) |
| 8000 | api (прямой) | для отладки, минуя Caddy |
| 5433 | Postgres | localhost:5433 (наружу), в контейнере 5432 |
| 6380 | Redis | localhost:6380 |

## Эндпоинты для проверки

- `http://localhost:8080/` — сайт ( MkDocs )
- `http://localhost:8080/ui/auth.html` — UI логина/регистрации (минимальный, на чистом JS)
- `http://localhost:8000/healthz` — liveness
- `http://localhost:8000/api/v1/openapi.json` — OpenAPI-схема
- `http://localhost:8000/api/docs` — Swagger UI

## UI логина/регистрации

Открыть в браузере: <http://localhost:8080/ui/auth.html>

- **Вход**: email + пароль → сессия (cookie `session`, httpOnly)
- **Регистрация**: email + ник (3–32 символа) + пароль (мин. 8) + чекбокс согласия
  → создаётся аккаунт с ролью `author` + автоматический вход
- **Выход**: ссылка «Выйти» в правом нижнем углу
- **Переход в модерацию**: после входа модератором появляется ссылка «Модерация →»

Тестовый админ (создан сидом):

```
email:    admin@example.com
password: admin
```

## UI модерации

Открыть: <http://localhost:8080/ui/moderation.html>

Требует роль `moderator` или `admin`. Возможности:

- **Табы**: В очереди / Одобрено / Отклонено / Публикуется — со счётчиками
- **Карточки правок**: страница, автор, время, `+/-` строк
- **Drawer (справа)**: unified diff с подсветкой, комментарий модератора
- **Действия**:
  - `✓ Одобрить` → `POST /moderation/edits/{id}/approve` (status → `merging`, воркер подхватит)
  - `✕ Отклонить` → `POST /moderation/edits/{id}/reject` (комментарий обязателен)
  - `Отклонить и забанить` → reject + бан автора одной операцией
- **Автообновление** очереди каждые 10 с (если drawer закрыт)

Примечание: worker в dev-режиме бежит в polling-цикле, забирает правки из
`suggested_edits` (status='pending'), делает merge через `git worktree`, собирает
`mkdocs build --strict`, деплоит в `/site/` и помечает правку `approved`. См.
`page-editing-pipeline.md` §4–7.

## UI редактора страницы

Открыть: <http://localhost:8080/ui/edit/<slug>>

где `<slug>` — путь страницы без `docs/` и `.md` (например, `index` или `энергия/водяное-колесо`).
Например: <http://localhost:8080/ui/edit/энергия/водяное-колесо>

Возможности:

- **Split-screen**: слева textarea с Markdown, справа live preview (marked + DOMPurify + highlight.js)
- **Подсветка кода** в блоках ` ``` ` (через highlight.js)
- **Счётчики**: символы/строки в редакторе, размер HTML в превью
- **Кнопка «Нет изменений»** — неактивна, пока текст не изменён
- **Комментарий** к правке (необязательно)
- **Отправка** → `POST /pages/{slug}/draft` → правка в очереди модерации → редирект на `/ui/moderation.html`

Кнопка «✎ Редактировать» добавлена на каждую страницу сайта (через `docs/js/floating-edit-btn.js`,
подключён в `mkdocs.yml`) — плавающая в правом нижнем углу, ведёт на `/ui/edit/<slug>`. После
изменения `mkdocs.yml` нужно пересобрать сайт (worker подхватит при следующем approve или вручную).

## Полезные команды

```bash
# логи сервиса
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml logs -f api
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml logs -f worker

# hot-reload: uvicorn --reload следит за services/api/app/ (bind-mount)
# worker: правки в services/worker/app/ подхватываются при restart worker

# полный сброс dev-стенда (осторожно: удалит БД)
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml down -v

# пересборка образа api после изменения pyproject.toml
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml build api && docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml up -d api
```

## Известные особенности Windows / Git Bash

1. **MSYS path conversion**: `/site` в `docker exec` превращается в `C:/Program Files/Git/site` →
   всегда префикс `MSYS_NO_PATHCONV=1` для команд с абсолютными путями.
2. **chown на volume**: worker бежит под uid 10001, volume создаётся root'ом. После `down -v` /
   первого `up` нужно разово сделать `chown -R worker:worker /site /repo /previews` (см. шаг 4).
3. **`os.replace` на Windows**: не работает между директориями на разных volume → в `build_site()`
   используется перенос содержимого (не самой директории).
4. **email-validator**: `admin@iswiki.local` отвергается (`.local` — special-use). Используйте
   `admin@example.com` (RFC 2606) или отключите `email-validator` на время dev.

## Что ещё не реализовано (TODO)

- `services/worker/app/merge.py` — merge-логика approve (см. `page-editing-pipeline.md` §5)
- SMTP-провайдер для password-reset и уведомлений (заглушка)
- CAPTCHA / rate-limit на регистрацию (slowapi подключён, нужно добавить декораторы)
- CLI для approve из dev (можно через `curl` + cookie или Swagger UI)