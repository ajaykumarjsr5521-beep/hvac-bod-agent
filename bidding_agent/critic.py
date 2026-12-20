"""Critic = deterministic engineering checks + a model review.

The automated checks catch the errors a model reviewer tends to miss
(unit conversions, missing sections). Either failing rejects the output.
"""
from __future__ import annotations

import re
from typing import Any

from bidding_agent.schemas import BODDocument, CriticVerdict, LoadEstimate, ProjectInput
from bidding_agent.tools import KW_PER_TON, rule_of_thumb

PLACEHOLDER = re.compile(r"\[(tbd|insert|xx+|placeholder)[^\]]*\]|lorem ipsum|\bTBD\b", re.I)

NUMBER = re.compile(r"\d+(?:\.\d+)?")


def _mentions(text: str, value: float, tolerance: float) -> bool:
    """True if `value` appears as a whole number in the text, with or without
    thousands separators (1518, 1,518.0 and 1 518 all match 1518.0)."""
    no_commas = re.sub(r"(?<=\d),(?=\d)", "", text)
    no_spaces = re.sub(r"(?<=\d)\s(?=\d{3}(?!\d))", "", no_commas)
    return any(abs(float(n) - value) <= tolerance for t in (no_commas, no_spaces) for n in NUMBER.findall(t))


def check_loads(loads: LoadEstimate, project: ProjectInput) -> list[str]:
    issues: list[str] = []
    expected_tons = loads.cooling_load_kw / KW_PER_TON
    if abs(loads.cooling_tons - expected_tons) > max(1.0, 0.05 * expected_tons):
        issues.append(f"cooling_tons {loads.cooling_tons} does not match {loads.cooling_load_kw} kW "
                      f"/ 3.517 = {expected_tons:.1f} TR.")
    ref = rule_of_thumb(project.building_type, project.gross_area_m2, project.location, project.occupants)
    ratio = loads.cooling_load_kw / ref["cooling_load_kw"] if ref["cooling_load_kw"] else 1
    if not 0.5 <= ratio <= 2.0:
        issues.append(f"Cooling load {loads.cooling_load_kw} kW is {ratio:.1f}x the rule-of-thumb "
                      f"value ({ref['cooling_load_kw']} kW); justify or correct it.")
    w_m2 = loads.cooling_load_kw * 1000 / project.gross_area_m2
    if project.building_type.lower() != "data center" and not 40 <= w_m2 <= 350:
        issues.append(f"Cooling intensity {w_m2:.0f} W/m2 is outside the plausible 40-350 W/m2 range.")
    if loads.ventilation_l_s <= 0:
        issues.append("Ventilation rate is missing or zero.")
    if loads.heating_load_kw < 0:
        issues.append("Heating load cannot be negative.")
    return issues


def check_bod(bod: BODDocument, cost_total: float, cooling_kw: float,
              schedule: dict[str, Any] | None = None) -> list[str]:
    issues: list[str] = []
    missing = bod.missing_sections()
    if missing:
        issues.append("Missing sections: " + ", ".join(missing))
    text = " ".join(s.body + " " + " ".join(s.bullets) for s in bod.sections)
    if PLACEHOLDER.search(text):
        issues.append("Document contains placeholder text.")
    for s in bod.sections:
        if len((s.body + " " + " ".join(s.bullets)).split()) < 5:
            issues.append(f"Section '{s.title}' is too thin to be useful.")
    if not _mentions(text, cost_total, 0.5):
        issues.append(f"Cost total {cost_total:,.0f} from the estimate does not appear in the BOD.")
    if not _mentions(text, cooling_kw, 0.05):
        issues.append(f"Cooling load {cooling_kw:g} kW from the load estimate does not appear in the BOD.")
    if schedule and schedule["meets_target"] is False and schedule["estimated_finish_month"] not in text:
        issues.append(f"The target completion ({schedule['target_completion']}) is not met. Say so and state the "
                      f"estimated finish, {schedule['estimated_finish_month']}.")
    return issues


def combine(auto_issues: list[str], model: CriticVerdict) -> CriticVerdict:
    issues = auto_issues + [i for i in model.issues if i not in auto_issues]
    approved = model.approved and not auto_issues
    feedback = model.feedback
    if auto_issues:
        feedback = ("Automated checks failed: " + " ".join(auto_issues) + " " + feedback).strip()
    return CriticVerdict(approved=approved, issues=issues, feedback=feedback)
