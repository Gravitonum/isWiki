# Pipeline worker'а — approve / merge правок

> Комплемент к `page-editing-db-api.md` (§6.2). Описывает, как устроен сервис-исполнитель:
> очередь, merge в git, сборка MkDocs, деплой, обработка конфликтов и инвалидация превью.

## 1. Общая схема

```
                   ┌─────────────────────────────────────────┐
  moderator ──────▶│ POST /moderation/edits/{id}/approve     │
  (api)            └──────────────┬──────────────────────────┘
                                  │ ставит задачу
                                  ▼
                   ┌─────────────────────────────────────────┐
                   │  queue (Postgres: suggested_edits +     │
                   │  advisory lock / Redis LIST)             │
                   └──────────────┬──────────────────────────┘
                                  │
                   ┌──────────────▼──────────────┐
                   │  worker (python, цикл)       │
                   │  1. claim → merge → build    │
                   │  2. deploy site/             │
                   │  3. finalize статус + аудит  │
                   │  4. опц.: email автору       │
                   └──────────────┬──────────────┘
                                  │
             ┌────────────────────┼─────────────────────┐
             ▼                    ▼                     ▼
        repo/ (git merge)    site/ (mkdocs build)   Postgres
        /previews (cleanup)  (atomic rename)        (audit)
```

Worker — **единственный**, кто пишет в `repo/` и `site/`. API работает с repo только на
чтение, а в `site/` вообще не пишет. Это даёт простую модель блокировок: один writer
(worker) + читатели (api, caddy).

## 2. Структура сервиса `services/worker`

```
services/worker/
├── Dockerfile
├── pyproject.toml
├── alembic.ini
├── app/
│   ├── __init__.py
│   ├── main.py               # точка входа: цикл polling/listen
│   ├── config.py             # pydantic-settings
│   ├── db.py                 # async engine, session factory
│   ├── queue.py              # claim/ack/fail правок
│   ├── merge.py              # git-операции (worktree, merge, conflict)
│   ├── build.py              # mkdocs build + strict + валидация
│   ├── deploy.py             # атомарный деплой в site/
│   ├── preview.py            # preview-сборки и очистка
│   ├── audit.py              # записи в moderator_actions/audit_log
│   ├── notify.py             # email/очередь уведомлений
│   └── tasks.py              # обёртки над всем этим (approve_edit, ban_cleanup, ...)
└── tests/
    ├── test_merge.py
    └── test_build.py
```

## 3. Очередь: как worker забирает правку на approve

Два варианта (MVP — A, V2 — B):

**A. Polling Postgres с advisory lock (без Redis-зависимости):**
```python
# app/queue.py (фрагмент)
async def claim_one(session) -> suggested_edit | None:
    async with session.begin():
        # 1. берём pending, отсортированные по FIFO
        row = await session.execute(text("""
            SELECT id FROM suggested_edits
             WHERE status = 'pending'
             ORDER BY created_at
             LIMIT 1
             FOR UPDATE SKIP LOCKED
        """))
        if not row:
            return None
        edit_id = row.scalar_one()

        # 2. « fossiliм» — помечаем, что взяли в работу (чтобы второй воркер не взял)
        await session.execute(text("""
            UPDATE suggested_edits
               SET status = 'merging', updated_at = now()
             WHERE id = :id AND status = 'pending'
        """), {"id": edit_id})

    return await load_edit(session, edit_id)
```

**B. Redis Stream / LIST** — если воркеров > 1 или нужен retry/backoff:
`XADD queue:merge '{"edit_id": 123}'` → воркеры `XREADGROUP`; после успеха `XACK`.
На MVP достаточно A — один воркер, нагрузка низкая.

> Статус `merging` — промежуточный. Если воркер упал в середине, крон-janitor через
> N минут вернёт `merging → pending` (или пометит `failed`, см. §6).

## 4. approve_edit — полный пошаговый флоу

```
async def approve_edit(edit_id, moderator_id, comment=None, session=...):
 1. Загрузить edit (page, author, base_commit, proposed_md, is_new_page).
 2. Проверить статус == 'pending' (или 'merging', если это наш claim).
 3. Проверить, что автор не забанен (users.status == 'active').
 4. git: HEAD main == base_commit? Если нет → 409 base_stale, вернуть в pending,
    audit_log('edit.base_stale'), уведомить автора.
 5. merge → см. §5. Возвращает merge_commit_sha ИЛИ бросает MergeConflict.
 6. build → см. §6. Возвращает build_id ИЛИ бросает BuildFailed (с логом).
 7. deploy → см. §7. Атомарный своп site/.
 8. finalize:
    UPDATE suggested_edits SET
      status='approved', reviewed_by=:mod, reviewed_at=now(),
      review_comment=:comment, merge_commit=:sha, updated_at=now();
    INSERT moderator_actions(action='approve', target_type='edit', target_id=:id,
                             reason=COALESCE(:comment,'ok'), meta={...});
    INSERT audit_log(action='edit.approved', target=:id::text, detail={...});
    UPDATE pages SET last_commit=:sha, last_edited_by=author, last_edited_at=now(),
                     content_hash=sha256(proposed_md);
 9. notify: автору «ваша правка опубликована» (опц.).
10. cleanup: удалить worktree, черновик ветки, старые preview для этой страницы.
```

Ошибки на любом шаге → `fail_edit(edit_id, reason, exc)` (§6) + rollback git-состояния.

## 5. merge.py — работа с git

### 5.1 Изоляция через worktree

```python
# app/merge.py (фрагмент)
import subprocess, tempfile, os, pathlib

REPO = pathlib.Path(settings.REPO_PATH)

async def merge_edit(edit, proposed_md: str) -> str:
    """Возвращает merge_commit SHA или бросает MergeConflict/BuildError."""
    wt = pathlib.Path(tempfile.mkdtemp(prefix="merge-")) / "wt"

    def run(*args, check=True):
        return subprocess.run(["git", "-C", str(REPO), *args],
                              capture_output=True, text=True, check=check)

    # 1. worktree на base_commit (изолированно от main!)
    run("worktree", "add", "--detach", str(wt), edit.base_commit)

    # 2. записать proposed_md в нужный файл
    target = wt / "docs" / (edit.page.path.removeprefix("docs/"))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(proposed_md, encoding="utf-8")

    # 3. commit в worktree ( автор — пользователь, committer — worker )
    run_wt = lambda *a: subprocess.run(["git", "-C", str(wt), *a],
                                        capture_output=True, text=True, check=True)
    run_wt("add", "-A")
    run_wt("commit", "-m", f"edit: {edit.page.slug} (#{edit.id})",
           "--trailer", f"Co-authored-by: {edit.author.nickname}")

    # 4. cherry-pick / merge в main
    #    Вариант «merge --no-ff»: сохраняем ветку-источник как отдельный коммит-предок.
    try:
        run("merge", "--no-ff", "--no-edit", "HEAD")  # HEAD worktree'а
    except subprocess.CalledProcessError as e:
        # конфликт — оставляем маркеры, вернём info
        raise MergeConflict(output=e.stdout + e.stderr)

    merge_sha = run("rev-parse", "HEAD").stdout.strip()
    run("worktree", "remove", "--force", str(wt))
    return merge_sha
```

### 5.2 Стратегия merge: `merge --no-ff` vs `rebase`

| | `merge --no-ff` | `cherry-pick` | `rebase -i` |
|---|---|---|---|
| История | наглядный «коммит слияния» | линейная | линейная, но переписывает |
| Конфликты | решаются один раз | решаются один раз | могут arise на каждом шаге |
| Аудит «кто автор» | коммит-предок + Co-authored-by | только Co-authored-by | то же |
| **Выбор** | **да, для MVP** | если хотим строго линейную | нет |

Для MVP — `merge --no-ff` с `--trailer Co-authored-by:`: видно и автора правки, и
модератора-апп密度为.

### 5.3 Конфликты

```
MergeConflict → 
  - НЕ трогаем main (git merge прервался — откатываем `git merge --abort`)
  - status='pending' (или новый 'conflicted', автору предложено освежить base)
  - audit_log('edit.merge_conflict', detail={files, our, their snippets})
  - автору: «Страница изменилась, пока ваша правка ждала. Откройте заново.»
```

Политика: **никаких авто-мерджей**. Доверие к тексту важнее, чем автоматизация.

## 6. build.py — сборка MkDocs

```python
# app/build.py (фрагмент)
import subprocess, tempfile, pathlib

SITE = pathlib.Path(settings.SITE_PATH)

async def build_site(repo: pathlib.Path) -> BuildResult:
    """mkdocs build --strict → temp dir, затем атомарный своп в SITE."""
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="mkdocs-")) / "site"
    cmd = ["mkdocs", "build", "--strict",
           "--config-file", str(repo / "mkdocs.yml"),
           "--site-dir", str(tmp)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise BuildFailed(stderr=proc.stderr, stdout=proc.stdout)

    # валидация: нет «битых» ссылок уже покрыта --strict (broken links → nonzero)
    # дополнительно: git-пре-коммит хук `mkdocs build` в CI (опц.)

    # атомарный своп: mv tmp → site.new → rename → site
    new = SITE.parent / (SITE.name + ".new")
    if new.exists(): shutil.rmtree(new)
    shutil.move(str(tmp), str(new))
    os.replace(new, SITE)     # атомарно на одной ФС
    return BuildResult(ok=True)
```

**Почему `--strict`:** любая broken-link / missing-nav = ошибка сборки = правка не
публикуется. Это ловит большую часть «неаккуратных» правок автоматически.

## 7. deploy.py — деплой и атомарность

```python
# app/deploy.py (фрагмент)
async def deploy_site():
    """site/ уже собран атомарно; здесь — дёрнуть caddy reload (опц.) + инвалидация кэша."""
    # Caddy читает /srv/site напрямую и подхватывает изменения сам.
    # Если используется nginx → nginx -s reload.
    # Если CDN前置 — пушим purge (опц., через API провайдера).
    audit_log("deploy.site", target="site", detail={"size": dir_size(SITE)})
```

**Атомарность на одной ФС (volume `site`):** `os.replace()` между двумя путями внутри
одного volume — атомарно, читатель никогда не видит «полусобранный» сайт.

**Откат:** `git revert` плохого merge → `mkdocs build` заново → deploy. Вся история в git,
поэтому откат всегда возможен одной командой:
```bash
docker compose exec worker git -C /repo revert -m 1 <merge_sha> --no-edit
docker compose exec worker python -m app.tasks rebuild
```

## 8. preview.py — превью для модератора

```python
# app/preview.py (фрагмент)
async def build_preview(edit_id) -> str:  # -> preview_url
    edit = load(edit_id)
    jti = make_jwt({"edit_id": edit_id, "exp": now()+600}, PREVIEW_TOKEN_SECRET)

    # worktree + запись proposed_md + mkdocs build в /previews/<jti>/
    wt = worktree_on(edit.base_commit)
    write_file(wt, edit.page.path, edit.proposed_md)
    out = PREVIEW_ROOT / jti
    subprocess.run(["mkdocs","build","--strict",
                    "--config-file", str(wt/"mkdocs.yml"),
                    "--site-dir", str(out)], check=True)
    cleanup_worktree(wt)
    return f"https://{PREVIEW_DOMAIN}/{jti}/"
```

- Контейнер worker работает с `network_mode: none` для preview (если совсем параноик —
  запускать preview в отдельном ephemeral-контейнере без сети, read-only FS).
- `forward_auth` в Caddyfile дёргает `GET /api/v1/internal/preview/verify` в api —
  api проверяет подпись JWT и возвращает `200` + `X-Preview-Jti`, иначе `401`.
- Cron в worker раз в 10 мин: `find /previews -mtime +1 -delete` (TTL 24 ч).

## 9. Обработка ошибок и ретраи

| Класс ошибки | Реакция | Статус правки |
|---|---|---|
| `base_stale` (HEAD ≠ base_commit) | не публиковать, вернуть автору | `pending` (или `conflicted`) |
| `MergeConflict` | `git merge --abort`, лог, автору | `conflicted` |
| `BuildFailed` (--strict) | не деплоить, лог в `meta.build_log` | `rejected` (reason: сборка) или `pending` с комментарием |
| `GitError` (диск, права) | retry 3× с backoff, затем алерт админу | `merging` (завис) → janitor вернёт в `pending` |
| `DeployError` | retry 3×, затем алерт | `approved` в git, но деплой отложен |
| Прочее исключение | rollback worktree, `failed` | `failed` (требует ручного разбора) |

**Janitor (cron внутри worker, каждые 5 мин):**
```sql
-- зависшие merging старше 10 минут → обратно в pending
UPDATE suggested_edits SET status='pending'
 WHERE status='merging' AND updated_at < now() - interval '10 min';
```

**Backoff на повторы:** простой `asyncio.sleep(2 ** attempt)` для GitError/DeployError,
без внешней очереди (на MVP этого достаточно).

## 10. Уведомления автору

```python
# app/notify.py (фрагмент)
async def notify_author(edit, event: str):
    # event: 'approved' | 'rejected' | 'base_stale' | 'banned'
    msg = render_template(event, edit)
    # email на email_hash → нужен可逆? нет: шлём на введённый при регистрации адрес,
    # который хранится только в зашифрованном виде в отдельном secret-store / KMS.
    # MVP: SMTP напрямую, адрес не логируется.
    await smtp_send(to=decrypt_email(edit.author_id), subject=..., body=msg)
```

> Email для отправки хранится **зашифрованным** (KMS envelope encryption) отдельно от
> `email_hash` (HMAC для поиска). Ключ KMS недоступен из git-репо и из Compose-переменных
> в открытом виде. Если шифрование не настраиваем на MVP — не храним email вовсе, только
> `email_hash`, и уведомления отключаем (согласовать в §14 vision).

## 11. Dockerfile worker'а (эскиз)

```dockerfile
# services/worker/Dockerfile
FROM python:3.12-slim AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

# git + mkdocs + build-зависимости
RUN apt-get update && apt-get install -y --no-install-recommends \
      git openssh-client build-essential curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml ./
RUN pip install --no-cache-dir -e .          # или: pip install -r requirements.txt

COPY app ./app

# non-root
RUN useradd -m -u 10001 worker && chown -R worker:worker /app
USER worker

# healthcheck: воркер жив, если т.к. цикл стартовал
HEALTHCHECK --interval=60s --timeout=5s --retries=3 \
  CMD python -c "import app.health; app.health.check()"

CMD ["python", "-m", "app.main"]
```

`pyproject.toml` (зависимости):
```toml
[project]
name = "iswiki-worker"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
  "asyncpg>=0.29",
  "sqlalchemy[asyncio]>=2.0",
  "alembic>=1.13",
  "mkdocs>=1.6",
  "mkdocs-material>=9.5",
  "pydantic>=2.7",
  "pydantic-settings>=2.3",
  "pyjwt[crypto]>=2.8",
  "httpx>=0.27",           # для SMTP-провайдера/очереди
]
```

## 12. Запуск цикла воркера (`app/main.py`)

```python
# app/main.py (эскиз)
import asyncio, signal
from app.db import session_scope
from app.queue import claim_one
from app.tasks import approve_edit, janitor_pending

async def worker_loop(stop: asyncio.Event):
    async with session_scope() as session:
        while not stop.is_set():
            edit = await claim_one(session)
            if edit is None:
                await asyncio.sleep(2.0)      # пустая очередь — поспать
                continue
            try:
                await approve_edit(edit.id, moderator_id=..., session=session)
            except Exception as e:
                await fail_edit(edit.id, reason=str(e), session=session)
                # backoff уже внутри approve_edit для известных классов

async def janitor_loop(stop: asyncio.Event):
    while not stop.is_set():
        await janitor_pending()               # merging → pending старше 10 мин
        await cleanup_previews()              # TTL preview
        await asyncio.sleep(300)

async def main():
    stop = asyncio.Event()
    for s in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_event_loop().add_signal_handler(s, stop.set)

    await asyncio.gather(worker_loop(stop), janitor_loop(stop))

if __name__ == "__main__":
    asyncio.run(main())
```

## 13. Как это выглядит со стороны модератора (end-to-end)

1. Модератор жмёт **Approve** → `POST /api/v1/moderation/edits/42/approve`
   → api вставляет задачу (или просто оставляет `pending`, а воркер сам подберёт).
2. Воркер: `claim_one` → `merging` → merge → build → deploy → `approved`.
   Среднее время 5–30 с (зависит от размера `mkdocs build`).
3. UI показывает спиннер «Публикуется…», затем зелёный «Опубликовано» с
   `merge_commit`-коротким SHA и ссылкой на страницу.
4. При конфликте — красный «Конфликт: страница изменилась», кнопка «Сообщить автору»
   (или автоматическое письмо).
5. При падении сборки (`--strict`) — «Сборка не прошла: <краткий лог>», правка
   остаётся в очереди с пометкой `failed`, модератор может поправить `proposed_md`
   вручную и повторить approve.

## 14. Что мониторить

- `suggested_edits` count by status (pending > 50 → алерт).
- Время `approve` p95 (если > 60 с — узкое место в build).
- `git fsck` раз в сутки (целостность repo).
- Место на диске volume `repo`/`site`/`previews` (> 80% → алерт).
- Логи воркера (`docker logs`) в journald + алерт в Telegram при panic/retry>3.

---

_Этот документ — реализуемый эскиз: код фрагментарный, но структура, транзакции,
обработка ошибок и атомарность покрывают MVP. Конкретные имена полей и импорты нужно
сверить с финальной схемой БД из `page-editing-db-api.md`._