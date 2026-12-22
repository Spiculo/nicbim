# SPDX-License-Identifier: GPL-3.0-or-later
"""W7.1: the property line exported as the IfcSite footprint boundary."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def parcel():
    assert call("new_project", "Boundary")["ok"]
    r = call("create_parcel", json.dumps([[0, 0, 0], [10, 0, 0], [10, 8, 0], [0, 8, 0]]), "Plot")
    assert r["ok"], r
    return r["guid"]


def test_a_parcel_becomes_the_site_boundary_and_round_trips(parcel, tmp_path):
    assert call("site_boundary")["points"] == []
    r = call("set_site_boundary", parcel)
    assert r["ok"], r
    assert r["area"] == pytest.approx(80.0)
    boundary = call("site_boundary")
    assert boundary["area"] == pytest.approx(80.0) and boundary["perimeter"] == pytest.approx(36.0)
    assert boundary["points"][0] == pytest.approx([0.0, 0.0, 0.0])
    path = tmp_path / "site.ifc"
    assert call("export_ifc", str(path))["ok"]
    assert call("open_model", str(path))["ok"]
    again = call("site_boundary")
    assert again["ok"] and again["area"] == pytest.approx(80.0)
    assert call("clear_site_boundary")["ok"]
    assert call("site_boundary")["points"] == []
    assert not call("clear_site_boundary")["ok"]
    assert call("undo")["ok"]
    assert call("site_boundary")["points"]


def test_site_boundary_refuses_bad_input(parcel):
    assert not call("set_site_boundary", "missing")["ok"]
    assert not call("clear_site_boundary")["ok"] or call("site_boundary")["points"]
