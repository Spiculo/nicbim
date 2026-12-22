# SPDX-License-Identifier: GPL-3.0-or-later
"""W5.7: free-form legend views placed on sheets."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def test_a_legend_view_is_a_worksheet_placed_on_a_sheet():
    assert call("new_project", "Legends")["ok"]
    r = call("create_legend_view", "Legend view")
    assert r["ok"], r
    assert r["guid"] and r["drawing"]
    assert call("add_annotation", r["guid"], "text", json.dumps([[0, 0]]), "Legend")["ok"]
    sheet = call("add_sheet", "A3", "Test sheet")
    assert sheet["ok"], sheet
    placed = call("place_legend_view", sheet["number"], "Legend view")
    assert placed["ok"], placed
    info = next(s for s in call("sheets")["sheets"] if s["number"] == sheet["number"])
    assert any(v["drawing"] == r["drawing"] for v in info["views"])
    assert call("legend_views")["legend_views"][0]["guid"] == r["guid"]
    assert not call("create_legend_view", "Legend view")["ok"]


def test_legend_views_refuse_bad_input():
    assert call("new_project", "Legends")["ok"]
    assert not call("create_legend_view", "")["ok"]
    assert not call("place_legend_view", "A01", "missing")["ok"]
