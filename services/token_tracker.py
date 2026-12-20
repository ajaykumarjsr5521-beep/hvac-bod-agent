"""Per-request token accounting.

A new TokenTracker is created for every Lambda invocation, so counts never
carry over between warm-start requests. It is attached as a LangChain callback
to every model call (structured calls, ReAct loops, PDF extraction, critic),
so no call goes uncounted.
"""
from __future__ import annotations

import threading
from collections import defaultdict
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult


class TokenTracker(BaseCallbackHandler):
    def __init__(self) -> None:
        self._lock = threading.Lock()  # cost and timeline nodes run in parallel
        self.by_task: dict[str, dict[str, int]] = defaultdict(lambda: {"input": 0, "output": 0, "calls": 0})

    # -- LangChain callback ------------------------------------------------
    def on_llm_end(self, response: LLMResult, *, tags: list[str] | None = None, **kwargs: Any) -> None:
        task = next((t for t in (tags or []) if t.startswith("task:")), "task:unknown")[5:]
        inp = out = 0
        for gens in response.generations:
            for gen in gens:
                usage = getattr(getattr(gen, "message", None), "usage_metadata", None) or {}
                inp += usage.get("input_tokens", 0)
                out += usage.get("output_tokens", 0)
        if not (inp or out):  # fall back to provider-level totals
            usage = (response.llm_output or {}).get("token_usage", {})
            inp, out = usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)
        self.record(task, inp, out)

    # -- direct recording (used by the mock client) ------------------------
    def record(self, task: str, input_tokens: int, output_tokens: int) -> None:
        with self._lock:
            row = self.by_task[task]
            row["input"] += input_tokens
            row["output"] += output_tokens
            row["calls"] += 1

    @property
    def total_input(self) -> int:
        return sum(r["input"] for r in self.by_task.values())

    @property
    def total_output(self) -> int:
        return sum(r["output"] for r in self.by_task.values())

    @property
    def total(self) -> int:
        return self.total_input + self.total_output

    def summary(self) -> dict[str, Any]:
        return {
            "input_tokens": self.total_input,
            "output_tokens": self.total_output,
            "total_tokens": self.total,
            "by_task": {k: dict(v) for k, v in self.by_task.items()},
        }
