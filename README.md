# Мир наизнанку

Wiki-база технологий для попаданцев и прогрессоров: **как сделать** удочку, печь, сталь или мельницу в средневековье — и **почему обычно не выходит**.

Главная идея: прогресс — это не список изобретений, а граф зависимостей. Каждая статья о технологии заканчивается блоком «Чего не хватает», который ссылается на конкретное узкое место.

## Стек

- [MkDocs](https://www.mkdocs.org/) 1.6 + [Material for MkDocs](https://squidfunk.github.io/mkdocs-material/) 9.5 — сборка сайта
- FastAPI + asyncpg — API редактирования, модерации и RAG-поиска (`services/api`)
- PostgreSQL 16 + pgvector — реляционная и векторная база знаний
- Redis 7 — очередь задач воркера
- Worker — merge правок, переиндексация RAG и сборка сайта (`services/worker`)
- RAG («ИИ-советник попаданца») — гибридный семантический поиск и генерация ответов со ссылками на wiki
- Caddy — reverse proxy и раздача статики
- Docker Compose — локальный стенд и деплой (`deploy/`)
- Markdown-файлы в `docs/`, Git — история правок и версионность
- GitHub Pages / Cloudflare Pages — хостинг

## Локальный запуск

Проект поднимается в Docker Compose: Caddy + API + worker + Postgres + Redis.
**Полная пошаговая инструкция (macOS / Linux / Windows) — [deploy/README-dev.md](deploy/README-dev.md).**

Коротко (macOS/Linux, из корня репозитория):

```bash
cp deploy/.env.dev deploy/.env
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml up -d --build
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml exec -T api sh -c "cd /app; PYTHONPATH=/app python -m alembic upgrade head"
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml exec -T api sh -c "cd /app; python -m scripts.seed_pages"
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml exec -T api sh -c "cd /app; python -m scripts.seed_admin"
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml exec -T api sh -c "cd /app; python -m scripts.seed_rag_index"
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml exec -T worker sh -c "cd /app; python -c \"from app.main import build_site; build_site()\""
```

> Worker в dev работает под `root` (нужно для bind-mount на macOS/Windows);
> отдельный `chown` не требуется. В прод-образе worker — non-root.

### Адреса

| Порт | Сервис | Адрес |
|---|---|---|
| 8080 | сайт (Caddy) | http://localhost:8080/ |
| 8080 | логин/регистрация | http://localhost:8080/ui/auth.html |
| 8080 | модерация | http://localhost:8080/ui/moderation.html |
| 8080 | Swagger API | http://localhost:8080/api/docs |
| 8000 | API напрямую (отладка) | http://localhost:8000/healthz |
| 5433 | Postgres | localhost:5433 |
| 6380 | Redis | localhost:6380 |

> **Порт 8000 — это API, а не сайт.** На `/isWiki/` он вернёт 404 (`{"type":"about:blank","title":"Not Found",...}`).
> Сайт живёт на **8080**.

Тестовый админ после сидов: `admin@example.com` / `admin`.

### Полезные команды

```bash
# логи
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml logs -f api
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml logs -f worker

# перезапуск
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml restart

# полный сброс dev-стенда (осторожно: удалит БД)
docker compose --env-file deploy/.env -f deploy/docker-compose.dev.yml down -v
```

### Только контент (без Docker)

Если правите только Markdown и не трогаете API, можно обойтись локальным MkDocs.
Порт 8001 выбран намеренно — 8000 занят контейнером API.

```powershell
.\.venv\Scripts\python.exe -m mkdocs serve --dev-addr 127.0.0.1:8001
```

Сайт откроется на `http://127.0.0.1:8001/isWiki/` — путь `/isWiki/` соответствует `site_url` в `mkdocs.yml`.
Пересборка статики: `.\.venv\Scripts\python.exe -m mkdocs build` → результат в `site/`.

Проверить, что ни одна внутренняя ссылка не сломана:

```powershell
.\.venv\Scripts\python.exe tools\checklinks3.py
```

## Утилиты

### Граф зависимостей кода (CodeGraph)

[CodeGraph](https://pypi.org/project/codegraph/) — статический анализатор Python-кода: строит граф сущностей (модули, классы, методы) и их зависимостей, генерирует интерактивную D3.js-визуализацию без выполнения кода. Инструмент разработки, в `requirements.txt` не входит.

```powershell
.\codegraph.ps1
```

или вручную (переменная `PYTHONUTF8=1` обязательна — иначе файлы в UTF-8 падают на кодировке cp1251):

```powershell
$env:PYTHONUTF8=1; .\.venv\Scripts\codegraph.exe tools --output codegraph.html
```

Результат — `codegraph.html` в корне проекта, инструмент сам открывает его в браузере. Целевая папка по умолчанию — `tools/` (основные скрипты проекта).

### Карта зависимостей вики

`docs/технологии/карта-зависимостей.md` генерируется автоматически из ссылок в статьях:
блок «Стартовая точка», блок «Чего не хватает» и обратные ссылки.

```powershell
$env:PYTHONUTF8=1; .\.venv\Scripts\python.exe tools\gen_drevo.py
```

Пересобирать после правок статей. Файл помечен как сгенерированный — вручную его не редактировать.

## Структура

```
docs/
├── index.md                 посадочная: эпоха / область / узкие места
├── временная-лента.md       главная хронологическая навигация
├── в-разработке.md          страницы-заготовки
├── палеолит/, неолит/       ранние эпохи
├── металлы/, строительство/, дерево/, рыболовство/,
│   энергия/, химия/, транспорт/, письменность/,
│   печатное-дело/, сельское-хозяйство/, торговля/,
│   военное-дело/, медицина/, биология/, наука/,
│   электричество/, электроника/, промышленность/,
│   компьютеры/, оптика/, связь/, искусство/, быт/
├── технологии/              обзор всех областей + технологическое древо
├── проблемы/                чего в мире нет (узкие места)
├── мир/                     уровень технологий, ресурсы
├── справка/                 шаблон, правила, красные темы
├── навигация/               служебные страницы навигации
├── css/ и js/               оформление
└── templates/               служебные шаблоны темы

services/
├── api/                     FastAPI: авторизация, правки, модерация
└── worker/                  merge правок и сборка сайта

deploy/
├── docker-compose.dev.yml   dev-стенд
├── docker-compose.yml       прод
├── caddy/                   конфигурация Caddy
└── README-dev.md            подробный гайд по dev-стенду
```

## Как писать статью

1. Скопируй `docs/справка/шаблон-статьи.md` в нужную папку.
2. Заполни разделы по порядку.
3. **Не удаляй блок «Чего не хватает»** — это то, что связывает вики в граф.
4. Проверь ссылки скриптом.
5. Добавь страницу в `nav` в `mkdocs.yml`.

Подробнее — [docs/справка/как-писать.md](docs/справка/как-писать.md).

## Что дальше

- [Красные темы](docs/справка/красные-темы.md) — список ненаписанного.
- [Критические узкие места](docs/проблемы/критические-узкие-места.md) — ядро проекта.