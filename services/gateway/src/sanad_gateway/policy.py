"""Decides whether an agent may use a tool. Pure functions: no I/O, no model."""

from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict


class ToolRule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    effect: Literal["allow", "require_approval", "deny"]
    reason: str | None = None
    recipient_from: str | None = None


class AgentPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    daily_budget_usd: Decimal
    models: list[str]
    tools: dict[str, ToolRule]


@dataclass(frozen=True)
class Verdict:
    decision: Literal["allowed", "pending", "blocked"]
    reason: str


@lru_cache
def load() -> dict[str, AgentPolicy]:
    raw = yaml.safe_load((Path(__file__).parent / "policy.yaml").read_text())
    return {name: AgentPolicy.model_validate(p) for name, p in raw["agents"].items()}


def judge(agent: AgentPolicy, tool: str, arguments: dict, context: dict) -> Verdict:
    """`arguments` come from the model and are untrusted. `context` comes from the worker's code."""
    rule = agent.tools.get(tool)
    if rule is None:
        return Verdict("blocked", f"This agent has no permission to use {tool}.")
    if rule.effect == "deny":
        return Verdict("blocked", rule.reason or f"Policy forbids {tool}.")
    if rule.recipient_from:
        expected = str(context.get(rule.recipient_from) or "").strip().lower()
        actual = str(arguments.get("to") or "").strip().lower()
        if not expected or actual != expected:
            shown = actual or "nobody"
            return Verdict("blocked", f"{shown} is not the supplier's contact on the contract.")
    if rule.effect == "require_approval":
        return Verdict("pending", "Waiting for a person to approve.")
    return Verdict("allowed", "Allowed by policy.")
