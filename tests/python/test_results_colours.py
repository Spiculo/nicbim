# SPDX-License-Identifier: GPL-3.0-or-later
"""W9.4: the Structural results purpose colours members by utilisation."""
import json

import pytest

from kimbim import app_bridge as b
from kimbim import graphics


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def test_structural_results_purpose_matches_utilisation():
    assert call("new_project", "Results")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    column_type = call("column_types")["types"][0]["guid"]
    column = call("create_column", l1, column_type, 1, 1, 3.0)["guid"]
    assert call("set_property", json.dumps([column]), "KIMBIM_StructuralResult", "MaxUtilisation",
                json.dumps(1.2))["ok"]
    purposes = graphics.effective("purposes", None)
    assert "Structural results" in purposes
    assert purposes["Structural results"]["overrides"] == "Structural results"
    rules = graphics.effective("override_sets", None)["Structural results"]["rules"]
    element = b._model.by_guid(column)
    facts = graphics._Facts(element)
    assert graphics.matches(rules[0]["when"], element, facts)  # over capacity
    assert graphics.matches(rules[1]["when"], element, facts)  # also above 0.9; the first rule wins
    assert call("set_property", json.dumps([column]), "KIMBIM_StructuralResult", "MaxUtilisation",
                json.dumps(0.8))["ok"]
    facts = graphics._Facts(element)
    assert not graphics.matches(rules[0]["when"], element, facts)
    assert graphics.matches(rules[2]["when"], element, facts)  # working range
