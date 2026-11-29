"""services/api/app/rag/retriever.py — гибридный поиск по базе знаний (pgvector + FTS + RRF)."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Sequence

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

log = logging.getLogger("iswiki.rag.retriever")

# Стоп-слова (частотные служебные слова), не несущие смысла для поиска.
# Оставшиеся значимые слова объединяются в OR-запрос (см. build_fts_query).
_STOPWORDS = frozenset(
    """
    если я в во не что он на с со как а то все она так его но да ты к у же
    вы за бы по только ее мне было вот от меня еще нет о из ему теперь когда
    даже ну вдруг ли уже или ни быть был него до вас опять уж вам ведь там
    потом себя ничего ей может они тут где есть надо ней для мы тебя их чем
    была сам чтоб без будто чего раз тоже себе под будет ж тогда кто этот того
    потому этого какой совсем ним здесь этом один почти мой тем чтобы нее сейчас
    были куда зачем всех никогда можно при наконец два об другой хоть после над
    больше тот через эти нас про всего них какая много разве три эту моя впрочем
    хорошо свою этой перед иногда лучше чуть том нельзя такой им более всегда
    конечно всю между веке века век году получить сделать делать нужно надо также
    """.split()
)

_WORD_RE = re.compile(r"[а-яё]+", re.IGNORECASE)


def build_query_terms(query: str, limit: int = 16) -> list[str]:
    """Возвращает значимые слова запроса (длиной ≥ 3, не стоп-слова), без повторов.

    Число терминов ограничено `limit` — защита от DoS (слишком длинный запрос
    не должен порождать сотни условий в SQL).
    """
    tokens = []
    for w in _WORD_RE.findall(query.lower()):
        if len(w) >= 3 and w not in _STOPWORDS:
            tokens.append(w)
    seen = set()
    uniq = [t for t in tokens if not (t in seen or seen.add(t))]
    return uniq[:limit]


def build_fts_query(query: str) -> str:
    """OR-запрос tsquery из значимых слов.

    `plainto_tsquery` объединяет слова через AND, поэтому длинный запрос
    («Если я в 14 веке, как мне получить алкоголь …») не находит ничего.
    Объединяем значимые слова через OR.
    """
    return " | ".join(build_query_terms(query))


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
    use_dense: bool = True,
) -> list[RetrievedChunk]:
    """Выполняет гибридный поиск (векторный + полнотекстовый) со слиянием через Reciprocal Rank Fusion (RRF).

    `use_dense=False` отключает векторную ветку (её эмбеддинги несемантичны,
    если API-ключ не задан) — остаётся полнотекстовый поиск по значимым словам.
    """
    # 1. Dense (vector cosine similarity)
    # 2. Sparse (IDF-взвешенный полнотекстовый поиск по значимым словам)
    # Преобразуем вектор в строковый вид для pgvector: '[0.1, 0.2, ...]'
    vector_literal = "[" + ",".join(f"{x:.6f}" for x in query_vector) + "]"
    terms = build_query_terms(query)  # не более 16 терминов (см. build_query_terms)

    sql = text("""
        WITH terms AS (
            SELECT unnest(CAST(:terms AS text[])) AS term
        ),
        n_docs AS (
            SELECT count(*) AS n FROM page_chunks
        ),
        term_df AS (
            SELECT t.term, count(DISTINCT c.id)::float AS df
            FROM terms t
            JOIN page_chunks c
              ON to_tsvector('russian', c.content) @@ to_tsquery('russian', t.term)
            GROUP BY t.term
        ),
        sparse_scored AS (
            SELECT
                c.id AS chunk_id,
                c.page_id,
                sum(ln(1.0 + (SELECT n FROM n_docs) / term_df.df)) AS base
            FROM page_chunks c
            JOIN terms t
              ON to_tsvector('russian', c.content) @@ to_tsquery('russian', t.term)
            JOIN term_df ON term_df.term = t.term
            GROUP BY c.id, c.page_id
        ),
        title_bonus AS (
            SELECT c.id AS chunk_id, count(*)::float * 4.0 AS bonus
            FROM sparse_scored s
            JOIN page_chunks c ON c.id = s.chunk_id
            JOIN pages p ON p.id = c.page_id
            JOIN terms t
              ON to_tsvector('russian', p.title || ' ' || p.slug) @@ to_tsquery('russian', t.term)
            GROUP BY c.id
        ),
        scored AS (
            SELECT s.chunk_id, s.page_id, s.base + COALESCE(tb.bonus, 0.0) AS score
            FROM sparse_scored s
            LEFT JOIN title_bonus tb ON tb.chunk_id = s.chunk_id
        ),
        per_page AS (
            SELECT chunk_id, page_id, score,
                ROW_NUMBER() OVER (PARTITION BY page_id ORDER BY score DESC) AS rn
            FROM scored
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
                ROW_NUMBER() OVER (ORDER BY pp.score DESC) AS rank
            FROM per_page pp
            JOIN page_chunks c ON c.id = pp.chunk_id
            JOIN pages p ON p.id = c.page_id AND p.is_draft = false
            WHERE pp.rn <= 2
            ORDER BY pp.score DESC
            LIMIT 20
        ),
        dense_search AS (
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
            JOIN pages p ON p.id = c.page_id AND p.is_draft = false
            WHERE :use_dense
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
                "terms": terms,
                "use_dense": use_dense,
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
