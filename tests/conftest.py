import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setenv("MOCK_LLM", "1")
    monkeypatch.setenv("LOCAL_STORAGE", "1")
    monkeypatch.delenv("MOCK_INJECT_LOAD_ERROR", raising=False)


@pytest.fixture
def form_event(tmp_path):
    event = json.loads((ROOT / "samples" / "event_form.json").read_text())
    event["output_uri"] = str(tmp_path / "BOD_Report.docx")
    return event
