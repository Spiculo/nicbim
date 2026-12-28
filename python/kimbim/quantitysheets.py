# SPDX-License-Identifier: GPL-3.0-or-later
"""Quantity sheets (D395): the bill of quantities of the model on sheets, in one command.

One table per kind of element, a row per type with its count, lengths, surfaces and volumes, then the
building materials and the rooms. They are placed schedules (schedules.compute), so they follow the model;
a long table continues in the next column or sheet. The command lays them out again on the same sheets.
"""
from __future__ import annotations

import json

from . import app_bridge as B
from . import authoring as A
from . import schedules as Sch
from . import sheets as S
from .doclang import t

FLAG = "quantities"  # in the sheet's own data: a sheet this command lays out
PREFIX = "Q"
TOP = 15.0  # where the tables start, below and right of the sheet's edge
GAP = 8.0  # between tables
MIN_COLUMN = 180.0
MIN_PRICED = 240.0  # with the unit, the price and the cost of each row
MIN_ROWS = 3  # a table does not start with fewer rows than this at the end of a column


def _section(sid: str, name: str, classes, quantities, group=("info:type",), **more) -> dict:
    by_name = group == ("attribute:Name",)  # for what usually has no type
    fields = [Sch._field("attribute", "Name") if by_name else Sch._field("info", "type"), Sch._field("quantity", "count")]
    fields += [Sch._field("quantity", q) if isinstance(q, str) else q for q in quantities]
    return {"id": f"quantities-{sid}", "name": name, "classes": list(classes), "fields": fields,
            "group_by": list(group), **more}


def _q(name: str, label: str) -> dict:
    return Sch._field("quantity", name, label=label)


# Short headings: the whole of each shows in its column.
_BODY = ("surface_area", "volume")
SECTIONS = [
    _section("walls", "Walls", ["IfcWall"], ["length", _q("gross_side_area", "Gross area"), _q("opening_area", "Openings"),
                                            _q("net_side_area", "Net area"), "volume"]),
    _section("curtain-walls", "Curtain walls", ["IfcCurtainWall"], [], ("attribute:Name",)),
    _section("slabs", "Slabs", ["IfcSlab"], ["gross_area", _q("opening_area", "Openings"), _q("area", "Net area"), "perimeter", "volume"]),
    _section("roofs", "Roofs", ["IfcRoof"], ["area", "volume"], ("attribute:Name",)),
    _section("coverings", "Finishes and ceilings", ["IfcCovering"], ["area", "volume"], ("attribute:Name",)),
    _section("columns", "Columns", ["IfcColumn"], ["length", *_BODY]),
    _section("beams", "Beams", ["IfcBeam"], ["length", *_BODY]),
    _section("members", "Members and plates", ["IfcMember", "IfcPlate"], _BODY),
    _section("foundations", "Foundations", ["IfcFooting", "IfcPile"], _BODY),
    _section("stairs", "Stairs, ramps and railings", ["IfcStair", "IfcRamp", "IfcRailing"], [], ("attribute:Name",)),
    _section("doors", "Doors", ["IfcDoor"], ["width", "height", "area"], ("info:type", "quantity:width", "quantity:height")),
    _section("windows", "Windows", ["IfcWindow"], ["width", "height", "area"],
             ("info:type", "quantity:width", "quantity:height")),
    {"id": "quantities-materials", "name": "Building materials", "takeoff": True,
     "classes": ["IfcWall", "IfcSlab", "IfcRoof", "IfcColumn", "IfcBeam", "IfcCovering"],
     "fields": [Sch._field("info", "material"), Sch._field("quantity", "area"), Sch._field("quantity", "volume")],
     "group_by": ["info:material"]},
    {"id": "quantities-rooms", "name": "Rooms", "classes": ["IfcSpace"],
     "fields": [Sch._field("attribute", "Name", label="Number"), Sch._field("attribute", "LongName", label="Name"),
                Sch._field("info", "level"), Sch._field("quantity", "area"), Sch._field("quantity", "perimeter"),
                Sch._field("quantity", "height"), Sch._field("quantity", "volume")],
     "group_by": ["attribute:Name", "attribute:LongName", "info:level"]},
    {"id": "quantities-ducts", "name": "Ducts", "classes": ["IfcDuctSegment", "IfcDuctFitting"],
     "fields": [Sch._field("attribute", "Name"), Sch._field("property", "Width", pset="KIMBIM_MEP"),
                Sch._field("property", "Height", pset="KIMBIM_MEP"), Sch._field("quantity", "count"),
                *(Sch._field("quantity", q) for q in _BODY)],
     "group_by": ["attribute:Name", "property:KIMBIM_MEP:Width", "property:KIMBIM_MEP:Height"]},
    {"id": "quantities-pipes", "name": "Pipes", "classes": ["IfcPipeSegment", "IfcPipeFitting"],
     "fields": [Sch._field("attribute", "Name"), Sch._field("property", "Width", pset="KIMBIM_MEP", label="Diameter"),
                Sch._field("quantity", "count"), *(Sch._field("quantity", q) for q in _BODY)],
     "group_by": ["attribute:Name", "property:KIMBIM_MEP:Width"]},
    {"id": "quantities-equipment", "name": "Fixtures, terminals and devices",
     "classes": ["IfcFlowTerminal", "IfcEnergyConversionDevice", "IfcFlowMovingDevice", "IfcFlowStorageDevice",
                 "IfcElectricDistributionBoard", "IfcSwitchingDevice"],
     "fields": [Sch._field("attribute", "Name"), Sch._field("quantity", "count")],
     "group_by": ["attribute:Name"]},
    {"id": "quantities-furniture", "name": "Furniture", "classes": ["IfcFurnishingElement"],
     "fields": [Sch._field("attribute", "Name"), Sch._field("info", "type"), Sch._field("quantity", "count")],
     "group_by": ["attribute:Name", "info:type"]},
]
_KINDS = [(c, s["name"]) for s in SECTIONS if not s.get("takeoff") and s["classes"] != ["IfcSpace"] for c in s["classes"]]
SUMMARY = {"id": "quantities-summary", "name": "Cost summary", "classes": [c for c, _name in _KINDS],
           "fields": [Sch._field("info", "category"), Sch._field("quantity", "cost")], "group_by": ["info:category"],
           "filters": {"op": "and", "rules": [{"field": Sch._field("quantity", "cost"), "op": "is_not_empty"}]}}


def category(element) -> str:
    """The table of the bill of quantities an element is in ("Walls", "Doors"...), or "Other"."""
    return next((name for c, name in _KINDS if element.is_a(c)), "Other")


def _priced(scheme: dict) -> dict:
    """A section with the unit, the unit price and the cost of each row (D400)."""
    if scheme.get("takeoff") or scheme["classes"] == ["IfcSpace"]:
        return scheme  # what the elements cost already
    money = [Sch._field("info", "price_unit"), Sch._field("quantity", "price"), Sch._field("quantity", "cost")]
    group = scheme["group_by"]
    if "info:type" not in group:  # a rate goes by type
        group = [*group, "info:type"]
    return {**scheme, "fields": scheme["fields"] + money, "group_by": group}


def _rows(prices: bool = False) -> list:
    """[(scheme, rows, has totals)] of the sections the model has something for, in order."""
    out = []
    for scheme in ([_priced(s) for s in SECTIONS] + [SUMMARY] if prices else SECTIONS):
        data = Sch.compute(scheme, True)
        if data.get("ok") and data["rows"]:
            out.append((scheme, len(data["rows"]), any(v is not None for v in data["totals"])))
    return out


def quantity_sections() -> str:
    """The sections a quantity sheet can have for this model: [{id, name, rows}]; and what the sheets made
    before show ({"sheets": [numbers], "paper", "chosen"}), for the dialog."""
    if B._model is None:
        return A._fail("no model open")
    made = _made()
    chosen = [e["scheme"]["id"] for sheet in made for e in S._schedule_entries(sheet) if isinstance(e.get("scheme"), dict)]
    from . import settings

    return B._dump({"ok": True, "language": settings.current()["document_language"], "currency": settings.current()["currency"],
                    "prices": any(f.get("name") == "cost" for sheet in made for e in S._schedule_entries(sheet)
                                  if isinstance(e.get("scheme"), dict) for f in e["scheme"].get("fields") or ()),
                    "sections": [{"id": s["id"], "name": s["name"], "rows": n} for s, n, _t in _rows()],
                    "sheets": [S._number(x) for x in made], "paper": made[0].Scope if made else "", "chosen": chosen})


def _made() -> list:
    return sorted((s for s in S._sheets() if S._sheet_data(s).get(FLAG)), key=S._number)


def _layout(sections, paper: str, narrowest: float = MIN_COLUMN) -> list:
    """The tables of each sheet: [[entry]]; columns top to bottom, left to right, clear of the title block."""
    width, height = S.PAPERS[paper]
    room = width - 2 * TOP
    columns = max(1, int((room + GAP) // (narrowest + GAP)))
    column = (room - GAP * (columns - 1)) / columns
    title_x, title_y = width - S.MARGIN - S.TITLE_W, height - S.MARGIN - S.TITLE_H
    sheets, at, y = [[]], 0, TOP

    def left():
        return TOP + at * (column + GAP)

    def bottom():
        return title_y - GAP if left() + column > title_x else height - TOP

    def advance():
        nonlocal at, y
        at, y = at + 1, TOP
        if at == columns:
            at = 0
            sheets.append([])

    head = S.TABLE_TITLE_H + S.TABLE_HEADER_H
    for scheme, count, totals in sections:
        first = 0
        while True:
            left_rows = count - first
            fits = int((bottom() - y - head) // S.TABLE_ROW_H)
            need = left_rows + (1 if totals else 0)
            if fits < min(need, MIN_ROWS):
                if y > TOP:
                    advance()
                    continue
                fits = max(fits, 1)  # a paper too small for the rule: one row at a time
            whole = need <= fits
            take = left_rows if whole else min(fits, left_rows - 1) or 1
            entry = {"scheme": scheme, "x": round(left(), 3), "y": round(y, 3), "width": round(column, 3), "merge": True}
            last = whole or first + take >= count
            if first or not last:
                entry["rows"] = [first, None if last else first + take]
            sheets[-1].append(entry)
            y += head + (take + (1 if totals and last else 0)) * S.TABLE_ROW_H + GAP
            first += take
            if last:
                break
            advance()
    return [s for s in sheets if s]


def create_quantity_sheets(options_json: str = "") -> str:
    """Lay the bill of quantities out on sheets. Options: paper (default A3, or the paper of the sheets made
    before), sections (ids of quantity_sections; default all), title, prices (true: the unit price and the cost of
    each row, from the cost rates, and a cost summary), language ("en" or "es") and currency, which are project
    settings. Sheets made before are laid out again:
    they keep their numbers and title blocks, and other things placed on them. One undo step.
    Returns {sheets: [numbers]}."""
    if B._model is None:
        return A._fail("no model open")
    try:
        o = json.loads(options_json) if options_json else {}
    except ValueError:
        o = None
    if not isinstance(o, dict):
        return A._fail("bad options")
    old = _made()
    paper = str(o.get("paper") or (old[0].Scope if old else "") or "A3")
    if paper not in S.PAPERS:
        return A._fail(f"unknown paper size {paper}")
    from . import settings

    changes = {k: o[name] for k, name in (("document_language", "language"), ("currency", "currency")) if o.get(name) is not None}
    for k, v in changes.items():
        if (err := settings._error(k, v)) is not None:
            return A._fail(err)
    prices = bool(o.get("prices"))
    sections = _rows(prices)
    if (wanted := o.get("sections")) is not None:
        known = {s["id"] for s in SECTIONS}
        if not isinstance(wanted, list) or not wanted or (unknown := [w for w in wanted if w not in known]):
            return A._fail(f"unknown section {unknown[0]}" if isinstance(wanted, list) and wanted else "choose at least one section")
        sections = [row for row in sections if row[0]["id"] in wanted or row[0] is SUMMARY]
    if not sections:
        return A._fail("the model has nothing to count yet")
    pages = _layout(sections, paper, MIN_PRICED if prices else MIN_COLUMN)
    title = str(o.get("title") or "").strip()
    numbers: list = []

    def action():
        if changes and not (r := json.loads(settings.set_project_settings(json.dumps(changes)))).get("ok"):
            raise ValueError(r.get("error"))
        for i, entries in enumerate(pages):
            if i < len(old):
                sheet = old[i]
                sheet.Scope = paper
            else:
                sheet = S._new_sheet(paper, title or t("Quantities"), S._next_number(PREFIX))
            data = S._sheet_data(sheet)
            # what someone else placed on the sheet stays
            kept = [e for e in S._schedule_entries(sheet)
                    if not (isinstance(e.get("scheme"), dict) and str(e["scheme"].get("id", "")).startswith("quantities-"))]
            data.update({FLAG: True, S.SCHEDULES: entries + kept})
            S._write_sheet_data(sheet, data)
            numbers.append(S._number(sheet))
        for sheet in old[len(pages):]:
            S._remove_sheet(sheet)
        return len(pages)

    try:
        r = B._run_settings(action)
    except Exception as ex:
        return A._fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "sheets": numbers})
