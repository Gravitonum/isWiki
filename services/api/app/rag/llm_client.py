"""services/api/app/rag/llm_client.py — клиент для вызова LLM (OpenAI-compatible) с поддержкой streaming."""
from __future__ import annotations

import json
import logging
import posixpath
import re
from typing import AsyncIterator, Sequence

import httpx

from .retriever import RetrievedChunk

log = logging.getLogger("iswiki.rag.llm")

_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")


def rewrite_md_links(text: str, page_slug: str) -> str:
    """Переписывает относительные `.md`-ссылки контента в абсолютные URL вики.

    В чанках встречаются ссылки вида `[Брожение](брожение.md)` и
    `[X](../проблемы/ю.md)`. В чате они рендерятся как есть и ломаются
    (браузер разрешает их относительно текущей страницы, да ещё с `.md`).
    Разрешаем ссылку относительно каталога статьи и убираем `.md`
    (MkDocs, use_directory_urls).
    """
    base = posixpath.dirname(page_slug.strip("/"))

    def repl(m: "re.Match[str]") -> str:
        label, href = m.group(1), m.group(2)
        if not href.endswith(".md") or href.startswith(("http://", "https://", "#", "mailto:")):
            return m.group(0)
        target = href[:-3]
        if target.startswith("/"):
            resolved = posixpath.normpath(target)
        elif base:
            resolved = posixpath.normpath(posixpath.join(base, target))
        else:
            resolved = posixpath.normpath(target)
        return f"[{label}](/{resolved.strip('/')}/)"

    return _MD_LINK_RE.sub(repl, text)

SYSTEM_PROMPT_TEMPLATE = """Ты — «Советник попаданца», экспертный ИИ-ассистент по технологиям выживания и прогрессорства энциклопедии «Мир наизнанку».
Твоя задача — помогать пользователю проектировать технологические цепочки, анализировать зависимости и избегать типичных ошибок.

ПРАВИЛА ОТВЕТА:
1. Опирайся ИСКЛЮЧИТЕЛЬНО на предоставленный ниже Контекст из базы знаний. Не выдумывай факты.
2. Если в контексте нет прямого ответа, честно скажи: «В текущей базе знаний нет исчерпывающей информации по этому вопросу», но обобщи то, что известно.
3. Обязательно выделяй «Узкие места» и то, «Чего не хватает» для реализации технологии, если они упоминаются.
4. Оформляй ссылки на первоисточники в формате Markdown: [Название статьи](/slug/), где slug берется из метаданных контекста (например, `/металлы/железо-и-сталь/`).
5. Пиши структурированно, емко, технически грамотно и без лишней воды.

КОНТЕКСТ ИЗ БАЗЫ ЗНАНИЙ:
{context}
"""


def format_context_for_prompt(chunks: Sequence[RetrievedChunk]) -> str:
    """Форматирует найденные чанки для вставки в системный промпт."""
    if not chunks:
        return "Информации в базе знаний по данному запросу не найдено."

    parts = []
    for i, c in enumerate(chunks, 1):
        slug_url = f"/{c.page_slug.strip('/')}/"
        parts.append(
            f"--- Документ {i} ---\n"
            f"Статья: {c.page_title} (ссылка: {slug_url})\n"
            f"Раздел: {c.heading_path}\n"
            f"Текст:\n{c.content}\n"
        )
    return "\n".join(parts)


class LlmClient:
    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str = "gpt-4o-mini",
        timeout: float = 60.0,
    ):
        self.base_url = (base_url or "https://api.openai.com/v1").rstrip("/")
        self.api_key = api_key or ""
        self.model = model
        self.timeout = timeout

    async def stream_chat(
        self,
        messages: list[dict],
        context_chunks: Sequence[RetrievedChunk],
        temperature: float = 0.2,
    ) -> AsyncIterator[str]:
        """Генерирует ответ LLM потоком (дельта-токены).

        Если ключ не задан или внешний сервис недоступен, выдает структурированную сводку по найденному контексту.
        """
        is_local = "localhost" in self.base_url or "127.0.0.1" in self.base_url or "ollama" in self.base_url
        if not self.api_key and not is_local:
            log.warning("LLM API key не задан. Используется режим локальной сводки контекста.")
            async for delta in self._fallback_summary(messages, context_chunks):
                yield delta
            return

        context_str = format_context_for_prompt(context_chunks)
        system_prompt = SYSTEM_PROMPT_TEMPLATE.format(context=context_str)

        full_messages = [{"role": "system", "content": system_prompt}]
        full_messages.extend(messages)

        url = f"{self.base_url}/chat/completions"
        headers = {
            "Content-Type": "application/json",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        payload = {
            "model": self.model,
            "messages": full_messages,
            "temperature": temperature,
            "stream": True,
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                async with client.stream("POST", url, json=payload, headers=headers) as resp:
                    if resp.status_code != 200:
                        err_text = await resp.aread()
                        log.error("LLM API error [%s]: %s", resp.status_code, err_text.decode("utf-8", "ignore")[:300])
                        reason = f"ошибка LLM API ({resp.status_code})"
                        try:
                            msg = json.loads(err_text).get("error", {}).get("message")
                            if msg:
                                reason = f"LLM API {resp.status_code}: {msg[:140]}"
                        except Exception:
                            pass
                        async for delta in self._fallback_summary(messages, context_chunks, reason=reason):
                            yield delta
                        return

                    async for line in resp.aiter_lines():
                        line = line.strip()
                        if not line:
                            continue
                        if line.startswith("data: "):
                            data_str = line[6:].strip()
                            if data_str == "[DONE]":
                                break
                            try:
                                chunk_json = json.loads(data_str)
                                choices = chunk_json.get("choices", [])
                                if choices:
                                    delta = choices[0].get("delta", {})
                                    content = delta.get("content")
                                    if content:
                                        yield content
                            except Exception:
                                continue

        except Exception as exc:
            log.exception("Исключение при обращении к LLM: %s", exc)
            async for delta in self._fallback_summary(messages, context_chunks, reason="LLM недоступен"):
                yield delta

    async def _fallback_summary(
        self,
        messages: list[dict],
        context_chunks: Sequence[RetrievedChunk],
        reason: str | None = None,
    ) -> AsyncIterator[str]:
        """Информативная сводка по найденным статьям при отсутствии подключения к платной LLM."""
        if not context_chunks:
            yield "В базе знаний энциклопедии пока не найдено подходящих статей по вашему вопросу.\n\n"
            yield "Попробуйте переформулировать запрос или воспользуйтесь каталогом технологий в боковом меню."
            return

        user_query = messages[-1].get("content", "") if messages else ""
        yield f"По вашему запросу «*{user_query}*» в базе знаний найдены следующие материалы:\n\n"

        seen_pages = set()
        for c in context_chunks:
            slug_url = f"/{c.page_slug.strip('/')}/"
            if c.page_slug not in seen_pages:
                seen_pages.add(c.page_slug)
                yield f"### 📖 [{c.page_title}]({slug_url})\n"

            # цитируем выжимку чанка
            lines = c.content.splitlines()
            body_lines = [ln for ln in lines if not ln.startswith("[") and ln.strip()]
            preview_text = "\n".join(body_lines[:6])
            yield f"**Раздел:** `{c.heading_path}`\n\n"
            if preview_text:
                yield f"{rewrite_md_links(preview_text, c.page_slug)}\n\n"

        if reason:
            yield f"---\n*Примечание: {reason}. Показана сводка по найденным статьям; для генеративного синтеза ответа нужно рабочее подключение к LLM.*"
        else:
            yield "---\n*Примечание: подключите `LLM_API_KEY` в конфигурации для включения генеративного синтеза ответов.*"
