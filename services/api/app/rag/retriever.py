"""services/api/app/rag/retriever.py — гибридный поиск по базе знаний (pgvector + FTS + RRF)."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Sequence

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

log = logging.getLogger("iswiki.rag.retriever")


@dataclass
class RetrievedChunk:
    chunk_id: int
    page_id: int
    page_title: str
    page_slug: str
    heading_path: str
    section_name: str | None
    content: str
    score: float


async def hybrid_retrieve(
    session: AsyncSession,
    query: str,
    query_vector: Sequence[float],
    top_k: int = 5,
    dense_weight: float = 1.0,
    sparse_weight: float = 1.0,
) -> list[RetrievedChunk]:
    """Выполняет гибридный поиск (векторный + полнотекстовый) со слиянием через Reciprocal Rank Fusion (RRF)."""
    # 1. Dense (vector cosine similarity)
    # 2. Sparse (tsvector match)
    # Преобразуем вектор в строковый вид для pgvector: '[0.1, 0.2, ...]'
    vector_literal = "[" + ",".join(f"{x:.6f}" for x in query_vector) + "]"

    sql = text("""
        WITH dense_search AS (
            SELECT
                c.id AS chunk_id,
                c.page_id,
                p.title AS page_title,
                p.slug AS page_slug,
                c.heading_path,
                c.section_name,
                c.content,
                ROW_NUMBER() OVER (ORDER BY c.embedding <=> CAST(:vector_literal AS vector)) AS rank
            FROM page_chunks c
            JOIN pages p ON p.id = c.page_id
            LIMIT 20
        ),
        sparse_search AS (
            SELECT
                c.id AS chunk_id,
                c.page_id,
                p.title AS page_title,
                p.slug AS page_slug,
                c.heading_path,
                c.section_name,
                c.content,
                ROW_NUMBER() OVER (
                    ORDER BY ts_rank_cd(to_tsvector('russian', c.content), plainto_tsquery('russian', :query)) DESC
                ) AS rank
            FROM page_chunks c
            JOIN pages p ON p.id = c.page_id
            WHERE to_tsvector('russian', c.content) @@ plainto_tsquery('russian', :query)
            LIMIT 20
        ),
        combined AS (
            SELECT
                COALESCE(d.chunk_id, s.chunk_id) AS chunk_id,
                COALESCE(d.page_id, s.page_id) AS page_id,
                COALESCE(d.page_title, s.page_title) AS page_title,
                COALESCE(d.page_slug, s.page_slug) AS page_slug,
                COALESCE(d.heading_path, s.heading_path) AS heading_path,
                COALESCE(d.section_name, s.section_name) AS section_name,
                COALESCE(d.content, s.content) AS content,
                (
                    COALESCE(:dense_weight / (60.0 + d.rank), 0.0) +
                    COALESCE(:sparse_weight / (60.0 + s.rank), 0.0)
                ) AS rrf_score
            FROM dense_search d
            FULL OUTER JOIN sparse_search s ON d.chunk_id = s.chunk_id
        )
        SELECT
            chunk_id,
            page_id,
            page_title,
            page_slug,
            heading_path,
            section_name,
            content,
            rrf_score
        FROM combined
        ORDER BY rrf_score DESC
        LIMIT :top_k;
    """)

    try:
        res = await session.execute(
            sql,
            {
                "vector_literal": vector_literal,
                "query": query,
                "top_k": top_k,
                "dense_weight": dense_weight,
                "sparse_weight": sparse_weight,
            },
        )
        rows = res.mappings().all()

        return [
            RetrievedChunk(
                chunk_id=r["chunk_id"],
                page_id=r["page_id"],
                page_title=r["page_title"],
                page_slug=r["page_slug"],
                heading_path=r["heading_path"],
                section_name=r["section_name"],
                content=r["content"],
                score=float(r["rrf_score"]),
            )
            for r in rows
        ]

    except Exception as exc:
        log.exception("Ошибка при выполнении гибридного поиска: %s", exc)
        # fallback: чисто по pgvector или пустой список
        return []
