"""Write token usage to CloudWatch (via structured logs) and DynamoDB, and
add it to the project owner's quota. Skipped in LOCAL_STORAGE mode."""
from __future__ import annotations

import json
import logging
import time
from decimal import Decimal

from config import get_settings
from services.token_tracker import TokenTracker

log = logging.getLogger(__name__)


def log_usage(tracker: TokenTracker, *, request_id: str, project_id: str, user_id: str | None,
              environment: str, status: str) -> None:
    summary = tracker.summary()
    # A single JSON line; CloudWatch Logs Insights can query it directly.
    log.info(json.dumps({"event": "token_usage", "request_id": request_id, "project_id": project_id,
                         "user_id": user_id, "environment": environment, "status": status, **summary}))

    s = get_settings()
    if s.local_storage:
        return
    import boto3

    ddb = boto3.resource("dynamodb", region_name=s.aws_region)
    ddb.Table(s.usage_table).put_item(Item={
        "request_id": request_id, "project_id": project_id, "user_id": user_id or "unknown",
        "environment": environment, "status": status, "timestamp": int(time.time()),
        "input_tokens": summary["input_tokens"], "output_tokens": summary["output_tokens"],
        "total_tokens": summary["total_tokens"], "by_task": json.dumps(summary["by_task"]),
    })
    if user_id:
        ddb.Table(s.quota_table).update_item(
            Key={"user_id": user_id},
            UpdateExpression="ADD tokens_used :t",
            ExpressionAttributeValues={":t": Decimal(summary["total_tokens"])},
        )
