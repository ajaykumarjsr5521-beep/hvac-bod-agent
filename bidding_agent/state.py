"""Shared LangGraph state. Every node reads it and returns a partial update."""
from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


class BODState(TypedDict, total=False):
    project: dict[str, Any]          # ProjectInput as dict
    company: dict[str, Any]          # CompanyInfo as dict

    context: dict[str, Any]
    loads: dict[str, Any]
    system: dict[str, Any]
    cost: dict[str, Any]
    timeline: dict[str, Any]
    bod: dict[str, Any]

    # Critic bookkeeping, one set per reviewed stage.
    load_attempts: int
    load_feedback: str | None
    load_approved: bool
    bod_attempts: int
    bod_feedback: str | None
    bod_approved: bool

    # Appended to (not overwritten) so every critic verdict is kept.
    critic_log: Annotated[list[dict[str, Any]], operator.add]
