# SPDX-License-Identifier: GPL-3.0-or-later
"""MEP spaces and zones (W6.4): analysis spaces separate from rooms, and IfcZone groups.

An MEP space is an ``IfcSpace`` with ``KIMBIM_MepSpace`` instead of ``KIMBIM_Room``, so room
schedules and stamps ignore it. A zone is an ``IfcZone`` grouping spaces and equipment. Same
protocol as app_bridge.
"""
from __future__ import annotations

import json

import ifcopenshell.api.aggregate
import ifcopenshell.api.group
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.util.element

from . import app_bridge as B
from . import authoring as A
from . import rooms

PSET = "KIMBIM_MepSpace"


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def create_mep_space(storey_guid: str, x, y, name: str = "MEP space") -> str:
    """An MEP analysis space filling the walls around a point. One undo step."""
    if B._model is None:
        return _fail("no model open")
    storey = A._by_guid(storey_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("unknown level")
    try:
        x, y = float(x), float(y)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    outline = rooms.boundary(storey, x, y)
    if outline is None:
        return _fail("click inside a space enclosed by walls")
    made = {}

    def action():
        f = B._model
        space = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSpace", name=(name or "MEP space"))
        space.PredefinedType = "INTERNAL"
        space.LongName = name or "MEP space"
        ifcopenshell.api.aggregate.assign_object(f, products=[space], relating_object=storey)
        pset = ifcopenshell.api.pset.add_pset(f, product=space, name=PSET)
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={"SeedX": x, "SeedY": y})
        rooms._shape(space, storey, outline)
        made["guid"] = space.GlobalId
        return 1, [space.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["guid"]})


def mep_spaces(storey_guid: str = "") -> str:
    """Every MEP space, or the spaces on one level, with area and points."""
    if B._model is None:
        return B._dump({"ok": True, "spaces": []})
    storey = A._by_guid(storey_guid) if storey_guid else None
    if storey_guid and (storey is None or not storey.is_a("IfcBuildingStorey")):
        return _fail("unknown level")
    out = []
    for pset in B._model.by_type("IfcPropertySet"):
        if pset.Name != PSET:
            continue
        for space in B._pset_users(pset):
            if not space.is_a("IfcSpace"):
                continue
            if storey is not None and ifcopenshell.util.element.get_aggregate(space) != storey:
                continue
            points = rooms._outline(space)
            out.append({"guid": space.GlobalId, "name": space.LongName or space.Name or "",
                        "area": round(abs(rooms._signed_area(points)), 3),
                        "points": [[round(px, 6), round(py, 6)] for px, py in points]})
    return B._dump({"ok": True, "spaces": out})


def create_zone(name: str, space_guids_json: str = "") -> str:
    """An IfcZone grouping spaces. One undo step."""
    if B._model is None:
        return _fail("no model open")
    name = (name or "").strip()
    if not name:
        return _fail("a zone needs a name")
    try:
        guids = json.loads(space_guids_json) if space_guids_json else []
        if not isinstance(guids, list):
            raise ValueError
    except (TypeError, ValueError):
        return _fail("bad space list")
    spaces = []
    for guid in guids:
        space = A._by_guid(str(guid))
        if space is None or not space.is_a("IfcSpace"):
            return _fail(f"{guid} is not a space")
        spaces.append(space)
    made = {}

    def action():
        zone = ifcopenshell.api.root.create_entity(B._model, ifc_class="IfcZone", name=name)
        if spaces:
            ifcopenshell.api.group.assign_group(B._model, products=spaces, group=zone)
        made["guid"] = zone.GlobalId
        return 1, [zone.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["guid"]})


def zones() -> str:
    """Every IfcZone with its members."""
    if B._model is None:
        return B._dump({"ok": True, "zones": []})
    out = []
    for zone in B._model.by_type("IfcZone"):
        members = []
        for rel in getattr(zone, "IsGroupedBy", ()) or ():
            for member in rel.RelatedObjects or ():
                members.append({"guid": member.GlobalId, "class": member.is_a(),
                                "name": member.Name or ""})
        out.append({"guid": zone.GlobalId, "name": zone.Name or "", "members": members})
    return B._dump({"ok": True, "zones": out})


def assign_zone_equipment(zone_guid: str, guids_json: str) -> str:
    """Add equipment or spaces to a zone. One undo step."""
    zone = A._by_guid(zone_guid) if B._model is not None else None
    if zone is None or not zone.is_a("IfcZone"):
        return _fail("not a zone")
    try:
        guids = json.loads(guids_json)
        if not isinstance(guids, list) or not guids:
            raise ValueError
    except (TypeError, ValueError):
        return _fail("choose at least one element")
    products = []
    for guid in guids:
        element = A._by_guid(str(guid))
        if element is None or not element.is_a("IfcProduct"):
            return _fail(f"{guid} is not an element")
        products.append(element)

    def action():
        ifcopenshell.api.group.assign_group(B._model, products=products, group=zone)
        return len(products), [p.GlobalId for p in products], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "zone": zone.GlobalId})
