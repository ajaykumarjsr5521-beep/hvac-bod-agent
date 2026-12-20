"""Tools available to the ReAct agents.

`hvac_rule_of_thumb` is a deterministic engineering check the agent can call
to sanity-check its own numbers. It is also used by the critic and by mock mode.
"""
from __future__ import annotations

import json

from langchain_core.tools import tool

# Cooling intensity in W/m2 by building type (early-stage, conditioned floor area).
COOLING_W_PER_M2 = {
    "office": 110, "school": 120, "hospital": 160, "retail": 140,
    "hotel": 100, "residential": 80, "data center": 600, "laboratory": 200,
    "warehouse": 50, "restaurant": 220,
}
HEATING_RATIO = {"hot": 0.25, "temperate": 0.6, "cold": 1.0}
# Outdoor air per person, L/s (ASHRAE 62.1-style default including area component).
OA_L_S_PER_PERSON = {"office": 8.5, "school": 7.5, "hospital": 12.0, "retail": 9.0}
DEFAULT_DENSITY_M2_PER_PERSON = {"office": 10, "school": 4, "hospital": 12, "retail": 7}

KW_PER_TON = 3.517
HOT_HINTS = ("india", "dubai", "uae", "singapore", "phoenix", "mumbai", "chennai", "texas", "florida", "saudi")
COLD_HINTS = ("canada", "chicago", "minneapolis", "norway", "sweden", "moscow", "alaska", "finland")


def climate_band(location: str) -> str:
    loc = location.lower()
    if any(h in loc for h in HOT_HINTS):
        return "hot"
    if any(h in loc for h in COLD_HINTS):
        return "cold"
    return "temperate"


def rule_of_thumb(building_type: str, area_m2: float, location: str, occupants: int | None = None) -> dict:
    bt = building_type.lower().strip()
    w_m2 = COOLING_W_PER_M2.get(bt, 120)
    band = climate_band(location)
    climate_factor = {"hot": 1.15, "temperate": 1.0, "cold": 0.85}[band]
    cooling_kw = area_m2 * w_m2 * climate_factor / 1000
    heating_kw = cooling_kw * HEATING_RATIO[band]
    people = occupants or int(area_m2 / DEFAULT_DENSITY_M2_PER_PERSON.get(bt, 10))
    vent = people * OA_L_S_PER_PERSON.get(bt, 8.5)
    return {
        "cooling_load_kw": round(cooling_kw, 1),
        "heating_load_kw": round(heating_kw, 1),
        "cooling_tons": round(cooling_kw / KW_PER_TON, 1),
        "ventilation_l_s": round(vent, 0),
        "climate_band": band,
        "basis": f"{w_m2} W/m2 x {climate_factor} climate factor, {people} occupants",
    }


@tool
def hvac_rule_of_thumb(building_type: str, area_m2: float, location: str, occupants: int | None = None) -> str:
    """Return rule-of-thumb cooling/heating loads (kW), tons and ventilation (L/s)
    for a building. Use it to sanity-check detailed estimates."""
    return json.dumps(rule_of_thumb(building_type, area_m2, location, occupants))


@tool
def convert_kw_to_tons(kw: float) -> float:
    """Convert a thermal load in kW to refrigeration tons."""
    return round(kw / KW_PER_TON, 2)


def web_search_tool(max_results: int = 3):
    """Tavily search, imported lazily so mock mode needs no API key."""
    from langchain_tavily import TavilySearch

    return TavilySearch(max_results=max_results)
