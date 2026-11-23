"""services/worker/app/rag_indexer.py — инкрементальная переиндексация страниц воркером при мердже."""
from __future__ import annotations

import hashlib
import logging
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import httpx
from sqlalchemy import delete, select, text

from .config import get_settings

log = logging.getLogger("worker.rag")


@dataclass
class Chunk:
    chunk_index: int
    heading_path: str
    section_name: str | None
    content: str
    token_count: int


_BADGE_RE = re.compile(r'<span class="badge[^"]*">([^<]+)</span>', re.IGNORECASE)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_MULTIPLE_NEWLINES_RE = re.compile(r"\n{3,}")


def clean_markdown_text(text: str) -> str:
    cleaned = _BADGE_RE.sub(r"[\1]", text)
    cleaned = _HTML_TAG_RE.sub("", cleaned)
    cleaned = _MULTIPLE_NEWLINES_RE.sub("\n\n", cleaned)
    return cleaned.strip()


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    words = len(text.split())
    chars = len(text)
    return max(1, int(max(words * 1.3, chars / 3.5)))


def chunk_markdown(
    markdown_text: str,
    page_title: str,
    max_chunk_tokens: int = 500,
) -> list[Chunk]:
    cleaned = clean_markdown_text(markdown_text)
    lines = cleaned.splitlines()

    sections: list[tuple[str, str | None, list[str]]] = []
    current_h1 = page_title
    current_h2: str | None = None
    current_h3: str | None = None
    current_lines: list[str] = []

    def save_current_section():
        nonlocal current_lines
        content = "\n".join(current_lines).strip()
        if content:
            path_parts = [current_h1]
            if current_h2:
                path_parts.append(current_h2)
            if current_h3:
                path_parts.append(current_h3)
            heading_path = " > ".join(path_parts)
            section_name = current_h3 or current_h2 or current_h1
            sections.append((heading_path, section_name, [content]))
        current_lines = []

    for line in lines:
        h1_match = re.match(r"^#\s+(.+)$", line)
        h2_match = re.match(r"^##\s+(.+)$", line)
        h3_match = re.match(r"^###\s+(.+)$", line)

        if h1_match:
            save_current_section()
            current_h1 = h1_match.group(1).strip()
            current_h2 = None
            current_h3 = None
        elif h2_match:
            save_current_section()
            current_h2 = h2_match.group(1).strip()
            current_h3 = None
        elif h3_match:
            save_current_section()
            current_h3 = h3_match.group(1).strip()
        else:
            current_lines.append(line)

    save_current_section()

    result_chunks: list[Chunk] = []
    chunk_index = 0

    for heading_path, section_name, section_lines in sections:
        section_text = "\n".join(section_lines).strip()
        if not section_text:
            continue

        contextualized = f"[{heading_path}]\n{section_text}"
        tokens = estimate_tokens(contextualized)
        result_chunks.append(
            Chunk(
                chunk_index=chunk_index,
                heading_path=heading_path,
                section_name=section_name,
                content=contextualized,
                token_count=tokens,
            )
        )
        chunk_index += 1

    return result_chunks


def _pseudo_embedding(text: str, dim: int = 1536) -> list[float]:
    vec = [0.0] * dim
    words = text.lower().split()
    if not words:
        words = ["empty"]
    for w in words:
        h = int(hashlib.md5(w.encode("utf-8")).hexdigest(), 16)
        vec[h % dim] += 1.0
    norm = math.sqrt(sum(x * x for x in vec))
    if norm > 0:
        vec = [x / norm for x in vec]
    return vec


async def get_embeddings(texts: Sequence[str]) -> list[list[float]]:
    settings = get_settings()
    base_url = (settings.embedding_base_url or settings.llm_base_url).rstrip("/")
    api_key = settings.embedding_api_key or settings.llm_api_key
    dim = settings.embedding_dimensions
    model = settings.embedding_model

    is_local = "localhost" in base_url or "127.0.0.1" in base_url or "ollama" in base_url
    if not api_key and not is_local:
        return [_pseudo_embedding(t, dim) for t in texts]

    url = f"{base_url}/embeddings"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    results: list[list[float]] = []
    async with httpx.AsyncClient(timeout=30.0) as client:
        try:
            resp = await client.post(
                url,
                json={"model": model, "input": list(texts)},
                headers=headers,
            )
            if resp.status_code == 200:
                data = resp.json().get("data", [])
                for item in sorted(data, key=lambda x: x.get("index", 0)):
                    emb = item["embedding"]
                    if len(emb) < dim:
                        emb = emb + [0.0] * (dim - len(emb))
                    elif len(emb) > dim:
                        emb = emb[:dim]
                    results.append(emb)
            else:
                log.warning("Embedding API вернул %s, fallback на псевдо-вектор", resp.status_code)
                results.extend([_pseudo_embedding(t, dim) for t in texts])
        except Exception as exc:
            log.warning("Ошибка при получении эмбеддингов: %s, fallback", exc)
            results.extend([_pseudo_embedding(t, dim) for t in texts])

    return results


async def reindex_page_chunks(session, page_path: str, repo_path: Path) -> int:
    """Переиндексирует страницу по ее пути `docs/...`."""
    settings = get_settings()
    if not settings.rag_enabled:
        return 0

    file_full = repo_path / page_path
    if not file_full.exists():
        log.warning("Файл для переиндексации не найден: %s", file_full)
        return 0

    page_row = (await session.execute(
        text("SELECT id, title FROM pages WHERE path = :path"),
        {"path": page_path},
    )).mappings().first()

    if not page_row:
        log.warning("Запись page не найдена в БД для пути %s", page_path)
        return 0

    page_id = page_row["id"]
    title = page_row["title"]
    md_text = file_full.read_text(encoding="utf-8")

    chunks = chunk_markdown(md_text, title)
    if not chunks:
        return 0

    embeddings = await get_embeddings([c.content for c in chunks])

    # удаляем старые чанки
    await session.execute(
        text("DELETE FROM page_chunks WHERE page_id = :pid"),
        {"pid": page_id},
    )

    # вставляем новые чанки
    for c, emb in zip(chunks, embeddings):
        vec_literal = "[" + ",".join(f"{x:.6f}" for x in emb) + "]"
        await session.execute(
            text("""
                INSERT INTO page_chunks (
                    page_id, chunk_index, heading_path, section_name,
                    content, token_count, embedding, created_at, updated_at
                ) VALUES (
                    :page_id, :chunk_index, :heading_path, :section_name,
                    :content, :token_count, CAST(:embedding AS vector), now(), now()
                )
            """),
            {
                "page_id": page_id,
                "chunk_index": c.chunk_index,
                "heading_path": c.heading_path,
                "section_name": c.section_name,
                "content": c.content,
                "token_count": c.token_count,
                "embedding": vec_literal,
            },
        )

    log.info("RAG: переиндексирована страница %s (id=%s), создано %s чанков", page_path, page_id, len(chunks))
    return len(chunks)
