"""Testes unitários para utils/title_equivalences.json."""

import json
from pathlib import Path


def test_title_equivalences_json():
    json_path = Path("utils/title_equivalences.json")
    assert json_path.exists(), "title_equivalences.json should exist"

    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    assert "safe_expansions" in data
    assert "ambiguous_or_contextual" in data
    assert "false_title_equivalences" in data

    safe = data["safe_expansions"]
    assert safe["DR"] == "DOUTOR"
    assert safe["PROF"] == "PROFESSOR"
    assert safe["CEL"] == "CORONEL"
    assert safe["PRES"] == "PRESIDENTE"
    assert safe["GOV"] == "GOVERNADOR"
    assert safe["ENG"] == "ENGENHEIRO"

    ambiguous = data["ambiguous_or_contextual"]
    assert ambiguous["PE"]["allow_global_replacement"] is False
    assert ambiguous["MAR"]["allow_global_replacement"] is False
    assert ambiguous["SEN"]["allow_global_replacement"] is False
    assert ambiguous["D"]["allow_global_replacement"] is False
