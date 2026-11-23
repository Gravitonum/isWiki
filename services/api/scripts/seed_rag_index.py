#!/usr/bin/env python3
"""seed_rag_index.py — первичное наполнение векторного индекса page_chunks из docs/.

Запуск:
    # в контейнере api
    docker compose exec api python -m scripts.seed_rag_index

    # или локально
    python -m scripts.seed_rag_index
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

# добавляем директорию сервиса в sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings
from app.db import SessionFactory
from app.rag import RagService


async def main() -> None:
    settings = get_settings()
    repo_path = Path(settings.repo_path)

    print(f"=== Запуск индексации базы знаний RAG (repo: {repo_path}) ===")
    rag_service = RagService(settings)

    async with SessionFactory() as session:
        stats = await rag_service.reindex_all_pages(session, repo_path)
        print("=== Индексация завершена успешно! ===")
        print(f"Всего страниц в базе: {stats['total_pages']}")
        print(f"Успешно обработано:    {stats['indexed_pages']}")
        print(f"Создано чанков:        {stats['total_chunks']}")


if __name__ == "__main__":
    asyncio.run(main())
