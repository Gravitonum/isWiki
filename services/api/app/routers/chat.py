"""services/api/app/routers/chat.py — эндпоинты RAG чата."""
from __future__ import annotations

import json
import logging
from typing import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import get_session
from ..deps import CurrentUser, get_current_user, limiter
from ..models import PageChunk
from ..rag import RagService
from ..schemas.chat import ChatHealthResponse, ChatRequest, ChatResponse, ContextSource

log = logging.getLogger("iswiki.chat")

router = APIRouter(prefix="/chat", tags=["chat"])
settings = get_settings()
rag_service = RagService(settings)


@router.post("/completions")
@limiter.limit(f"{settings.rag_rate_limit_per_minute}/minute")
async def chat_completions(
    request: Request,
    body: ChatRequest,
    user: CurrentUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Потоковый эндпоинт генерации ответов ИИ-советника с цитированием базы знаний.

    Требует аутентификации: анонимный доступ к платной LLM — это вектор
    финансового/ресурсного abuse (см. threat model TM-006).
    """
    if not settings.rag_enabled:
        raise HTTPException(status_code=503, detail="RAG подсистема отключена администратором")

    # Получаем последний запрос пользователя
    user_messages = [m for m in body.messages if m.role == "user"]
    if not user_messages:
        raise HTTPException(status_code=400, detail="Отсутствует сообщение от пользователя")
    last_query = user_messages[-1].content

    # Формируем историю для контекста диалога
    history = [m.model_dump() for m in body.messages[:-1]]

    chunks, stream = await rag_service.stream_answer(
        session=session,
        query=last_query,
        history=history,
        top_k=body.top_k,
    )

    sources = [
        ContextSource(
            slug=c.page_slug,
            title=c.page_title,
            heading=c.heading_path,
            section=c.section_name,
            score=round(c.score, 4),
        )
        for c in chunks
    ]

    if not body.stream:
        # Непотоковый режим
        answer_parts = []
        async for delta in stream:
            answer_parts.append(delta)
        return ChatResponse(
            answer="".join(answer_parts),
            sources=sources,
        )

    # Потоковый режим через Server-Sent Events (SSE)
    async def event_generator() -> AsyncIterator[str]:
        # 1. Отправляем источники
        sources_payload = [s.model_dump() for s in sources]
        yield f"event: context\ndata: {json.dumps(sources_payload, ensure_ascii=False)}\n\n"

        # 2. Отправляем дельты текста
        async for delta in stream:
            yield f"event: delta\ndata: {json.dumps({'delta': delta}, ensure_ascii=False)}\n\n"

        # 3. Сигнал завершения
        yield "event: done\ndata: [DONE]\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/health", response_model=ChatHealthResponse)
async def chat_health(session: AsyncSession = Depends(get_session)):
    """Проверка доступности RAG и количества проиндексированных фрагментов."""
    total_chunks = (
        await session.scalar(select(func.count(PageChunk.id)))
    ) or 0

    return ChatHealthResponse(
        rag_enabled=settings.rag_enabled,
        total_chunks=total_chunks,
        llm_model=settings.llm_model,
        embedding_model=settings.embedding_model,
        llm_provider=settings.llm_provider,
    )
