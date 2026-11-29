"""Тесты построения FTS-запроса для RAG-ретривера."""
from app.rag.retriever import build_fts_query, build_query_terms


def test_build_fts_query_drops_stopwords_and_joins_with_or():
    q = "Если я в 14 веке, как мне получить алкоголь для консервации и обеззараживания ран"
    out = build_fts_query(q)
    terms = out.split(" | ")
    assert "алкоголь" in terms
    assert " | " in out  # это OR-запрос, а не AND (plainto_tsquery дал бы 0 совпадений)
    for stop in ("если", "как", "мне", "для", "и", "в", "я", "14"):
        assert stop not in terms


def test_build_fts_query_empty_for_stopwords_only():
    assert build_fts_query("в и я не") == ""


def test_build_fts_query_empty_input():
    assert build_fts_query("") == ""


def test_build_query_terms_capped():
    letters = "абвгдежзиклмнопрстфхцчшщыэюя"
    q = " ".join(f"слов{letters[i]}" for i in range(20))
    assert len(build_query_terms(q)) == 16  # ограничение против DoS
    assert len(build_query_terms(q, limit=5)) == 5
