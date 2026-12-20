"""Compare the estimated timeline with the client's target completion date.

Done in code, not by the model: date arithmetic is where a model reviewer slips.
"""
from __future__ import annotations

import calendar
import re
from datetime import date, datetime, timedelta
from typing import Any

MONTHS = {name.lower(): i for names in (calendar.month_name, calendar.month_abbr)
          for i, name in enumerate(names) if name}


def _month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def parse_target(text: str | None) -> date | None:
    """Latest date that still meets the target, or None if the text is not a clear date."""
    t = re.sub(r"^(by|in|end of|by the end of|by end of)\s+", "", (text or "").strip().lower())
    if m := re.fullmatch(r"q([1-4])[\s,/-]*(20\d\d)", t):
        return _month_end(int(m[2]), int(m[1]) * 3)
    if (m := re.fullmatch(r"([a-z]+)[\s,]+(20\d\d)", t)) and m[1] in MONTHS:
        return _month_end(int(m[2]), MONTHS[m[1]])
    if re.fullmatch(r"20\d\d", t):
        return date(int(t), 12, 31)
    for fmt in ("%Y-%m-%d", "%d %B %Y", "%d %b %Y", "%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            continue
    return None


def check_schedule(total_weeks: float, target: str | None, start: date | None = None) -> dict[str, Any]:
    """Finish date if work starts on `start` (today by default). `meets_target` is None
    when there is no target or it cannot be read as a date."""
    start = start or date.today()
    finish = start + timedelta(weeks=total_weeks)
    deadline = parse_target(target)
    return {
        "assumed_start": start.isoformat(),
        "estimated_finish": finish.isoformat(),
        "estimated_finish_month": f"{calendar.month_name[finish.month]} {finish.year}",
        "target_completion": target,
        "meets_target": None if deadline is None else finish <= deadline,
    }
