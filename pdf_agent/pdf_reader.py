"""PDF Reader Agent: requirements PDF -> text -> ProjectInput."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pdfplumber

from bidding_agent import prompts
from bidding_agent.llm import LLMClient
from bidding_agent.schemas import ProjectInput

log = logging.getLogger(__name__)
MAX_CHARS = 60_000  # keep the prompt within a sensible budget


def extract_text(pdf_path: str | Path) -> str:
    parts: list[str] = []
    with pdfplumber.open(pdf_path) as pdf:
        for i, page in enumerate(pdf.pages, 1):
            text = page.extract_text() or ""
            for table in page.extract_tables():
                text += "\n" + "\n".join(" | ".join(c or "" for c in row) for row in table)
            if text.strip():  # no marker for blank pages, so image-only PDFs yield ""
                parts.append(f"--- page {i} ---\n{text}")
    full = "\n".join(parts)
    if len(full) > MAX_CHARS:
        log.warning("PDF text truncated from %d to %d chars", len(full), MAX_CHARS)
    return full[:MAX_CHARS]


def pdf_to_project(llm: LLMClient, pdf_path: str | Path) -> dict[str, Any]:
    text = extract_text(pdf_path)
    if not text.strip():
        raise ValueError("No extractable text in PDF (scanned image PDFs are not supported).")
    project = llm.structured("pdf_extract", prompts.PDF_EXTRACT, {"pdf_text": text}, ProjectInput)
    return project.model_dump(exclude_none=True)


def merge_inputs(from_pdf: dict[str, Any], from_form: dict[str, Any] | None) -> dict[str, Any]:
    """Form values the user typed win over values extracted from the PDF."""
    merged = dict(from_pdf)
    for k, v in (from_form or {}).items():
        if v not in (None, "", [], {}):
            merged[k] = v
    return ProjectInput(**merged).model_dump()
