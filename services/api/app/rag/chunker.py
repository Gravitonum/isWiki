"""services/api/app/rag/chunker.py — семантический чанкинг Markdown-статей wiki."""
from __future__ import annotations

import re
from dataclasses import dataclass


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
    """Очищает Markdown от сырого HTML (бейджи разворачивает в текст), нормализует пробелы."""
    # бейджи преобразуем в читаемый текст: [Категория]
    cleaned = _BADGE_RE.sub(r"[\1]", text)
    # остальные html теги убираем
    cleaned = _HTML_TAG_RE.sub("", cleaned)
    # сжимаем повторяющиеся пустые строки
    cleaned = _MULTIPLE_NEWLINES_RE.sub("\n\n", cleaned)
    return cleaned.strip()


def estimate_tokens(text: str) -> int:
    """Грубая оценка количества токенов (слова + пунктуация).

    Для смешанного русского/английского текста в среднем 1 токен ~ 3-4 символа.
    """
    if not text:
        return 0
    words = len(text.split())
    chars = len(text)
    # среднее между подсчетом по словам и по символам
    return max(1, int(max(words * 1.3, chars / 3.5)))


def split_large_text(text: str, max_tokens: int = 500, overlap_tokens: int = 50) -> list[str]:
    """Разбивает длинный текст по параграфам или строкам с перекрытием."""
    tokens = estimate_tokens(text)
    if tokens <= max_tokens:
        return [text.strip()]

    paragraphs = text.split("\n\n")
    chunks: list[str] = []
    current_parts: list[str] = []
    current_tokens = 0

    for p in paragraphs:
        p_clean = p.strip()
        if not p_clean:
            continue
        p_tokens = estimate_tokens(p_clean)

        if current_tokens + p_tokens > max_tokens and current_parts:
            chunk_body = "\n\n".join(current_parts).strip()
            chunks.append(chunk_body)
            # перекрытие: берем последний абзац, если он не гигантский
            if current_parts and estimate_tokens(current_parts[-1]) <= overlap_tokens * 2:
                current_parts = [current_parts[-1], p_clean]
                current_tokens = estimate_tokens("\n\n".join(current_parts))
            else:
                current_parts = [p_clean]
                current_tokens = p_tokens
        else:
            current_parts.append(p_clean)
            current_tokens += p_tokens

    if current_parts:
        chunks.append("\n\n".join(current_parts).strip())

    return chunks if chunks else [text.strip()]


def chunk_markdown(
    markdown_text: str,
    page_title: str,
    max_chunk_tokens: int = 500,
    overlap_tokens: int = 60,
) -> list[Chunk]:
    """Разбивает Markdown-документ на смысловые чанки с контекстной шапкой."""
    cleaned = clean_markdown_text(markdown_text)
    lines = cleaned.splitlines()

    # Секции: список кортежей (heading_path, section_name, [lines])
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

        # если секция большая, делим на подфрагменты
        sub_texts = split_large_text(
            section_text,
            max_tokens=max_chunk_tokens,
            overlap_tokens=overlap_tokens,
        )

        for sub_text in sub_texts:
            # формируем контекстную шапку
            contextualized = f"[{heading_path}]\n{sub_text}"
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
