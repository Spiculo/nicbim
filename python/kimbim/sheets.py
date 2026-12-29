# SPDX-License-Identifier: GPL-3.0-or-later
"""Sheets and project info (Slice 16, M4 exit). Same protocol as app_bridge.

A sheet (Archicad: a layout) is an IfcDocumentInformation with Purpose "SHEET" (Bonsai stores sheets
the same way): Identification = sheet number, Name = title, Scope = paper size. Each drawing placed on it
is an IfcDocumentReference to that sheet: Identification = the drawing's GlobalId (its name is read
from the drawing; IFC allows a Name or a referenced document, not both), Description = where it sits ({"x", "y"} top-left in sheet millimetres, "scale" as 1:n). IFC2X3 names these DocumentId and
ItemReference; its references have no Description (and a Name is not allowed beside the document), so
there the position follows the marker in Location: "kimbim:drawing#{...}". Sheets are model
data (versioned, undoable); their SVG is composed on demand from the drawings' cached SVG.

Project info goes where IFC keeps it (and where Archicad's IFC export puts it): project number in
IfcProject.Name, project name in IfcProject.LongName, the site address in IfcBuilding.BuildingAddress,
and the client as an IfcActor assigned to the project with the CLIENT role.
"""
from __future__ import annotations

import datetime
import json
import re

import ifcopenshell.api.document
import ifcopenshell.guid

from . import app_bridge as B
from . import authoring as A
from . import drawings as D
from . import drawgen as G
from .doclang import t

PURPOSE = "SHEET"
# Landscape, millimetres: ISO A sizes and the US ANSI/ARCH sizes (D232) in inches x 25.4.
PAPERS = {"A0": (1189, 841), "A1": (841, 594), "A2": (594, 420), "A3": (420, 297), "A4": (297, 210),
          "ANSI B": (431.8, 279.4), "ANSI D": (863.6, 558.8), "ARCH D": (914.4, 609.6),
          "ARCH E1": (1066.8, 762.0), "ARCH E": (1219.2, 914.4)}
PAPER_LABELS = {"A0": "A0 (1189 x 841 mm)", "A1": "A1 (841 x 594 mm)", "A2": "A2 (594 x 420 mm)",
                "A3": "A3 (420 x 297 mm)", "A4": "A4 (297 x 210 mm)", "ANSI B": "ANSI B (17 x 11 in)",
                "ANSI D": "ANSI D (34 x 22 in)", "ARCH D": "ARCH D (36 x 24 in)", "ARCH E1": "ARCH E1 (42 x 30 in)",
                "ARCH E": "ARCH E (48 x 36 in)"}


def papers() -> str:
    """The sheet papers, in order: [{"name", "label", "width", "height"}] (millimetres, landscape)."""
    return B._dump({"ok": True, "papers": [{"name": k, "label": PAPER_LABELS[k], "width": w, "height": h}
                                           for k, (w, h) in PAPERS.items()]})
MARGIN = 10.0
TITLE_W, TITLE_H = 180.0, 50.0
TITLE_BLOCK = "title_block"
TITLE_FIELDS = ("project", "project_number", "client", "address", "title", "sheet_number", "scale", "date", "issued", "revision")
_HEX = re.compile(r"#[0-9a-fA-F]{6}")


def _x3() -> bool:
    return B._model.schema == "IFC2X3"


def _number_attr() -> str:  # a sheet's number
    return "DocumentId" if _x3() else "Identification"


def _link_attr() -> str:  # the GlobalId of the drawing a placed view shows
    return "ItemReference" if _x3() else "Identification"


MARKER = "kimbim:drawing"


def _data(ref) -> str:  # where a placed view sits, as JSON
    if _x3():
        return (ref.Location or "").partition("#")[2]
    return ref.Description or ""


def _data_fields(data: str, marker: str = MARKER) -> dict:
    return {"Location": f"{marker}#{data}"} if _x3() else {"Location": marker, "Description": data}


def _number(sheet) -> str:
    return getattr(sheet, _number_attr())


def _link(ref) -> str:
    return getattr(ref, _link_attr())


def _sheet_data(sheet) -> dict:
    """The sheet's own JSON (Description): today only where its title block sits and its field
    overrides (D91: the sheet is freely editable)."""
    try:
        data = json.loads(sheet.Description or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _write_sheet_data(sheet, data: dict) -> None:
    sheet.Description = json.dumps(data, sort_keys=True) if data else None


GAP = 15.0  # between placed drawings
TITLE_BAND = 12.0  # the drawing title under each drawing


# ---------------------------------------------------------------- project info

def _project():
    return B._model.by_type("IfcProject")[0]


def _client_actor():
    for rel in B._model.by_type("IfcRelAssignsToActor"):
        role = rel.ActingRole
        if role is not None and role.Role == "CLIENT":
            return rel
    return None


def project_info() -> str:
    if B._model is None:
        return A._fail("no model open")
    project = _project()
    building = next(iter(B._model.by_type("IfcBuilding")), None)
    address = getattr(building, "BuildingAddress", None) if building else None
    rel = _client_actor()
    client = rel.RelatingActor.TheActor if rel else None
    return B._dump({"ok": True, "number": project.Name or "", "name": project.LongName or "",
                    "client": (getattr(client, "Name", None) or getattr(client, "FamilyName", None) or "") if client else "",
                    "address": ", ".join(address.AddressLines or ()) if address is not None and address.AddressLines else ""})


def _remove_if_unused(f, entity):
    """Remove a replaced organization, role or address once nothing refers to it (no loose records)."""
    if entity is not None and f.get_total_inverses(entity) == 0:
        f.remove(entity)


def set_project_info(info_json: str) -> str:
    """{number, name, client, address}: any of them; empty strings clear."""
    if B._model is None:
        return A._fail("no model open")
    try:
        info = json.loads(info_json)
    except ValueError as ex:
        return A._fail(f"bad input: {ex}")

    def action():
        f = B._model
        project = _project()
        if "number" in info:
            project.Name = info["number"] or None
        if "name" in info:
            project.LongName = info["name"] or None
        if "address" in info:
            building = next(iter(f.by_type("IfcBuilding")), None)
            if building is not None:
                if info["address"]:
                    if building.BuildingAddress is None:
                        building.BuildingAddress = f.createIfcPostalAddress(Purpose="SITE")
                    building.BuildingAddress.AddressLines = [info["address"]]
                else:
                    old, building.BuildingAddress = building.BuildingAddress, None
                    _remove_if_unused(f, old)
        if "client" in info:
            rel = _client_actor()
            if rel is not None:
                actor, role = rel.RelatingActor, rel.ActingRole
                f.remove(rel)
                org = actor.TheActor
                f.remove(actor)
                _remove_if_unused(f, role)
                _remove_if_unused(f, org)  # imported files can share it (e.g. with owner history)
            if info["client"]:
                org = f.createIfcOrganization(Name=info["client"])
                actor = f.createIfcActor(GlobalId=ifcopenshell.guid.new(), Name=info["client"], TheActor=org)
                role = f.createIfcActorRole(Role="CLIENT")
                f.createIfcRelAssignsToActor(GlobalId=ifcopenshell.guid.new(), RelatedObjects=[project],
                                             RelatingActor=actor, ActingRole=role)
        return 1

    return B._dump(B._run(action, affects_drawings=False))


# ---------------------------------------------------------------- sheets

def _sheets():
    out = [d for d in B._model.by_type("IfcDocumentInformation") if d.Purpose == PURPOSE]
    return sorted(out, key=lambda d: _number(d) or "")


def _sheet(number: str):
    return next((d for d in _sheets() if _number(d) == number), None)


def _views(sheet):
    refs = sheet.DocumentReferences if _x3() else getattr(sheet, "HasDocumentReferences", ())
    return [r for r in refs or () if (r.Location or "").partition("#")[0] == MARKER]


def _name(ref) -> str:
    d = D._drawing(_link(ref))
    return (d.Name or "") if d is not None else ""


def _placement(ref) -> dict:
    try:
        data = json.loads(_data(ref) or "{}")
    except ValueError:
        data = {}
    return {"x": float(data.get("x", MARGIN)), "y": float(data.get("y", MARGIN)), "scale": int(data.get("scale", 100))}


def _drawing_size(guid: str, hidden=()):
    """The drawing's size on paper at 1:100 (mm) and its unstyled SVG (generated if needed); `hidden`:
    the elements the sheet's purpose leaves out (D73)."""
    r = D.raw_drawing(guid, "", hidden)
    if not r.get("ok"):
        return None, r.get("error", "could not generate the drawing")
    return _svg_size(r["svg"]), r["svg"]


def sheets() -> str:
    """[{number, title, paper, width, height, views: [{drawing, name, x, y, w, h, scale}]}] (mm)."""
    if B._model is None:
        return B._dump({"sheets": []})
    out = []
    for sheet in _sheets():
        w, h = PAPERS.get(sheet.Scope or "A1", PAPERS["A1"])
        views = []
        for ref in _views(sheet):
            p = _placement(ref)
            size = _cached_size(_link(ref))
            k = _native_scale(_link(ref)) / p["scale"]
            views.append({"drawing": _link(ref), "name": _name(ref), "x": p["x"], "y": p["y"],
                          "w": round(size[0] * k, 3), "h": round(size[1] * k, 3), "scale": p["scale"]})
        legends = []
        refs = _legends(sheet)
        if refs:
            lw, lh = _legend_size(sheet)
            for ref in refs:
                p = _placement(ref)
                legends.append({"id": _link(ref), "x": p["x"], "y": p["y"], "w": round(lw, 3), "h": round(lh, 3)})
        out.append({"number": _number(sheet), "title": sheet.Name or "", "paper": sheet.Scope or "A1",
                    "width": w, "height": h, "background": _sheet_data(sheet).get("background") or "#ffffff",
                    "views": views, "legends": legends,
                    "symbols": _symbol_listing(sheet), "title_block": _title_block_listing(sheet),
                    "has_tables": bool(_schedule_entries(sheet) or _list_entries(sheet))})
    return B._dump({"sheets": out})


SHEET_SETS = "sheet_sets"  # D172: named subsets of sheets for batch publishing


def sheet_sets() -> str:
    """The project's named sheet sets: [{name, sheets: [number]}] by name."""
    from . import settings

    data = settings.current().get(SHEET_SETS, {})
    sets = []
    if isinstance(data, dict):
        for name in sorted(data):
            numbers = data[name]
            if isinstance(numbers, list):
                sets.append({"name": name, "sheets": [str(n) for n in numbers]})
    return B._dump({"ok": True, "sets": sets})


def save_sheet_set(name: str, numbers_json: str) -> str:
    """Save (or replace) a named set of existing sheet numbers."""
    from . import settings

    name = str(name or "").strip()
    if not name:
        return A._fail("type a set name")
    try:
        numbers = [str(n) for n in json.loads(numbers_json)]
    except (TypeError, ValueError) as ex:
        return A._fail(str(ex))
    known = {_number(s) for s in _sheets()} if B._model is not None else set()
    missing = [n for n in numbers if n not in known]
    if missing:
        return A._fail(f"unknown sheet(s): {', '.join(missing)}")
    data = settings.current().get(SHEET_SETS, {})
    data = dict(data) if isinstance(data, dict) else {}
    data[name] = numbers
    return settings.set_project_settings(json.dumps({SHEET_SETS: data}))


def delete_sheet_set(name: str) -> str:
    """Remove a named set (the sheets themselves stay)."""
    from . import settings

    data = settings.current().get(SHEET_SETS, {})
    data = dict(data) if isinstance(data, dict) else {}
    if name not in data:
        return A._fail("unknown sheet set")
    data.pop(name)
    return settings.set_project_settings(json.dumps({SHEET_SETS: data}))


_sizes: dict[str, tuple] = {}  # drawing GlobalId -> (model state, size): the last size measured


def _svg_size(svg: str):
    """A drawing's paper size (mm). The width/height attributes are authoritative: a detail's
    viewBox is in metres (D112), while a plan's is its paper millimetres at 1:100."""
    m = re.search(r'\bwidth="([\d.]+)mm"\s+height="([\d.]+)mm"', svg)
    if m:
        return float(m.group(1)), float(m.group(2))
    m = re.search(r'viewBox="([-\d.]+) ([-\d.]+) ([\d.]+) ([\d.]+)"', svg)
    return (float(m.group(3)), float(m.group(4))) if m else (0.0, 0.0)


def _is_detail(guid: str) -> bool:
    d = D._drawing(guid) if B._model is not None else None
    return d is not None and D._detail_settings(d) is not None


def _native_scale(guid: str) -> int:
    """The scale a drawing is generated at: its own 1:n (drawings.set_scale), 1:20 for a detail without
    one, 1:100 for the others. Plans, sections and elevations are drawn in paper millimetres at that
    scale; a detail's content is in metres (D112)."""
    d = D._drawing(guid) if B._model is not None else None
    if d is None:
        return 100
    detail = D._detail_settings(d)
    if detail is not None:
        return int(detail.get("scale") or 20)
    s = G.settings_of(d) or {}
    return max(1, int(s.get("scale") or 100))


def _paper_factor(guid: str, placed: int) -> float:
    """Sheet millimetres per unit of the drawing's SVG when it is placed at 1:placed."""
    if _is_detail(guid):
        return 1000.0 / placed
    return _native_scale(guid) / placed


def _cached_size(guid: str):
    """The drawing's size on paper. sheets() runs on the GUI thread after every edit, so a drawing is
    generated here only when it was never measured; otherwise its last size is kept until a generation
    at the current state (the sheet's, in the background) is in the drawing cache."""
    state = D._state_key()
    known = _sizes.get(guid)
    if known is not None and known[0] == state:
        return known[1]
    svg = next((s for k, s in D._cache.get(guid, {}).items() if k[:2] == state), None)
    if svg is not None:
        try:  # the cache holds the hidden-line result; the drawing grows with its marks (level marks beside it)
            size = _svg_size(D._drafted(svg, D._drawing(guid)))
        except Exception:  # noqa: BLE001 (a size is better than none)
            size = _svg_size(svg)
    elif known is not None:
        return known[1]
    else:
        size = _drawing_size(guid)[0] or (0.0, 0.0)
    _sizes[guid] = (state, size)
    return size


def _next_number(prefix: str = "A") -> str:
    taken = {_number(d) for d in _sheets()}
    n = 1
    while f"{prefix}{n:02d}" in taken:
        n += 1
    return f"{prefix}{n:02d}"


def _new_sheet(paper: str, title: str, number: str):
    """Inside an action: a sheet document."""
    f = B._model
    info = ifcopenshell.api.document.add_information(f)
    ifcopenshell.api.document.edit_information(f, information=info, attributes={
        _number_attr(): number, "Name": (title or "").strip() or f"Sheet {number}",
        "Purpose": PURPOSE, "Scope": paper})
    return info


def add_sheet(paper: str, title: str) -> str:
    """A new sheet on one of PAPERS (landscape), numbered automatically A01, A02..."""
    if B._model is None:
        return A._fail("no model open")
    if paper not in PAPERS:
        return A._fail(f"unknown paper size {paper}")
    number = _next_number()

    def action():
        _new_sheet(paper, title, number)
        return 1

    return B._dump({**B._run(action, affects_drawings=False), "number": number})


def edit_sheet(number: str, changes_json: str) -> str:
    """{title, number, paper}; a new number must be free."""
    sheet = _sheet(number) if B._model is not None else None
    if sheet is None:
        return A._fail("unknown sheet")
    try:
        changes = json.loads(changes_json)
    except ValueError as ex:
        return A._fail(f"bad input: {ex}")
    if "paper" in changes and changes["paper"] not in PAPERS:
        return A._fail("unknown paper size")
    if changes.get("number") and changes["number"] != number and _sheet(changes["number"]) is not None:
        return A._fail("that sheet number is taken")

    def action():
        attributes = {}
        if changes.get("title"):
            attributes["Name"] = changes["title"]
        if changes.get("number"):
            attributes[_number_attr()] = changes["number"]
        if changes.get("paper"):
            attributes["Scope"] = changes["paper"]
        ifcopenshell.api.document.edit_information(B._model, information=sheet, attributes=attributes)
        return 1

    return B._dump(B._run(action, affects_drawings=False))


def update_sheet(number: str, changes_json: str) -> str:
    """The sheet settings dialog's one undo step: {title, number, paper, background,
    placements: {drawing guid: {scale}}, removed: [drawing guid]}."""
    sheet = _sheet(number) if B._model is not None else None
    if sheet is None:
        return A._fail("unknown sheet")
    try:
        changes = json.loads(changes_json or "{}")
    except ValueError as ex:
        return A._fail(f"bad input: {ex}")
    if not isinstance(changes, dict):
        return A._fail("bad input: expected an object")
    new_number = str(changes.get("number") or number).strip()
    if not new_number:
        return A._fail("bad sheet number")
    if new_number != number and _sheet(new_number) is not None:
        return A._fail("that sheet number is taken")
    paper = changes.get("paper")
    if paper is not None and paper not in PAPERS:
        return A._fail("unknown paper size")
    background = changes.get("background")
    if background is not None and not (isinstance(background, str) and _HEX.fullmatch(background)):
        return A._fail("bad background colour")
    scales = {}
    placements = changes.get("placements") or {}
    if not isinstance(placements, dict):
        return A._fail("bad placements")
    for guid, placement in placements.items():
        try:
            scale = int((placement or {}).get("scale"))
        except (TypeError, ValueError, AttributeError):
            return A._fail("bad scale")
        if scale <= 0:
            return A._fail("bad scale")
        scales[str(guid)] = scale
    removed = changes.get("removed") or []
    if not isinstance(removed, list):
        return A._fail("bad removals")
    removed = {str(g) for g in removed}

    def action():
        attributes = {}
        if "title" in changes:
            attributes["Name"] = str(changes["title"] or "").strip() or None
        if new_number != number:
            attributes[_number_attr()] = new_number
        if paper:
            attributes["Scope"] = paper
        if attributes:
            ifcopenshell.api.document.edit_information(B._model, information=sheet, attributes=attributes)
        data = _sheet_data(sheet)
        if "background" in changes:
            if background and background.lower() != "#ffffff":
                data["background"] = background.lower()
            else:
                data.pop("background", None)
        _write_sheet_data(sheet, data)
        for guid, ref in ((_link(r), r) for r in _views(sheet)):
            if guid in removed:
                ifcopenshell.api.document.remove_reference(B._model, reference=ref)
            elif guid in scales:
                p = _placement(ref)
                p["scale"] = scales[guid]
                payload = json.dumps({"x": round(p["x"], 3), "y": round(p["y"], 3), "scale": p["scale"]})
                for name, value in _data_fields(payload).items():
                    setattr(ref, name, value)
        if new_number != number:  # the purpose override follows the sheet
            from . import settings as S

            current = S.current()
            purposes = dict(current.get("sheet_purposes", {}))
            if number in purposes:
                purposes[new_number] = purposes.pop(number)
                current["sheet_purposes"] = purposes
                S.restore(current)
        return 1

    return B._dump({**B._run_settings(action, affects_drawings=False), "number": new_number})


def delete_sheet(number: str) -> str:
    sheet = _sheet(number) if B._model is not None else None
    if sheet is None:
        return A._fail("unknown sheet")

    def action():
        _remove_sheet(sheet)
        return 1

    return B._dump(B._run(action, affects_drawings=False))


def _remove_sheet(sheet) -> None:
    """Inside an action."""
    for ref in _views(sheet) + _legends(sheet) + _symbols(sheet):
        ifcopenshell.api.document.remove_reference(B._model, reference=ref)
    ifcopenshell.api.document.remove_information(B._model, information=sheet)


def _free_spot(sheet, w, h):
    """Where a w x h drawing fits: left to right, top to bottom, clear of the others and the title block."""
    width, height = PAPERS.get(sheet.Scope or "A1", PAPERS["A1"])
    taken = []
    for ref in _views(sheet):
        p = _placement(ref)
        sw, sh = _cached_size(_link(ref))
        k = _native_scale(_link(ref)) / p["scale"]
        taken.append((p["x"], p["y"], sw * k, sh * k + TITLE_BAND))
    for ref in _legends(sheet):
        p = _placement(ref)
        lw, lh = _legend_size(sheet)
        taken.append((p["x"], p["y"], lw, lh))
    for item in _symbol_listing(sheet):  # D87
        taken.append((item["x"], item["y"], item["w"], item["h"]))
    for item in _placed_tables(sheet):  # schedules and lists (Archicad: a schedule is a layout item)
        taken.append(item)
    tx, ty = _title_block_geometry(sheet)
    taken.append((tx, ty, TITLE_W, TITLE_H))
    y = MARGIN + 5
    while y + h <= height - MARGIN:
        x = MARGIN + 5
        while x + w <= width - MARGIN:
            box = (x, y, w, h + TITLE_BAND)
            clash = next((t for t in taken if box[0] < t[0] + t[2] + GAP and t[0] < box[0] + box[2] + GAP
                          and box[1] < t[1] + t[3] + GAP and t[1] < box[1] + box[3] + GAP), None)
            if clash is None:
                return x, y
            x = clash[0] + clash[2] + GAP
        y += 10
    # No free room: the spot overlapping the others least (the user moves it), not on top of another drawing.
    def overlap(x, y):
        return sum(max(0.0, min(x + w, t[0] + t[2]) - max(x, t[0])) * max(0.0, min(y + h + TITLE_BAND, t[1] + t[3]) - max(y, t[1]))
                   for t in taken)

    candidates = [(MARGIN + 5 + i * 5.0, MARGIN + 5 + j * 5.0)
                  for j in range(int(max(0.0, height - 2 * MARGIN - 5 - h) // 5) + 1)
                  for i in range(int(max(0.0, width - 2 * MARGIN - 5 - w) // 5) + 1)]
    return min(candidates, key=lambda c: (round(overlap(*c), 3), c[1], c[0]))


def place_drawing(number: str, drawing_guid: str, x=-1, y=-1, scale=100) -> str:
    """Put a drawing on a sheet at scale 1:scale; x, y < 0 finds a free spot (top-left, mm)."""
    sheet = _sheet(number) if B._model is not None else None
    if sheet is None:
        return A._fail("unknown sheet")
    d = D._drawing(drawing_guid)
    if d is None:
        return A._fail("not a drawing")
    try:
        x, y, scale = float(x), float(y), int(scale)
    except (TypeError, ValueError):
        return A._fail("bad position or scale")
    if scale <= 0:
        return A._fail("bad scale")
    if any(_link(r) == drawing_guid for r in _views(sheet)):
        return A._fail("the drawing is already on this sheet")
    size, _ = _drawing_size(drawing_guid)
    if size is None:
        return A._fail("could not generate the drawing")
    native = _native_scale(drawing_guid)
    if scale == 100 and native != 100:  # a detail goes on the sheet at its own scale by default
        scale = native
    k = native / scale  # the size attributes are at the drawing's native scale
    if x < 0 or y < 0:
        x, y = _free_spot(sheet, size[0] * k, size[1] * k)

    def action():
        f = B._model
        ref = ifcopenshell.api.document.add_reference(f, information=sheet)
        ifcopenshell.api.document.edit_reference(f, reference=ref, attributes={
            _link_attr(): drawing_guid,
            **_data_fields(json.dumps({"x": round(x, 3), "y": round(y, 3), "scale": scale}))})
        return 1

    return B._dump(B._run(action, affects_drawings=False))


def _edit_placed(number, drawing_guid, change):
    sheet = _sheet(number) if B._model is not None else None
    ref = next((r for r in _views(sheet) if _link(r) == drawing_guid), None) if sheet else None
    if ref is None:
        return A._fail("the drawing is not on that sheet")

    def action():
        p = _placement(ref)
        change(p)
        data = json.dumps({"x": round(p["x"], 3), "y": round(p["y"], 3), "scale": p["scale"]})
        for name, value in _data_fields(data).items():
            setattr(ref, name, value)
        return 1

    return B._dump(B._run(action, affects_drawings=False))


def move_placed(number: str, drawing_guid: str, x, y) -> str:
    try:
        x, y = float(x), float(y)
    except (TypeError, ValueError):
        return A._fail("bad position")
    return _edit_placed(number, drawing_guid, lambda p: p.update(x=x, y=y))


def set_placed_scale(number: str, drawing_guid: str, scale) -> str:
    try:
        scale = int(scale)
    except (TypeError, ValueError):
        return A._fail("bad scale")
    if scale <= 0:
        return A._fail("bad scale")
    return _edit_placed(number, drawing_guid, lambda p: p.update(scale=scale))


def update_placed(number: str, drawing_guid: str, changes_json: str) -> str:
    """The placed drawing's settings in one undo step: {x, y, scale, title}. A new title renames the
    drawing itself; a move or a new scale does not make its generated linework stale."""
    sheet = _sheet(number) if B._model is not None else None
    ref = next((r for r in _views(sheet) if _link(r) == drawing_guid), None) if sheet else None
    if ref is None:
        return A._fail("the drawing is not on that sheet")
    drawing = D._drawing(drawing_guid)
    if drawing is None:
        return A._fail("not a drawing")
    changes = _symbol_options(changes_json)
    if changes is None:
        return A._fail("bad input")
    try:
        if "x" in changes:
            changes["x"] = float(changes["x"])
        if "y" in changes:
            changes["y"] = float(changes["y"])
        if "scale" in changes:
            changes["scale"] = int(changes["scale"])
            if changes["scale"] <= 0:
                return A._fail("bad scale")
    except (TypeError, ValueError):
        return A._fail("bad position or scale")
    title = None
    if "title" in changes:
        title = str(changes["title"] or "").strip()
        if not title:
            return A._fail("type a name")

    def action():
        p = _placement(ref)
        if "x" in changes:
            p["x"] = round(changes["x"], 3)
        if "y" in changes:
            p["y"] = round(changes["y"], 3)
        if "scale" in changes:
            p["scale"] = changes["scale"]
        payload = json.dumps({"x": p["x"], "y": p["y"], "scale": p["scale"]})
        for name, value in _data_fields(payload).items():
            setattr(ref, name, value)
        if title is not None:
            drawing.Name = title
        return 1

    return B._dump(B._run(action, affects_drawings=title is not None))


def remove_drawing_placements(guid: str) -> None:
    """Remove every sheet reference that places this drawing (its sheets would otherwise keep a broken
    view). Called inside delete_drawing's undo step."""
    for sheet in _sheets():
        for ref in list(_views(sheet)):
            if _link(ref) == guid:
                ifcopenshell.api.document.remove_reference(B._model, reference=ref)


def remove_placed(number: str, drawing_guid: str) -> str:
    sheet = _sheet(number) if B._model is not None else None
    ref = next((r for r in _views(sheet) if _link(r) == drawing_guid), None) if sheet else None
    if ref is None:
        return A._fail("the drawing is not on that sheet")

    def action():
        ifcopenshell.api.document.remove_reference(B._model, reference=ref)
        return 1

    return B._dump(B._run(action, affects_drawings=False))


# ---------------------------------------------------------------- legends (D74)
# A legend is a reference on the sheet like a placed drawing, with its own marker: an id (in the drawing
# link's attribute) and {"x", "y"} (mm). It is drawn from the sheet's purpose.

LEGEND = "kimbim:legend"


def _legends(sheet):
    refs = sheet.DocumentReferences if _x3() else getattr(sheet, "HasDocumentReferences", ())
    return [r for r in refs or () if (r.Location or "").partition("#")[0] == LEGEND]


def _sheet_resolved(number: str):
    from . import graphics, settings as S

    return graphics.resolve(S.current().get("sheet_purposes", {}).get(number) or None)


def _legend_max_height(sheet):
    """How tall a legend may be on this sheet (D91: it lists every rule when it fits)."""
    _, h = PAPERS.get(sheet.Scope or "A1", PAPERS["A1"])
    return h - 2 * MARGIN


def _legend_size(sheet):
    """The legend's size for listing and placing: from the whole model, so listing sheets never
    generates drawings (the composed legend, limited to the sheet's drawings, may have fewer rows)."""
    from . import graphics

    _, w, h = graphics.legend_svg(_sheet_resolved(_number(sheet)), max_height=_legend_max_height(sheet))
    return w, h


def _legend_content(sheet, resolved):
    """(body, w, h): the sheet purpose's legend, limited to the elements its drawings show."""
    from . import graphics

    views = _views(sheet)
    guids = set()
    for ref in views:
        size, svg = _drawing_size(_link(ref), resolved["hidden"])
        if size is not None:
            guids.update(re.findall(r'ifc:guid="([^"]+)"', svg))
    return graphics.legend_svg(resolved, guids if views else None, max_height=_legend_max_height(sheet))


def place_legend(number: str) -> str:
    """A legend of the sheet's purpose, at a free spot."""
    sheet = _sheet(number) if B._model is not None else None
    if sheet is None:
        return A._fail("unknown sheet")
    x, y = _free_spot(sheet, *_legend_size(sheet))
    legend_id = ifcopenshell.guid.new()[:8]

    def action():
        f = B._model
        ref = ifcopenshell.api.document.add_reference(f, information=sheet)
        ifcopenshell.api.document.edit_reference(f, reference=ref, attributes={
            _link_attr(): legend_id, **_data_fields(json.dumps({"x": round(x, 3), "y": round(y, 3)}), LEGEND)})
        return 1

    try:
        r = B._run(action, affects_drawings=False)
    except Exception as ex:
        return A._fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "id": legend_id})


def _legend_ref(number, legend_id):
    sheet = _sheet(number) if B._model is not None else None
    return next((r for r in _legends(sheet) if _link(r) == legend_id), None) if sheet else None


def move_legend(number: str, legend_id: str, x, y) -> str:
    try:
        x, y = float(x), float(y)
    except (TypeError, ValueError):
        return A._fail("bad position")
    ref = _legend_ref(number, legend_id)
    if ref is None:
        return A._fail("the legend is not on that sheet")

    def action():
        for name, value in _data_fields(json.dumps({"x": round(x, 3), "y": round(y, 3)}), LEGEND).items():
            setattr(ref, name, value)
        return 1

    return B._dump(B._run(action, affects_drawings=False))


def remove_legend(number: str, legend_id: str) -> str:
    ref = _legend_ref(number, legend_id)
    if ref is None:
        return A._fail("the legend is not on that sheet")

    def action():
        ifcopenshell.api.document.remove_reference(B._model, reference=ref)
        return 1

    return B._dump(B._run(action, affects_drawings=False))


# ---------------------------------------------------------------- symbols (D87)
# North arrows, scale bars and revision clouds on a sheet: references like legends, with their own
# marker: an id and {"kind", "x", "y" (top-left, mm), "w", "h" (a cloud's size), "text" (a cloud's
# revision), "drawing" (the placed drawing a scale bar or north arrow belongs to; default the first)}.

SYMBOL = "kimbim:symbol"
SYMBOL_KINDS = ("north", "scalebar", "cloud", "text", "image")  # image: D98, a picture on the sheet


def _symbols(sheet):
    refs = sheet.DocumentReferences if _x3() else getattr(sheet, "HasDocumentReferences", ())
    return [r for r in refs or () if (r.Location or "").partition("#")[0] == SYMBOL]


def _symbol_data(ref) -> dict:
    try:
        data = json.loads(_data(ref) or "{}")
    except ValueError:
        data = {}
    return data if isinstance(data, dict) else {}


def _symbol_scale(sheet, data) -> int:
    views = _views(sheet)
    ref = next((r for r in views if _link(r) == data.get("drawing")), views[0] if views else None)
    return _placement(ref)["scale"] if ref is not None else 100


def _symbol_geometry(sheet, data):
    """(geometry in mm with y up from the box's bottom-left, width, height) of a sheet symbol."""
    from . import symbols as Sy

    kind = data.get("kind")
    if kind == "north":
        return Sy.north_arrow((8.0, 8.0), Sy.true_north(), 1.0), 16.0, 22.0
    if kind == "scalebar":
        scale = _symbol_scale(sheet, data)
        geom = Sy.scale_bar((2.0, 6.0), scale, 1.0)
        width = max(p[0] for c in geom["curves"] for p in c) + 6.0
        return geom, width, 13.0
    if kind == "image":  # D98: drawn by symbols_svg as an <image>
        return {"curves": [], "solids": [], "labels": []}, float(data.get("w", 80.0)), float(data.get("h", 60.0))
    if kind == "text":  # D91: free text on a sheet, moved and edited like any placed item
        text = str(data.get("text") or "")
        size = float(data.get("size", 3.5))
        geom = {"curves": [], "solids": [],
                "labels": [{"text": text, "at": (0.0, size * 0.6), "size": size, "anchor": "start", "angle": 0.0}]}
        return geom, max(1.8 * size * len(text), size), size * 1.4
    w, h = float(data.get("w", 60.0)), float(data.get("h", 40.0))
    return Sy.revision_cloud([(0, 0), (w, 0), (w, h), (0, h)], str(data.get("text") or ""), 2.5, 1.0), w, h


def symbols_svg(sheet) -> list:
    """The sheet's symbols as SVG groups in sheet mm (black, as the sheet's chrome)."""
    from . import symbols as Sy

    out = []
    for ref in _symbols(sheet):
        data = _symbol_data(ref)
        if data.get("kind") not in SYMBOL_KINDS:
            continue
        geom, _w, h = _symbol_geometry(sheet, data)
        x, y = float(data.get("x", MARGIN)), float(data.get("y", MARGIN))
        if data["kind"] == "image":
            out.append(_image_svg(data, x, y))
            continue
        parts = Sy.svg_parts(geom, lambda p, x=x, y=y, h=h: (x + p[0], y + h - p[1]))
        body = "\n".join(parts).replace('data-fill="pen"', 'fill="#000000"').replace("<text ", '<text fill="#000000" stroke="none" ')
        out.append(f'<g class="kimbim-sheet-symbol" data-symbol="{data["kind"]}" fill="none" stroke="#000000" '
                   f'stroke-width="0.25" font-family="sans-serif">\n{body}\n</g>')
    return out


def _image_svg(data: dict, x: float, y: float) -> str:
    """A sheet picture as an SVG <image> (embedded, so exports carry it); a missing file is a crossed box."""
    import base64

    from . import underlays

    w, h = float(data.get("w", 80.0)), float(data.get("h", 60.0))
    p = underlays.file_path(str(data.get("file") or ""))
    if p is None:
        return (f'<g class="kimbim-sheet-symbol" data-symbol="image" fill="none" stroke="#c00000" stroke-width="0.25">'
                f'<rect x="{x:.3f}" y="{y:.3f}" width="{w:.3f}" height="{h:.3f}"/>'
                f'<path d="M{x:.3f},{y:.3f} L{x + w:.3f},{y + h:.3f} M{x + w:.3f},{y:.3f} L{x:.3f},{y + h:.3f}"/></g>')
    raw = p.read_bytes()
    mime = "image/png" if raw[:4] == b"\x89PNG" else "image/jpeg"
    href = f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")
    return (f'<image class="kimbim-sheet-symbol" data-symbol="image" x="{x:.3f}" y="{y:.3f}" width="{w:.3f}" '
            f'height="{h:.3f}" preserveAspectRatio="none" xlink:href="{href}" href="{href}"/>')


def _sheet_files(skip=()) -> list:
    """Every picture file the sheets use (D98), kept in the settings so versions and .nic files carry them.
    `skip`: symbol ids being removed (inverse references can still list them inside the transaction)."""
    names = set()
    for sheet in _sheets():
        for ref in _symbols(sheet):
            if _link(ref) in skip:
                continue
            data = _symbol_data(ref)
            if data.get("kind") == "image" and data.get("file"):
                names.add(str(data["file"]))
    return sorted(names)


def _sync_sheet_files(skip=()):
    from . import settings as S

    names = _sheet_files(skip)
    if S.current().get("sheet_files", []) != names:
        st = S.current()
        st["sheet_files"] = names
        S.restore(st)


def place_sheet_image(number: str, path: str, options_json: str = "") -> str:
    """D98 (Archicad's Figure on a layout): a PNG or JPEG copied into the project and placed on a sheet,
    `w` mm wide (80 by default; the height keeps its proportions) at options x, y or a free spot."""
    import pathlib
    import shutil

    from . import underlays

    sheet = _sheet(number) if B._model is not None else None
    if sheet is None:
        return A._fail("unknown sheet")
    o = _symbol_options(options_json)
    if o is None:
        return A._fail("bad options")
    src = pathlib.Path(path)
    if not src.is_file():
        return A._fail(f"no such file: {path}")
    try:
        pw, ph, _dpi = underlays._image_size(src)
        w = float(o.get("w", 80.0))
        if w <= 0 or pw <= 0 or ph <= 0:
            return A._fail("bad size")
        h = round(w * ph / pw, 3)
        x, y = (float(o["x"]), float(o["y"])) if "x" in o and "y" in o else _free_spot(sheet, w, h)
    except (TypeError, ValueError) as ex:
        return A._fail(str(ex))
    data = src.read_bytes()
    name = underlays.blob_name(data, ".png" if data[:4] == b"\x89PNG" else ".jpg")
    store = underlays.store_dir()
    store.mkdir(parents=True, exist_ok=True)
    if not (store / name).is_file():
        shutil.copyfile(src, store / name)
    info = {"kind": "image", "file": name, "x": round(x, 3), "y": round(y, 3), "w": round(w, 3), "h": h,
            "ratio": ph / pw, "name": src.name}
    symbol_id = ifcopenshell.guid.new()[:8]

    def action():
        ref = ifcopenshell.api.document.add_reference(B._model, information=sheet)
        ifcopenshell.api.document.edit_reference(B._model, reference=ref, attributes={
            _link_attr(): symbol_id, **_data_fields(json.dumps(info), SYMBOL)})
        _sync_sheet_files()
        return 1

    return B._dump({**B._run_settings(action), "id": symbol_id})


def _symbol_ref(number, symbol_id):
    sheet = _sheet(number) if B._model is not None else None
    return (sheet, next((r for r in _symbols(sheet) if _link(r) == symbol_id), None)) if sheet else (None, None)


def _symbol_options(options_json):
    try:
        o = json.loads(options_json) if options_json else {}
    except ValueError:
        return None
    return o if isinstance(o, dict) else None


def place_sheet_symbol(number: str, kind: str, options_json: str = "") -> str:
    """A north arrow, a scale bar (the scale of the sheet's first drawing, or options.drawing's) or a
    revision cloud (options: text, w, h in mm) on a sheet; options x, y (top-left mm) or a free spot."""
    sheet = _sheet(number) if B._model is not None else None
    if sheet is None:
        return A._fail("unknown sheet")
    if kind not in SYMBOL_KINDS:
        return A._fail(f"unknown sheet symbol {kind}")
    o = _symbol_options(options_json)
    if o is None:
        return A._fail("bad options")
    data = {"kind": kind}
    try:
        if kind == "cloud":
            data.update(w=float(o.get("w", 60.0)), h=float(o.get("h", 40.0)), text=str(o.get("text") or ""))
            if data["w"] <= 0 or data["h"] <= 0:
                return A._fail("bad size")
        if kind == "text":
            data["text"] = str(o.get("text") or "")
            if not data["text"].strip():
                return A._fail("the sheet text is empty")
            data["size"] = float(o.get("size", 3.5))
            if data["size"] <= 0:
                return A._fail("bad size")
        if o.get("drawing"):
            data["drawing"] = str(o["drawing"])
        _geom, w, h = _symbol_geometry(sheet, data)
        if "x" in o and "y" in o:
            x, y = float(o["x"]), float(o["y"])
        else:
            x, y = _free_spot(sheet, w, h)
    except (TypeError, ValueError):
        return A._fail("bad options")
    data.update(x=round(x, 3), y=round(y, 3))
    symbol_id = ifcopenshell.guid.new()[:8]

    def action():
        ref = ifcopenshell.api.document.add_reference(B._model, information=sheet)
        ifcopenshell.api.document.edit_reference(B._model, reference=ref, attributes={
            _link_attr(): symbol_id, **_data_fields(json.dumps(data), SYMBOL)})
        return 1

    return B._dump({**B._run(action, affects_drawings=False), "id": symbol_id})


def set_sheet_symbol(number: str, symbol_id: str, changes_json: str) -> str:
    """Move or change a sheet symbol: {x, y, w, h, text, drawing}."""
    sheet, ref = _symbol_ref(number, symbol_id)
    if ref is None:
        return A._fail("the symbol is not on that sheet")
    o = _symbol_options(changes_json)
    if o is None:
        return A._fail("bad input")
    data = _symbol_data(ref)
    try:
        for k in ("x", "y", "w", "h"):
            if k in o:
                data[k] = round(float(o[k]), 3)
        if "size" in o:  # D91: a sheet text's size
            data["size"] = round(float(o["size"]), 3)
            if data["size"] <= 0:
                return A._fail("bad size")
    except (TypeError, ValueError):
        return A._fail("bad input")
    if data.get("w", 1) <= 0 or data.get("h", 1) <= 0:
        return A._fail("bad size")
    if data.get("kind") == "image" and "w" in o and "h" not in o:  # a picture keeps its proportions
        data["h"] = round(data["w"] * float(data.get("ratio") or 1.0), 3)
    for k in ("text", "drawing"):
        if k in o:
            data[k] = str(o[k] or "")

    def action():
        for name, value in _data_fields(json.dumps(data), SYMBOL).items():
            setattr(ref, name, value)
        return 1

    return B._dump(B._run(action, affects_drawings=False))


def move_sheet_symbol(number: str, symbol_id: str, x, y) -> str:
    try:
        return set_sheet_symbol(number, symbol_id, json.dumps({"x": float(x), "y": float(y)}))
    except (TypeError, ValueError):
        return A._fail("bad position")


def remove_sheet_symbol(number: str, symbol_id: str) -> str:
    _sheet_, ref = _symbol_ref(number, symbol_id)
    if ref is None:
        return A._fail("the symbol is not on that sheet")

    image = _symbol_data(ref).get("kind") == "image"

    def action():
        ifcopenshell.api.document.remove_reference(B._model, reference=ref)
        if image:
            _sync_sheet_files(skip={symbol_id})  # D98: its file goes with it (undo brings both back)
        return 1

    return B._dump(B._run_settings(action) if image else B._run(action, affects_drawings=False))


def _symbol_listing(sheet) -> list:
    out = []
    for ref in _symbols(sheet):
        data = _symbol_data(ref)
        if data.get("kind") not in SYMBOL_KINDS:
            continue
        _geom, w, h = _symbol_geometry(sheet, data)
        out.append({"id": _link(ref), "kind": data["kind"], "x": float(data.get("x", MARGIN)),
                    "y": float(data.get("y", MARGIN)), "w": round(w, 3), "h": round(h, 3), "text": data.get("text", ""),
                    "size": float(data.get("size", 0.0))})
    return out


# ---------------------------------------------------------------- schedules and lists on sheets
# Archicad's Interactive Schedule on a layout: a table placed on the sheet, stored in the sheet's own
# JSON (Description) so it is versioned and undoable with the sheet. The same for the auto-generated
# drawing list and sheet list (Archicad's Drawing list / Layout list).

SCHEDULES = "schedules"
LISTS = "lists"
LIST_KINDS = ("drawings", "sheets", "revisions", "table")
TABLE_TITLE_H = 6.0
TABLE_HEADER_H = 6.0
TABLE_ROW_H = 6.0
TABLE_TEXT = 3.5
TABLE_HEADER_TEXT = 4.0
TABLE_MIN_COL = 10.0
TABLE_PAD = 1.5
TABLE_CHAR = 0.55  # average glyph width, as a fraction of the font size


def _num(value, default) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return float(default)


def _schedule_entries(sheet) -> list:
    entries = _sheet_data(sheet).get(SCHEDULES)
    return [e for e in entries if isinstance(e, dict)] if isinstance(entries, list) else []


def _list_entries(sheet) -> list:
    entries = _sheet_data(sheet).get(LISTS)
    return [e for e in entries if isinstance(e, dict)] if isinstance(entries, list) else []


def _scheme_ref(scheme):
    """The scheme as the sheet stores it: an id (built-in or stored) or the scheme object itself."""
    if isinstance(scheme, dict):
        return scheme
    text = str(scheme or "").strip()
    if text.startswith("{"):
        try:
            return json.loads(text)
        except ValueError:
            return None
    return text


def _schedule_data(entry) -> dict:
    """The computed schedule of a placement, or an error dict (never raises)."""
    from . import schedules as Sch

    try:
        data = Sch.compute(entry.get("scheme"), Sch._truthy(entry.get("merge")))
    except Exception as ex:
        return {"ok": False, "error": f"{type(ex).__name__}: {ex}"}
    # D395: a long table continues in other placements: rows [from, to), `to` null in the last one, which
    # takes every row left (also those added since it was laid out) and the totals.
    part = entry.get("rows")
    if data.get("ok") and isinstance(part, list) and len(part) == 2:
        first, last = int(part[0] or 0), part[1]
        data = {**data, "rows": data["rows"][first:None if last is None else int(last)]}
        if last is not None:
            data["totals"] = []
        if first:
            data["scheme"] = {**data["scheme"], "name": f"{t(data['scheme'].get('name') or '')} {t('(continued)')}"}
    return data


def _schedule_height(entry) -> float:
    data = _schedule_data(entry)
    if not data.get("ok"):
        return TABLE_TITLE_H + TABLE_HEADER_H
    totals = data.get("totals") or []
    rows = len(data.get("rows") or [])
    total_row = TABLE_ROW_H if any(v is not None for v in totals) else 0.0
    return TABLE_TITLE_H + TABLE_HEADER_H + rows * TABLE_ROW_H + total_row


def _list_rows(kind: str, entry=None):
    """(header, rows) of a drawing or sheet list, naturally sorted; only what exists is listed.
    A fixed table returns its own header and rows."""
    from . import schedules as Sch

    if kind == "table":
        entry = entry or {}
        header = entry.get("header") if isinstance(entry.get("header"), list) else []
        rows = entry.get("rows") if isinstance(entry.get("rows"), list) else []
        return ([str(h) for h in header],
                [[str(c) for c in row] for row in rows if isinstance(row, list)])
    if kind == "drawings":
        where: dict = {}
        for sheet in _sheets():
            for ref in _views(sheet):
                where.setdefault(_link(ref), []).append((_number(sheet) or "", _placement(ref)["scale"]))
        rows = []
        for d in D._drawings():
            spots = where.get(d.GlobalId, [])
            scales = sorted({s for _, s in spots}, key=Sch._natural)
            numbers = sorted({n for n, _ in spots}, key=Sch._natural)
            rows.append([d.Name or "", ", ".join(f"1:{s}" for s in scales), ", ".join(numbers)])
        rows.sort(key=lambda r: Sch._natural(r[0]))
        return ["Drawing", "Scale", "Sheet"], rows
    if kind == "revisions":  # the revision schedule: each revision and the sheets that carry it
        from . import revisions as R

        carried: dict = {}
        for sheet in _sheets():
            code = str(_title_block_fields(sheet).get("revision") or "").strip()
            if code:
                carried.setdefault(code, []).append(_number(sheet) or "")
        rows = [[str(r["code"]), str(r.get("date") or ""), str(r.get("description") or ""),
                 ", ".join(sorted(carried.get(str(r["code"]), []), key=Sch._natural))]
                for r in sorted(R._rows(), key=lambda r: Sch._natural(str(r["code"])))]
        return ["Rev", "Date", "Description", "Sheets"], rows
    rows = []
    for sheet in sorted(_sheets(), key=lambda s: Sch._natural(_number(s) or "")):
        rows.append([_number(sheet) or "", sheet.Name or "", sheet.Scope or "",
                     _title_block_fields(sheet).get("date") or ""])
    return ["Sheet", "Title", "Paper", "Date"], rows


def _list_height(entry) -> float:
    kind = entry.get("kind")
    if kind not in LIST_KINDS:
        return 0.0
    _header, rows = _list_rows(kind, entry)
    return TABLE_TITLE_H + TABLE_HEADER_H + len(rows) * TABLE_ROW_H


def _placed_tables(sheet) -> list:
    """(x, y, w, h) of the schedules and lists on a sheet, for the free-spot search."""
    out = []
    try:
        for entry in _schedule_entries(sheet):
            out.append((float(entry.get("x", MARGIN)), float(entry.get("y", MARGIN)),
                        float(entry.get("width", TITLE_W)), _schedule_height(entry)))
        for entry in _list_entries(sheet):
            out.append((float(entry.get("x", MARGIN)), float(entry.get("y", MARGIN)),
                        float(entry.get("width", TITLE_W)), _list_height(entry)))
    except Exception:  # a hand-edited placement never stops a drawing from being placed
        pass
    return out


def _fit(text, width: float, size: float) -> str:
    """Cut a cell's text to its column (the table never runs past its placed width)."""
    text = str(text)
    room = max(0.0, width - 2 * TABLE_PAD)
    limit = max(1, int(room / (size * TABLE_CHAR)))
    return text if len(text) <= limit else text[:max(1, limit - 1)] + "\u2026"


def _column_widths(header, body, total_row, width: float) -> list:
    """Columns proportional to their content, at least TABLE_MIN_COL wide, scaled to the placed width."""
    n = len(header)
    if n == 0:
        return []
    rows = [header] + body + ([total_row] if total_row else [])
    natural = []
    for i in range(n):
        widest = max(((str(r[i]) if i < len(r) else "") for r in rows), key=len)
        natural.append(max(TABLE_MIN_COL, len(widest) * TABLE_HEADER_TEXT * TABLE_CHAR + 2 * TABLE_PAD))
    total = sum(natural)
    if total <= width:  # short columns share the placed width, keeping their proportions
        return [w * width / total for w in natural]
    floor = min(TABLE_MIN_COL, width / n)
    widths = list(natural)
    for _ in range(24):  # shrink the wider columns first, down to the minimum
        excess = sum(widths) - width
        if excess <= 1e-9:
            break
        flex = [i for i, w in enumerate(widths) if w > floor + 1e-9]
        if not flex:
            break
        room = sum(widths[i] - floor for i in flex)
        for i in flex:
            widths[i] -= excess * (widths[i] - floor) / room
    total = sum(widths)
    if total > width:  # every column is at its minimum: scale them all to fit
        widths = [w * width / total for w in widths]
    return widths


def _table_svg(title, header, body, total_row, entry, css, attr, value, styles=None) -> str:
    """One table in sheet millimetres: title, bold header with a rule, body rows, optional totals row.
    `styles` is aligned with `body`; each entry is a list aligned with the header (or None)."""
    try:
        x, y = float(entry.get("x", MARGIN)), float(entry.get("y", MARGIN))
        width = float(entry.get("width", TITLE_W))
    except (TypeError, ValueError):
        x, y, width = MARGIN, MARGIN, TITLE_W
    if width <= 0:
        width = TITLE_W
    widths = _column_widths(header, body, total_row, width)
    if not widths:
        return ""
    height = TABLE_TITLE_H + TABLE_HEADER_H + len(body) * TABLE_ROW_H + (TABLE_ROW_H if total_row else 0.0)
    shown = _esc(str(value)).replace('"', "&quot;")
    out = [f'<g class="{css}" data-{attr}="{shown}" font-family="sans-serif" fill="#000">',
           f'<rect x="{x:.3f}" y="{y:.3f}" width="{width:.3f}" height="{height:.3f}" '
           f'fill="none" stroke="#000" stroke-width="0.35"/>',
           f'<text x="{x + TABLE_PAD:.3f}" y="{y + 4.2:.3f}" font-size="{TABLE_HEADER_TEXT:g}" '
           f'font-weight="bold" data-font="heading">{_esc(title)}</text>']
    top = y + TABLE_TITLE_H
    out.append(f'<path d="M{x:.3f},{top:.3f} L{x + width:.3f},{top:.3f}" stroke="#000" stroke-width="0.35"/>')

    def row(cells, size, bold=False, row_styles=None):
        nonlocal top
        cx = x
        for i, w in enumerate(widths):
            cell = cells[i] if i < len(cells) else ""
            style = row_styles[i] if row_styles and i < len(row_styles) else None
            if style and style.get("fill"):
                out.append(f'<rect x="{cx:.3f}" y="{top:.3f}" width="{w:.3f}" height="{TABLE_ROW_H:g}" '
                           f'fill="{_esc(style["fill"])}" stroke="none"/>')
            weight = ' font-weight="bold"' if bold or (style and style.get("bold")) else ""
            colour = f' fill="{_esc(style["text"])}"' if style and style.get("text") else ""
            out.append(f'<text x="{cx + TABLE_PAD:.3f}" y="{top + 4.2:.3f}" font-size="{size:g}"'
                       f'{weight}{colour}>{_esc(_fit(cell, w, size))}</text>')
            cx += w
        top += TABLE_ROW_H

    # Headings a little too long for their columns get smaller text before they are cut (D395).
    need = max((len(str(h)) * TABLE_CHAR * TABLE_HEADER_TEXT / max(w - 2 * TABLE_PAD, 0.1) for h, w in zip(header, widths)),
               default=1.0)
    row(header, max(TABLE_HEADER_TEXT * 0.65, TABLE_HEADER_TEXT / need / 1.001) if need > 1.0 else TABLE_HEADER_TEXT, True)
    out.append(f'<path d="M{x:.3f},{top:.3f} L{x + width:.3f},{top:.3f}" stroke="#000" stroke-width="0.4"/>')
    for i, cells in enumerate(body):
        row(cells, TABLE_TEXT, row_styles=styles[i] if styles and i < len(styles) else None)
        if not (total_row and i == len(body) - 1):
            out.append(f'<path d="M{x:.3f},{top:.3f} L{x + width:.3f},{top:.3f}" stroke="#000" stroke-width="0.12"/>')
    if total_row:
        out.append(f'<path d="M{x:.3f},{top:.3f} L{x + width:.3f},{top:.3f}" stroke="#000" stroke-width="0.35"/>')
        row(total_row, TABLE_TEXT, True)
    cx = x  # column separators
    for w in widths[:-1]:
        cx += w
        out.append(f'<path d="M{cx:.3f},{y + TABLE_TITLE_H:.3f} L{cx:.3f},{y + height:.3f}" '
                   f'stroke="#000" stroke-width="0.12"/>')
    out.append("</g>")
    return "\n".join(out)


def _schedule_group(entry, index):
    """(svg group, error): a placed schedule as a table, or the reason it cannot be computed."""
    from . import schedules as Sch

    data = _schedule_data(entry)
    if not data.get("ok"):
        return None, data.get("error") or "unknown schedule"
    columns = data.get("columns") or []
    unit = data.get("unit") or "m"
    kinds = [c["kind"] for c in columns]
    header = [t(c["label"]) + Sch.unit_suffix(c["kind"], unit) for c in columns]
    ours = [c["key"] in ("info:category", "info:price_unit") for c in columns]  # NicBim's own words, not the user's
    body = [[t(Sch._cell_text(v, k)) if own or isinstance(v, bool) else Sch._cell_text(v, k)
             for v, k, own in zip(r.get("values") or (), kinds, ours)] for r in data.get("rows") or []]
    totals = data.get("totals") or []
    total_row = None
    if any(v is not None for v in totals):
        total_row = [Sch._cell_text(v, k) for v, k in zip(totals, kinds)]
        if total_row and not total_row[0]:
            total_row[0] = t("Total")
    name = t((data.get("scheme") or {}).get("name") or "")
    styles = [r.get("styles") for r in data.get("rows") or []]
    return _table_svg(name, header, body, total_row, entry, "kimbim-schedule", "schedule", name or index,
                      styles=styles), None


def _list_group(entry, index):
    kind = entry.get("kind")
    if kind not in LIST_KINDS:
        return ""
    header, rows = _list_rows(kind, entry)
    titles = {"drawings": "Drawing list", "sheets": "Sheet list", "revisions": "Revision schedule"}
    title = str(entry.get("title") or t(titles.get(kind) or "Table"))
    if kind != "table":
        header = [t(h) for h in header]
    return _table_svg(title, header, rows, None, entry, "kimbim-list", "list", kind)


def table_groups(sheet) -> list:
    """Every placed schedule and list as (kind, svg) in sheet millimetres: "schedule" or "list", the
    order the sheet composes them in. A schedule that cannot be computed raises ValueError (the sheet's
    SVG fails the same way, so exports never silently drop a table)."""
    number = _number(sheet)
    out = []
    for i, entry in enumerate(_schedule_entries(sheet)):
        try:
            group, error = _schedule_group(entry, i)
        except Exception as ex:  # a hand-edited placement is reported, never raised raw
            group, error = None, f"{type(ex).__name__}: {ex}"
        if error is not None:
            raise ValueError(f"could not compute schedule {i + 1} on sheet {number}: {error}")
        if group:
            out.append(("schedule", group))
    for i, entry in enumerate(_list_entries(sheet)):
        try:
            group = _list_group(entry, i)
        except Exception as ex:
            raise ValueError(f"could not build list {i + 1} on sheet {number}: {type(ex).__name__}: {ex}") from ex
        if group:
            out.append(("list", group))
    return out


def place_schedule(number: str, scheme: str, x=-1, y=-1, width=180, merge="false") -> str:
    """Place a schedule table (an id, built-in or stored, or the scheme itself as JSON) on a sheet.
    x, y < 0 finds a free spot clear of the drawings, the title block and other tables."""
    sheet = _sheet(number) if B._model is not None else None
    if sheet is None:
        return A._fail("unknown sheet")
    from . import schedules as Sch

    ref = _scheme_ref(scheme)
    resolved = Sch._resolve(ref) if ref else None
    if resolved is None:
        return A._fail(f"unknown schedule {scheme}")
    if (err := Sch.scheme_error(resolved)) is not None:
        return A._fail(err)
    try:
        x, y, width = float(x), float(y), float(width)
    except (TypeError, ValueError):
        return A._fail("bad position or width")
    if width <= 0:
        return A._fail("bad width")
    entry = {"scheme": ref, "x": round(x, 3), "y": round(y, 3), "width": round(width, 3),
             "merge": Sch._truthy(merge)}
    if x < 0 or y < 0:
        x, y = _free_spot(sheet, width, _schedule_height(entry))
        entry["x"], entry["y"] = round(x, 3), round(y, 3)

    def action():
        data = _sheet_data(sheet)
        data.setdefault(SCHEDULES, []).append(entry)
        _write_sheet_data(sheet, data)
        return 1

    try:
        r = B._run(action, affects_drawings=False)
    except Exception as ex:
        return A._fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "index": len(_schedule_entries(sheet)) - 1})


def place_table(number: str, title: str, header_json: str, rows_json: str,
                x=-1, y=-1, width=180) -> str:
    """Place a fixed table (a title, a header row and body rows) on a sheet. x, y < 0 finds a free
    spot clear of the drawings, the title block and other tables. One undo step."""
    sheet = _sheet(number) if B._model is not None else None
    if sheet is None:
        return A._fail("unknown sheet")
    try:
        header = json.loads(header_json) if isinstance(header_json, str) else list(header_json)
        rows = json.loads(rows_json) if isinstance(rows_json, str) else list(rows_json)
        x, y, width = float(x), float(y), float(width)
    except (TypeError, ValueError) as ex:
        return A._fail(f"bad table: {ex}")
    if not isinstance(header, list) or not header or not all(isinstance(h, str) for h in header):
        return A._fail("a table needs a header row of names")
    if not isinstance(rows, list) or not rows:
        return A._fail("a table needs at least one row")
    if any(not isinstance(row, list) or any(isinstance(cell, (dict, list)) for cell in row)
           for row in rows):
        return A._fail("a table row is a list of cell values")
    if width <= 0:
        return A._fail("bad width")
    entry = {"kind": "table", "title": str(title or "Table"), "header": header,
             "rows": [[str(cell) for cell in row] for row in rows],
             "x": round(x, 3), "y": round(y, 3), "width": round(width, 3)}
    if x < 0 or y < 0:
        x, y = _free_spot(sheet, width, _list_height(entry))
        entry["x"], entry["y"] = round(x, 3), round(y, 3)

    def action():
        data = _sheet_data(sheet)
        data.setdefault(LISTS, []).append(entry)
        _write_sheet_data(sheet, data)
        return 1

    try:
        r = B._run(action, affects_drawings=False)
    except Exception as ex:
        return A._fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "index": len(_list_entries(sheet)) - 1})


def remove_schedule(number: str, index: int) -> str:
    sheet = _sheet(number) if B._model is not None else None
    if sheet is None:
        return A._fail("unknown sheet")
    try:
        i = int(index)
    except (TypeError, ValueError):
        return A._fail("bad schedule index")
    if i < 0 or i >= len(_schedule_entries(sheet)):
        return A._fail("no such schedule on that sheet")

    def action():
        data = _sheet_data(sheet)
        entries = data.get(SCHEDULES) or []
        entries.pop(i)
        if entries:
            data[SCHEDULES] = entries
        else:
            data.pop(SCHEDULES, None)
        _write_sheet_data(sheet, data)
        return 1

    return B._dump(B._run(action, affects_drawings=False))


def _place_list(number: str, kind: str, x=-1, y=-1, width=180) -> str:
    sheet = _sheet(number) if B._model is not None else None
    if sheet is None:
        return A._fail("unknown sheet")
    try:
        x, y, width = float(x), float(y), float(width)
    except (TypeError, ValueError):
        return A._fail("bad position or width")
    if width <= 0:
        return A._fail("bad width")
    entry = {"kind": kind, "x": round(x, 3), "y": round(y, 3), "width": round(width, 3)}
    if x < 0 or y < 0:
        x, y = _free_spot(sheet, width, _list_height(entry))
        entry["x"], entry["y"] = round(x, 3), round(y, 3)

    def action():
        data = _sheet_data(sheet)
        data.setdefault(LISTS, []).append(entry)
        _write_sheet_data(sheet, data)
        return 1

    try:
        r = B._run(action, affects_drawings=False)
    except Exception as ex:
        return A._fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "index": len(_list_entries(sheet)) - 1})


def place_drawing_list(number: str, x=-1, y=-1, width=180) -> str:
    """An auto-generated list of the project's drawings (name, scale, the sheets that show them)."""
    return _place_list(number, "drawings", x, y, width)


def place_sheet_list(number: str, x=-1, y=-1, width=180) -> str:
    """An auto-generated list of the project's sheets (number, title, paper, date)."""
    return _place_list(number, "sheets", x, y, width)


def place_revision_list(number: str, x=-1, y=-1, width=180) -> str:
    """The revision schedule: every project revision (code, date, description) and the sheets whose
    title block shows it, live from the project like the other lists."""
    return _place_list(number, "revisions", x, y, width)


def remove_list(number: str, index: int) -> str:
    sheet = _sheet(number) if B._model is not None else None
    if sheet is None:
        return A._fail("unknown sheet")
    try:
        i = int(index)
    except (TypeError, ValueError):
        return A._fail("bad list index")
    if i < 0 or i >= len(_list_entries(sheet)):
        return A._fail("no such list on that sheet")

    def action():
        data = _sheet_data(sheet)
        entries = data.get(LISTS) or []
        entries.pop(i)
        if entries:
            data[LISTS] = entries
        else:
            data.pop(LISTS, None)
        _write_sheet_data(sheet, data)
        return 1

    return B._dump(B._run(action, affects_drawings=False))


def _move_table(number: str, key: str, index: int, x, y) -> str:
    """Move a placed schedule or list; x, y are its top-left in sheet millimetres."""
    sheet = _sheet(number) if B._model is not None else None
    if sheet is None:
        return A._fail("unknown sheet")
    entries = _schedule_entries(sheet) if key == SCHEDULES else _list_entries(sheet)
    try:
        i, x, y = int(index), float(x), float(y)
    except (TypeError, ValueError):
        return A._fail("bad position or index")
    if i < 0 or i >= len(entries):
        return A._fail("no such table on that sheet")

    def action():
        data = _sheet_data(sheet)
        current = data.get(key) or []
        if i >= len(current):
            raise ValueError("no such table on that sheet")
        current[i]["x"] = round(x, 3)
        current[i]["y"] = round(y, 3)
        data[key] = current
        _write_sheet_data(sheet, data)
        return 1

    try:
        return B._dump(B._run(action, affects_drawings=False))
    except Exception as ex:
        return A._fail(f"{type(ex).__name__}: {ex}")


def move_schedule(number: str, index: int, x, y) -> str:
    """Move the schedule at `index` (see `sheet_schedules`) to (x, y) mm."""
    return _move_table(number, SCHEDULES, index, x, y)


def move_list(number: str, index: int, x, y) -> str:
    """Move the drawing or sheet list at `index` to (x, y) mm."""
    return _move_table(number, LISTS, index, x, y)


def sheet_schedules(number: str) -> str:
    """The schedules and lists placed on a sheet, for the UI: their stored data, name and rendered height."""
    sheet = _sheet(number) if B._model is not None else None
    if sheet is None:
        return A._fail("unknown sheet")
    from . import schedules as Sch

    try:
        schedules = []
        for i, entry in enumerate(_schedule_entries(sheet)):
            resolved = Sch._resolve(entry.get("scheme"))
            schedules.append({"index": i, "scheme": entry.get("scheme"),
                              "name": (resolved or {}).get("name") or "",
                              "merge": Sch._truthy(entry.get("merge")),
                              "x": _num(entry.get("x"), MARGIN), "y": _num(entry.get("y"), MARGIN),
                              "width": _num(entry.get("width"), TITLE_W),
                              "height": round(_schedule_height(entry), 3)})
        lists = [{"index": i, "kind": entry.get("kind"),
                  "x": _num(entry.get("x"), MARGIN), "y": _num(entry.get("y"), MARGIN),
                  "width": _num(entry.get("width"), TITLE_W),
                  "height": round(_list_height(entry), 3)} for i, entry in enumerate(_list_entries(sheet))]
    except Exception as ex:  # a hand-edited placement is reported, never raised
        return A._fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "schedules": schedules, "lists": lists})


# ---------------------------------------------------------------- composing the sheet

def _esc(value: str) -> str:
    return (value or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _inner(svg: str):
    """A drawing SVG's styles, its <defs> (markers its style points at with url(#...)) and its content
    without the outer <svg> element."""
    styles = re.findall(r"<style[^>]*>.*?</style>", svg, re.S)
    defs = re.findall(r"<defs>.*?</defs>", svg, re.S)
    body = re.sub(r"^.*?<svg[^>]*>", "", svg, count=1, flags=re.S)
    body = body.rsplit("</svg>", 1)[0]
    body = re.sub(r"<style[^>]*>.*?</style>", "", body, flags=re.S)
    body = re.sub(r"<defs>.*?</defs>", "", body, flags=re.S)
    return styles, defs, body


def _title_defaults(sheet, info=None) -> dict:
    """What the title block shows when the sheet has no override for a field."""
    if info is None:
        info = json.loads(project_info())
    scales = sorted({_placement(r)["scale"] for r in _views(sheet)})
    scale = f"1:{scales[0]}" if len(scales) == 1 else "As indicated" if scales else ""
    return {
        "project": info.get("name") or info.get("number") or "",
        "project_number": info.get("number") or "",
        "client": info.get("client") or "",
        "address": info.get("address") or "",
        "title": sheet.Name or "",
        "sheet_number": _number(sheet) or "",
        "scale": scale,
        "date": datetime.date.today().isoformat(),
        "issued": "NicBim",
        "revision": "",
    }


def _title_block_geometry(sheet):
    """The title block's top-left corner on the sheet (mm), bottom right until it is moved."""
    width, height = PAPERS.get(sheet.Scope or "A1", PAPERS["A1"])
    data = _sheet_data(sheet).get(TITLE_BLOCK, {})
    try:
        return float(data.get("x", width - MARGIN - TITLE_W)), float(data.get("y", height - MARGIN - TITLE_H))
    except (TypeError, ValueError):
        return width - MARGIN - TITLE_W, height - MARGIN - TITLE_H


def _title_block_fields(sheet, info=None) -> dict:
    """The title block's fields with the sheet's overrides applied."""
    fields = _title_defaults(sheet, info)
    overrides = _sheet_data(sheet).get(TITLE_BLOCK, {}).get("fields", {})
    if isinstance(overrides, dict):
        fields.update({k: str(v) for k, v in overrides.items() if k in TITLE_FIELDS})
    return fields


def _title_block_listing(sheet) -> dict:
    x, y = _title_block_geometry(sheet)
    return {"x": x, "y": y, "w": TITLE_W, "h": TITLE_H, "fields": _title_block_fields(sheet)}


def _title_block(sheet, width, height, info) -> list:
    """Archicad-like title block: project, client, address, sheet title and number, scale, date,
    issued by NicBim. It can be moved and each field edited (D91)."""
    x0, y0 = _title_block_geometry(sheet)
    fields = _title_block_fields(sheet, info)
    rows = [  # (x, y, size, text); the project name and the sheet title are headings (D419)
        (3, 8, 5.0, fields["project"]),
        (3, 14, 3.0, fields["project_number"]),
        (3, 19, 3.0, f'Client: {fields["client"]}' if fields["client"] else ""),
        (3, 24, 3.0, fields["address"]),
        (3, 36, 4.5, fields["title"]),
        (3, 45, 2.5, fields["date"]),
        (60, 45, 2.5, fields["issued"]),
        (100, 38, 2.5, f'Rev: {fields["revision"]}' if fields["revision"] else ""),
    ]
    out = [f'<rect x="{x0}" y="{y0}" width="{TITLE_W}" height="{TITLE_H}" fill="none" stroke="#000" stroke-width="0.5"/>',
           f'<path d="M{x0},{y0 + 28} L{x0 + TITLE_W},{y0 + 28}" stroke="#000" stroke-width="0.25"/>',
           f'<path d="M{x0 + 130},{y0 + 28} L{x0 + 130},{y0 + TITLE_H}" stroke="#000" stroke-width="0.25"/>',
           f'<text x="{x0 + 133}" y="{y0 + 34}" font-size="2.5">{t("Sheet")}</text>',
           f'<text x="{x0 + 133}" y="{y0 + 44}" font-size="7" data-font="heading">{_esc(fields["sheet_number"])}</text>',
           f'<text x="{x0 + 100}" y="{y0 + 45}" font-size="3">{_esc(fields["scale"])}</text>']
    headings = (fields["project"], fields["title"])
    for x, y, size, value in rows:
        if value:
            role = ' data-font="heading"' if value in headings and size >= 4.5 else ""
            out.append(f'<text x="{x0 + x}" y="{y0 + y}" font-size="{size}"{role}>{_esc(value)}</text>')
    return out


def set_title_block(number: str, changes_json: str) -> str:
    """Move the title block ({x, y}, top-left mm) or edit its fields ({fields: {name: value}}).
    A field equal to what the sheet derives by default is not kept as an override."""
    sheet = _sheet(number) if B._model is not None else None
    if sheet is None:
        return A._fail("unknown sheet")
    try:
        changes = json.loads(changes_json or "{}")
    except ValueError as ex:
        return A._fail(f"bad input: {ex}")
    if not isinstance(changes, dict):
        return A._fail("bad input: expected an object")
    data = _sheet_data(sheet)
    block = dict(data.get(TITLE_BLOCK, {}))
    try:
        if "x" in changes:
            block["x"] = round(float(changes["x"]), 3)
        if "y" in changes:
            block["y"] = round(float(changes["y"]), 3)
    except (TypeError, ValueError):
        return A._fail("bad position")
    if "fields" in changes:
        if not isinstance(changes["fields"], dict):
            return A._fail("bad fields")
        defaults = _title_defaults(sheet)
        overrides = dict(block.get("fields", {})) if isinstance(block.get("fields"), dict) else {}
        for key, value in changes["fields"].items():
            if key not in TITLE_FIELDS:
                return A._fail(f"unknown title block field {key}")
            text = "" if value is None else str(value)
            if text == defaults[key]:
                overrides.pop(key, None)
            else:
                overrides[key] = text
        if overrides:
            block["fields"] = overrides
        else:
            block.pop("fields", None)

    def action():
        data[TITLE_BLOCK] = block
        _write_sheet_data(sheet, data)
        return 1

    return B._dump(B._run(action, affects_drawings=False))


def move_title_block(number: str, x, y) -> str:
    try:
        return set_title_block(number, json.dumps({"x": float(x), "y": float(y)}))
    except (TypeError, ValueError):
        return A._fail("bad position")


# ---------------------------------------------------------------- title block templates (master layouts)
# A reusable title block, as Archicad's master layout carries one: where it sits, its field overrides and
# (optionally) its paper size. Stored in the project settings under "title_block_templates" (id -> template)
# so it travels with the project and its versions; the id comes from the name and stays on rename.

TEMPLATES = "title_block_templates"


def _template_slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "").strip().lower()).strip("-")
    return slug or "template"


def _template_table() -> dict:
    from . import settings as S

    table = S.current().get(TEMPLATES)
    return dict(table) if isinstance(table, dict) else {}


def _template_entry(template_id: str, data: dict) -> dict:
    """A stored template as the UI reads it: paper "" when it does not carry one."""
    fields = data.get("fields")
    fields = {str(k): str(v) for k, v in fields.items() if k in TITLE_FIELDS} if isinstance(fields, dict) else {}
    paper = data.get("paper") if data.get("paper") in PAPERS else ""
    return {"id": template_id, "name": str(data.get("name") or template_id), "paper": paper,
            "x": _num(data.get("x"), 0.0), "y": _num(data.get("y"), 0.0), "fields": fields}


def _template_by_name(table: dict, name: str):
    label = (name or "").strip().lower()
    return next((k for k, v in table.items() if isinstance(v, dict)
                 and str(v.get("name") or "").strip().lower() == label), None)


def title_block_templates() -> str:
    """{ok, templates: [{id, name, paper, x, y, fields}]}: the project's reusable title blocks."""
    templates = [_template_entry(k, v) for k, v in _template_table().items() if isinstance(v, dict)]
    templates.sort(key=lambda t: (t["name"].lower(), t["id"]))
    return B._dump({"ok": True, "templates": templates})


def _save_templates(table: dict) -> dict:
    from . import settings as S

    return json.loads(S.set_project_settings(json.dumps({TEMPLATES: table})))


def save_title_block_template(name: str, source_sheet: str, options_json: str = "") -> str:
    """Save a sheet's title block as a template: its position, its field overrides and its paper size
    (options {"paper": false} leaves the paper out). A name is required; an existing name replaces that
    template, keeping its id."""
    sheet = _sheet(source_sheet) if B._model is not None else None
    if sheet is None:
        return A._fail("unknown sheet")
    label = str(name or "").strip()
    if not label:
        return A._fail("type a name")
    options = _symbol_options(options_json)
    if options is None:
        return A._fail("bad options")
    x, y = _title_block_geometry(sheet)
    block = _sheet_data(sheet).get(TITLE_BLOCK)
    overrides = block.get("fields") if isinstance(block, dict) else None
    data = {"name": label, "x": round(x, 3), "y": round(y, 3),
            "fields": {str(k): str(v) for k, v in overrides.items() if k in TITLE_FIELDS}
                      if isinstance(overrides, dict) else {}}
    if options.get("paper", True) is not False:
        data["paper"] = sheet.Scope or "A1"
    table = _template_table()
    template_id = _template_by_name(table, label)
    if template_id is None:
        base = template_id = _template_slug(label)
        n = 2
        while template_id in table:
            template_id, n = f"{base}-{n}", n + 1
    table[template_id] = data
    r = _save_templates(table)
    if not r.get("ok"):
        return B._dump(r)
    return B._dump({"ok": True, "template": _template_entry(template_id, data)})


def apply_title_block_template(number: str, template_id: str, options_json: str = "") -> str:
    """Put a template's title block on a sheet: its position and fields (the sheet's own overrides are
    replaced by the template's), and its paper size unless options {"paper": false}. One undo step;
    returns the sheet's title block listing."""
    sheet = _sheet(number) if B._model is not None else None
    if sheet is None:
        return A._fail("unknown sheet")
    entry = _template_table().get(str(template_id or "").strip())
    if not isinstance(entry, dict):
        return A._fail("unknown title block template")
    options = _symbol_options(options_json)
    if options is None:
        return A._fail("bad options")
    x, y = _num(entry.get("x"), 0.0), _num(entry.get("y"), 0.0)
    fields = entry.get("fields")
    fields = {str(k): str(v) for k, v in fields.items() if k in TITLE_FIELDS} if isinstance(fields, dict) else {}
    paper = (entry.get("paper") or None) if options.get("paper", True) is not False else None
    if paper is not None and paper not in PAPERS:
        return A._fail("unknown paper size")

    def action():
        data = _sheet_data(sheet)
        block = {"x": round(x, 3), "y": round(y, 3)}
        if fields:
            block["fields"] = fields
        data[TITLE_BLOCK] = block
        _write_sheet_data(sheet, data)
        if paper:
            ifcopenshell.api.document.edit_information(B._model, information=sheet, attributes={"Scope": paper})
        return 1

    r = B._run(action, affects_drawings=False)
    return B._dump({**r, "title_block": _title_block_listing(sheet)})


def delete_title_block_template(template_id: str) -> str:
    """Remove a template from the project settings."""
    table = _template_table()
    key = str(template_id or "").strip()
    if key not in table:
        return A._fail("unknown title block template")
    table.pop(key)
    r = _save_templates(table)
    if not r.get("ok"):
        return B._dump(r)
    return B._dump({"ok": True, "deleted": key})


def rename_title_block_template(template_id: str, name: str) -> str:
    """Give a template a new name; its id stays, so sheets and menus keep referring to it."""
    table = _template_table()
    key = str(template_id or "").strip()
    entry = table.get(key)
    if not isinstance(entry, dict):
        return A._fail("unknown title block template")
    label = str(name or "").strip()
    if not label:
        return A._fail("type a name")
    other = _template_by_name(table, label)
    if other is not None and other != key:
        return A._fail("a template with that name already exists")
    data = {**entry, "name": label}
    table[key] = data
    r = _save_templates(table)
    if not r.get("ok"):
        return B._dump(r)
    return B._dump({"ok": True, "template": _template_entry(key, data)})



def sheet_svg(number: str) -> str:
    """The sheet as one SVG in millimetres: border, title block, each drawing at its scale with its title."""
    sheet = _sheet(number) if B._model is not None else None
    if sheet is None:
        return A._fail("unknown sheet")
    from . import graphics, settings as S

    width, height = PAPERS.get(sheet.Scope or "A1", PAPERS["A1"])
    info = json.loads(project_info())
    resolved = graphics.resolve(S.current().get("sheet_purposes", {}).get(number) or None)
    styles, parts = [], []
    for ref in _views(sheet):
        size, svg = _drawing_size(_link(ref), resolved["hidden"])
        if size is None:
            return A._fail(f"could not generate {_name(ref)}: {svg}")
        p = _placement(ref)
        # A plan's SVG is in paper millimetres at the drawing's own scale; a detail's content is in
        # metres (D112), so its factor is millimetres per metre at the placed scale.
        k = _paper_factor(_link(ref), p["scale"])
        svg = graphics.style_svg(svg, resolved, k)  # a pen prints at its weight at any scale
        m = re.search(r'viewBox="([-\d.]+) ([-\d.]+) ([\d.]+) ([\d.]+)"', svg)
        vx, vy = (float(m.group(1)), float(m.group(2))) if m else (0.0, 0.0)
        own_styles, own_defs, body = _inner(svg)
        for block in own_styles + own_defs:  # the drawings share them: each distinct one once
            if block not in styles:
                styles.append(block)
        clip = ""
        if m:  # the drawing shows only its viewBox (its crop): what lies outside it stays off the sheet
            clip_id = f"kimbim-view-clip-{len(parts)}"
            styles.append(f'<defs><clipPath id="{clip_id}"><rect x="{vx:.3f}" y="{vy:.3f}" '
                          f'width="{float(m.group(3)):.3f}" height="{float(m.group(4)):.3f}"/></clipPath></defs>')
            clip = f' clip-path="url(#{clip_id})"'
        parts.append(f'<g class="kimbim-view" transform="translate({p["x"]:.3f} {p["y"]:.3f}) scale({k:g}) '
                     f'translate({-vx:.3f} {-vy:.3f})"><g{clip}>\n{body}\n</g></g>')
        tx, ty = p["x"], p["y"] + size[1] * k + 6
        parts.append(f'<g class="kimbim-view-title"><path d="M{tx:.3f},{ty + 1.5:.3f} L{tx + size[0] * k:.3f},{ty + 1.5:.3f}" '
                     f'stroke="#000" stroke-width="0.35"/><text x="{tx:.3f}" y="{ty:.3f}" font-size="4" '
                     f'data-font="heading">{_esc(_name(ref))}</text>'
                     f'<text x="{tx:.3f}" y="{ty + 6:.3f}" font-size="3">1:{p["scale"]}</text></g>')
    legend_refs = _legends(sheet)
    if legend_refs:
        body, _, _ = _legend_content(sheet, resolved)
        for ref in legend_refs:
            p = _placement(ref)
            parts.append(f'<g class="kimbim-legend" transform="translate({p["x"]:.3f} {p["y"]:.3f})">\n{body}\n</g>')
    parts += symbols_svg(sheet)  # D87: north arrows, scale bars, revision clouds
    try:  # Archicad: Interactive Schedules and the drawing/sheet lists are layout items
        parts += [group for _kind, group in table_groups(sheet)]
    except ValueError as ex:
        return A._fail(str(ex))
    background = _sheet_data(sheet).get("background") or "#ffffff"
    frame = [f'<rect x="{MARGIN}" y="{MARGIN}" width="{width - 2 * MARGIN}" height="{height - 2 * MARGIN}" '
             f'fill="none" stroke="#000" stroke-width="0.7"/>']
    # The drawing groups carry `ifc:guid`/`ifc:name` for round-tripping; an SVG loaded as an image
    # is strict XML, so the prefix must be declared or browsers refuse the whole sheet.
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
           f'xmlns:ifc="https://standards.buildingsmart.org/IFC/DEV/IFC4/ADD2_TC1" '
           f'width="{width}mm" height="{height}mm" viewBox="0 0 {width} {height}">\n'
           + "\n".join(styles) + f'\n<rect x="0" y="0" width="100%" height="100%" fill="{_esc(background)}"/>\n'
           + "\n".join(frame + parts) + '\n<g class="kimbim-title-block" font-family="sans-serif" fill="#000">\n'
           + "\n".join(_title_block(sheet, width, height, info)) + "\n</g>\n</svg>\n")
    from . import fonts

    return B._dump({"ok": True, "svg": fonts.apply(svg), "width": width, "height": height})


def export_sheet_svg(number: str, path: str) -> str:
    r = json.loads(sheet_svg(number))
    if not r.get("ok"):
        return B._dump(r)
    try:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(r["svg"])
    except OSError as ex:
        return A._fail(str(ex))
    return B._dump({"ok": True, "path": path})


def set_sheet_purpose(number: str, purpose: str) -> str:
    from . import graphics, settings as S

    if _sheet(number) is None:
        return A._fail("unknown sheet")
    current = dict(S.current().get("sheet_purposes", {}))
    if purpose:
        if purpose not in graphics.effective("purposes"):
            return A._fail(f"no purpose called {purpose}")
        current[number] = purpose
    else:
        current.pop(number, None)
    r = json.loads(S.set_project_settings(json.dumps({"sheet_purposes": current})))
    return B._dump({"ok": r["ok"], "dirty": r.get("dirty", False)})
