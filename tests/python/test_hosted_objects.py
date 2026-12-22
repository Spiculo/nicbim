# SPDX-License-Identifier: GPL-3.0-or-later
"""W1.4: a library object hosted on a wall face."""
import json

import ifcopenshell.util.element
import ifcopenshell.util.placement
import ifcopenshell.util.unit
import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def wall():
    assert call("new_project", "Hosted")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    return call("create_wall", level, wall_type, 0, 0, 6, 0, 3.0)["guid"]


def test_an_object_fits_a_wall_face_and_keeps_the_host(wall):
    level = call("storeys")["storeys"][0]["guid"]
    r = call("place_object_on_wall", level, "chair", "", 2.0, 0.6)
    assert r["ok"], r
    assert r["host"] == wall
    element = b._model.by_guid(r["guid"])
    host = ifcopenshell.util.element.get_pset(element, "KIMBIM_Host")
    assert host["Host"] == wall
    placement = ifcopenshell.util.placement.get_local_placement(element.ObjectPlacement)
    scale = ifcopenshell.util.unit.calculate_unit_scale(b._model)
    assert abs(float(placement[1][3]) * scale) < 1.5  # against the wall, not away from it
    assert call("undo")["ok"]
    assert not b._model.by_type("IfcFurnishingElement")


def test_hosted_placement_needs_a_wall_in_reach(wall):
    level = call("storeys")["storeys"][0]["guid"]
    assert not call("place_object_on_wall", level, "chair", "", 2.0, 20.0)["ok"]
    assert not call("place_object_on_wall", "missing", "chair", "", 2.0, 0.6)["ok"]
    assert not call("place_object_on_wall", level, "missing", "", 2.0, 0.6)["ok"]


def test_an_object_sits_on_a_slab_and_keeps_the_host(wall):
    level = call("storeys")["storeys"][0]["guid"]
    slab_type = call("slab_types")["types"][0]["guid"]
    slab = call("create_slab", level, slab_type, json.dumps([[0, 0], [6, 0], [6, 4], [0, 4]]), 0.0)["guid"]
    r = call("place_object_on_slab", level, "chair", "", 2.0, 2.0)
    assert r["ok"], r
    assert r["host"] == slab
    element = b._model.by_guid(r["guid"])
    assert ifcopenshell.util.element.get_pset(element, "KIMBIM_Host")["Host"] == slab
    placement = ifcopenshell.util.placement.get_local_placement(element.ObjectPlacement)
    scale = ifcopenshell.util.unit.calculate_unit_scale(b._model)
    assert float(placement[2][3]) * scale == pytest.approx(r["top"], abs=0.01)
    assert call("undo")["ok"]
    assert not b._model.by_type("IfcFurnishingElement")
    assert not call("place_object_on_slab", level, "chair", "", 20.0, 20.0)["ok"]


def test_an_object_sits_on_a_roof_and_keeps_the_host(wall):
    level = call("storeys")["storeys"][0]["guid"]
    roof = call("create_roof", level, json.dumps([[0, 0], [8, 0], [8, 6], [0, 6]]),
                "flat", 0, 0.2, 0)["guid"]
    r = call("place_object_on_roof", level, "chair", "", 3, 3)
    assert r["ok"], r
    assert r["host"] == roof
    element = b._model.by_guid(r["guid"])
    assert ifcopenshell.util.element.get_pset(element, "KIMBIM_Host")["Host"] == roof
    placement = ifcopenshell.util.placement.get_local_placement(element.ObjectPlacement)
    scale = ifcopenshell.util.unit.calculate_unit_scale(b._model)
    assert float(placement[2][3]) * scale == pytest.approx(r["top"], abs=0.01)
    assert call("undo")["ok"]
    assert not b._model.by_type("IfcFurnishingElement")
    assert not call("place_object_on_roof", level, "chair", "", 30, 30)["ok"]


def test_an_object_places_on_a_picked_horizontal_or_vertical_face(wall):
    level = call("storeys")["storeys"][0]["guid"]
    slab_type = call("slab_types")["types"][0]["guid"]
    slab = call("create_slab", level, slab_type,
                json.dumps([[0, 0], [6, 0], [6, 4], [0, 4]]), 0.2)["guid"]
    horizontal = call("place_object_on_face", slab, "chair", "", 2, 2, 0.2, 0, 0, 1)
    assert horizontal["ok"], horizontal
    assert horizontal["orientation"] == "horizontal" and horizontal["host"] == slab
    vertical = call("place_object_on_face", wall, "chair", "", 2, 0.1, 1.5, 0, 1, 0)
    assert vertical["ok"], vertical
    assert vertical["orientation"] == "vertical" and vertical["host"] == wall
    assert ifcopenshell.util.element.get_pset(b._model.by_guid(vertical["guid"]), "KIMBIM_Host")["Host"] == wall
    assert call("undo")["ok"]
    assert call("undo")["ok"]
    assert not b._model.by_type("IfcFurnishingElement")
    assert not call("place_object_on_face", wall, "chair", "", 2, 0.1, 1.5, 0, 0.7, 0.7)["ok"]
