import json

import pytest

from bidding_agent import schemas as S


@pytest.mark.parametrize("model", [S.ProjectInput, S.ProjectContext, S.LoadEstimate, S.HVACSystem, S.CostEstimate,
                                   S.TimelineEstimate, S.CriticVerdict, S.BODDocument])
def test_schema_has_no_free_form_objects(model):
    """OpenAI strict structured output rejects dict fields (open-ended additionalProperties)."""
    assert "additionalProperties" not in json.dumps(model.model_json_schema())


@pytest.mark.parametrize("raw", ["Load Summary", "4. Load Summary", "4) load summary", "Section 4: Load Summary"])
def test_section_title_numbering_is_removed(raw):
    assert S.BODSection(title=raw, body="x").title == "Load Summary"


def test_other_titles_are_kept():
    assert S.BODSection(title="24x7 Server Room", body="x").title == "24x7 Server Room"
