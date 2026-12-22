# SPDX-License-Identifier: GPL-3.0-or-later
"""Parts (W4.3): divide a straight wall or a slab/roof into ``IfcBuildingElementPart`` slices.

The original element keeps its exact geometry under the renamed representation identifier
``KIMBIM_OriginalBody``, so merging restores it losslessly; the parts carry the visible Body.
Each part records its parent and index in ``KIMBIM_Parts``. One undo step per call.

Same protocol as app_bridge (strings in, JSON out, never raise).
"""
from __future__ import annotations

import json
import math

import ifcopenshell.api.aggregate
import ifcopenshell.api.geometry
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.util.element
import ifcopenshell.util.placement
import ifcopenshell.util.representation
import numpy as np

from . import app_bridge as B
from . import authoring as A
from . import editing
from . import layers

PSET = "KIMBIM_Parts"
ORIGINAL = "KIMBIM_OriginalBody"


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _body(element):
    return ifcopenshell.util.representation.get_representation(element, "Model", "Body", "MODEL_VIEW")


def _hide(element) -> bool:
    body = _body(element)
    if body is None:
        return False
    body.RepresentationIdentifier = ORIGINAL
    return True


def _restore(element) -> bool:
    for rep in (element.Representation.Representations if element.Representation else ()):
        if rep.RepresentationIdentifier == ORIGINAL:
            rep.RepresentationIdentifier = "Body"
            return True
    return False


def _parts(element) -> list:
    return [o for rel in (getattr(element, "IsDecomposedBy", ()) or ())
            for o in rel.RelatedObjects if o.is_a("IfcBuildingElementPart")]


def _pset_write(element, values) -> None:
    data = ifcopenshell.util.element.get_pset(element, PSET)
    pset = B._model.by_id(data["id"]) if data else ifcopenshell.api.pset.add_pset(
        B._model, product=element, name=PSET)
    ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties=values)


def _divide_wall(wall, count: int) -> list:
    f = B._model
    axis = A._axis_world(wall)
    if axis is None:
        raise ValueError(f"{wall.Name or 'the wall'} has no straight axis")
    (x1, y1), (x2, y2) = axis
    length = math.dist((x1, y1), (x2, y2))
    height = A._wall_height(wall)
    layer_set = A._layer_set(wall)
    thickness = A._thickness(layer_set) if layer_set is not None else 0.0
    if length < 0.05:
        raise ValueError("the wall is too short to divide")
    if height <= 0:
        raise ValueError("the wall's height is unknown")
    if thickness <= 0:
        thickness = 0.2
    placement = ifcopenshell.util.placement.get_local_placement(wall.ObjectPlacement)
    z = float(placement[2][3]) * A._scale()
    angle = math.atan2(y2 - y1, x2 - x1)
    c, sn = math.cos(angle), math.sin(angle)
    step = length / count
    made = []
    for i in range(count):
        part = ifcopenshell.api.root.create_entity(
            f, ifc_class="IfcBuildingElementPart", name=f"{wall.Name or 'Wall'} part {i + 1}")
        part.PredefinedType = "PRECASTPANEL"
        representation = ifcopenshell.api.geometry.add_wall_representation(
            f, context=A._body_context(), length=step, height=height, thickness=thickness)
        ifcopenshell.api.geometry.assign_representation(f, product=part, representation=representation)
        matrix = np.array([[c, -sn, 0, x1 + c * step * i],
                           [sn, c, 0, y1 + sn * step * i],
                           [0, 0, 1, z], [0, 0, 0, 1]], dtype=float)
        ifcopenshell.api.geometry.edit_object_placement(f, product=part, matrix=matrix, is_si=True)
        ifcopenshell.api.aggregate.assign_object(f, products=[part], relating_object=wall)
        layers.assign_active(part)
        _pset_write(part, {"Original": wall.GlobalId, "Index": i})
        made.append(part)
    _hide(wall)
    _pset_write(wall, {"IsDivided": True, "Count": count, "Axis": "length"})
    return made


def _divide_slab(slab, count: int, axis: str) -> list:
    f = B._model
    outline = editing._slab_outline_world(slab)
    if len(outline) < 3:
        raise ValueError(f"{slab.Name or 'the slab'} has no simple outline")
    solid = editing._slab_solid(slab)
    depth = float(solid.Depth) * A._scale() if solid is not None else 0.0
    if depth <= 0:
        depth = 0.2
    values = [p[0] for p in outline] if axis == "x" else [p[1] for p in outline]
    lo, hi = min(values), max(values)
    if hi - lo < 0.05:
        raise ValueError("the slab is too small to divide")
    step = (hi - lo) / count
    placement = ifcopenshell.util.placement.get_local_placement(slab.ObjectPlacement)
    inverse = np.linalg.inv(placement)
    s = A._scale()
    from . import drawings

    made = []
    for i in range(count):
        a, b = lo + step * i, lo + step * (i + 1)
        polygon = outline
        if axis == "x":
            polygon = drawings._clip_half(polygon, 1.0, 0.0, -a)
            polygon = drawings._clip_half(polygon, -1.0, 0.0, b)
        else:
            polygon = drawings._clip_half(polygon, 0.0, 1.0, -a)
            polygon = drawings._clip_half(polygon, 0.0, -1.0, b)
        if len(polygon) < 3:
            continue
        local = [tuple((inverse @ np.array([x / s, y / s, 0.0, 1.0]))[:2] * s) for x, y in polygon]
        part = ifcopenshell.api.root.create_entity(
            f, ifc_class="IfcBuildingElementPart", name=f"{slab.Name or 'Slab'} part {i + 1}")
        part.PredefinedType = "USERDEFINED"
        representation = ifcopenshell.api.geometry.add_slab_representation(
            f, context=A._body_context(), depth=depth, polyline=local)
        ifcopenshell.api.geometry.assign_representation(f, product=part, representation=representation)
        ifcopenshell.api.geometry.edit_object_placement(f, product=part, matrix=placement, is_si=False)
        ifcopenshell.api.aggregate.assign_object(f, products=[part], relating_object=slab)
        layers.assign_active(part)
        _pset_write(part, {"Original": slab.GlobalId, "Index": i})
        made.append(part)
    _hide(slab)
    _pset_write(slab, {"IsDivided": True, "Count": count, "Axis": axis})
    return made


def divide_parts(guids_json: str, count="2", axis: str = "x") -> str:
    """Divide straight walls by length, or slabs/roofs into strips along x or y. One undo step."""
    if B._model is None:
        return _fail("no model open")
    try:
        guids = json.loads(guids_json)
        if not isinstance(guids, list) or not guids:
            raise ValueError
        count = int(count)
    except (TypeError, ValueError):
        return _fail("choose elements and a part count")
    if not 2 <= count <= 50:
        return _fail("the part count must be between 2 and 50")
    if axis not in ("x", "y"):
        return _fail("the slab division axis is x or y")
    elements = []
    for guid in guids:
        element = A._by_guid(str(guid))
        if element is None:
            return _fail(f"{guid} not found")
        if not (element.is_a("IfcWall") or element.is_a("IfcSlab") or element.is_a("IfcRoof")):
            return _fail("divide walls, slabs or roofs")
        elements.append(element)
    from . import console

    made = []
    try:
        with console.edit():
            for element in elements:
                parts = _divide_wall(element, count) if element.is_a("IfcWall") \
                    else _divide_slab(element, count, axis)
                made += [p.GlobalId for p in parts]
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "created": made, "count": len(made)})


def parts() -> str:
    """Every divided element with its parts."""
    if B._model is None:
        return B._dump({"ok": True, "parts": []})
    out = []
    for element in B._model.by_type("IfcElement"):
        data = ifcopenshell.util.element.get_pset(element, PSET) or {}
        if not data.get("IsDivided"):
            continue
        members = _parts(element)
        out.append({"guid": element.GlobalId, "name": element.Name or "", "class": element.is_a(),
                    "axis": data.get("Axis") or "", "count": len(members),
                    "show_parts": bool(data.get("ShowParts", True)),
                    "parts": [{"guid": p.GlobalId, "name": p.Name or ""} for p in members]})
    return B._dump({"ok": True, "parts": out})


def set_parts_visible(guid: str, visible="true") -> str:
    """Show an element's parts or its original body. One undo step."""
    element = A._by_guid(guid) if B._model is not None else None
    if element is None:
        return _fail("not found")
    members = _parts(element)
    if not members:
        return _fail("the element has no parts")
    show = str(visible).strip().lower() in ("1", "true", "yes", "on")

    def action():
        if show:
            for part in members:
                for rep in (part.Representation.Representations if part.Representation else ()):
                    if rep.RepresentationIdentifier == "KIMBIM_PartBody":
                        rep.RepresentationIdentifier = "Body"
            _hide(element)
        else:
            _restore(element)
            for part in members:
                for rep in (part.Representation.Representations if part.Representation else ()):
                    if rep.RepresentationIdentifier == "Body":
                        rep.RepresentationIdentifier = "KIMBIM_PartBody"
        _pset_write(element, {"IsDivided": True, "Count": len(members), "ShowParts": show})
        return 1, [element.GlobalId, *[p.GlobalId for p in members]], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": element.GlobalId, "show_parts": show})


def merge_parts(guid: str) -> str:
    """Remove an element's parts and restore its own body. One undo step."""
    element = A._by_guid(guid) if B._model is not None else None
    if element is None:
        return _fail("not found")
    members = _parts(element)
    member_guids = [m.GlobalId for m in members]

    def action():
        if members:
            A._remove_products(members)
        _restore(element)
        _pset_write(element, {"IsDivided": False, "Count": 0, "Axis": ""})
        return 1, [element.GlobalId, *member_guids], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": element.GlobalId})
