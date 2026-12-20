import pytest

from bidding_agent import critic
from bidding_agent.schemas import BOD_SECTIONS, BODDocument, BODSection, CriticVerdict, LoadEstimate, ProjectInput
from bidding_agent.tools import rule_of_thumb

PROJECT = ProjectInput(building_type="office", location="Pune, India", gross_area_m2=10000, floors=5)


def _loads(**over):
    ref = rule_of_thumb("office", 10000, "Pune, India")
    base = dict(cooling_load_kw=ref["cooling_load_kw"], heating_load_kw=ref["heating_load_kw"],
                cooling_tons=ref["cooling_tons"], ventilation_l_s=ref["ventilation_l_s"], method="area")
    return LoadEstimate(**{**base, **over})


def test_good_loads_pass():
    assert critic.check_loads(_loads(), PROJECT) == []


def test_ton_conversion_error_caught():
    issues = critic.check_loads(_loads(cooling_tons=1000), PROJECT)
    assert any("3.517" in i for i in issues)


def test_implausible_load_caught():
    issues = critic.check_loads(_loads(cooling_load_kw=50, cooling_tons=14.2), PROJECT)
    assert any("rule-of-thumb" in i for i in issues)


def test_bod_missing_sections_and_placeholders():
    bod = BODDocument(title="t", sections=[BODSection(title="Project Overview", body="Cost is [TBD] for now ok")])
    issues = critic.check_bod(bod, 1_000_000, 500.0)
    assert any("Missing sections" in i for i in issues)
    assert any("placeholder" in i for i in issues)


def test_bod_complete_passes():
    secs = [BODSection(title=t, body="Total installed cost is USD 1,000,000 for a 500 kW plant.")
            for t in BOD_SECTIONS]
    assert critic.check_bod(BODDocument(title="t", sections=secs), 1_000_000, 500.0) == []


def test_auto_failure_overrides_model_approval():
    v = critic.combine(["bad units"], CriticVerdict(approved=True))
    assert not v.approved and "bad units" in v.feedback


def _bod(body):
    return BODDocument(title="t", sections=[BODSection(title=t, body=body) for t in BOD_SECTIONS])


@pytest.mark.parametrize("load", ["1518 kW", "1,518 kW", "1,518.0 kW", "1 518 kW"])
def test_bod_number_formats_accepted(load):
    assert critic.check_bod(_bod(f"Total cost is USD 3,120,000 and peak cooling is {load}."), 3_120_000, 1518.0) == []


def test_bod_wrong_numbers_still_caught():
    # 11518 and 13120000 contain the right digits but are different numbers.
    issues = critic.check_bod(_bod("Total cost is USD 13,120,000 and cooling is 11,518 kW."), 3_120_000, 1518.0)
    assert any("Cost total" in i for i in issues)
    assert any("Cooling load" in i for i in issues)


@pytest.mark.parametrize("line", ["2 x 225 TR Water-Cooled Centrifugal Chillers (N+1 configuration)",
                                  "Two Centrifugal Chillers (each 200 TR capacity with N+1 configuration)",
                                  "3 x 130 TR VRF outdoor units (N+1)"])
def test_false_n_plus_1_is_caught(line):
    assert any("N+1" in i for i in critic.check_redundancy([line], 412.3))


def test_n_plus_1_claim_in_the_text_is_compared_with_the_schedule():
    assert critic.check_redundancy(["2 x 225 TR Centrifugal Chillers", "The N+1 water-cooled chiller plant"], 412.3)


@pytest.mark.parametrize("lines", [["3 x 225 TR Centrifugal Chillers (N+1)"], ["2 x 225 TR Centrifugal Chillers"],
                                   ["2 x 225 TR Centrifugal Chillers", "2 x 35 kW PAC units (N+1) for server room"]])
def test_valid_redundancy_passes(lines):
    assert critic.check_redundancy(lines, 412.3) == []


SELECTED = ["3 x 250 TR Water-Cooled Screw Chillers (N+1)", "3 x 300 TR Cooling Towers", "2 x 60 kW PAC units"]


@pytest.mark.parametrize("line", [
    "3 x 300 TR Water-Cooled Screw Chillers in N+1 configuration",
    "The central plant utilizes three 300 TR water-cooled screw chillers",
    "Chillers: 4 x 250 TR screw chillers",
])
def test_plant_that_was_not_priced_is_caught(line):
    assert any("3 x 250 TR" in i for i in critic.check_plant_matches([line], SELECTED))


@pytest.mark.parametrize("line", [
    "Three 250 TR water-cooled screw chillers in N+1",
    "Two 250 TR chillers carry the peak load with one on standby",
    "3 x 350 TR cooling towers serve the chiller plant",
    "Peak cooling load is 448.7 TR, met by the chiller plant",
    "2 x 60 kW precision units",
])
def test_selected_plant_passes(line):
    assert critic.check_plant_matches([line], SELECTED) == []


def test_plant_check_needs_a_sized_selection():
    assert critic.check_plant_matches(["3 x 300 TR chillers"], ["Water-cooled chillers"]) == []
