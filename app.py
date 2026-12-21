"""Web page for the BOD agent (Gradio), used for the Hugging Face Space.

    pip install gradio
    python app.py                  # then open http://127.0.0.1:7860

Two modes:
- Demo: the offline sample model. Free, no keys, open to everyone.
- Live: Gemini and Tavily, with keys from the environment (or .env locally). If ACCESS_CODE is set,
  live runs need it, so visitors cannot use up the owner's free quota. LIVE_DAILY_LIMIT caps them per day.
"""
from __future__ import annotations

import datetime as dt
import hmac
import json
import os
import tempfile
import threading
from pathlib import Path

import gradio as gr

ROOT = Path(__file__).resolve().parent
DEMO, LIVE = "Demo (sample model, free)", "Live (Gemini + web search)"
BUILDING_TYPES = ["office", "hospital", "school", "retail", "hotel", "residential", "data center", "laboratory"]


def _load_env(path: Path) -> None:
    """Read KEY=value lines for local runs. Variables already set win."""
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            key, sep, value = line.strip().partition("=")
            if sep and value.strip() and not key.startswith("#"):
                os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


_load_env(ROOT / ".env")
os.environ["LOCAL_STORAGE"] = "1"  # files stay on the host: no S3 or DynamoDB

from services.lambda_services import process_request  # noqa: E402  (after the environment is set)

_lock = threading.Lock()  # one request at a time: settings are read from the environment
_live_runs: dict[str, int] = {}


def _live_ready() -> bool:
    provider = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
    return bool(os.getenv("OPENAI_API_KEY" if provider == "openai" else "GEMINI_API_KEY"))


def _check_live(code: str) -> str | None:
    """Return a reason live mode is refused, or None."""
    if not _live_ready():
        return "Live mode is not set up on this server (no model API key). Use demo mode."
    expected = os.getenv("ACCESS_CODE", "")
    if expected and not hmac.compare_digest(code.strip().encode(), expected.encode()):
        return "Live mode needs the correct access code. Demo mode is open to everyone."
    today = dt.date.today().isoformat()
    if _live_runs.get(today, 0) >= int(os.getenv("LIVE_DAILY_LIMIT", "20")):
        return "Today's live runs are used up. Demo mode is still available."
    if today not in _live_runs:
        _live_runs.clear()  # keep today's count only
    _live_runs[today] = _live_runs.get(today, 0) + 1
    return None


def _num(value):
    return None if value in (None, "") else value


def generate(mode, code, pdf, project_name, building_type, location, area, floors, occupants, budget,
             target, special, company):
    form = {"project_name": project_name.strip() or None, "building_type": building_type or None,
            "location": location.strip() or None, "gross_area_m2": _num(area), "floors": _num(floors),
            "occupants": _num(occupants), "budget_usd": _num(budget), "target_completion": target.strip() or None,
            "special_requirements": [s.strip() for s in special.splitlines() if s.strip()]}
    if not pdf and not all(form[k] for k in ("building_type", "location", "gross_area_m2")):
        raise gr.Error("Upload a requirements PDF, or fill in at least building type, location and area.")
    live = mode == LIVE
    if live and (reason := _check_live(code)):
        raise gr.Error(reason)

    out = Path(tempfile.mkdtemp(prefix="bod_web_")) / "BOD_Report.docx"
    event = {"project_id": "WEB", "user_id": None, "environment": "Production", "output_uri": str(out),
             "company": {"name": company.strip() or "Your Engineering Firm"},
             "project": {k: v for k, v in form.items() if v not in (None, [])}}
    if pdf:
        event["pdf_uri"] = pdf
    elif not event["project"].get("project_name"):
        event["project"]["project_name"] = "Untitled Project"
    with _lock:
        os.environ["MOCK_LLM"] = "0" if live else "1"
        result = process_request(event)
    body = json.loads(result["body"])
    if result["statusCode"] != 200:
        raise gr.Error(f"{body.get('error_code')}: {body.get('message', '')[:400]}")

    target_note = {True: "met", False: "**not met**", None: "no target given"}[body["meets_target_date"]]
    summary = (f"### {'Live' if live else 'Demo'} result\n"
               f"- **System:** {body['system']}\n"
               f"- **Cooling load:** {body['cooling_tons']:,} TR\n"
               f"- **Cost:** USD {body['cost_total_usd']:,.0f}\n"
               f"- **Timeline:** {body['timeline_weeks']:g} weeks; target date {target_note}\n"
               f"- **Time taken:** {body['duration_s']} s, {body['tokens']['total_tokens']:,} tokens")
    reviews = [[c["stage"], c["attempt"], "approved" if c["approved"] else "rejected", "; ".join(c["issues"])]
               for c in body["critic"]]
    return summary, str(out), reviews


with gr.Blocks(title="HVAC Basis of Design Agent", delete_cache=(3600, 3600)) as demo:
    gr.Markdown("# HVAC Basis of Design Agent\nTurns a project brief into a Basis of Design Word report. "
                "A critic checks the loads, redundancy, cost and schedule before the report is written. "
                "**Demo mode** uses a built-in sample model and is free. **Live mode** uses Gemini and web "
                "search and takes about two minutes.")
    with gr.Row():
        with gr.Column():
            mode = gr.Radio([DEMO, LIVE], value=DEMO, label="Mode")
            code = gr.Textbox(label="Access code (live mode only)", type="password")
            pdf = gr.File(label="Requirements PDF (optional)", file_types=[".pdf"], type="filepath")
            gr.Markdown("Values typed below override values read from the PDF.")
            project_name = gr.Textbox(label="Project name", value="Riverside Corporate Tower")
            building_type = gr.Dropdown(BUILDING_TYPES, value="office", label="Building type", allow_custom_value=True)
            location = gr.Textbox(label="Location (city, country)", value="Pune, India")
            with gr.Row():
                area = gr.Number(label="Gross area (m²)", value=12000, minimum=1)
                floors = gr.Number(label="Floors", value=8, minimum=1, precision=0)
                occupants = gr.Number(label="Occupants", value=1100, minimum=0, precision=0)
            with gr.Row():
                budget = gr.Number(label="Budget (USD)", value=3500000, minimum=0)
                target = gr.Textbox(label="Target completion", value="Q4 2027")
            special = gr.Textbox(label="Special requirements (one per line)", lines=3,
                                 value="IGBC Gold target\n24x7 server room on level 3")
            company = gr.Textbox(label="Your company name", value="Apex MEP Consultants")
            run = gr.Button("Generate report", variant="primary")
        with gr.Column():
            summary = gr.Markdown()
            report = gr.File(label="Word report")
            reviews = gr.Dataframe(headers=["Stage", "Attempt", "Result", "Issues"], label="Critic reviews",
                                   wrap=True)
    run.click(generate, [mode, code, pdf, project_name, building_type, location, area, floors, occupants,
                         budget, target, special, company], [summary, report, reviews],
              concurrency_limit=1)

if __name__ == "__main__":
    demo.queue(max_size=10).launch()
