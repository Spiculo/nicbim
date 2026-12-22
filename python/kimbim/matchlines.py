# SPDX-License-Identifier: GPL-3.0-or-later
"""Matchlines (W5.6 first part): a line and a label that mark where a plan is split.

A matchline is a drafting line with a text label at its midpoint and a ``KIMBIM_Matchline`` pset
linking the two. Dependent cropped views are the next part. Same protocol as app_bridge.
"""
from __future__ import annotations

import json

import ifcopenshell.api.pset
import ifcopenshell.util.element

from . import app_bridge as B
from . import authoring as A

PSET = "KIMBIM_Matchline"


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def create_matchline(storey_guid: str, x1, y1, x2, y2, label: str = "Match line") -> str:
    """A matchline from (x1, y1) to (x2, y2) with its label at the midpoint. One undo step."""
    if B._model is None:
        return _fail("no model open")
    storey = A._by_guid(storey_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("unknown level")
    try:
        x1, y1, x2, y2 = float(x1), float(y1), float(x2), float(y2)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5 < 0.01:
        return _fail("the matchline has no length")
    from . import annotations as N
    from . import console
    from . import drafting as D

    made = {}
    try:
        with console.edit():
            line = json.loads(D.add_drafting(storey_guid, "line", json.dumps([[x1, y1], [x2, y2]])))
            if not line.get("ok"):
                raise ValueError(line.get("error") or "could not draw the matchline")
            text = json.loads(N.add_annotation(storey_guid, "text",
                                               json.dumps([[(x1 + x2) / 2, (y1 + y2) / 2]]),
                                               (label or "Match line").strip()))
            if not text.get("ok"):
                raise ValueError(text.get("error") or "could not add the label")
            annotation = B._model.by_guid(line["guid"])
            pset = ifcopenshell.api.pset.add_pset(B._model, product=annotation, name=PSET)
            ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties={
                "IsMatchline": True, "Label": text["guid"]})
            made["guid"], made["label"] = line["guid"], text["guid"]
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "guid": made["guid"], "label": made["label"]})


def matchlines(storey_guid: str) -> str:
    """Every matchline on a level with its endpoints and label."""
    from . import annotations as N

    storey = A._by_guid(storey_guid) if B._model is not None else None
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("unknown level")
    out = []
    for annotation in B._model.by_type("IfcAnnotation"):
        data = ifcopenshell.util.element.get_pset(annotation, PSET) or {}
        if not data.get("IsMatchline") or ifcopenshell.util.element.get_container(annotation) != storey:
            continue
        points = N.world_points(annotation)
        label = A._by_guid(data.get("Label") or "")
        text = N._read(label)[1] if label is not None and N._read(label) is not None else ""
        out.append({"guid": annotation.GlobalId, "label": data.get("Label") or "", "text": text,
                    "points": [[round(p[0], 6), round(p[1], 6)] for p in points]})
    return B._dump({"ok": True, "matchlines": out})


def delete_matchline(guid: str) -> str:
    """Remove a matchline and its label. One undo step."""
    annotation = A._by_guid(guid) if B._model is not None else None
    data = ifcopenshell.util.element.get_pset(annotation, PSET) if annotation is not None else {}
    if not data or not data.get("IsMatchline"):
        return _fail("not a matchline")
    label = A._by_guid(data.get("Label") or "")
    targets = [annotation] + ([label] if label is not None else [])

    def action():
        A._remove_products(targets)
        return 1, [t.GlobalId for t in targets], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)
