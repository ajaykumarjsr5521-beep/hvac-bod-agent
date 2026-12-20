"""AWS Lambda entry point."""
from __future__ import annotations

import json
import logging
import uuid

from services.lambda_services import process_request
from services.responses import BODError, ErrorCode, failure

logging.getLogger().setLevel(logging.INFO)


def lambda_handler(event, context):
    request_id = getattr(context, "aws_request_id", None) or str(uuid.uuid4())
    # Accept both direct invocation and API Gateway proxy events.
    if isinstance(event, dict) and isinstance(event.get("body"), str):
        try:
            event = json.loads(event["body"])
        except json.JSONDecodeError as e:
            return failure(BODError(ErrorCode.INVALID_REQUEST, f"Body is not valid JSON: {e}", 400), request_id)
    if not isinstance(event, dict):
        return failure(BODError(ErrorCode.INVALID_REQUEST, "Request must be a JSON object.", 400), request_id)
    return process_request(event, request_id=request_id)
