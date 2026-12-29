from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field

EMBEDDING_SIZE = 512


class Document(BaseModel):
    """Third-party text. Scanned for injected instructions and fenced off in the prompt."""

    name: str
    text: Annotated[str, Field(max_length=400_000)]


class GenerateRequest(BaseModel):
    trace_id: UUID
    purpose: Annotated[str, Field(pattern=r"^[a-z_]+$", max_length=60)]
    instructions: str
    documents: list[Document] = []
    data: Any = None
    output_schema: dict


class GenerateResponse(BaseModel):
    output: dict
    model: str
    flags: list[str]


class EmbedRequest(BaseModel):
    trace_id: UUID
    texts: Annotated[list[str], Field(min_length=1, max_length=500)]


class EmbedResponse(BaseModel):
    vectors: list[list[float]]


class ToolRequest(BaseModel):
    trace_id: UUID
    arguments: dict
    context: dict = {}


class ToolResponse(BaseModel):
    decision: Literal["allowed", "pending", "blocked"]
    reason: str
    approval_id: UUID | None = None


class Approval(BaseModel):
    id: UUID
    trace_id: UUID
    agent: str
    tool: str
    arguments: dict
    warning: str | None
    status: Literal["pending", "approved", "rejected"]
    decided_by: str | None
    decided_at: datetime | None
    created_at: datetime


class ApprovalDecision(BaseModel):
    approve: bool


class Event(BaseModel):
    id: UUID
    trace_id: UUID
    agent: str
    kind: str
    name: str
    decision: str
    reason: str | None
    model: str | None
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    latency_ms: int | None
    created_at: datetime


class AgentUsage(BaseModel):
    agent: str
    spent_today_usd: Decimal
    daily_budget_usd: Decimal
    model_calls_today: int
    blocked_today: int
