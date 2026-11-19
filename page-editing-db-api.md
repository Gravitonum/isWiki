# Схема БД и API — публичное редактирование isWiki

> Сопроводительный документ к `page-editing-vision.md`. Уровень детализации: ТЗ для
> backend-разработчика. СУБД — PostgreSQL 15+; ORM — SQLAlchemy 2.0; миграции — Alembic.

## 1. Общие принципы

- Все таблицы с `id BIGSERIAL PRIMARY KEY`, `created_at TIMESTAMPTZ NOT NULL DEFAULT now()`.
- «Мягкое» удаление (`deleted_at`) — только в `users`; остальное удаляется физически,
  кроме `audit_log` (только append).
- Деньги/счётчики правок — не дублируем, считаем через `COUNT(*)` / оконки (нагрузка
  низкая, оптимизация не нужна).
- Email нигде не хранится в открытом виде: только `email_hash CHAR(64)` + `email_domain`.
- Все временные метки — UTC.

## 2. ER-диаграмма

```
users ──┐
        ├──< user_roles >── roles
        ├──< suggested_edits >── pages
        │        │
        │        └──> moderator_actions (target_type='edit', target_id=edit.id)
        ├──< bans
        └──< audit_log (actor_id)

suggested_edits ──> moderator_actions (approve/reject)
bans (user_id) ──> users
```

## 3. Таблицы (DDL)

```sql
-- ============ ПОЛЬЗОВАТЕЛИ ============
CREATE TABLE users (
    id            BIGSERIAL PRIMARY KEY,
    nickname      TEXT NOT NULL,
    nickname_norm TEXT NOT NULL,           -- lower(nickname) для уникальности
    email_hash    CHAR(64) NOT NULL,       -- HMAC-SHA256(email, server_secret), hex
    email_domain  TEXT NOT NULL,           -- открытая часть после @ (не ПДн сама по себе)
    password_hash TEXT NOT NULL,           -- argon2id / bcrypt
    status        TEXT NOT NULL DEFAULT 'active'
                  CHECK (status IN ('active','banned','deleted')),
    trust_level   SMALLINT NOT NULL DEFAULT 0
                  CHECK (trust_level BETWEEN 0 AND 3),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_login_at TIMESTAMPTZ,
    deleted_at    TIMESTAMPTZ,
    CONSTRAINT uq_users_nickname UNIQUE (nickname_norm),
    CONSTRAINT uq_users_email   UNIQUE (email_hash)
);
CREATE INDEX ix_users_status ON users(status);

-- ============ РОЛИ (мультимодератор на будущее) ============
CREATE TABLE roles (
    id    SMALLSERIAL PRIMARY KEY,
    code  TEXT NOT NULL UNIQUE            -- 'author' | 'moderator' | 'admin'
);
INSERT INTO roles(code) VALUES ('author'),('moderator'),('admin');

CREATE TABLE user_roles (
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role_id SMALLINT NOT NULL REFERENCES roles(id) ON DELETE RESTRICT,
    granted_by BIGINT REFERENCES users(id),          -- кто выдал (для аудита)
    granted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, role_id)
);

-- ============ СТРАНИЦЫ (кэш метаданных; контент — в git) ============
CREATE TABLE pages (
    id         BIGSERIAL PRIMARY KEY,
    slug       TEXT NOT NULL,             -- 'energiya/vodyanoe-koleso'
    path       TEXT NOT NULL,             -- 'docs/energiya/vodyanoe-koleso.md'
    title      TEXT NOT NULL,
    nav_path   TEXT,                      -- путь в nav mkdocs.yml (NULL = вне nav)
    -- последние известные метаданные из git (обновляются worker'ом):
    last_commit    TEXT,                  -- SHA коммита в main
    last_edited_by BIGINT REFERENCES users(id),
    last_edited_at TIMESTAMPTZ,
    content_hash   TEXT,                  -- sha256(markdown) для дедупликации
    CONSTRAINT uq_pages_slug UNIQUE (slug),
    CONSTRAINT uq_pages_path UNIQUE (path)
);
CREATE INDEX ix_pages_last_edit ON pages(last_edited_at DESC NULLS LAST);

-- ============ ПРАВКИ (очередь) ============
CREATE TABLE suggested_edits (
    id            BIGSERIAL PRIMARY KEY,
    page_id       BIGINT NOT NULL REFERENCES pages(id) ON DELETE RESTRICT,
    author_id     BIGINT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    base_commit   TEXT,                            -- SHA main'а на момент чтения
    proposed_md   TEXT NOT NULL,                   -- полный markdown новой версии
    diff_hash     TEXT,                            -- sha256(proposed_md + base_commit)
    status        TEXT NOT NULL DEFAULT 'pending'
                  CHECK (status IN ('pending','approved','rejected','withdrawn','expired')),
    comment       TEXT,                            -- комментарий автора к правке
    -- результат модерации:
    reviewed_by   BIGINT REFERENCES users(id),
    reviewed_at   TIMESTAMPTZ,
    review_comment TEXT,                           -- причина (обязательна при reject)
    merge_commit  TEXT,                            -- SHA коммита после approve
    -- для новых страниц:
    is_new_page   BOOLEAN NOT NULL DEFAULT false,
    new_nav_path  TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_edits_pending ON suggested_edits(status, created_at) WHERE status='pending';
CREATE INDEX ix_edits_author  ON suggested_edits(author_id, status);
CREATE INDEX ix_edits_page    ON suggested_edits(page_id, status);

-- ============ ДЕЙСТВИЯ МОДЕРАТОРА (аудит) ============
CREATE TABLE moderator_actions (
    id          BIGSERIAL PRIMARY KEY,
    moderator_id BIGINT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    action      TEXT NOT NULL
                CHECK (action IN ('approve','reject','warning','ban','unban','edit_trust','role_change')),
    -- цель действия:
    target_type TEXT NOT NULL,             -- 'edit' | 'user' | 'page'
    target_id   BIGINT NOT NULL,           -- id suggested_edits / users / pages
    reason      TEXT NOT NULL,             -- обязательна всегда
    meta        JSONB NOT NULL DEFAULT '{}', -- доп.: old/new trust, срок бана и т.п.
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_modlog_created ON moderator_actions(created_at DESC);
CREATE INDEX ix_modlog_target  ON moderator_actions(target_type, target_id);

-- ============ БАНЫ ============
CREATE TABLE bans (
    id          BIGSERIAL PRIMARY KEY,
    user_id     BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    banned_by   BIGINT REFERENCES users(id) ON DELETE SET NULL,
    reason      TEXT NOT NULL,
    starts_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    until_at    TIMESTAMPTZ,               -- NULL = перманентный
    active      BOOLEAN NOT NULL DEFAULT true,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- один активный бан на пользователя:
CREATE UNIQUE INDEX uq_bans_active ON bans(user_id) WHERE active;

-- ============ ОБЩИЙ АУДИТ (append-only) ============
CREATE TABLE audit_log (
    id         BIGSERIAL PRIMARY KEY,
    actor_id   BIGINT REFERENCES users(id) ON DELETE SET NULL, -- NULL = system
    actor_ip   INET,          -- только в operational-логе; см. оговорку в vision §5
    action     TEXT NOT NULL,  -- 'user.registered' | 'edit.submitted' | 'preview.build' | ...
    target     TEXT,           -- строковый идентификатор цели
    detail     JSONB NOT NULL DEFAULT '{}',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_audit_created ON audit_log(created_at DESC);
```

### 3.1 Справочники статусов

| `suggested_edits.status` | Кто ставит | Следующий переход |
|---|---|---|
| `pending`  | автор при submit | → `approved` / `rejected` / `withdrawn` / `expired` |
| `approved` | модератор (approve) | терминальное |
| `rejected` | модератор (reject) | терминальное |
| `withdrawn`| автор (отмена до ревью) | терминальное |
| `expired`  | cron: `pending` старше 30 дней | терминальное |

### 3.2 Ограничения целостности (бизнес-правила в CHECK + триггерах)

- При `status='rejected'` → `review_comment` обязателен (CHECK или триггер BEFORE UPDATE).
- Нельзя approve правку, если у автора `status='banned'` (проверка в сервисе, не в БД).
- Нельзя создать `pending`-правку на `page_id`, у которой уже есть `pending` от того же
  автора (UNIQUE partial index `WHERE status='pending'` по `(page_id, author_id)`).
- `users.trust_level` меняется только через `moderator_actions(action='edit_trust')`
  — триггер пишет запись в аудит автоматически.

## 4. API — общие правила

- Base URL: `https://<host>/api/v1`.
- Auth: httpOnly + Secure + SameSite=Lax cookie `session`; CSRF-токен в двойной подаче
  (double-submit) для всех мутирующих запросов.
- Формат ошибок (RFC 7807):
  ```json
  {"type":"https://iswiki.example/errors/forbidden","title":"Forbidden",
   "status":403,"detail":"user is banned","instance":"/api/v1/edits"}
  ```
- Пагинация: `?page=1&page_size=20`; ответы коллекций — `{"items":[...],"total":N}`.
- Rate limit: заголовки `X-RateLimit-Limit / Remaining / Reset`; 429 с `Retry-After`.
- Идемпотентность: `Idempotency-Key` на `POST /edits` (опционально).

## 5. Эндпоинты

### 5.1 Auth

| Метод | Путь | Роль | Описание |
|---|---|---|---|
| POST | `/auth/register` | аноним | `{email, nickname, password, consent:true}` → 201. Валидации: email-формат, nickname 3–32 `[a-zA-Z0-9_-а-яА-Я]`, consent обязателен. Возвращает `user` (без email_hash) + ставит сессию. |
| POST | `/auth/login` | аноним | `{email, password}` → 200 + сессия. Ошибка — обезличенная (не раскрываем, существует ли email). |
| POST | `/auth/logout` | любой | Инвалидирует сессию. |
| GET  | `/auth/me` | любой | Текущий пользователь: `{id, nickname, trust_level, roles:[], status}`. |
| POST | `/auth/password-reset/request` | аноним | `{email}` → всегда 202 (антиэнумерация). Письмо со ссылкой-TTL. |
| POST | `/auth/password-reset/confirm` | аноним | `{token, new_password}` → 200. |
| POST | `/auth/consent` | любой | Обновляет согласие (version). |
| DELETE | `/auth/me` | любой | Удаление аккаунта: `status='deleted'`, `deleted_at`, сессия инвалидируется, ник в истории правок заменяется на `deleted-<id>` через триггер/скрипт. |

### 5.2 Страницы (чтение + черновики)

| Метод | Путь | Роль | Описание |
|---|---|---|---|
| GET | `/pages` | любой | Список: `?q=&page=&page_size=`. Поля: `slug,title,nav_path,last_edited_at,last_edited_by`. |
| GET | `/pages/{slug}` | любой | Метаданные + `content` (текущий markdown из git, кэш 60 с). |
| POST | `/pages` | moderator+ | Создать страницу вручную (slug, path, title, nav_path) — минуя очередь. |
| POST | `/pages/{slug}/draft` | автор+ | `{title, proposed_md, comment?}` → создаёт `suggested_edits` со `is_new_page=false` и `base_commit`=текущий. 201 + `{edit_id, status:"pending"}`. |
| POST | `/pages/new` | автор+ | `{slug, path, title, proposed_md, nav_path?, comment?}` → `suggested_edits` c `is_new_page=true`. Валидация: slug уникален среди `pages` **и** среди pending-новых; path не выходит за `docs/`; нет path-traversal. |
| GET | `/pages/{slug}/history` | любой | История из git: список коммитов, затрагивающих файл (`git log --follow`), + join с `moderator_actions` (кто approve). |

### 5.3 Правки (пользователь)

| Метод | Путь | Роль | Описание |
|---|---|---|---|
| POST | `/edits` | автор+ | `{page_id, proposed_md, comment?}` → `pending`. Проверки: нет pending от того же автора на эту страницу; нет активного бана; rate limit (см. §6). Возвращает `edit` + `base_commit`. |
| GET | `/edits/mine` | автор+ | Мои правки: `?status=&page=`. |
| GET | `/edits/{id}` | автор (свой) / moderator+ | Полная карточка. |
| DELETE | `/edits/{id}` | автор (свой, `pending`) | → `withdrawn`. |
| GET | `/edits/{id}/diff` | автор / moderator+ | Unified diff `base_commit..proposed_md` (считается на лету, кэш 5 мин). |
| GET | `/edits/{id}/preview` | moderator+ | Одноразовый preview-токен: `{preview_url, expires_in:600}`. Строит контейнер `mkdocs build` на временной ветке (read-only FS, без сети, non-root), выкладывает в `/preview/<token>/`, удаляет по TTL. |

### 5.4 Модерация (moderator+)

| Метод | Путь | Роль | Описание |
|---|---|---|---|
| GET | `/moderation/queue` | moderator+ | `?status=pending&author_id=&page_id=&since=&page=`. Элементы: `edit_id, page, author, created_at, +/-, comment`. |
| GET | `/moderation/queue/count` | moderator+ | Счётчики по статусам (для badge). |
| GET | `/moderation/edits/{id}/diff` | moderator+ | То же, что `/edits/{id}/diff`, но + `base_commit_full` и `proposed_commit` (если автор прислал через git). |
| POST | `/moderation/edits/{id}/approve` | moderator+ | `{comment?}` → worker-merge. Ответ: `{status:"approved", merge_commit}`. При ошибке merge (конфликт/устаревший base) → 409 `base_stale` с `current_commit`, автору предлагается перечитать страницу. |
| POST | `/moderation/edits/{id}/reject` | moderator+ | `{comment}` (обязателен) → `status='rejected'`, комментарий виден автору. |
| POST | `/moderation/edits/{id}/reject-and-ban` | moderator+ | `{comment, ban_until?}` → reject + создание `bans` + `users.status='banned'`. |
| POST | `/moderation/users/{id}/ban` | moderator+ | `{reason, until?}` → бан. Если уже активен бан — 409. |
| POST | `/moderation/users/{id}/unban` | moderator+ | `{reason}` → `bans.active=false`, `users.status='active'`, запись в `moderator_actions`. |
| POST | `/moderation/users/{id}/warning` | moderator+ | `{reason}` → запись warning + (опц.) email-уведомление. |
| POST | `/moderation/users/{id}/trust` | moderator+ | `{trust_level:0..3, reason}` → `moderator_actions(action='edit_trust')` + UPDATE. |
| POST | `/moderation/users/{id}/role` | admin | `{role, granted:boolean}` → выдать/снять роль. |
| GET | `/moderation/log` | moderator+ | Журнал `moderator_actions`: `?moderator_id=&target_type=&since=&page=`. |
| GET | `/moderation/log/export` | admin | CSV/JSON-выгрузка за период (для разбора инцидентов). |

### 5.5 Reviewer’s preview — поток

1. `GET /moderation/edits/{id}/preview` → `{preview_url: "https://preview.iswiki.example/eyJ...", expires_in: 600}`
2. Токен — JWT с `edit_id` и `exp`; nginx валидирует подпись и проксирует в статику `/preview/<jti>/`.
3. Worker по завершении сборки кладёт артефакт в `minio`/`data/previews/<jti>/`; cron раз в 10 мин чистит старше TTL.
4. Preview никогда не доступен по «угадываемому» URL — только по подписанному токену.

### 5.6 Admin

| Метод | Путь | Роль | Описание |
|---|---|---|---|
| GET | `/admin/stats` | admin | Пользователи, pending-очередь, баны, размер репо. |
| GET | `/admin/users` | admin | Список с фильтрами `?status=&role=&q=`. |
| POST | `/admin/users/{id}/role` | admin | = `/moderation/users/{id}/role` (алиас). |
| POST | `/admin/rebuild` | admin | Принудительный `mkdocs build` + деплой (после ручного git-пуша). |
| GET | `/admin/audit` | admin | `audit_log` с фильтрами. |

## 6. Ключевые бизнес-процессы (коды и переходы)

### 6.1 `POST /edits` — submit

1. Проверка: сессия валидна, `users.status='active'` (иначе 403 `account_banned`).
2. Rate limit: ≤ 10 правок/час и ≤ 5 pending одновременно (in-memory `slowapi`,
   ключ = `user_id`).
3. Валидация markdown: длина ≤ 200 КБ, нет запрещённых паттернов (см. §7).
4. `base_commit` = `git rev-parse main` (или `pages.last_commit`), `diff_hash` = sha256.
5. INSERT `suggested_edits(status='pending')` + `audit_log('edit.submitted')`.

### 6.2 `POST /moderation/edits/{id}/approve` — merge

```
1. Проверка прав moderator+.
2. Если base_commit != текущий HEAD main → 409 base_stale.
3. Worker:
   a. git worktree add ../merge-tmp <base_commit>
   b. записать proposed_md в docs/<path>.md (или создать новый файл)
   c. git add -A && git commit -m "edit: <slug> (#id)" \
        --trailer "Co-authored-by: <nickname>"
   d. git checkout main && git merge --no-ff (или cherry-pick)
   e. mkdocs build (strict: broken links → fail)
   f. деплой site/ → caddy serves
   g. UPDATE suggested_edits SET status='approved', merge_commit=...,
        reviewed_by, reviewed_at
   h. audit_log('edit.approved', target=edit_id)
4. Ответ 200 {status, merge_commit}. Автору — опц. email/уведомление.
```

### 6.3 `POST /moderation/users/{id}/ban` — бан

```
1. Транзакция:
   - INSERT bans(user_id, banned_by, reason, until_at)  -- active=true
   - UPDATE users SET status='banned'
   - UPDATE suggested_edits SET status='rejected',
       review_comment='author banned: <reason>', reviewed_by=moderator, reviewed_at=now()
       WHERE author_id=? AND status='pending'
   - INSERT moderator_actions(action='ban', target_type='user', target_id=?)
   - audit_log('user.banned')
2. Опц.: email на hash-адрес (через очередь рассылки, без логирования адреса).
```

### 6.4 Удаление аккаунта (`DELETE /auth/me`)

```
- users.status='deleted', deleted_at=now(), email_hash+password_hash обнуляются
- pending suggested_edits → withdrawn (review_comment='author deleted account')
- все moderator_actions/log сохраняются (юридическая значимость), но
  nickname автора в UI заменяется на 'deleted-<id>' (view, не мутация)
- git-история не трогается (аудит неотменяем)
```

## 7. Анти-Спам и валидация контента

- **Запрещённые паттерны** (regex + список стоп-слов, обновляемый модератором через
  `/admin`):参考文献 наporn/extremist domains, base64-блобы > N КБ, скрытые ссылки,
  агрессивные скрипты/теги (`<script`, `javascript:`, `onerror=`).
- **CAPTCHA** — только для trust_level=0 и подозрительных подсетей (hCaptcha/Cloudflare
  Turnstile, privacy-friendly).
- **Diff size limit**: правка > 500 строк диффа → только ручная модерация (даже для trust 2+).
- **Antivirus** (опц., V2): ClamAV на вложения/preview-артефакты.

## 8. Индексы и производительность

- Все запросы модератора идут по `ix_edits_pending` (partial index) — очередь всегда < 100 строк.
- `pages.content_hash` + `last_commit` — для быстрого «есть ли изменения» без чтения git.
- `audit_log` партиционировать по месяцам (range on `created_at`) при > 1M строк.
- Preview-контейнеры — пул воркеров (1–2), очередь через Redis, чтобы не плодить контейнеры.

## 9. Миграции и seed

```bash
alembic init migrations
alembic revision --autogenerate -m "init: users, pages, edits, moderation"
alembic upgrade head
python -m app.seed --roles --admin-email <email>   # создаёт admin, остальные роли
```

- Начальный admin — из env (`ADMIN_EMAIL` + одноразовый пароль/инвайт).
- Сиды `roles` идемпотентны (`ON CONFLICT DO NOTHING`).

---

_Схема покрывает MVP и V1 из `page-editing-vision.md`. Trust levels, preview-токены и
мультимодератор закладываются в схему сразу, чтобы не делать болезненных миграций позже._