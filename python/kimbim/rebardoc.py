# SPDX-License-Identifier: GPL-3.0-or-later
"""Rebar documentation (W3.3): tags, a bending detail and a reinforcement sheet.

The bar and bending schedules come from ``rebar.rebar_schedule``. Tags use the project's tag styles;
a bar is tagged with the plain label style unless another one is named. Same protocol as app_bridge.
"""
from __future__ import annotations

import json

import ifcopenshell.geom
import ifcopenshell.util.element

from . import app_bridge as B
from . import authoring as A
from . import rebar


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _bounds(element):
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    shape = ifcopenshell.geom.create_shape(settings, element)
    verts = shape.geometry.verts
    if not verts:
        return None
    return (min(verts[0::3]), min(verts[1::3]), min(verts[2::3]),
            max(verts[0::3]), max(verts[1::3]), max(verts[2::3]))


def tag_rebars(host_guid: str, style: str = "") -> str:
    """Tag every bar of a host. One undo step."""
    if B._model is None:
        return _fail("no model open")
    data = json.loads(rebar.rebar(host_guid))
    if not data.get("ok"):
        return B._dump(data)
    bars = data.get("bars") or []
    if not bars:
        return _fail("the host has no reinforcement")
    from . import console, tags

    guids = []
    try:
        with console.edit():
            for bar in bars:
                options = json.dumps({"style": style}) if style else ""
                result = json.loads(tags.add_tag(bar["guid"], options))
                if not result.get("ok"):
                    raise ValueError(result.get("error") or "could not tag the bar")
                guids.append(result["guid"])
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "tags": guids, "count": len(guids)})


def bending_detail(host_guid: str = "") -> str:
    """The bending schedule rows: shape, segment lengths, bends and count."""
    data = json.loads(rebar.rebar_schedule(host_guid))
    if not data.get("ok"):
        return B._dump(data)
    rows = data.get("bending") or []
    return B._dump({"ok": True, "rows": rows, "count": len(rows),
                    "header": ["Shape", "Segments (m)", "Bends", "Count"]})


def create_rebar_sheet(host_guid: str, paper: str = "A3") -> str:
    """A reinforcement sheet: a detail view, the bar schedule and the bending schedule. One undo step."""
    host = A._by_guid(host_guid) if B._model is not None else None
    if host is None or not host.is_a("IfcElement"):
        return _fail("the reinforcement drawing needs a host element")
    storey = ifcopenshell.util.element.get_container(host)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("the host's level is unknown")
    schedule = json.loads(rebar.rebar_schedule(host_guid))
    if not schedule.get("ok"):
        return B._dump(schedule)
    if not schedule.get("rows"):
        return _fail("the host has no reinforcement")
    bounds = _bounds(host)
    if bounds is None:
        return _fail("the host has no geometry")
    x0, y0, _z0, x1, y1, _z1 = bounds
    pad = 1.0
    region = [[x0 - pad, y0 - pad], [x1 + pad, y0 - pad], [x1 + pad, y1 + pad], [x0 - pad, y1 + pad]]
    name = (host.Name or host.Tag or "Reinforcement").strip() or "Reinforcement"
    from . import console, drawings, sheets

    made = {}
    try:
        with console.edit():
            detail = json.loads(drawings.create_detail(storey.GlobalId, json.dumps(region), 20,
                                                       f"{name} Reinforcement"))
            if not detail.get("ok"):
                raise ValueError(detail.get("error") or "could not create the detail")
            sheet = json.loads(sheets.add_sheet(paper, f"{name} Reinforcement"))
            if not sheet.get("ok"):
                raise ValueError(sheet.get("error") or "could not create the sheet")
            number = sheet["number"]
            placed = json.loads(sheets.place_drawing(number, detail["guid"], -1, -1, 20))
            if not placed.get("ok"):
                raise ValueError(placed.get("error") or "could not place the detail")
            bar_rows = [[row.get("mark") or "", f'{float(row.get("diameter") or 0.0) * 1000:.0f}',
                         row.get("shape") or "straight", row.get("count") or 0,
                         f'{float(row.get("length") or 0.0):.2f}',
                         f'{float(row.get("weight") or 0.0):.2f}']
                        for row in schedule.get("rows") or []]
            table = json.loads(sheets.place_table(
                number, f"{name} Bar schedule",
                json.dumps(["Mark", "Diameter (mm)", "Shape", "Count", "Length (m)", "Weight (kg)"]),
                json.dumps(bar_rows)))
            if not table.get("ok"):
                raise ValueError(table.get("error") or "could not place the bar schedule")
            tables = 1
            bending = schedule.get("bending") or []
            if bending:
                bending_rows = [[row.get("shape") or "straight",
                                 " + ".join(f'{float(v):.2f}' for v in row.get("segments") or []),
                                 row.get("bends") or 0, row.get("count") or 0] for row in bending]
                table = json.loads(sheets.place_table(
                    number, f"{name} Bending schedule",
                    json.dumps(["Shape", "Segments (m)", "Bends", "Count"]),
                    json.dumps(bending_rows)))
                if not table.get("ok"):
                    raise ValueError(table.get("error") or "could not place the bending schedule")
                tables += 1
            titled = json.loads(sheets.set_title_block(
                number, json.dumps({"fields": {"title": f"{name} Reinforcement"}})))
            if not titled.get("ok"):
                raise ValueError(titled.get("error") or "could not set the title block")
            made.update({"sheet": number, "paper": paper, "views": 1, "tables": tables})
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, **made})
