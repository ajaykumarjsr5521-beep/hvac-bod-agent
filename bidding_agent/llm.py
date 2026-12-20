"""Model access behind one small interface.

Nodes never talk to a provider directly. They call `structured()` for a single
call with a typed result, or `react()` for a tool-using ReAct agent with a
typed final answer. `MockLLMClient` implements the same interface offline.
"""
from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel

from config import Settings, get_settings
from services.token_tracker import TokenTracker

T = TypeVar("T", bound=BaseModel)


class LLMClient(Protocol):
    tracker: TokenTracker

    def structured(self, task: str, system: str, payload: dict[str, Any], schema: type[T]) -> T: ...

    def react(self, task: str, system: str, payload: dict[str, Any], schema: type[T],
              tools: Sequence[Any] = ()) -> T: ...


def _tidy(value: Any) -> Any:
    """3500000.0 -> 3500000, because models copy the trailing .0 into the report."""
    if isinstance(value, dict):
        return {k: _tidy(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_tidy(v) for v in value]
    return int(value) if isinstance(value, float) and value.is_integer() else value


def _user_message(payload: dict[str, Any]) -> str:
    return "Inputs (JSON):\n" + json.dumps(_tidy(payload), indent=2, default=str)


def build_model(s: Settings):
    """Create the chat model for LLM_PROVIDER. Imports are lazy, so only the chosen provider is loaded."""
    if s.llm_provider == "gemini":
        from langchain_core.rate_limiters import InMemoryRateLimiter
        from langchain_google_genai import ChatGoogleGenerativeAI

        # The free tier limits requests per minute, so space calls out instead of hitting 429s.
        limiter = InMemoryRateLimiter(requests_per_second=s.gemini_rpm / 60) if s.gemini_rpm > 0 else None
        return ChatGoogleGenerativeAI(model=s.gemini_model, rate_limiter=limiter)
    if s.llm_provider == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(model=s.openai_model, temperature=s.openai_temperature)
    raise ValueError(f"Unknown LLM_PROVIDER {s.llm_provider!r}; use 'gemini' or 'openai'.")


class ChatModelClient:
    def __init__(self, tracker: TokenTracker, model: Any = None) -> None:
        self.tracker = tracker
        self.settings = get_settings()
        self.model = model or build_model(self.settings)

    def _config(self, task: str) -> dict[str, Any]:
        return {"callbacks": [self.tracker], "tags": [f"task:{task}"], "run_name": task}

    def structured(self, task, system, payload, schema):
        chain = self.model.with_structured_output(schema, include_raw=False)
        return chain.invoke(
            [("system", system), ("user", _user_message(payload))], config=self._config(task)
        )

    def react(self, task, system, payload, schema, tools=()):
        from langgraph.prebuilt import create_react_agent

        from bidding_agent.tools import web_search_tool

        all_tools = [web_search_tool(self.settings.tavily_max_results), *tools]
        agent = create_react_agent(self.model, all_tools, prompt=system)
        result = agent.invoke(
            {"messages": [("user", _user_message(payload))]},
            config={**self._config(task), "recursion_limit": 12},
        )
        # Ask for the typed answer in a separate user turn. create_react_agent's own response_format
        # ends on a model message, which Gemini rejects as "prefilling".
        chain = self.model.with_structured_output(schema, include_raw=False)
        return chain.invoke(
            [("system", system), *result["messages"],
             ("user", "Now give the final answer in the required structure.")],
            config=self._config(task),
        )


def make_client(tracker: TokenTracker) -> LLMClient:
    if get_settings().mock_llm:
        from bidding_agent.mock_llm import MockLLMClient

        return MockLLMClient(tracker)
    return ChatModelClient(tracker)
