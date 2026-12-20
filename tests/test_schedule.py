import json
from datetime import date

import pytest
from docx import Document

from bidding_agent import critic
from bidding_agent.schedule import check_schedule, parse_target
from bidding_agent.schemas import BOD_SECTIONS, BODDocument, BODSection
from services.lambda_services import process_request


@pytest.mark.parametrize("text, expected", [
    ("Q4 2027", date(2027, 12, 31)), ("by Q1 2028", date(2028, 3, 31)), ("June 2027", date(2027, 6, 30)),
    ("end of 2027", date(2027, 12, 31)), ("2027-05-15", date(2027, 5, 15)), ("15 May 2027", date(2027, 5, 15)),
])
def test_target_dates_are_read(text, expected):
    assert parse_target(text) == expected


@pytest.mark.parametrize("text", [None, "", "as soon as possible", "mid 2027", "04/05/2027"])
def test_unclear_targets_are_not_guessed(text):
    assert parse_target(text) is None
    assert check_schedule(10, text)["meets_target"] is None


def test_overrun_is_detected():
    start = date(2026, 12, 20)
    assert check_schedule(40, "Q4 2027", start)["meets_target"] is True
    late = check_schedule(60, "Q4 2027", start)
    assert late["meets_target"] is False
    assert late["estimated_finish_month"] == "February 2028"


def test_critic_requires_the_overrun_to_be_stated():
    late = check_schedule(60, "Q4 2027", date(2026, 12, 20))

    def review(text):
        bod = BODDocument(title="t", sections=[BODSection(title=t, body=f"Cost USD 1,000,000, cooling 500 kW. {text}")
                                               for t in BOD_SECTIONS])
        return critic.check_bod(bod, 1_000_000, 500.0, late)

    assert any("February 2028" in i for i in review("The project meets the Q4 2027 target."))
    assert review("Completion is expected in February 2028, after the target.") == []


def test_overrun_is_shown_in_the_report(form_event):
    form_event["project"]["target_completion"] = "January 2020"
    body = json.loads(process_request(form_event)["body"])
    assert body["meets_target_date"] is False
    cells = [c.text for t in Document(body["output_uri"]).tables for r in t.rows for c in r.cells]
    assert "January 2020" in cells and "No - estimated finish is after the target" in cells
