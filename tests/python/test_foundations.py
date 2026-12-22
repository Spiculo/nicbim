# SPDX-License-Identifier: GPL-3.0-or-later
"""W3.4: pad, strip and raft foundations."""
import json

import ifcopenshell.util.element
import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def level():
    assert call("new_project", "Foundations")["ok"]
    return call("storeys")["storeys"][0]["guid"]


def test_pad_strip_and_raft_foundations(level):
    pad = call("create_pad_foundation", level, 2, 2, 2.0, 2.0, 0.5, "Concrete")
    assert pad["ok"], pad
    assert pad["area"] == pytest.approx(4.0)
    footing = b._model.by_guid(pad["guid"])
    assert footing.is_a("IfcFooting") and footing.Representation is not None
    assert ifcopenshell.util.element.get_material(footing) is not None
    strip = call("create_strip_foundation", level, 0, 6, 6, 6, 0.6, 0.4)
    assert strip["ok"], strip
    assert strip["area"] == pytest.approx(3.6)
    raft = call("create_raft_foundation", level,
                json.dumps([[0, 0], [10, 0], [10, 8], [0, 8]]), 0.3)
    assert raft["ok"], raft
    assert raft["area"] == pytest.approx(80.0)
    listed = call("foundations", level)["foundations"]
    assert len(listed) == 3
    assert {row["kind"] for row in listed} == {"pad", "strip", "raft"}
    assert next(row for row in listed if row["kind"] == "strip")["length"] == pytest.approx(6.0)
    assert call("delete_foundation", pad["guid"])["ok"]
    assert len(call("foundations", level)["foundations"]) == 2
    assert call("undo")["ok"]
    assert len(call("foundations", level)["foundations"]) == 3


def test_foundations_refuse_bad_input(level):
    assert not call("create_pad_foundation", "missing", 0, 0)["ok"]
    assert not call("create_pad_foundation", level, 0, 0, 0.0, 1.0)["ok"]
    assert not call("create_strip_foundation", level, 0, 0, 0, 0)["ok"]
    assert not call("create_raft_foundation", level, json.dumps([[0, 0], [1, 1]]))["ok"]
    assert not call("delete_foundation", level)["ok"]


def test_foundation_rebar_and_a_foundation_schedule(level):
    pad = call("create_pad_foundation", level, 2, 2, 2.0, 2.0, 0.5, "Concrete")["guid"]
    call("create_strip_foundation", level, 0, 6, 6, 6, 0.6, 0.4)
    bars = call("reinforce_foundation", pad, 0.05, 0.016, 0.4, "F1")
    assert bars["ok"], bars
    assert bars["count"] == 12 and bars["direction"] == "bottom"
    assert len(call("rebar", pad)["bars"]) == 12
    schedule = call("foundation_schedule", level)
    assert schedule["ok"], schedule
    assert schedule["totals"]["count"] == 2
    assert schedule["totals"]["volume"] == pytest.approx(4.0 * 0.5 + 3.6 * 0.4)
    pad_row = next(row for row in schedule["rows"] if row["kind"] == "pad")
    assert pad_row["count"] == 1 and pad_row["volume"] == pytest.approx(2.0)
    both = call("reinforce_foundation", pad, 0.05, 0.016, 0.4, "F1", "Steel", "both")
    assert both["ok"] and both["count"] == 24
    assert call("undo")["ok"]
    assert len(call("rebar", pad)["bars"]) == 12
    assert not call("reinforce_foundation", "missing")["ok"]
    assert not call("reinforce_foundation", pad, 0.05, 0.016, 0.4, "F1", "Steel", "side")["ok"]
