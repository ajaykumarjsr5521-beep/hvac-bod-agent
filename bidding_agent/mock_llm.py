"""Deterministic offline stand-in for the model.

Produces plausible, input-driven outputs so the whole pipeline, critic loop,
token logging and Word rendering can be run and tested without API keys.

Set MOCK_INJECT_LOAD_ERROR=1 to make the first load estimate internally
inconsistent, which demonstrates the critic rejecting it and the retry.
"""
from __future__ import annotations

import json
import os
from typing import Any

from bidding_agent import schemas as S
from bidding_agent.tools import rule_of_thumb
from services.token_tracker import TokenTracker

SYSTEM_LIBRARY = {
    "data center": ("In-row cooling with chilled water and economiser",
                    ["Air-cooled chillers with free cooling", "In-row CRAH units", "Hot-aisle containment"]),
    "hospital": ("Central chilled-water plant with dedicated outdoor air and HEPA-filtered AHUs",
                 ["Water-cooled centrifugal chillers", "Dedicated outdoor air system (DOAS)",
                  "AHUs with HEPA filtration"]),
    "_large": ("Central chilled-water plant with VAV air handling",
               ["Water-cooled chillers", "Cooling towers", "VAV air handling units", "Condensing boilers"]),
    "_small": ("Variable refrigerant flow (VRF) with dedicated outdoor air system",
               ["VRF heat-recovery outdoor units", "Ducted and cassette indoor units", "DOAS with energy recovery"]),
}


class MockLLMClient:
    def __init__(self, tracker: TokenTracker) -> None:
        self.tracker = tracker
        self.inject_load_error = os.getenv("MOCK_INJECT_LOAD_ERROR", "0") == "1"

    # Same interface as ChatModelClient ---------------------------------------
    def structured(self, task, system, payload, schema):
        return self._answer(task, system, payload, schema)

    def react(self, task, system, payload, schema, tools=()):
        return self._answer(task, system, payload, schema)

    # -------------------------------------------------------------------------
    def _answer(self, task: str, system: str, payload: dict[str, Any], schema):
        handler = getattr(self, f"_{task}")
        result = handler(payload)
        # Rough token estimate (4 chars per token) so logging is exercised.
        self.tracker.record(task, (len(system) + len(json.dumps(payload, default=str))) // 4,
                            len(result.model_dump_json()) // 4)
        return schema.model_validate(result.model_dump())

    def _pdf_extract(self, p):
        text = p.get("pdf_text", "")
        return S.ProjectInput(project_name="Extracted Project", building_type="office",
                              location="Pune, India", gross_area_m2=5000, floors=4,
                              notes=text[:200] or None)

    def _context(self, p):
        pr = S.ProjectInput(**p["project"])
        band = rule_of_thumb(pr.building_type, pr.gross_area_m2, pr.location)["climate_band"]
        return S.ProjectContext(
            summary=f"{pr.floors}-storey {pr.building_type} of {pr.gross_area_m2:,.0f} m2 in {pr.location}.",
            design_conditions=[S.DesignCondition(name="Climate band", value=band),
                               S.DesignCondition(name="Indoor cooling", value="24 C / 50% RH"),
                               S.DesignCondition(name="Indoor heating", value="21 C")],
            key_constraints=pr.special_requirements or ["None stated"],
            assumptions=["Conditioned area equals gross area", "Standard occupancy schedule"],
        )

    def _load_estimation(self, p):
        pr = S.ProjectInput(**p["project"])
        r = rule_of_thumb(pr.building_type, pr.gross_area_m2, pr.location, pr.occupants)
        tons = r["cooling_tons"]
        if self.inject_load_error and not p.get("critic_feedback"):
            tons = round(tons * 3, 1)  # deliberate unit error for the critic to catch
        return S.LoadEstimate(
            cooling_load_kw=r["cooling_load_kw"], heating_load_kw=r["heating_load_kw"],
            cooling_tons=tons, ventilation_l_s=r["ventilation_l_s"],
            method="Area-based W/m2 method with climate adjustment",
            assumptions=[r["basis"]],
            calculation_steps=[f"Cooling = area x intensity = {r['cooling_load_kw']} kW",
                               f"Tons = kW / 3.517 = {tons}"],
        )

    def _system_selection(self, p):
        pr = S.ProjectInput(**p["project"])
        key = pr.building_type.lower()
        if key not in SYSTEM_LIBRARY:
            key = "_large" if p["loads"]["cooling_tons"] > 150 else "_small"
        name, equip = SYSTEM_LIBRARY[key]
        return S.HVACSystem(system_type=name, description=f"{name} serving all floors.",
                            primary_equipment=equip,
                            rationale=f"Suits a {p['loads']['cooling_tons']} TR {pr.building_type} load.",
                            efficiency_notes="High part-load efficiency; variable-speed drives throughout.")

    def _cost(self, p):
        pr = S.ProjectInput(**p["project"])
        sysname = p["system"]["system_type"]
        rate = 260 if "chilled" in sysname.lower() else 210
        total = pr.gross_area_m2 * rate
        split = [("Equipment", 0.45), ("Ductwork and piping", 0.25), ("Controls", 0.10),
                 ("Installation labour", 0.15), ("Testing and commissioning", 0.05)]
        return S.CostEstimate(system_type=sysname, total_usd=round(total, -3), cost_per_m2_usd=rate,
                              breakdown=[S.CostLine(item=i, amount_usd=round(total * f, -2)) for i, f in split],
                              within_budget=(total <= pr.budget_usd) if pr.budget_usd else None,
                              notes="Order-of-magnitude estimate, +/-25%.")

    def _timeline(self, p):
        pr = S.ProjectInput(**p["project"])
        scale = max(1.0, pr.gross_area_m2 / 5000)
        phases = [("Detailed design", 6), ("Procurement", 10), ("Installation", 12 * scale),
                  ("Testing and commissioning", 3)]
        return S.TimelineEstimate(system_type=p["system"]["system_type"],
                                  total_weeks=round(sum(w for _, w in phases), 1),
                                  phases=[S.TimelinePhase(phase=n, weeks=round(w, 1)) for n, w in phases],
                                  notes="Procurement assumes standard lead times.")

    def _critic(self, p):
        return S.CriticVerdict(approved=True, feedback="Reads professionally; no issues beyond automated checks.")

    _critic_load = _critic_bod = _critic

    def _bod(self, p):
        pr, ld, sy = p["project"], p["loads"], p["system"]
        co, tl, comp = p["cost"], p["timeline"], p["company"]
        sched = tl["schedule"]
        late = "" if sched["meets_target"] is not False else (
            f" The target completion of {sched['target_completion']} is not met; "
            f"the estimated finish is {sched['estimated_finish_month']}.")
        body = {
            "Project Overview": f"{comp['name']} presents this Basis of Design for {pr['project_name']}, "
                                f"a {pr['floors']}-storey {pr['building_type']} in {pr['location']}.",
            "Design Criteria": "Indoor 24 C / 50% RH for cooling and 21 C for heating.",
            "Applicable Codes and Standards": "ASHRAE 62.1, ASHRAE 90.1, ASHRAE 55 and applicable local codes.",
            "Load Summary": f"Peak cooling {ld['cooling_load_kw']} kW ({ld['cooling_tons']} TR); "
                            f"heating {ld['heating_load_kw']} kW; outdoor air {ld['ventilation_l_s']} L/s.",
            "Recommended HVAC System": f"{sy['system_type']}. {sy['rationale']}",
            "Equipment Schedule": "Principal equipment is listed below.",
            "Ventilation and Indoor Air Quality": "Outdoor air per ASHRAE 62.1 with MERV 13 filtration.",
            "Energy Efficiency and Sustainability": sy.get("efficiency_notes") or "Variable-speed drives.",
            "Controls and Building Automation": "BACnet BMS with demand-controlled ventilation and trend logging.",
            "Cost Estimate": f"Estimated installed cost USD {co['total_usd']:,.0f} "
                             f"(USD {co['cost_per_m2_usd']}/m2).",
            "Project Timeline": f"Approximately {tl['total_weeks']} weeks from design to handover.{late}",
            "Assumptions and Exclusions": "Excludes builder's work, utility connection fees and taxes.",
            "Conclusion": f"The proposed {sy['system_type']} meets the project's comfort, efficiency and "
                          f"budget objectives.{late}",
        }
        bullets = {"Equipment Schedule": sy["primary_equipment"]}
        return S.BODDocument(title=f"Basis of Design - {pr['project_name']}",
                             sections=[S.BODSection(title=t, body=body[t], bullets=bullets.get(t, []))
                                       for t in S.BOD_SECTIONS])
