# SPDX-License-Identifier: GPL-3.0-or-later
"""W5.6: matchlines with labels."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def test_a_matchline_has_a_label_and_can_be_deleted():
    assert call("new_project", "Matchlines")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    r = call("create_matchline", level, 0, 5, 10, 5, "A-A")
    assert r["ok"], r
    listed = call("matchlines", level)["matchlines"]
    assert listed[0]["text"] == "A-A"
    assert listed[0]["points"] == [[0, 5], [10, 5]]
    assert call("delete_matchline", r["guid"])["ok"]
    assert not call("matchlines", level)["matchlines"]
    assert call("undo")["ok"]
    assert call("matchlines", level)["matchlines"][0]["guid"] == r["guid"]


def test_matchlines_refuse_bad_input():
    assert call("new_project", "Matchlines")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    assert not call("create_matchline", level, 0, 0, 0, 0, "Bad")["ok"]
    assert not call("create_matchline", "missing", 0, 0, 1, 1, "Bad")["ok"]
    assert not call("delete_matchline", level)["ok"]
