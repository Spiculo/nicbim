# SPDX-License-Identifier: GPL-3.0-or-later
"""Mullion profile families (W8.2): change a curtain wall's mullions to L, T or I sections.

The member placements stay; only the body representation changes, so spacing, rails and panels are
untouched. One undo step. Same protocol as app_bridge.
"""
from __future__ import annotations

import json

import ifcopenshell.api.geometry
import ifcopenshell.api.pset
import ifcopenshell.util.element

from . import app_bridge as B
from . import authoring as A

FAMILIES = ("rectangle", "circle", "L", "T", "I")


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _family(value) -> str:
    text = str(value or "rectangle").strip()
    if text.lower() == "l":
        return "L"
    if text.lower() == "t":
        return "T"
    if text.lower() == "i":
        return "I"
    if text.lower() == "box":
        return "rectangle"
    return text.lower() if text.lower() in ("rectangle", "circle") else text


def _mullions(wall) -> list:
    return [m for rel in (getattr(wall, "IsDecomposedBy", ()) or ())
            for m in (rel.RelatedObjects or ())
            if m.is_a("IfcMember") and (m.Name or "") == "Curtain wall mullion"]


def _profile(f, family, depth, height, thickness):
    if family == "L":
        return f.createIfcLShapeProfileDef("AREA", None, None, height, depth, thickness,
                                           None, None, None)
    if family == "T":
        return f.createIfcTShapeProfileDef("AREA", None, None, height, depth, thickness, thickness,
                                           None, None, None, None, None)
    return f.createIfcIShapeProfileDef("AREA", None, None, depth, height, thickness, thickness,
                                       None, None, None)


def _body(f, family, width, depth, height, thickness):
    if family == "rectangle":
        return ifcopenshell.api.geometry.add_wall_representation(
            f, context=A._body_context(), length=width, height=height, thickness=depth)
    if family == "circle":
        origin = f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0)), None)
        profile = f.createIfcCircleProfileDef("AREA", None, origin, min(width, depth) / 2.0)
        return ifcopenshell.api.geometry.add_profile_representation(
            f, context=A._body_context(), profile=profile, depth=height)
    profile = _profile(f, family, depth, height, thickness)
    position = f.createIfcAxis2Placement3D(
        f.createIfcCartesianPoint((0.0, -depth / 2.0, 0.0)),
        f.createIfcDirection((1.0, 0.0, 0.0)),
        f.createIfcDirection((0.0, 1.0, 0.0)))
    solid = f.createIfcExtrudedAreaSolid(
        profile, position, f.createIfcDirection((0.0, 0.0, 1.0)), width)
    return f.createIfcShapeRepresentation(A._body_context(), "Body", "SweptSolid", [solid])


def set_mullion_family(guid: str, family: str = "L", thickness=0.01) -> str:
    """Change every mullion of a curtain wall to rectangle, circle, L, T or I. One undo step."""
    wall = A._by_guid(guid) if B._model is not None else None
    if wall is None or not wall.is_a("IfcCurtainWall"):
        return _fail("not a curtain wall")
    family = _family(family)
    if family not in FAMILIES:
        return _fail(f"the mullion family is {', '.join(FAMILIES)}")
    try:
        thickness = float(thickness)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    info = json.loads(A.curtain_wall_info(guid))
    if not info.get("ok"):
        return B._dump(info)
    width = float(info.get("mullion_width") or 0.05)
    depth = float(info.get("mullion_depth") or 0.05)
    height = float(info.get("height") or 3.0)
    if family in ("L", "T", "I") and not 0.002 <= thickness <= min(depth, height) / 2.0:
        return _fail("the profile wall thickness is too large for the mullion")
    mullions = _mullions(wall)
    if not mullions:
        return _fail("the curtain wall has no mullions")
    made = []

    def action():
        f = B._model
        data = ifcopenshell.util.element.get_pset(wall, A.CURTAIN_PSET) or {}
        pset = f.by_id(data["id"]) if data.get("id") else ifcopenshell.api.pset.add_pset(
            f, product=wall, name=A.CURTAIN_PSET)
        for mullion in mullions:
            A._replace_body(mullion, _body(f, family, width, depth, height, thickness))
            made.append(mullion.GlobalId)
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={
            "MullionFamily": family, "MullionThickness": thickness})
        return len(made), made, []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": guid, "family": family, "thickness": thickness,
                    "mullions": len(made)})


def mullion_family(guid: str) -> str:
    """The mullion family and profile wall thickness of a curtain wall."""
    wall = A._by_guid(guid) if B._model is not None else None
    if wall is None or not wall.is_a("IfcCurtainWall"):
        return _fail("not a curtain wall")
    data = ifcopenshell.util.element.get_pset(wall, A.CURTAIN_PSET) or {}
    return B._dump({"ok": True, "guid": guid,
                    "family": data.get("MullionFamily") or data.get("MullionProfile") or "rectangle",
                    "thickness": data.get("MullionThickness") or 0.01,
                    "mullions": len(_mullions(wall))})
