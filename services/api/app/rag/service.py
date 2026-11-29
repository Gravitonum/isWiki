"""services/api/app/rag/service.py — сервис координации RAG (индексация, поиск, ответ)."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import AsyncIterator

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import Settings, get_settings
from ..models import Page, PageChunk
from .chunker import chunk_markdown
from .embeddings import EmbeddingClient
from .llm_client import LlmClient
from .retriever import RetrievedChunk, hybrid_retrieve

log = logging.getLogger("iswiki.rag.service")


class RagService:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()

        emb_base = self.settings.embedding_base_url or self.settings.llm_base_url
        emb_key = self.settings.embedding_api_key or self.settings.llm_api_key
        self.embedding_client = EmbeddingClient(
            base_url=emb_base,
            api_key=emb_key,
            model=self.settings.embedding_model,
            dimensions=self.settings.embedding_dimensions,
        )

        self.llm_client = LlmClient(
            base_url=self.settings.llm_base_url,
            api_key=self.settings.llm_api_key,
            model=self.settings.llm_model,
        )

    async def get_relevant_chunks(
        self,
        session: AsyncSession,
        query: str,
        top_k: int | None = None,
    ) -> list[RetrievedChunk]:
        k = top_k or self.settings.rag_top_k
        # Векторная ветка имеет смысл только при семантичных эмбеддингах;
        # иначе (offline, без ключа) опираемся на полнотекстовый поиск.
        use_dense = self.embedding_client.semantic_available
        if use_dense:
            query_vector = await self.embedding_client.get_embedding(query)
            # ключ есть, но embeddings- API недоступен → псевдо-векторы, dense отключаем
            if self.embedding_client.last_was_fallback:
                use_dense = False
        else:
            query_vector = [0.0] * self.settings.embedding_dimensions
        chunks = await hybrid_retrieve(
            session, query, query_vector, top_k=k, use_dense=use_dense
        )
        return chunks

    async def stream_answer(
        self,
        session: AsyncSession,
        query: str,
        history: list[dict] | None = None,
        top_k: int | None = None,
    ) -> tuple[list[RetrievedChunk], AsyncIterator[str]]:
        """Возвращает список найденных источников и асинхронный генератор потока ответа."""
        chunks = await self.get_relevant_chunks(session, query, top_k=top_k)

        messages = list(history or [])
        messages.append({"role": "user", "content": query})

        stream = self.llm_client.stream_chat(messages, chunks)
        return chunks, stream

    async def index_page(
        self,
        session: AsyncSession,
        page_id: int,
        markdown_text: str,
        page_title: str,
    ) -> int:
        """Нарезает Markdown страницы на чанки, вычисляет эмбеддинги и сохраняет в БД."""
        chunks = chunk_markdown(markdown_text, page_title)
        if not chunks:
            log.warning("Для страницы %s (id=%s) не сформировано чанков", page_title, page_id)
            return 0

        # Вычисляем эмбеддинги батчем
        contents = [c.content for c in chunks]
        embeddings = await self.embedding_client.get_embeddings(contents)

        # Удаляем старые чанки этой страницы
        await session.execute(delete(PageChunk).where(PageChunk.page_id == page_id))

        # Вставляем новые чанки
        for c, emb in zip(chunks, embeddings):
            chunk_row = PageChunk(
                page_id=page_id,
                chunk_index=c.chunk_index,
                heading_path=c.heading_path,
                section_name=c.section_name,
                content=c.content,
                token_count=c.token_count,
                embedding=emb,
            )
            session.add(chunk_row)

        await session.commit()
        log.info(
            "Проиндексирована страница id=%s (%s): создано %s чанков",
            page_id,
            page_title,
            len(chunks),
        )
        return len(chunks)

    async def reindex_all_pages(
        self,
        session: AsyncSession,
        repo_path: Path,
    ) -> dict[str, int]:
        """Полная переиндексация всех страниц из docs/."""
        # Черновики не индексируем — их чанки не должны попадать в выдачу.
        stmt = select(Page).where(Page.is_draft == False)  # noqa: E712
        pages = list((await session.execute(stmt)).scalars().all())

        stats = {"total_pages": len(pages), "indexed_pages": 0, "total_chunks": 0}

        for page in pages:
            file_path = repo_path / page.path
            if not file_path.exists():
                log.warning("Файл не найден: %s (пропуск)", file_path)
                continue

            try:
                md_text = file_path.read_text(encoding="utf-8")
                count = await self.index_page(session, page.id, md_text, page.title)
                stats["indexed_pages"] += 1
                stats["total_chunks"] += count
            except Exception as exc:
                log.exception("Ошибка индексации файла %s: %s", file_path, exc)

        return stats
