# SPDX-License-Identifier: GPL-3.0-or-later
"""W11.4: a family repeated on points and along a curve."""
import json

import ifcopenshell.util.element
import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def level():
    assert call("new_project", "Adaptive")["ok"]
    return call("storeys")["storeys"][0]["guid"]


def test_repeats_on_points_share_one_type(level):
    r = call("place_on_points", level, "chair", json.dumps([[0, 0], [2, 0], [4, 1]]))
    assert r["ok"], r
    assert r["count"] == 3 and r["type"]
    elements = [b._model.by_guid(guid) for guid in r["guids"]]
    assert all(element.is_a("IfcFurnishingElement") for element in elements)
    types = {ifcopenshell.util.element.get_type(element).GlobalId for element in elements}
    assert types == {r["type"]}
    assert call("undo")["ok"]
    assert not b._model.by_type("IfcFurnishingElement")


def test_repeats_along_a_curve(level):
    r = call("place_on_curve", level, "chair", 0, 0, 4, 0, 1.0)
    assert r["ok"], r
    assert r["count"] == 5
    assert call("place_on_curve", level, "chair", 0, 2, 4.5, 2, 1.0)["count"] == 6
    assert not call("place_on_curve", level, "chair", 0, 0, 0, 0)["ok"]
    assert not call("place_on_curve", level, "chair", 0, 0, 1, 0, 0.0)["ok"]


def test_adaptive_refuses_bad_input(level):
    assert not call("place_on_points", level, "chair", "[]")["ok"]
    assert not call("place_on_points", "missing", "chair", json.dumps([[0, 0]]))["ok"]
    assert not call("place_on_points", level, "missing", json.dumps([[0, 0]]))["ok"]


def test_repeats_on_a_divided_horizontal_face():
    assert call("new_project", "Adaptive face")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    slab_type = call("slab_types")["types"][0]["guid"]
    slab = call("create_slab", level, slab_type,
                json.dumps([[0, 0], [6, 0], [6, 4], [0, 4]]), 0.2)["guid"]
    r = call("place_on_face", slab, "chair", 2, 2, 0.2, 0, 0, 1, 2, 2)
    assert r["ok"], r
    assert r["count"] == 4 and r["columns"] == 2 and r["rows"] == 2
    import ifcopenshell.util.placement
    import ifcopenshell.util.unit

    scale = ifcopenshell.util.unit.calculate_unit_scale(b._model)
    for guid in r["guids"]:
        element = b._model.by_guid(guid)
        placement = ifcopenshell.util.placement.get_local_placement(element.ObjectPlacement)
        assert float(placement[2][3]) * scale == pytest.approx(0.2, abs=0.01)
    assert call("undo")["ok"]
    assert not b._model.by_type("IfcFurnishingElement")
    assert not call("place_on_face", slab, "chair", 2, 2, 0.2, 0, 1, 0)["ok"]
    assert not call("place_on_face", slab, "chair", 2, 2, 0.2, 0, 0, 1, 0, 2)["ok"]


def test_repeat_points_can_lift_each_occurrence():
    assert call("new_project", "Adaptive heights")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    r = call("place_on_points", level, "chair", json.dumps([[0, 0, 1.0], [2, 0, 1.5]]))
    assert r["ok"], r
    import ifcopenshell.util.placement
    import ifcopenshell.util.unit

    scale = ifcopenshell.util.unit.calculate_unit_scale(b._model)
    zs = sorted(float(ifcopenshell.util.placement.get_local_placement(
        b._model.by_guid(guid).ObjectPlacement)[2][3]) * scale for guid in r["guids"])
    assert zs == pytest.approx([1.0, 1.5])
    assert call("undo")["ok"]
    assert not b._model.by_type("IfcFurnishingElement")


def _top_face(guid):
    import ifcopenshell.geom
    import numpy as np

    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    shape = ifcopenshell.geom.create_shape(settings, b._model.by_guid(guid))
    verts = np.asarray(shape.geometry.verts, dtype=float).reshape(-1, 3)
    faces = np.asarray(shape.geometry.faces, dtype=np.int64).reshape(-1, 3)
    for tri in faces:
        p0, p1, p2 = verts[tri[0]], verts[tri[1]], verts[tri[2]]
        normal = np.cross(p1 - p0, p2 - p0)
        length = float(np.linalg.norm(normal))
        if length > 1e-12 and normal[2] / length > 0.9:
            return (p0 + p1 + p2) / 3.0, normal / length
    raise AssertionError("no upward face")


def test_repeats_on_a_tilted_face_follow_its_height():
    assert call("new_project", "Adaptive slope")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    slab_type = call("slab_types")["types"][0]["guid"]
    slab = call("create_slab", level, slab_type,
                json.dumps([[0, 0], [6, 0], [6, 4], [0, 4]]), 0.2)["guid"]
    assert call("set_slab_slope", json.dumps([slab]), 0.06, 0.0)["ok"]
    point, normal = _top_face(slab)
    r = call("place_on_face", slab, "chair", float(point[0]), float(point[1]), float(point[2]),
             float(normal[0]), float(normal[1]), float(normal[2]), 2, 2)
    assert r["ok"], r
    assert r["count"] == 4
    import ifcopenshell.util.placement

    zs = [float(ifcopenshell.util.placement.get_local_placement(
        b._model.by_guid(guid).ObjectPlacement)[2][3]) for guid in r["guids"]]
    assert max(zs) - min(zs) > 0.1  # the grid follows the tilted face, not one flat height
    assert call("undo")["ok"]
    assert not b._model.by_type("IfcFurnishingElement")


def test_repeats_follow_a_non_planar_surface(tmp_path):
    assert call("new_project", "Adaptive surface")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    obj = tmp_path / "warped.obj"
    obj.write_text("\n".join([
        "v 0 0 0", "v 4 0 0", "v 4 4 0", "v 0 4 0",
        "v 0 0 2", "v 4 0 2", "v 4 4 3", "v 0 4 2",
        "f 1 3 2", "f 1 4 3", "f 5 6 7", "f 5 7 8",
        "f 1 2 6", "f 1 6 5", "f 2 3 7", "f 2 7 6",
        "f 3 4 8", "f 3 8 7", "f 4 1 5", "f 4 5 8",
    ]) + "\n", encoding="utf-8")
    host = call("import_mesh", str(obj), level)["guid"]
    r = call("place_on_surface", host, "chair", 3, 3)
    assert r["ok"], r
    assert r["count"] >= 4 and r["columns"] == 3 and r["rows"] == 3
    import ifcopenshell.util.placement

    zs = [float(ifcopenshell.util.placement.get_local_placement(
        b._model.by_guid(guid).ObjectPlacement)[2][3]) for guid in r["guids"]]
    assert max(zs) - min(zs) > 0.3  # the varied surface, not a single plane
    assert call("undo")["ok"]
    assert not b._model.by_type("IfcFurnishingElement")
    assert not call("place_on_surface", host, "chair", 0, 3)["ok"]
    assert not call("place_on_surface", "missing", "chair")["ok"]
