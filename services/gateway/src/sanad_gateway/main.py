"""The one door between agents and everything they use.

Agents call /internal (never exposed by the ingress) with their own key. People call /api/gateway
with their session to see what agents did and to decide what is waiting for approval.
"""

import hashlib
import hmac
import json
import logging
import time
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic_settings import BaseSettings
from sanad_common import auth
from sanad_common.db import tenant_session
from sanad_common.web import create_app
from sqlalchemy import text

from . import policy, providers, scan
from .schemas import (
    AgentUsage,
    Approval,
    ApprovalDecision,
    EmbedRequest,
    EmbedResponse,
    Event,
    GenerateRequest,
    GenerateResponse,
    ToolRequest,
    ToolResponse,
)


class Settings(BaseSettings):
    agent_keys: dict[str, str]  # agent name -> SHA-256 of its key
    model_provider: str = "anthropic"
    embedding_provider: str = "bedrock"


@lru_cache
def settings() -> Settings:
    return Settings()


log = logging.getLogger("gateway")
app = create_app("Sanad AI gateway")


@dataclass(frozen=True)
class Agent:
    name: str
    tenant_id: UUID
    policy: policy.AgentPolicy


def current_agent(
    x_agent: Annotated[str, Header()],
    x_agent_key: Annotated[str, Header()],
    x_tenant_id: Annotated[UUID, Header()],
) -> Agent:
    given = hashlib.sha256(x_agent_key.encode()).hexdigest()
    known = settings().agent_keys.get(x_agent, "")
    if not hmac.compare_digest(given, known) or x_agent not in policy.load():
        raise HTTPException(401, "Unknown agent or wrong key.")
    return Agent(x_agent, x_tenant_id, policy.load()[x_agent])


CurrentAgent = Annotated[Agent, Depends(current_agent)]


def record(s, agent: Agent, trace_id: UUID, kind: str, name: str, decision: str, **extra) -> None:
    row = {
        "tenant_id": agent.tenant_id,
        "trace_id": trace_id,
        "agent": agent.name,
        "kind": kind,
        "name": name,
        "decision": decision,
        **extra,
    }
    # Column names come from this module's own keyword arguments, never from a request.
    columns, values = ", ".join(row), ", ".join(f":{c}" for c in row)
    s.execute(text(f"INSERT INTO events ({columns}) VALUES ({values})"), row)  # noqa: S608


def spent_today(s, agent_name: str) -> Decimal:
    return s.execute(
        text(
            "SELECT coalesce(sum(cost_usd), 0) FROM events"
            " WHERE agent = :a AND cost_usd > 0 AND created_at >= date_trunc('day', now())"
        ),
        {"a": agent_name},
    ).scalar_one()


internal = APIRouter(prefix="/internal/v1")


@internal.post("/generate")
def generate(body: GenerateRequest, agent: CurrentAgent) -> GenerateResponse:
    flags = sorted({why for doc in body.documents for why in scan.scan(doc.text)})
    with tenant_session(agent.tenant_id) as s:
        if flags:
            record(
                s, agent, body.trace_id, "scan", body.purpose, "flagged",
                reason=f"A document {'; '.join(flags)}.",
            )  # fmt: skip
        budget = agent.policy.daily_budget_usd
        over_budget = spent_today(s, agent.name) >= budget
        if over_budget:
            reason = f"The daily budget of ${budget} is used up."
            record(s, agent, body.trace_id, "model_call", body.purpose, "blocked", reason=reason)
    if over_budget:
        raise HTTPException(429, reason)

    provider = providers.model_provider(settings().model_provider)
    for model in agent.policy.models:
        started = time.perf_counter()
        try:
            result = provider.generate(model, body)
        except providers.ProviderError as exc:
            log.warning("model failed", extra={"fields": {"model": model, "error": str(exc)}})
            with tenant_session(agent.tenant_id) as s:
                record(
                    s, agent, body.trace_id, "model_call", body.purpose, "failed",
                    reason=str(exc), model=model,
                )  # fmt: skip
            continue
        with tenant_session(agent.tenant_id) as s:
            record(
                s, agent, body.trace_id, "model_call", body.purpose, "allowed",
                model=result.model,
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
                cost_usd=providers.cost(result),
                latency_ms=round((time.perf_counter() - started) * 1000),
            )  # fmt: skip
        return GenerateResponse(output=result.output, model=result.model, flags=flags)
    raise HTTPException(503, "No model is available right now.")


@internal.post("/embed")
def embed(body: EmbedRequest, agent: CurrentAgent) -> EmbedResponse:
    provider = providers.embedding_provider(settings().embedding_provider)
    started = time.perf_counter()
    vectors = provider.embed(body.texts)
    with tenant_session(agent.tenant_id) as s:
        record(
            s, agent, body.trace_id, "embedding", f"{len(body.texts)} passages", "allowed",
            model=provider.name,
            latency_ms=round((time.perf_counter() - started) * 1000),
        )  # fmt: skip
    return EmbedResponse(vectors=vectors)


@internal.post("/tools/{tool}")
def use_tool(tool: str, body: ToolRequest, agent: CurrentAgent) -> ToolResponse:
    verdict = policy.judge(agent.policy, tool, body.arguments, body.context)
    approval_id = None
    with tenant_session(agent.tenant_id) as s:
        if verdict.decision == "pending":
            warning = s.execute(
                text(
                    "SELECT reason FROM events WHERE trace_id = :t AND kind = 'scan'"
                    " ORDER BY created_at LIMIT 1"
                ),
                {"t": body.trace_id},
            ).scalar()
            params = {
                "tenant": agent.tenant_id,
                "trace": body.trace_id,
                "agent": agent.name,
                "tool": tool,
                "args": json.dumps(body.arguments),
                "warning": warning,
            }
            approval_id = s.execute(
                text("""
                    INSERT INTO approvals (tenant_id, trace_id, agent, tool, arguments, warning)
                    VALUES (:tenant, :trace, :agent, :tool, :args, :warning)
                    ON CONFLICT (tenant_id, trace_id, tool, arguments) DO NOTHING RETURNING id"""),
                params,
            ).scalar()
            if approval_id is None:  # Already requested by an earlier delivery of this message.
                approval_id = s.execute(
                    text(
                        "SELECT id FROM approvals WHERE trace_id = :trace AND tool = :tool"
                        " AND arguments = CAST(:args AS jsonb)"
                    ),
                    params,
                ).scalar_one()
                return ToolResponse(
                    decision="pending", reason=verdict.reason, approval_id=approval_id
                )
        record(s, agent, body.trace_id, "tool_call", tool, verdict.decision, reason=verdict.reason)
    return ToolResponse(decision=verdict.decision, reason=verdict.reason, approval_id=approval_id)


public = APIRouter(prefix="/api/gateway")
Approver = Annotated[auth.Principal, Depends(auth.require_role("owner", "approver"))]


@public.get("/approvals")
def list_approvals(user: auth.CurrentUser, trace_id: UUID | None = None) -> list[Approval]:
    with tenant_session(user.tenant_id) as s:
        rows = s.execute(
            text("""
                SELECT * FROM approvals WHERE CAST(:t AS uuid) IS NULL OR trace_id = :t
                ORDER BY status = 'pending' DESC, created_at DESC LIMIT 100"""),
            {"t": trace_id},
        ).mappings()
        return [Approval(**r) for r in rows]


@public.post("/approvals/{approval_id}/decision")
def decide(approval_id: UUID, body: ApprovalDecision, user: Approver) -> Approval:
    status = "approved" if body.approve else "rejected"
    with tenant_session(user.tenant_id) as s:
        # The status check and the change are one statement, so two people cannot both decide.
        row = (
            s.execute(
                text("""
                    UPDATE approvals SET status = :s, decided_by = :by, decided_at = now()
                    WHERE id = :id AND status = 'pending' RETURNING *"""),
                {"s": status, "by": user.email, "id": approval_id},
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            exists = s.execute(
                text("SELECT 1 FROM approvals WHERE id = :id"), {"id": approval_id}
            ).scalar()
            if exists:
                raise HTTPException(409, "Someone has already decided this request.")
            raise HTTPException(404, "There is no such request.")
        if body.approve and row["tool"] == "send_email":
            args = row["arguments"]
            s.execute(
                text("""
                    INSERT INTO outbox (tenant_id, approval_id, recipient, subject, body)
                    VALUES (:t, :a, :to, :subject, :body)"""),
                {
                    "t": user.tenant_id,
                    "a": approval_id,
                    "to": args["to"],
                    "subject": args["subject"],
                    "body": args["body"],
                },
            )
        actor = Agent(row["agent"], user.tenant_id, policy.load()[row["agent"]])
        record(
            s, actor, row["trace_id"], "approval", row["tool"],
            "allowed" if body.approve else "blocked",
            reason=f"{status.capitalize()} by {user.email}.",
        )  # fmt: skip
        return Approval(**row)


@public.get("/events")
def list_events(user: auth.CurrentUser, trace_id: UUID | None = None) -> list[Event]:
    with tenant_session(user.tenant_id) as s:
        rows = s.execute(
            text("""
                SELECT * FROM events WHERE CAST(:t AS uuid) IS NULL OR trace_id = :t
                ORDER BY created_at DESC LIMIT 200"""),
            {"t": trace_id},
        ).mappings()
        return [Event(**r) for r in rows]


@public.get("/usage")
def usage(user: auth.CurrentUser) -> list[AgentUsage]:
    with tenant_session(user.tenant_id) as s:
        rows = {
            r.agent: r
            for r in s.execute(
                text("""
                    SELECT agent, sum(cost_usd) AS spent,
                        count(*) FILTER (WHERE kind = 'model_call' AND decision = 'allowed')
                            AS calls,
                        count(*) FILTER (WHERE decision = 'blocked') AS blocked
                    FROM events WHERE created_at >= date_trunc('day', now()) GROUP BY agent""")
            )
        }
    return [
        AgentUsage(
            agent=name,
            spent_today_usd=rows[name].spent if name in rows else 0,
            daily_budget_usd=p.daily_budget_usd,
            model_calls_today=rows[name].calls if name in rows else 0,
            blocked_today=rows[name].blocked if name in rows else 0,
        )
        for name, p in policy.load().items()
    ]


app.include_router(internal)
app.include_router(public)
