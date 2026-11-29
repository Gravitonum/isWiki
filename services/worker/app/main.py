"""worker/main.py — dev-режим worker'а (см. page-editing-pipeline.md).

Задачи:
  - polling очереди suggested_edits (только одобренные модератором: status='merging')
  - merge правки в git (merge.py)
  - mkdocs build --strict + деплой в site/
  - finalize: UPDATE suggested_edits SET status='approved', merge_commit=...
  - аудит в moderator_actions / audit_log
  - janitor: зависшие merging → pending, очистка preview

Запуск:  python -m app.main
"""
from __future__ import annotations

import asyncio
import logging
import signal
import shutil
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import text, select, update

from .config import get_settings
from .db import SessionFactory
from .merge import merge_edit, MergeConflict, BaseStale, current_head
from .rag_indexer import reindex_page_chunks

logging.basicConfig(
    level=getattr(logging, get_settings().log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("worker")


# ─── mkdocs build + deploy ────────────────────────────────────────────
def build_site() -> Path:
    settings = get_settings()
    repo = Path(settings.repo_path)
    site = Path(settings.site_path)
    mkdocs_yml = repo / "mkdocs.yml"

    if not mkdocs_yml.exists():
        raise FileNotFoundError(f"mkdocs.yml не найден: {mkdocs_yml}")

    site.mkdir(parents=True, exist_ok=True)
    staging = site / ".staging"
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir()

    strict = "--strict" if settings.mkdocs_strict else ""
    cmd = ["mkdocs", "build", *([strict] if strict else []),
           "--config-file", str(mkdocs_yml),
           "--site-dir", str(staging)]
    log.info("запуск: %s", " ".join(cmd))
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        shutil.rmtree(staging, ignore_errors=True)
        log.error("mkdocs build failed:\n%s", proc.stderr)
        raise RuntimeError(f"mkdocs build failed: {proc.stderr[-500:]}")

    # атомарный своп: очищаем /site, переносим содержимое staging
    for child in site.iterdir():
        if child.name == ".staging":
            continue
        if child.is_dir():
            shutil.rmtree(child, ignore_errors=True)
        else:
            try:
                child.unlink()
            except OSError:
                pass
    for child in staging.iterdir():
        shutil.move(str(child), str(site / child.name))
    shutil.rmtree(staging, ignore_errors=True)
    log.info("сайт собран и задеплоен в %s", site)
    return site


# ─── claim правки ─────────────────────────────────────────────────────
async def claim_one(session) -> dict | None:
    """Берёт одну правку в работу. Возвращает dict с полями или None.

    Берём ТОЛЬКО одобренные модератором правки (status='merging' с заполненным
    reviewed_by). Правки в статусе 'pending' воркер не трогает — иначе
    модерация обходится и любой автор публикует произвольный контент.
    """
    async with session.begin():
        row = (await session.execute(text("""
            SELECT id, page_id, author_id, base_commit, proposed_md,
                   is_new_page, status
              FROM suggested_edits
             WHERE status = 'merging'
               AND reviewed_by IS NOT NULL
             ORDER BY created_at
             LIMIT 1
             FOR UPDATE SKIP LOCKED
        """))).mappings().first()
        if not row:
            return None
        edit_id = row["id"]
        # уже merging; обновляем updated_at, чтобы janitor не вернул в pending
        await session.execute(text("""
            UPDATE suggested_edits
               SET status = 'merging', updated_at = now()
             WHERE id = :id AND status = 'merging'
        """), {"id": edit_id})
    return dict(row)


async def finalize_approved(session, *, edit_id: int, merge_sha: str,
                             page_path: str, content_hash: str) -> None:
    """Помечает правку approved, обновляет pages, пишет аудит."""
    await session.execute(text("""
        UPDATE suggested_edits
           SET status = 'approved',
               merge_commit = :sha,
               reviewed_at = now(),
               updated_at = now()
         WHERE id = :id
    """), {"id": edit_id, "sha": merge_sha})

    # обновляем pages (last_commit, last_edited_by, last_edited_at, content_hash)
    await session.execute(text("""
        UPDATE pages
           SET last_commit = :sha,
               last_edited_at = now(),
               content_hash = :hash,
               is_draft = false
         WHERE path = :path
    """), {"sha": merge_sha, "hash": content_hash, "path": page_path})

    # аудит: воркер — системный актор (actor_id=NULL), не приписываем
    # автопубликацию конкретному модератору (ранее стоял hardcoded moderator_id=1).
    await session.execute(text("""
        INSERT INTO audit_log (actor_id, action, target, detail)
        VALUES (NULL, 'edit.auto_approved_by_worker', :target, :detail)
    """), {
        "target": str(edit_id),
        "detail": '{"merge_commit": "' + merge_sha + '"}',
    })


async def fail_edit(session, *, edit_id: int, reason: str) -> None:
    """Помечает правку rejected с причиной (worker-ошибка)."""
    await session.execute(text("""
        UPDATE suggested_edits
           SET status = 'rejected',
               review_comment = :reason,
               reviewed_at = now(),
               updated_at = now()
         WHERE id = :id AND status = 'merging'
    """), {"id": edit_id, "reason": reason[:1990]})

    await session.execute(text("""
        INSERT INTO audit_log (actor_id, action, target, detail)
        VALUES (NULL, 'edit.worker_failed', :target, :detail)
    """), {
        "target": str(edit_id),
        "detail": '{"reason": ' + repr(reason[:200]) + '}',
    })


# ─── основной цикл ───────────────────────────────────────────────────
async def worker_loop(stop: asyncio.Event) -> None:
    while not stop.is_set():
        claimed = None
        async with SessionFactory() as session:
            claimed = await claim_one(session)
        if not claimed:
            await asyncio.sleep(2.0)
            continue

        edit_id = claimed["id"]
        page_path = None
        author_nick = "author"
        # подгружаем путь страницы и ник автора
        async with SessionFactory() as session:
            row = (await session.execute(text(
                "SELECT p.path, u.nickname FROM pages p "
                "JOIN users u ON u.id = :aid WHERE p.id = :pid"
            ), {"pid": claimed["page_id"], "aid": claimed["author_id"]})).first()
            if row:
                page_path = row[0]
                author_nick = row[1] or "author"

        log.info("обработка правки #%s (page=%s, author=%s, base=%s)",
                 edit_id, page_path, author_nick, (claimed["base_commit"] or "")[:8])

        try:
            # 1. merge
            merge_sha = merge_edit(
                page_path=page_path,
                proposed_md=claimed["proposed_md"],
                base_commit=claimed["base_commit"],
                author_nickname=author_nick,
                edit_id=edit_id,
            )
            log.info("merge ok: #%s → %s", edit_id, merge_sha[:8])

            # 2. build + deploy
            build_site()

            # 3. finalize
            import hashlib
            content_hash = hashlib.sha256(
                claimed["proposed_md"].encode()).hexdigest()
            async with SessionFactory() as session:
                await finalize_approved(
                    session, edit_id=edit_id, merge_sha=merge_sha,
                    page_path=page_path, content_hash=content_hash,
                )
                try:
                    await reindex_page_chunks(
                        session, page_path=page_path,
                        repo_path=Path(get_settings().repo_path))
                except Exception as rex:
                    log.warning("Ошибка переиндексации RAG для #%s: %s", edit_id, rex)
                await session.commit()
            log.info("правка #%s опубликована", edit_id)

        except BaseStale as e:
            log.warning("правка #%s: %s", edit_id, e)
            async with SessionFactory() as session:
                await fail_edit(session, edit_id=edit_id,
                                reason=f"base stale: {e}")
                await session.commit()

        except MergeConflict as e:
            log.warning("правка #%s: конфликт", edit_id)
            async with SessionFactory() as session:
                await fail_edit(session, edit_id=edit_id,
                                reason=f"merge conflict: {e}")
                await session.commit()

        except Exception as e:
            log.exception("правка #%s упала", edit_id)
            async with SessionFactory() as session:
                await fail_edit(session, edit_id=edit_id,
                                reason=f"worker error: {e}")
                await session.commit()


async def janitor_loop(stop: asyncio.Event) -> None:
    """Зависшие merging → pending (старше 10 мин), очистка preview."""
    while not stop.is_set():
        try:
            async with SessionFactory() as session:
                # зависшие merging старше 10 минут — возвращаем в pending
                await session.execute(text("""
                    UPDATE suggested_edits
                       SET status = 'pending', updated_at = now()
                     WHERE status = 'merging'
                       AND updated_at < now() - interval '10 minutes'
                """))
                await session.commit()
        except Exception:
            log.exception("janitor error")

        # очистка preview старше 24 ч
        try:
            previews = Path(get_settings().preview_root)
            if previews.exists():
                cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
                for p in previews.iterdir():
                    if p.is_dir() and p.stat().st_mtime < cutoff.timestamp():
                        shutil.rmtree(p, ignore_errors=True)
        except Exception:
            pass

        await asyncio.sleep(300)


async def main() -> None:
    # настраиваем git identity для коммитов воркера
    settings = get_settings()
    # bind-mount (dev) принадлежит хостовому uid → git считает repo «dubious»;
    # разрешаем его явно (в проде с named-volume это no-op).
    subprocess.run(
        ["git", "config", "--global", "--add", "safe.directory", settings.repo_path],
        check=False, capture_output=True,
    )
    try:
        subprocess.run(
            ["git", "-C", settings.repo_path, "config", "user.name", settings.git_user_name],
            check=True, capture_output=True,
        )
        subprocess.run(
            ["git", "-C", settings.repo_path, "config", "user.email", settings.git_user_email],
            check=True, capture_output=True,
        )
    except Exception:
        log.warning("не удалось настроить git config (не критично)")

    log.info("worker (dev) стартовал, repo=%s", settings.repo_path)
    stop = asyncio.Event()
    loop = asyncio.get_event_loop()
    for s in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(s, stop.set)
        except NotImplementedError:
            signal.signal(s, lambda *_: stop.set())

    await asyncio.gather(worker_loop(stop), janitor_loop(stop))
    log.info("worker остановлен")


if __name__ == "__main__":
    asyncio.run(main())