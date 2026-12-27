"""Pydantic request and response schemas for the FastAPI gateway."""

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class SourceDetail(BaseModel):
    source: str
    page: Optional[int] = None
    snippet: str
    score: float


class HealthResponse(BaseModel):
    status: str
    chat_model: str
    embed_model: str
    indexed_chunks: int


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, description="User question for the RAG pipeline.")
    k: Optional[int] = Field(default=None, ge=1, le=20, description="Number of chunks to retrieve.")


class ChatResponse(BaseModel):
    answer: str
    sources: List[str]
    model: str
    source_details: Optional[List[SourceDetail]] = None
    timings: Optional[Dict[str, Any]] = None


class UrlIngestRequest(BaseModel):
    urls: List[str] = Field(..., min_length=1, description="Website URLs to fetch and index.")


class IngestItemResult(BaseModel):
    source: str
    chunks_added: int
    pages: int


class IngestResponse(BaseModel):
    status: str
    items: List[IngestItemResult]


class HistoryMessage(BaseModel):
    role: str
    content: str


class HistoryResponse(BaseModel):
    messages: List[HistoryMessage]


class SourcesResponse(BaseModel):
    sources: List[str]
    total_chunks: int


class ResetResponse(BaseModel):
    reset: bool


class CreateCaseRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    category: str = "general"
    incident_date: Optional[str] = None
    location: Optional[str] = None
    language: str = "en"


class CaseMessageRequest(BaseModel):
    message: str = Field(..., min_length=1)


class LegalSearchRequest(BaseModel):
    query: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=20)
    act: Optional[str] = None
    incident_date: Optional[str] = None


class TimelineEventRequest(BaseModel):
    timestamp_original: str = Field(..., min_length=1)
    source_type: str = Field(..., min_length=1)
    source_ref: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)


class MarkUnavailableRequest(BaseModel):
    item_label: str = Field(..., min_length=1, max_length=200)
    reason: str = Field(default="Marked unavailable by user.", max_length=500)

