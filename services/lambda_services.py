"""End-to-end orchestration of one BOD request."""
from __future__ import annotations

import logging
import time
import uuid
from typing import Any

from pydantic import ValidationError

from bidding_agent.graph import run_bidding_agent
from bidding_agent.llm import make_client
from bidding_agent.schemas import CompanyInfo, ProjectInput
from config import get_settings
from pdf_agent.pdf_reader import merge_inputs, pdf_to_project
from services import storage
from services.report_writer import render_bod
from services.responses import BODError, ErrorCode, failure, success
from services.token_tracker import TokenTracker
from services.usage_logger import log_usage
from user_data.workspace import request_workspace

log = logging.getLogger(__name__)


def _validate(event: dict[str, Any]) -> dict[str, Any]:
    missing = [k for k in ("project_id", "environment", "output_uri") if not event.get(k)]
    if missing:
        raise BODError(ErrorCode.INVALID_REQUEST, f"Missing fields: {', '.join(missing)}", 400)
    if event["environment"] not in get_settings().allowed_envs:
        raise BODError(ErrorCode.INVALID_REQUEST, f"Unknown environment {event['environment']!r}", 400)
    if not event.get("pdf_uri") and not event.get("project"):
        raise BODError(ErrorCode.INVALID_REQUEST, "Provide either pdf_uri or a project form.", 400)
    for field in ("output_uri", "pdf_uri"):
        if event.get(field):
            try:
                storage.check_uri(str(event[field]))
            except ValueError as e:
                raise BODError(ErrorCode.INVALID_REQUEST, f"{field}: {e}", 400) from e
    return event


def process_request(event: dict[str, Any], request_id: str | None = None) -> dict[str, Any]:
    request_id = request_id or str(uuid.uuid4())
    tracker = TokenTracker()  # fresh per request: no carry-over between warm invocations
    started = time.time()
    status = "failed"
    project_id = str(event.get("project_id", "unknown"))

    try:
        _validate(event)
        llm = make_client(tracker)

        with request_workspace(request_id) as ws:
            # 1. Inputs
            form = event.get("project") or {}
            if event.get("pdf_uri"):
                try:
                    pdf_path = storage.download(event["pdf_uri"], ws / "input")
                except Exception as e:
                    raise BODError(ErrorCode.INPUT_DOWNLOAD_FAILED, str(e)) from e
                try:
                    project = merge_inputs(pdf_to_project(llm, pdf_path), form)
                except (ValueError, ValidationError) as e:
                    raise BODError(ErrorCode.PDF_EXTRACTION_FAILED, str(e), 422) from e
            else:
                try:
                    project = ProjectInput(**form).model_dump()
                except ValidationError as e:
                    raise BODError(ErrorCode.INVALID_REQUEST, str(e), 400) from e
            company = CompanyInfo(**(event.get("company") or {})).model_dump()

            # 2. Agent workflow
            try:
                state = run_bidding_agent(llm, project, company)
            except Exception as e:
                log.exception("Agent workflow failed")
                raise BODError(ErrorCode.AGENT_FAILED, f"{type(e).__name__}: {e}") from e

            # 3. Report
            try:
                docx_path = render_bod(state, ws / "output" / "BOD_Report.docx")
            except Exception as e:
                raise BODError(ErrorCode.REPORT_RENDER_FAILED, str(e)) from e
            try:
                output_uri = storage.upload(docx_path, event["output_uri"])
            except Exception as e:
                raise BODError(ErrorCode.UPLOAD_FAILED, str(e)) from e

        status = "success"
        return success({
            "request_id": request_id, "project_id": project_id, "output_uri": output_uri,
            "system": state["system"]["system_type"],
            "cooling_tons": state["loads"]["cooling_tons"],
            "cost_total_usd": state["cost"]["total_usd"],
            "timeline_weeks": state["timeline"]["total_weeks"],
            "meets_target_date": state["timeline"]["schedule"]["meets_target"],
            "critic": [{k: c[k] for k in ("stage", "attempt", "approved", "issues")} for c in state["critic_log"]],
            "tokens": tracker.summary(),
            "duration_s": round(time.time() - started, 1),
        })
    except BODError as e:
        log.error("Request %s failed: %s %s", request_id, e.code.value, e.message)
        return failure(e, request_id)
    except Exception as e:  # last-resort guard
        log.exception("Unexpected failure")
        return failure(BODError(ErrorCode.INTERNAL_ERROR, str(e)), request_id)
    finally:
        try:
            log_usage(tracker, request_id=request_id, project_id=project_id, user_id=event.get("user_id"),
                      environment=event.get("environment", "unknown"), status=status)
        except Exception:
            log.exception("Usage logging failed (request result unaffected)")

