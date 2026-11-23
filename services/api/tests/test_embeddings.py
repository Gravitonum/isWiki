"""Тесты модуля эмбеддингов."""
import math
import pytest
from app.rag.embeddings import _pseudo_embedding, EmbeddingClient


def test_pseudo_embedding():
    text = "Проверка генерации псевдо-вектора"
    vec = _pseudo_embedding(text, dim=1536)
    assert len(vec) == 1536

    # Проверка L2-нормализации: сумма квадратов ~ 1.0
    norm_sq = sum(x * x for x in vec)
    assert math.isclose(norm_sq, 1.0, rel_tol=1e-4)

    # Детерминированность: одинаковый текст дает одинаковый вектор
    vec2 = _pseudo_embedding(text, dim=1536)
    assert vec == vec2


@pytest.mark.asyncio
async def test_embedding_client_fallback_without_key():
    client = EmbeddingClient(api_key="", model="text-embedding-3-small", dimensions=512)
    embeddings = await client.get_embeddings(["Первый текст", "Второй текст"])
    assert len(embeddings) == 2
    assert len(embeddings[0]) == 512
    assert len(embeddings[1]) == 512
