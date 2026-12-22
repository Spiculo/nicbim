# SPDX-License-Identifier: GPL-3.0-or-later
"""W5.4: key and key-schedule columns in a normal schedule."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def wall():
    assert call("new_project", "Keys")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    return call("create_wall", l1, wall_type, 0, 0, 4, 0, 3.0)["guid"]


def test_key_columns_show_the_applied_key(wall):
    saved = call("save_key_schedule", "fire", "Fire rating",
                 json.dumps({"FR60": {"Pset_WallCommon": {"FireRating": "60"}}}))
    assert saved["ok"], saved
    assert call("apply_key", "fire", "FR60", json.dumps([wall]))["ok"]
    fields = call("schedule_fields", "IfcWall")["fields"]
    assert any(f["key"] == "info:key" and f["label"] == "Key" for f in fields)
    scheme = {"name": "Keys", "classes": ["IfcWall"],
              "fields": [{"source": "info", "name": "key"},
                         {"source": "info", "name": "key_schedule"},
                         {"source": "attribute", "name": "Name"}]}
    data = call("schedule", json.dumps(scheme))
    assert data["ok"], data
    keys = [c["key"] for c in data["columns"]]
    row = next(r for r in data["rows"] if wall in r["guids"])
    values = dict(zip(keys, row["values"]))
    assert values["info:key"] == "FR60"
    assert values["info:key_schedule"] == "Fire rating"
    # a wall without a key stays empty instead of failing
    other = call("create_wall", call("storeys")["storeys"][0]["guid"],
                 call("wall_types")["types"][0]["guid"], 6, 0, 10, 0, 3.0)["guid"]
    data = call("schedule", json.dumps(scheme))
    row = next(r for r in data["rows"] if other in r["guids"])
    values = dict(zip([c["key"] for c in data["columns"]], row["values"]))
    assert values["info:key"] in (None, "")
    assert call("clear_key", json.dumps([wall]))["ok"]
    data = call("schedule", json.dumps(scheme))
    row = next(r for r in data["rows"] if wall in r["guids"])
    assert dict(zip([c["key"] for c in data["columns"]], row["values"]))["info:key"] in (None, "")
