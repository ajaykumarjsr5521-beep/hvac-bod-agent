"""Runs the real Gemini and OpenAI client libraries against a fake HTTP server (no network, no keys)."""
import json

import httpx
import pytest

from bidding_agent.graph import build_graph
from bidding_agent.llm import ChatModelClient, build_model
from bidding_agent.mock_llm import MockLLMClient
from config import get_settings
from services.token_tracker import TokenTracker

TASK_BY_SCHEMA = {"ProjectContext": "context", "LoadEstimate": "load_estimation", "HVACSystem": "system_selection",
                  "CostEstimate": "cost", "TimelineEstimate": "timeline", "BODDocument": "bod",
                  "CriticVerdict": "critic"}


@pytest.fixture
def keys(monkeypatch):
    for name in ("GEMINI_API_KEY", "OPENAI_API_KEY", "TAVILY_API_KEY"):
        monkeypatch.setenv(name, "test-key")
    for name in ("GOOGLE_API_KEY", "LLM_PROVIDER", "GEMINI_MODEL"):
        monkeypatch.delenv(name, raising=False)


def _fake_gemini(request: httpx.Request) -> httpx.Response:
    sent = json.loads(request.content)
    schema = sent.get("generationConfig", {}).get("responseJsonSchema")
    part = {"text": "Research done."}
    declared = [f["name"] for t in sent.get("tools", []) for f in t.get("functionDeclarations", [])]
    if "hvac_rule_of_thumb" in declared and "functionResponse" not in json.dumps(sent["contents"]):
        part = {"functionCall": {"name": "hvac_rule_of_thumb",
                                 "args": {"building_type": "office", "area_m2": 12000, "location": "Pune, India"}}}
    if schema:
        user = sent["contents"][0]["parts"][0]["text"]
        payload = json.loads(user.split("\n", 1)[1])
        task = TASK_BY_SCHEMA[schema["title"]]
        part = {"text": getattr(MockLLMClient(TokenTracker()), f"_{task}")(payload).model_dump_json()}
    return httpx.Response(200, json={
        "candidates": [{"content": {"role": "model", "parts": [part]}, "finishReason": "STOP", "index": 0}],
        "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5, "totalTokenCount": 15}})


def test_gemini_runs_the_whole_pipeline(keys, form_event):
    from langchain_google_genai import ChatGoogleGenerativeAI

    model = ChatGoogleGenerativeAI(model="gemini-3.5-flash-lite", max_retries=1,
                                   client_args={"transport": httpx.MockTransport(_fake_gemini)})
    tracker = TokenTracker()
    state = build_graph(ChatModelClient(tracker, model)).invoke(
        {"project": form_event["project"], "company": form_event["company"], "critic_log": []})
    assert state["load_approved"] and state["bod_approved"]
    # Every call is counted under its task: the ReAct turns plus one for the typed answer.
    assert set(tracker.by_task) == {"context", "load_estimation", "critic_load", "system_selection", "cost",
                                    "timeline", "bod", "critic_bod"}
    assert tracker.by_task["cost"] == {"input": 20, "output": 10, "calls": 2}
    assert tracker.by_task["load_estimation"]["calls"] == 3  # includes one tool round trip


def test_gemini_is_the_default_provider(keys):
    model = build_model(get_settings())
    assert type(model).__name__ == "ChatGoogleGenerativeAI"
    assert "gemini-3.5-flash-lite" in model.model
    assert model.rate_limiter is not None


def test_openai_can_still_be_selected(keys, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    assert type(build_model(get_settings())).__name__ == "ChatOpenAI"


def test_unknown_provider_is_rejected(keys, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "nope")
    with pytest.raises(ValueError, match="LLM_PROVIDER"):
        build_model(get_settings())
