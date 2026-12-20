import json

import pytest
from docx import Document

from bidding_agent.graph import build_graph
from bidding_agent.mock_llm import MockLLMClient
from bidding_agent.schemas import BOD_SECTIONS
from handler import lambda_handler
from services.lambda_services import process_request
from services.token_tracker import TokenTracker


def _body(resp):
    return json.loads(resp["body"])


def test_end_to_end_form(form_event):
    resp = process_request(form_event)
    body = _body(resp)
    assert resp["statusCode"] == 200, body
    doc = Document(body["output_uri"])
    text = "\n".join(p.text for p in doc.paragraphs)
    for title in BOD_SECTIONS:
        assert title in text
    # Company details reach the document.
    cells = [c.text for t in doc.tables for r in t.rows for c in r.cells]
    assert "Apex MEP Consultants" in cells


def test_cost_and_timeline_use_selected_system(form_event):
    llm = MockLLMClient(TokenTracker())
    state = build_graph(llm).invoke({"project": form_event["project"], "company": form_event["company"],
                                     "critic_log": []})
    chosen = state["system"]["system_type"]
    assert state["cost"]["system_type"] == chosen
    assert state["timeline"]["system_type"] == chosen


def test_critic_rejection_triggers_retry(form_event, monkeypatch):
    monkeypatch.setenv("MOCK_INJECT_LOAD_ERROR", "1")
    body = _body(process_request(form_event))
    load_reviews = [c for c in body["critic"] if c["stage"] == "load"]
    assert [c["approved"] for c in load_reviews] == [False, True]
    assert body["tokens"]["by_task"]["load_estimation"]["calls"] == 2


def test_retries_are_capped(form_event, monkeypatch):
    monkeypatch.setenv("MOCK_INJECT_LOAD_ERROR", "1")
    llm = MockLLMClient(TokenTracker())
    llm.inject_load_error = True
    # Make every attempt fail by ignoring feedback.
    original = llm._load_estimation
    llm._load_estimation = lambda p: original({**p, "critic_feedback": None})
    state = build_graph(llm, max_retries=2).invoke(
        {"project": form_event["project"], "company": form_event["company"], "critic_log": []})
    assert state["load_attempts"] == 3          # 1 + 2 retries
    assert state["bod"]                         # pipeline still finished


def test_token_counts_do_not_leak_between_requests(form_event, tmp_path):
    first = _body(process_request(form_event))["tokens"]["total_tokens"]
    form_event["output_uri"] = str(tmp_path / "second.docx")
    second = _body(process_request(form_event))["tokens"]["total_tokens"]
    assert first == second > 0


def test_invalid_request_returns_error_code():
    resp = lambda_handler({"project_id": "x"}, None)
    body = _body(resp)
    assert resp["statusCode"] == 400 and body["error_code"] == "INVALID_REQUEST"


def test_api_gateway_body_is_unwrapped(form_event):
    resp = lambda_handler({"body": json.dumps(form_event)}, None)
    assert resp["statusCode"] == 200


@pytest.mark.parametrize("event", [{"body": "{bad"}, {"body": "[]"}, {"body": ""}, [], None])
def test_malformed_event_returns_400(event):
    resp = lambda_handler(event, None)
    assert resp["statusCode"] == 400 and _body(resp)["error_code"] == "INVALID_REQUEST"


def test_false_redundancy_is_sent_back(form_event):
    llm = MockLLMClient(TokenTracker())
    original = llm._system_selection

    def select(p):
        units = 3 if p.get("critic_feedback") else 2
        return original(p).model_copy(update={"primary_equipment": [f"{units} x 225 TR Chillers (N+1)"]})

    llm._system_selection = select
    state = build_graph(llm).invoke({"project": form_event["project"], "company": form_event["company"],
                                     "critic_log": []})
    assert [c["approved"] for c in state["critic_log"] if c["stage"] == "system"] == [False, True]
    assert state["system"]["primary_equipment"] == ["3 x 225 TR Chillers (N+1)"]


@pytest.mark.parametrize("field", ["output_uri", "pdf_uri"])
@pytest.mark.parametrize("uri", ["out/report.docx", "s3://bucket-only", "s3:///key.docx", "s3://bucket/folder/"])
def test_bad_s3_address_is_rejected_before_any_model_call(form_event, monkeypatch, field, uri):
    monkeypatch.setenv("LOCAL_STORAGE", "0")
    monkeypatch.setattr("services.lambda_services.log_usage", lambda *a, **k: None)
    monkeypatch.setattr("services.lambda_services.make_client", lambda tracker: pytest.fail("model client created"))
    event = {**form_event, "output_uri": "s3://bucket/report.docx", field: uri}
    result = process_request(event)
    assert result["statusCode"] == 400
    assert field in json.loads(result["body"])["message"]
