# SPDX-License-Identifier: GPL-3.0-or-later
"""Analysis results import (W9.4): read member results and store them on the elements.

The file is a JSON list of ``{guid, MaxUtilisation, Status, GoverningCheck, Deflection,
DeflectionLimit}``. Values go to ``KIMBIM_StructuralResult``, which the structural schedule and
tags already read. One undo step. Same protocol as app_bridge.
"""
from __future__ import annotations

import json
import math

import ifcopenshell.api.pset
import ifcopenshell.util.element

from . import app_bridge as B
from . import authoring as A

PSET = "KIMBIM_StructuralResult"
FIELDS = ("MaxUtilisation", "Status", "GoverningCheck", "Deflection", "DeflectionLimit")


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _rows(path: str) -> list:
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as ex:
        raise ValueError(f"cannot read {path}: {ex}")
    if not isinstance(data, list):
        raise ValueError("the results file is a list of {guid, ...} objects")
    return data


def import_results(path: str) -> str:
    """Store a JSON list of member results on the elements. One undo step."""
    if B._model is None:
        return _fail("no model open")
    try:
        rows = _rows(path)
    except ValueError as ex:
        return _fail(str(ex))
    plan = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("guid"), str):
            return _fail("each result needs a guid")
        element = A._by_guid(row["guid"])
        if element is None or not element.is_a("IfcElement"):
            return _fail(f"unknown element {row['guid']}")
        values = {}
        for field in FIELDS:
            if field not in row or row[field] in (None, ""):
                continue
            value = row[field]
            if field in ("Status", "GoverningCheck"):
                values[field] = str(value)
            else:
                try:
                    number = float(value)
                except (TypeError, ValueError):
                    return _fail(f"{field} must be a number")
                if not math.isfinite(number):
                    return _fail(f"{field} must be finite")
                values[field] = number
        plan.append((element, values))
    if not plan:
        return _fail("the results file is empty")

    def action():
        for element, values in plan:
            pset = ifcopenshell.api.pset.add_pset(B._model, product=element, name=PSET)
            ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties=values)
        return len(plan), [e.GlobalId for e, _ in plan], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "count": len(plan), "path": path})


def results() -> str:
    """Every element with stored analysis results."""
    if B._model is None:
        return B._dump({"ok": True, "results": []})
    out = []
    for element in B._model.by_type("IfcElement"):
        data = ifcopenshell.util.element.get_pset(element, PSET)
        if not data:
            continue
        out.append({"guid": element.GlobalId, "name": element.Name or "", "class": element.is_a(),
                    **{k: data[k] for k in FIELDS if k in data}})
    return B._dump({"ok": True, "results": out})
