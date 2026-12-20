import json

import pytest

from pdf_agent.pdf_reader import extract_text, merge_inputs


def _make_pdf(path, text):
    reportlab = pytest.importorskip("reportlab.pdfgen.canvas")
    c = reportlab.Canvas(str(path))
    for i, line in enumerate(text.splitlines()):
        c.drawString(72, 750 - 16 * i, line)
    c.save()


def test_extract_text(tmp_path):
    pdf = tmp_path / "req.pdf"
    _make_pdf(pdf, "Project: Lakeside Clinic\nBuilding type: hospital\nArea: 8,000 m2")
    text = extract_text(pdf)
    assert "Lakeside Clinic" in text and "hospital" in text


def test_form_values_override_pdf():
    merged = merge_inputs(
        {"building_type": "office", "location": "Pune, India", "gross_area_m2": 5000, "budget_usd": 1e6},
        {"budget_usd": 2e6, "notes": ""},
    )
    assert merged["budget_usd"] == 2e6
    assert merged["building_type"] == "office"


def test_pdf_event_end_to_end(tmp_path, form_event):
    from services.lambda_services import process_request

    pdf = tmp_path / "req.pdf"
    _make_pdf(pdf, "Office building in Pune, 5000 m2, 4 floors")
    form_event.pop("project")
    form_event["pdf_uri"] = str(pdf)
    resp = process_request(form_event)
    assert resp["statusCode"] == 200, resp["body"]


def test_image_only_pdf_is_rejected(tmp_path, form_event):
    from services.lambda_services import process_request

    canvas = pytest.importorskip("reportlab.pdfgen.canvas")
    pdf = tmp_path / "scan.pdf"
    c = canvas.Canvas(str(pdf))
    c.rect(50, 50, 200, 200, fill=1)
    c.save()
    assert extract_text(pdf) == ""
    form_event.pop("project")
    form_event["pdf_uri"] = str(pdf)
    resp = process_request(form_event)
    assert resp["statusCode"] == 422
    assert json.loads(resp["body"])["error_code"] == "PDF_EXTRACTION_FAILED"
