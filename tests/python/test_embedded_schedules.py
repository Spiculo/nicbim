# SPDX-License-Identifier: GPL-3.0-or-later
"""W5.8: an embedded schedule shows the children of the selected parent rows."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def test_embedded_schedule_follows_the_parent_slab():
    assert call("new_project", "Embedded")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    slab_type = call("slab_types")["types"][0]["guid"]
    slab = call("create_slab", level, slab_type,
                json.dumps([[0, 0], [6, 0], [6, 4], [0, 4]]), 0.0)["guid"]
    chair = call("place_object_on_slab", level, "chair", "", 2, 2)["guid"]
    child = call("save_schedule_scheme", json.dumps({
        "name": "Furniture embedded", "classes": ["IfcFurnishingElement"],
        "fields": [{"source": "attribute", "name": "Name"}]}))
    assert child["ok"], child
    parent = call("save_schedule_scheme", json.dumps({
        "name": "Slabs embedded", "classes": ["IfcSlab"],
        "fields": [{"source": "attribute", "name": "Name"}], "embedded": child["id"]}))
    assert parent["ok"], parent
    result = call("embedded_schedule", parent["id"], child["id"], json.dumps([slab]))
    assert result["ok"], result
    assert result["count"] == 1
    assert result["rows"][0]["guids"] == [chair]
    assert call("embedded_schedule", parent["id"], child["id"], json.dumps([]))["count"] == 0
    assert not call("embedded_schedule", parent["id"], "missing", json.dumps([slab]))["ok"]
    assert not call("embedded_schedule", parent["id"], "furniture", "not json")["ok"]
