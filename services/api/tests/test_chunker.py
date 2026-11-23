"""Тесты модуля семантического чанкинга Markdown."""
from app.rag.chunker import clean_markdown_text, estimate_tokens, chunk_markdown, split_large_text


def test_clean_markdown_text():
    raw = '# Заголовок\n\n<span class="badge badge-ru">Металлургия</span> <span class="badge">Средневековье</span>\nТекст статьи.'
    cleaned = clean_markdown_text(raw)
    assert "[Металлургия]" in cleaned
    assert "[Средневековье]" in cleaned
    assert "<span" not in cleaned


def test_estimate_tokens():
    text = "Короткий текст для проверки подсчета токенов"
    tokens = estimate_tokens(text)
    assert tokens > 0
    assert tokens < len(text)


def test_split_large_text():
    paragraphs = [f"Параграф {i} с некоторым текстом для проверки деления на фрагменты." for i in range(20)]
    long_text = "\n\n".join(paragraphs)
    chunks = split_large_text(long_text, max_tokens=100, overlap_tokens=20)
    assert len(chunks) > 1
    for c in chunks:
        assert len(c.strip()) > 0


def test_chunk_markdown_hierarchy():
    sample_md = """# Железо и сталь

<span class="badge badge-ru">Металлургия</span>

## Задача
Получить пригодное для инструмента железо.

## Стартовая точка
Предполагаем, что есть медь и бронза.

## Пошагово
1. Добыть руду.
2. Обжиг руды.
3. Плавка в сыродутной печи.

## Чего не хватает
- Точной температуры
- Углерода как переменной
"""
    chunks = chunk_markdown(sample_md, page_title="Железо и сталь")
    assert len(chunks) >= 4

    headings = [c.heading_path for c in chunks]
    assert any("Железо и сталь > Задача" in h for h in headings)
    assert any("Железо и сталь > Чего не хватает" in h for h in headings)
    assert all(c.token_count > 0 for c in chunks)
    assert all(c.content.startswith("[Железо и сталь") for c in chunks)
