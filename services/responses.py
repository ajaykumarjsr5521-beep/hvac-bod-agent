"""Uniform Lambda responses with explicit error codes."""
from __future__ import annotations

import json
from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    INVALID_REQUEST = "INVALID_REQUEST"
    INPUT_DOWNLOAD_FAILED = "INPUT_DOWNLOAD_FAILED"
    PDF_EXTRACTION_FAILED = "PDF_EXTRACTION_FAILED"
    AGENT_FAILED = "AGENT_FAILED"
    REPORT_RENDER_FAILED = "REPORT_RENDER_FAILED"
    UPLOAD_FAILED = "UPLOAD_FAILED"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class BODError(Exception):
    def __init__(self, code: ErrorCode, message: str, status: int = 500) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def success(body: dict[str, Any]) -> dict[str, Any]:
    return {"statusCode": 200, "body": json.dumps({"status": "success", **body}, default=str)}


def failure(err: BODError, request_id: str) -> dict[str, Any]:
    return {"statusCode": err.status, "body": json.dumps(
        {"status": "error", "error_code": err.code.value, "message": err.message, "request_id": request_id})}
