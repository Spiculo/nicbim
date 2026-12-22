# SPDX-License-Identifier: GPL-3.0-or-later
"""W8.2: curtain-wall mullions can use L, T or I profile families."""
import json

import ifcopenshell.geom

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def members(guid):
    wall = b._model.by_guid(guid)
    return [m for rel in (wall.IsDecomposedBy or ()) for m in (rel.RelatedObjects or ())]


def mullion_items(guid):
    mullion = next(m for m in members(guid) if m.Name == "Curtain wall mullion")
    return mullion, [item for rep in (mullion.Representation.Representations if mullion.Representation else ())
                     for item in (rep.Items or ())]


def test_mullion_profile_families():
    assert call("new_project", "Mullion profiles")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    wall = call("create_curtain_wall", level, 0, 0, 6, 0, 3.0, 1.5, 0.04)["guid"]
    for family, cls in (("L", "IfcLShapeProfileDef"), ("T", "IfcTShapeProfileDef"),
                        ("I", "IfcIShapeProfileDef")):
        changed = call("set_mullion_family", wall, family, 0.01)
        assert changed["ok"], changed
        assert changed["family"] == family and changed["mullions"] == 5
        mullion, items = mullion_items(wall)
        assert any(item.is_a("IfcExtrudedAreaSolid") and item.SweptArea.is_a(cls)
                   for item in items), family
        shape = ifcopenshell.geom.create_shape(ifcopenshell.geom.settings(), mullion)
        assert len(shape.geometry.verts) > 0
    info = call("mullion_family", wall)
    assert info["family"] == "I" and info["thickness"] == 0.01
    assert call("set_mullion_family", wall, "rectangle")["ok"]
    assert call("mullion_family", wall)["family"] == "rectangle"
    assert call("undo")["ok"]
    assert call("mullion_family", wall)["family"] == "I"
    assert not call("set_mullion_family", wall, "hexagon")["ok"]
    assert not call("set_mullion_family", wall, "L", 2.0)["ok"]
    assert not call("set_mullion_family", "missing", "L")["ok"]
