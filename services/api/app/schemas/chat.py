"""services/api/app/schemas/chat.py — схемы для RAG чата."""
from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


class ChatMessage(BaseModel):
    role: Literal["user", "assistant", "system"]
    content: str = Field(..., min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(..., min_length=1)
    stream: bool = True
    temperature: float = Field(0.2, ge=0.0, le=1.0)
    top_k: int = Field(5, ge=1, le=15)


class ContextSource(BaseModel):
    slug: str
    title: str
    heading: str
    section: str | None = None
    score: float


class ChatResponse(BaseModel):
    answer: str
    sources: list[ContextSource]


class ChatHealthResponse(BaseModel):
    rag_enabled: bool
    total_chunks: int
    llm_model: str
    embedding_model: str
    llm_provider: str
