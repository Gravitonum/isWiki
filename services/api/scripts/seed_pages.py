#!/usr/bin/env python3
"""seed_pages.py — разовое наполнение таблицы `pages` из существующего `docs/`.

Запуск (один раз после первого `docker compose up` или локально против прод-БД):

    # в контейнере api
    docker compose exec api python -m scripts.seed_pages

    # или локально
    REPO_PATH=/path/to/isWiki DATABASE_URL=postgresql+asyncpg://... \
        python -m scripts.seed_pages

Скрипт:
  1. сканирует `docs/**.md` в репозитории;
  2. для каждого файла создаёт (или обновляет) запись в `pages`
     с slug, path, title, nav_path (парсится из mkdocs.yml), content_hash;
  3. идемпотентен — повторный запуск не создаёт дубликатов.

Ничего из `docs/` не трогает и не переписывает — только читает.
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

# добавляем корень проекта в sys.path, чтобы import'ы из app/ работали
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from sqlalchemy import select

from app.config import get_settings
from app.db import SessionFactory
from app.models import Page


def _read_mkdocs_nav(mkdocs_yml: Path) -> dict[str, str]:
    """Парсит mkdocs.yml и возвращает {docs-relative-path: nav_path}.

    Грубый парсер (без deps на yaml): достаточно для MVP. Если в nav есть
    якоря/ссылки — просто игнорируются.
    """
    try:
        import yaml  # type: ignore
        with mkdocs_yml.open("r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except Exception:
        # fallback: пробуем без yaml
        return _parse_nav_fallback(mkdocs_yml)

    mapping: dict[str, str] = {}

    def walk(items, prefix=""):
        if not items:
            return
        for item in items:
            if isinstance(item, dict):
                for key, val in item.items():
                    if isinstance(val, str) and val.endswith(".md"):
                        # val уже относительный к docs_dir (обычно)
                        path = val if val.startswith("docs/") else f"docs/{val}"
                        mapping[path] = f"{prefix}{key}".strip()
                    elif isinstance(val, list):
                        walk(val, prefix=f"{prefix}{key} / ")
            elif isinstance(item, str) and item.endswith(".md"):
                path = item if item.startswith("docs/") else f"docs/{item}"
                mapping[path] = prefix.strip()

    walk(data.get("nav"))
    return mapping


def _parse_nav_fallback(mkdocs_yml: Path) -> dict[str, str]:
    """Минимальный парсер nav, если PyYAML недоступен."""
    text = mkdocs_yml.read_text(encoding="utf-8")
    mapping: dict[str, str] = {}
    in_nav = False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("nav:"):
            in_nav = True
            continue
        if not in_nav:
            continue
        if s and not line.startswith(" "):
            # новый top-level ключ — nav закончился
            break
        m = re.search(r"([A-Za-zА-Яа-яёЁ0-9 _/–—-]+):\s*([^\s#]+\.md)", s)
        if m:
            title, path = m.group(1).strip(), m.group(2)
            p = path if path.startswith("docs/") else f"docs/{path}"
            mapping[p] = title
    return mapping


def _head_commit(repo: Path) -> str | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=True,
        )
        return out.stdout.strip() or None
    except Exception:
        return None


def _slug_from_path(repo: Path, md: Path) -> str:
    """docs/энергия/водяное-колесо.md → 'энергия/водяное-колесо'."""
    docs_root = repo / "docs"
    rel = md.relative_to(docs_root)
    return rel.with_suffix("").as_posix()


def _title_from_path(repo: Path, md: Path) -> str:
    """Грубый title: имя файла без расширения, дефисы → пробелы."""
    return md.stem.replace("-", " ").replace("_", " ").strip().capitalize()


async def seed_pages(repo: Path | None = None,
                     dry_run: bool = False) -> int:
    settings = get_settings()
    repo = repo or Path(settings.repo_path)
    docs = repo / "docs"
    mkdocs_yml = repo / "mkdocs.yml"

    if not docs.exists():
        raise SystemExit(f"docs/ не найден: {docs}")
    if not mkdocs_yml.exists():
        print(f"предупреждение: {mkdocs_yml} не найден, nav_path будет пустым",
              file=sys.stderr)

    nav_map = _read_mkdocs_nav(mkdocs_yml) if mkdocs_yml.exists() else {}
    head = _head_commit(repo)

    created, updated, skipped = 0, 0, 0

    async with SessionFactory() as session:
        # существующие пути, чтобы не дублировать
        existing_stmt = select(Page)
        existing_pages = list((await session.execute(existing_stmt)).scalars())
        existing_by_path = {p.path: p for p in existing_pages}

        md_files = sorted(docs.rglob("*.md"))
        print(f"найдено {len(md_files)} .md файлов в {docs}")

        for md in md_files:
            rel = md.relative_to(repo).as_posix()  # "docs/..."
            content_hash = hashlib.sha256(md.read_bytes()).hexdigest()
            slug = _slug_from_path(repo, md)
            title = _title_from_path(repo, md)
            nav_path = nav_map.get(rel)

            if rel in existing_by_path:
                page = existing_by_path[rel]
                changed = False
                if page.content_hash != content_hash:
                    page.content_hash = content_hash
                    changed = True
                if page.title != title and page.title:
                    # не перетираем ручной title, если уже задан
                    pass
                elif not page.title:
                    page.title = title
                    changed = True
                if nav_path and not page.nav_path:
                    page.nav_path = nav_path
                    changed = True
                if changed and not dry_run:
                    updated += 1
                elif changed and dry_run:
                    print(f"~ {rel}  (обновлён)")
                    updated += 1
                else:
                    skipped += 1
                continue

            # новая запись
            page = Page(
                slug=slug,
                path=rel,
                title=title,
                nav_path=nav_path,
                last_commit=head,
                last_edited_by=None,
                last_edited_at=None,
                content_hash=content_hash,
            )
            if not dry_run:
                session.add(page)
            print(f"+ {rel}  →  slug={slug!r}  nav={nav_path!r}")
            created += 1

        if not dry_run:
            await session.commit()
            print(f"\nготово: создано {created}, обновлено {updated}, "
                  f"без изменений {skipped}")
        else:
            print(f"\n(dry-run) создано бы {created}, обновлено бы {updated}, "
                  f"без изменений {skipped}")

    return created + updated


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=None,
                        help="путь к репозиторию (по умолчанию $REPO_PATH)")
    parser.add_argument("--dry-run", action="store_true",
                        help="ничего не писать в БД")
    args = parser.parse_args()

    import asyncio
    n = asyncio.run(seed_pages(repo=args.repo, dry_run=args.dry_run))
    print(f"\nзатронуто записей: {n}")