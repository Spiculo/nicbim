# SPDX-License-Identifier: GPL-3.0-or-later
"""Legend views (W5.7): a free-form worksheet that can be placed on sheets.

A legend view is a worksheet marked with ``KIMBIM_Legend`` and its drawing, so symbols, text and
drafting placed on it appear on every sheet that shows it. Same protocol as app_bridge.
"""
from __future__ import annotations

import json

import ifcopenshell.api.pset
import ifcopenshell.util.element

from . import app_bridge as B
from . import authoring as A
from . import sheets
from . import worksheets

PSET = "KIMBIM_Legend"


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _legend(storey) -> dict:
    return ifcopenshell.util.element.get_pset(storey, PSET) or {}


def create_legend_view(name: str) -> str:
    """A worksheet marked as a legend view. One undo step."""
    if B._model is None:
        return _fail("no model open")
    name = (name or "").strip()
    if not name:
        return _fail("a legend view needs a name")
    from . import console

    made = {}
    try:
        with console.edit():
            worksheet = json.loads(worksheets.create_worksheet(name))
            if not worksheet.get("ok"):
                raise ValueError(worksheet.get("error") or "could not create the worksheet")
            storey = A._by_guid(worksheet["guid"])
            pset = ifcopenshell.api.pset.add_pset(B._model, product=storey, name=PSET)
            ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties={
                "IsLegendView": True, "Drawing": worksheet.get("drawing") or ""})
            made["guid"], made["drawing"] = worksheet["guid"], worksheet.get("drawing") or ""
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, **made})


def legend_views() -> str:
    """Every legend view with its worksheet and drawing."""
    if B._model is None:
        return B._dump({"ok": True, "legend_views": []})
    out = []
    for storey in B._model.by_type("IfcBuildingStorey"):
        data = _legend(storey)
        if data.get("IsLegendView"):
            out.append({"guid": storey.GlobalId, "name": storey.Name or "",
                        "drawing": data.get("Drawing") or ""})
    return B._dump({"ok": True, "legend_views": out})


def place_legend_view(number: str, view: str, x=-1, y=-1, scale=100) -> str:
    """Place a legend view's drawing on a sheet. One undo step."""
    if B._model is None:
        return _fail("no model open")
    data = json.loads(legend_views()).get("legend_views", [])
    found = next((v for v in data if v["guid"] == view or v["name"].strip().lower() == str(view).strip().lower()), None)
    if found is None:
        return _fail("unknown legend view")
    if not found["drawing"]:
        return _fail("the legend view has no drawing")
    return sheets.place_drawing(number, found["drawing"], x, y, scale)
