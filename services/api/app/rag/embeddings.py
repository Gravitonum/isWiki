"""services/api/app/rag/embeddings.py — сервис получения векторных представлений (эмбеддингов)."""
from __future__ import annotations

import hashlib
import logging
import math
from typing import Sequence

import httpx

log = logging.getLogger("iswiki.rag.embeddings")


def _pseudo_embedding(text: str, dim: int = 1536) -> list[float]:
    """Детерминированный fallback псевдо-эмбеддинг для offline/тестового режима без API ключа.

    Преобразует n-граммы текста в L2-нормализованный вектор заданной размерности.
    """
    vec = [0.0] * dim
    words = text.lower().split()
    if not words:
        words = ["empty"]

    for w in words:
        h = int(hashlib.md5(w.encode("utf-8")).hexdigest(), 16)
        idx = h % dim
        vec[idx] += 1.0

    # L2-нормализация
    norm = math.sqrt(sum(x * x for x in vec))
    if norm > 0:
        vec = [x / norm for x in vec]
    return vec


class EmbeddingClient:
    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str = "text-embedding-3-small",
        dimensions: int = 1536,
        timeout: float = 30.0,
    ):
        self.base_url = (base_url or "https://api.openai.com/v1").rstrip("/")
        self.api_key = api_key or ""
        self.model = model
        self.dimensions = dimensions
        self.timeout = timeout
        self._last_fallback = True

    @property
    def semantic_available(self) -> bool:
        """True, если эмбеддинги семантичны (задан ключ или локальный сервер).

        Иначе используется fallback-псевдоэмбеддинг (хеш слов), который не даёт
        осмысленного векторного поиска — такую ветку ретривер отключает.
        """
        is_local = "localhost" in self.base_url or "127.0.0.1" in self.base_url or "ollama" in self.base_url
        return bool(self.api_key) or is_local

    @property
    def last_was_fallback(self) -> bool:
        """True, если последний вызов get_embeddings вернул псевдо-эмбеддинги
        (ключ есть, но API недоступен/не поддерживает embeddings)."""
        return self._last_fallback

    async def get_embeddings(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []

        # если ключ не задан и не локальный сервер (например localhost / ollama)
        is_local = "localhost" in self.base_url or "127.0.0.1" in self.base_url or "ollama" in self.base_url
        if not self.api_key and not is_local:
            log.warning("LLM/Embedding API key не задан. Используется fallback pseudo-embedding.")
            self._last_fallback = True
            return [_pseudo_embedding(t, self.dimensions) for t in texts]

        url = f"{self.base_url}/embeddings"
        headers = {
            "Content-Type": "application/json",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        results: list[list[float]] = []
        batch_size = 64
        self._last_fallback = False

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for i in range(0, len(texts), batch_size):
                batch = list(texts[i : i + batch_size])
                payload = {
                    "model": self.model,
                    "input": batch,
                }
                # для text-embedding-3 можно передавать dimensions
                if "text-embedding-3" in self.model:
                    payload["dimensions"] = self.dimensions

                try:
                    resp = await client.post(url, json=payload, headers=headers)
                    if resp.status_code != 200:
                        log.error(
                            "Ошибка получения эмбеддингов [%s]: %s",
                            resp.status_code,
                            resp.text[:300],
                        )
                        # fallback
                        self._last_fallback = True
                        results.extend([_pseudo_embedding(t, self.dimensions) for t in batch])
                        continue

                    data = resp.json()
                    # сортируем по index на всякий случай
                    embeddings_data = sorted(data.get("data", []), key=lambda x: x.get("index", 0))
                    for item in embeddings_data:
                        emb = item["embedding"]
                        # дополняем или усекаем до self.dimensions при расхождении
                        if len(emb) < self.dimensions:
                            emb = emb + [0.0] * (self.dimensions - len(emb))
                        elif len(emb) > self.dimensions:
                            emb = emb[: self.dimensions]
                        results.append(emb)

                except Exception as exc:
                    log.exception("Исключение при запросе к Embedding API: %s", exc)
                    self._last_fallback = True
                    results.extend([_pseudo_embedding(t, self.dimensions) for t in batch])

        return results

    async def get_embedding(self, text: str) -> list[float]:
        res = await self.get_embeddings([text])
        return res[0]
