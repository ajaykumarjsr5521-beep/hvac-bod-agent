"""Pydantic models for every structured hand-off between nodes."""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class CompanyInfo(BaseModel):
    name: str = "Your Engineering Firm"
    address: str | None = None
    contact_person: str | None = None
    email: str | None = None
    phone: str | None = None


class ProjectInput(BaseModel):
    """Project brief, from the form or extracted from a requirements PDF."""

    project_name: str = "Untitled Project"
    building_type: str = Field(..., description="e.g. office, hospital, school, retail, data center")
    location: str = Field(..., description="City and country")
    climate_zone: str | None = None
    gross_area_m2: float = Field(..., gt=0)
    floors: int = Field(1, ge=1)
    occupants: int | None = None
    budget_usd: float | None = None
    target_completion: str | None = None
    special_requirements: list[str] = Field(default_factory=list)
    notes: str | None = None


class DesignCondition(BaseModel):
    name: str = Field(..., description="e.g. outdoor summer dry bulb, indoor cooling setpoint")
    value: str = Field(..., description="Value with units")


class ProjectContext(BaseModel):
    summary: str
    # A list, not a dict: strict structured output does not accept free-form objects.
    design_conditions: list[DesignCondition] = Field(default_factory=list)
    key_constraints: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)


class LoadEstimate(BaseModel):
    cooling_load_kw: float
    heating_load_kw: float
    cooling_tons: float
    ventilation_l_s: float
    method: str
    assumptions: list[str] = Field(default_factory=list)
    calculation_steps: list[str] = Field(default_factory=list)


class HVACSystem(BaseModel):
    system_type: str
    description: str
    primary_equipment: list[str]
    rationale: str
    efficiency_notes: str = ""


class CostLine(BaseModel):
    item: str
    amount_usd: float


class CostEstimate(BaseModel):
    system_type: str = Field(..., description="Must match the selected system")
    total_usd: float
    cost_per_m2_usd: float
    breakdown: list[CostLine]
    within_budget: bool | None = None
    notes: str = ""


class TimelinePhase(BaseModel):
    phase: str
    weeks: float


class TimelineEstimate(BaseModel):
    system_type: str = Field(..., description="Must match the selected system")
    total_weeks: float
    phases: list[TimelinePhase]
    notes: str = ""


class CriticVerdict(BaseModel):
    approved: bool
    issues: list[str] = Field(default_factory=list)
    feedback: str = ""


BOD_SECTIONS: tuple[str, ...] = (
    "Project Overview",
    "Design Criteria",
    "Applicable Codes and Standards",
    "Load Summary",
    "Recommended HVAC System",
    "Equipment Schedule",
    "Ventilation and Indoor Air Quality",
    "Energy Efficiency and Sustainability",
    "Controls and Building Automation",
    "Cost Estimate",
    "Project Timeline",
    "Assumptions and Exclusions",
    "Conclusion",
)


class BODSection(BaseModel):
    title: str
    body: str
    bullets: list[str] = Field(default_factory=list)

    @field_validator("title")
    @classmethod
    def _clean_title(cls, v: str) -> str:
        """Models often return "1. Project Overview". The report adds its own numbers, and
        the critic and the report tables match on the exact title."""
        v = re.sub(r"^\s*(?:section\s+)?\d+\s*[.):-]\s*", "", v, flags=re.I).strip()
        return next((t for t in BOD_SECTIONS if t.lower() == v.lower()), v)


class BODDocument(BaseModel):
    title: str
    sections: list[BODSection]

    def missing_sections(self) -> list[str]:
        have = {s.title.strip().lower() for s in self.sections}
        return [t for t in BOD_SECTIONS if t.lower() not in have]


Stage = Literal["load", "bod"]
