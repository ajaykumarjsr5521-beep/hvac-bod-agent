"""Render the structured BOD into a styled Word document."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

BRAND = RGBColor(0x1F, 0x4E, 0x79)


def _shade(cell, hex_fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), hex_fill)
    tc_pr.append(shd)


def _table(doc, header: list[str], rows: list[list[str]], right_cols: tuple[int, ...] = ()) -> None:
    t = doc.add_table(rows=1, cols=len(header))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, h in enumerate(header):
        cell = t.rows[0].cells[i]
        cell.text = ""
        run = cell.paragraphs[0].add_run(h)
        run.bold = True
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        _shade(cell, "1F4E79")
    for r in rows:
        cells = t.add_row().cells
        for i, v in enumerate(r):
            cells[i].text = v
            if i in right_cols:
                cells[i].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
    doc.add_paragraph()


def _long_date(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d %B %Y")


def _setup_styles(doc) -> None:
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(11)
    for name, size in (("Heading 1", 15), ("Heading 2", 12)):
        st = doc.styles[name]
        st.font.name = "Calibri"
        st.font.size = Pt(size)
        st.font.color.rgb = BRAND


def render_bod(state: dict[str, Any], out_path: Path) -> Path:
    bod, project, company = state["bod"], state["project"], state.get("company") or {}
    loads, system, cost, tl = state["loads"], state["system"], state["cost"], state["timeline"]

    doc = Document()
    _setup_styles(doc)

    # Cover block, including the submitting company's details.
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run(bod["title"])
    run.bold, run.font.size, run.font.color.rgb = True, Pt(22), BRAND
    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub.add_run(f"{project['building_type'].title()}  |  {project['location']}  |  "
                f"{project['gross_area_m2']:,.0f} m2").italic = True

    company_rows = [[k, v] for k, v in (
        ("Prepared by", company.get("name")), ("Address", company.get("address")),
        ("Contact", company.get("contact_person")), ("Email", company.get("email")),
        ("Phone", company.get("phone")), ("Date", date.today().strftime("%d %B %Y")),
    ) if v]
    _table(doc, ["Item", "Details"], company_rows)

    for i, sec in enumerate(bod["sections"], 1):
        doc.add_heading(f"{i}. {sec['title']}", level=1)
        doc.add_paragraph(sec["body"])
        for b in sec.get("bullets", []):
            doc.add_paragraph(b, style="List Bullet")

        t = sec["title"].lower()
        if t == "load summary":
            _table(doc, ["Parameter", "Value"], [
                ["Peak cooling load", f"{loads['cooling_load_kw']:,.1f} kW ({loads['cooling_tons']:,.1f} TR)"],
                ["Peak heating load", f"{loads['heating_load_kw']:,.1f} kW"],
                ["Outdoor air", f"{loads['ventilation_l_s']:,.0f} L/s"],
                ["Method", loads["method"]],
            ])
        elif t == "equipment schedule" and not sec.get("bullets"):
            for e in system["primary_equipment"]:
                doc.add_paragraph(e, style="List Bullet")
        elif t == "cost estimate":
            rows = [[c["item"], f"{c['amount_usd']:,.0f}"] for c in cost["breakdown"]]
            rows.append(["Total", f"{cost['total_usd']:,.0f}"])
            _table(doc, ["Item", "USD"], rows, right_cols=(1,))
        elif t == "project timeline":
            rows = [[p["phase"], f"{p['weeks']:g}"] for p in tl["phases"]]
            rows.append(["Total", f"{tl['total_weeks']:g}"])
            _table(doc, ["Phase", "Weeks"], rows, right_cols=(1,))
            sched = tl["schedule"]
            if sched["target_completion"]:
                verdict = {True: "Yes", False: "No - estimated finish is after the target",
                           None: "Not checked - target is not a clear date"}[sched["meets_target"]]
                _table(doc, ["Target date check", "Result"], [
                    ["Assumed start", _long_date(sched["assumed_start"])],
                    ["Estimated finish", _long_date(sched["estimated_finish"])],
                    ["Target completion", sched["target_completion"]],
                    ["Target met", verdict],
                ])

    # Be honest about anything the reviewer could not get fixed.
    final = {c["stage"]: c for c in state.get("critic_log", [])}  # last verdict per stage
    open_items = [c for c in final.values() if not c["approved"]]
    if open_items:
        doc.add_heading("Appendix: Open Review Items", level=1)
        doc.add_paragraph("The automated reviewer raised the following points that were not fully "
                          "resolved. Please review them before issuing this document.")
        for c in open_items:
            for issue in c["issues"]:
                doc.add_paragraph(f"[{c['stage']}] {issue}", style="List Bullet")

    section = doc.sections[0]
    footer = section.footer.paragraphs[0]
    footer.text = f"{company.get('name', '')}  -  Basis of Design  -  {project['project_name']}"
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.runs[0].font.size = Pt(8)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(out_path)
    return out_path
