# SPDX-License-Identifier: GPL-3.0-or-later
"""Schedules and quantities (doc 14 §15, D77), after Archicad's Interactive Schedule: a scheme picks
IFC classes and fields (attributes, properties, quantities); the schedule lists one row per element,
or merges identical items (same values in the scheme's group fields) and sums their quantities.

Quantities are read from the element's Qto_ quantity set when it has one, else computed from its
parameters (wall axis, extrusion depth, layer thickness, opening sizes, profiles), and only as a last
resort from its tessellated shape (ifcopenshell.util.shape), batched in one geometry pass.

Schemes are a project settings table like D73's (`schedules` in settings.json: {id: scheme}), so they
are versioned and merged with the project. Built-in schemes need no entry; editing one stores a copy.

Same protocol as app_bridge (strings in, JSON out, never raise).
"""
from __future__ import annotations

import copy
import csv
import json
import math
import re
import time
import ast

import ifcopenshell
import ifcopenshell.api.attribute
import ifcopenshell.util.element
import ifcopenshell.util.placement
import ifcopenshell.util.representation
import ifcopenshell.util.unit

from . import app_bridge as B
from . import settings

KEY = "schedules"

# ---------------------------------------------------------------- fields

# Attributes a schedule can show; the editable ones are written back from the table.
ATTRIBUTES = ["Name", "Tag", "LongName", "Description", "ObjectType", "PredefinedType", "GlobalId"]
EDITABLE_ATTRIBUTES = {"Name", "Tag", "LongName", "Description", "ObjectType"}
INFO = ["class", "category", "type", "level", "material", "key", "key_schedule", "price_unit"]  # W5.4: applied key schedule values
# Quantity name -> (kind, summed when merging)
QUANTITIES = {
    "length": ("length", True), "height": ("length", False), "width": ("length", False),
    "thickness": ("length", False), "perimeter": ("length", True), "sill": ("length", False),
    "inside_face_length": ("length", True), "outside_face_length": ("length", True),
    "area": ("area", True), "gross_area": ("area", True),
    "gross_side_area": ("area", True), "net_side_area": ("area", True), "opening_area": ("area", True),
    "surface_area": ("area", True),  # D395: every face of the element's body
    "volume": ("volume", True), "gross_volume": ("volume", True), "count": ("count", True),
    "price": ("money", False), "cost": ("money", True),  # D400: from the project's cost rates
}
LABELS = {  # English labels; the app translates these (custom labels show as typed)
    "attribute:Name": "Name", "attribute:Tag": "Mark", "attribute:LongName": "Long name",
    "attribute:Description": "Description", "attribute:ObjectType": "Object type",
    "attribute:PredefinedType": "Predefined type", "attribute:GlobalId": "GlobalId",
    "info:category": "Kind", "info:price_unit": "Unit", "quantity:price": "Unit price", "quantity:cost": "Cost",
    "info:class": "Class", "info:type": "Type", "info:level": "Level", "info:material": "Building material",
    "info:key": "Key", "info:key_schedule": "Key schedule",
    "quantity:length": "Length", "quantity:height": "Height", "quantity:width": "Width",
    "quantity:thickness": "Thickness", "quantity:perimeter": "Perimeter", "quantity:area": "Area",
    "quantity:sill": "Sill height",
    "quantity:inside_face_length": "Inside face length", "quantity:outside_face_length": "Outside face length",
    "quantity:gross_area": "Gross area", "quantity:gross_side_area": "Gross side area",
    "quantity:net_side_area": "Net side area", "quantity:opening_area": "Opening area",
    "quantity:surface_area": "Surface area",
    "quantity:volume": "Volume", "quantity:gross_volume": "Gross volume", "quantity:count": "Count",
}


def _field(source: str, name: str, pset: str = "", label: str = "") -> dict:
    out = {"source": source, "name": name}
    if pset:
        out["pset"] = pset
    if label:
        out["label"] = label
    return out


def field_key(f: dict) -> str:
    if f.get("source") == "property":
        return f"property:{f.get('pset', '')}:{f.get('name', '')}"
    return f"{f.get('source', '')}:{f.get('name', '')}"


def _label(f: dict) -> str:
    return f.get("label") or LABELS.get(field_key(f)) or f.get("name", "")


_FORMULA_NODES = {ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Call, ast.Name, ast.Load,
                  ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow, ast.UAdd, ast.USub}
_FORMULA_FUNCS = {"min": min, "max": max, "round": round, "abs": abs}
_FIELD_REF = re.compile(r"\{([^{}]+)\}")


def _formula_error(expr: str) -> str | None:
    """Why a calculated field's expression cannot run, or None."""
    try:
        tree = ast.parse(_FIELD_REF.sub("0", str(expr)), mode="eval")
    except SyntaxError as ex:
        return f"bad formula: {ex.msg}"
    for node in ast.walk(tree):
        if type(node) not in _FORMULA_NODES:
            return "a formula may use numbers, + - * / // % **, min, max, round and abs"
        if isinstance(node, ast.Call) and (not isinstance(node.func, ast.Name) or node.func.id not in _FORMULA_FUNCS):
            return "a formula may call min, max, round or abs only"
        if isinstance(node, ast.Name) and node.id not in _FORMULA_FUNCS:
            return f"unknown name {node.id}; write field references as {{source:name}}"
    return None


def _formula_value(expr: str, values: dict):
    """The value of a calculated field: {field:key} references are replaced by the row's numbers."""
    missing = False

    def replace(match):
        nonlocal missing
        v = values.get(match.group(1))
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            missing = True
            return "0"
        return repr(float(v))

    text = _FIELD_REF.sub(replace, str(expr))
    if missing:
        return None
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError:
        return None
    for node in ast.walk(tree):
        if type(node) not in _FORMULA_NODES:
            return None
        if isinstance(node, ast.Call) and (not isinstance(node.func, ast.Name) or node.func.id not in _FORMULA_FUNCS):
            return None
    try:
        return float(eval(compile(tree, "<formula>", "eval"), {"__builtins__": {}}, dict(_FORMULA_FUNCS)))
    except Exception:  # noqa: BLE001 - a formula that cannot run shows an empty cell
        return None


A_, I_, Q_, P_ = (lambda n, **k: _field("attribute", n, **k)), (lambda n, **k: _field("info", n, **k)), \
    (lambda n, **k: _field("quantity", n, **k)), (lambda p, n, **k: _field("property", n, pset=p, **k))

BUILTIN = [
    {"id": "doors", "name": "Doors", "classes": ["IfcDoor"],
     "fields": [A_("Tag"), A_("Name"), I_("type"), I_("level"), Q_("width"), Q_("height"), Q_("area"),
                P_("Pset_DoorCommon", "FireRating"), P_("Pset_DoorCommon", "IsExternal")],
     "group_by": ["info:type", "quantity:width", "quantity:height"]},
    {"id": "windows", "name": "Windows", "classes": ["IfcWindow"],
     "fields": [A_("Tag"), A_("Name"), I_("type"), I_("level"), Q_("width"), Q_("height"), Q_("area"),
                P_("Pset_WindowCommon", "IsExternal")],
     "group_by": ["info:type", "quantity:width", "quantity:height"]},
    {"id": "walls", "name": "Walls", "classes": ["IfcWall"],
     "fields": [A_("Tag"), A_("Name"), I_("type"), I_("level"), Q_("length"), Q_("height"), Q_("thickness"),
                Q_("inside_face_length"), Q_("outside_face_length"),
                Q_("gross_side_area"), Q_("opening_area"), Q_("net_side_area"), Q_("volume"),
                P_("Pset_WallCommon", "IsExternal"), P_("Pset_WallCommon", "LoadBearing")],
     "group_by": ["info:type"]},
    {"id": "slabs", "name": "Slabs", "classes": ["IfcSlab"],
     "fields": [A_("Tag"), A_("Name"), I_("type"), I_("level"), Q_("thickness"), Q_("gross_area"),
                Q_("opening_area"), Q_("area", label="Net area"), Q_("perimeter"), Q_("volume")],
     "group_by": ["info:type"]},
    {"id": "columns", "name": "Columns", "classes": ["IfcColumn"],
     "fields": [A_("Tag"), A_("Name"), I_("type"), I_("level"), Q_("height"), Q_("area", label="Section area"),
                Q_("volume")],
     "group_by": ["info:type", "quantity:height"]},
    {"id": "beams", "name": "Beams", "classes": ["IfcBeam"],
     "fields": [A_("Tag"), A_("Name"), I_("type"), I_("level"), Q_("length"), Q_("area", label="Section area"),
                Q_("volume")],
     "group_by": ["info:type"]},
    # D96: Archicad's component list: one row per layer (or element) of each building material
    {"id": "materials", "name": "Building materials", "takeoff": True,
     "classes": ["IfcWall", "IfcSlab", "IfcRoof", "IfcColumn", "IfcBeam", "IfcCovering"],
     "fields": [I_("material"), I_("type"), I_("level"), Q_("thickness"), Q_("area"), Q_("volume"), Q_("count")],
     "group_by": ["info:material"]},
    {"id": "rooms", "name": "Rooms", "classes": ["IfcSpace"],
     "fields": [A_("Name", label="Number"), A_("LongName", label="Name"), I_("level"), Q_("area"),
                Q_("perimeter"), Q_("height"), Q_("volume")],
     "group_by": ["info:level"]},
    # W4.4: parts of divided walls, slabs and roofs, grouped by their original element
    {"id": "parts", "name": "Parts", "classes": ["IfcBuildingElementPart"],
     "fields": [A_("Name"), I_("class"), I_("level"),
                P_("KIMBIM_Parts", "Original", label="Original element"),
                Q_("volume"), Q_("area"), Q_("count")],
     "group_by": ["property:KIMBIM_Parts:Original"]},
    # D248: MEP and structural schedules read the design values the calculations write
    {"id": "ducts", "name": "Ducts", "classes": ["IfcDuctSegment", "IfcDuctFitting"],
     "fields": [A_("Name"), I_("class"), I_("level"), P_("KIMBIM_MEP", "Width"), P_("KIMBIM_MEP", "Height"),
                P_("KIMBIM_MEP", "Length"),
                P_("KIMBIM_MEP", "InsulationThickness", label="Insulation (m)"),
                P_("KIMBIM_MEP", "InsulationMaterial", label="Insulation material"),
                P_("KIMBIM_MEPDesign", "Flow", label="Flow (L/s)"),
                P_("KIMBIM_MEPDesign", "Velocity", label="Velocity (m/s)"),
                P_("KIMBIM_MEPDesign", "PressureDrop", label="Pressure drop (Pa)"), Q_("count")],
     "group_by": ["info:class", "property:KIMBIM_MEP:Width", "property:KIMBIM_MEP:Height"]},
    {"id": "pipes", "name": "Pipes", "classes": ["IfcPipeSegment", "IfcPipeFitting"],
     "fields": [A_("Name"), I_("class"), I_("level"), P_("KIMBIM_MEPDesign", "Nominal", label="Nominal size"),
                P_("KIMBIM_MEP", "Width", label="Diameter"), P_("KIMBIM_MEP", "Length"),
                P_("KIMBIM_MEP", "Slope"),
                P_("KIMBIM_MEP", "InsulationThickness", label="Insulation (m)"),
                P_("KIMBIM_MEP", "InsulationMaterial", label="Insulation material"),
                P_("KIMBIM_MEPDesign", "Flow", label="Flow (L/s)"), Q_("count")],
     "group_by": ["info:class", "property:KIMBIM_MEPDesign:Nominal"]},
    {"id": "fixtures", "name": "Fixtures and terminals",
     "classes": ["IfcSanitaryTerminal", "IfcWasteTerminal", "IfcAirTerminal"],
     "fields": [A_("Name"), I_("class"), I_("level"), P_("KIMBIM_MEPDesign", "LoadingUnits", label="Loading units"),
                P_("KIMBIM_MEPDesign", "DischargeUnits", label="Discharge units"),
                P_("KIMBIM_MEPDesign", "DesignFlow", label="Design flow (L/s)"), Q_("count")],
     "group_by": ["attribute:Name", "info:level"]},
    {"id": "electrical", "name": "Electrical devices",
     "classes": ["IfcOutlet", "IfcLightFixture", "IfcElectricAppliance", "IfcSwitchingDevice",
                 "IfcElectricDistributionBoard"],
     "fields": [A_("Name"), I_("class"), I_("level"), P_("KIMBIM_MEPDesign", "ApparentPower", label="Power (VA)"),
                P_("KIMBIM_MEPDesign", "LoadClass", label="Load class"), Q_("count")],
     "group_by": ["attribute:Name", "info:level"]},
    {"id": "structure", "name": "Structural results", "classes": ["IfcColumn", "IfcBeam", "IfcMember"],
     "fields": [A_("Name"), I_("class"), I_("type"), I_("level"),
                P_("KIMBIM_StructuralResult", "MaxUtilisation", label="Utilisation"),
                P_("KIMBIM_StructuralResult", "Status"), P_("KIMBIM_StructuralResult", "GoverningCheck", label="Governing"),
                P_("KIMBIM_StructuralResult", "Deflection"), P_("KIMBIM_StructuralResult", "DeflectionLimit",
                                                               label="Deflection limit")],
     "group_by": ["info:class", "info:type"]},
]
_BUILTIN = {s["id"]: s for s in BUILTIN}


# ---------------------------------------------------------------- scheme v2 keys (W5.1-W5.3)
# Filters, sort keys, grouping options and formatting rules. They are optional: an old scheme keeps
# exactly its old output. See docs/superpowers/plans/2026-12-07-revit-wave-1-schedules.md.

TEXT_OPS = {"eq", "ne", "contains", "not_contains", "starts_with", "ends_with", "is_empty", "is_not_empty"}
NUMBER_OPS = {"eq", "ne", "gt", "gte", "lt", "lte", "is_empty", "is_not_empty"}
BOOL_OPS = {"eq", "ne", "is_true", "is_false", "is_empty", "is_not_empty"}
FILTER_OPS = TEXT_OPS | {"gt", "gte", "lt", "lte", "is_true", "is_false"}
MAX_FILTER_RULES = 50
MAX_SORT_KEYS = 8
MAX_FORMAT_FIELDS = 20
MAX_FORMAT_RULES = 20
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


# ---------------------------------------------------------------- schemes in the project settings

def _stored() -> dict:
    table = settings.current().get(KEY)
    return {k: v for k, v in table.items() if isinstance(v, dict)} if isinstance(table, dict) else {}


def table_error(table) -> str | None:
    """None, or what is wrong with the `schedules` settings table."""
    if not isinstance(table, dict):
        return "schedules must map ids to schedule schemes"
    for sid, scheme in table.items():
        if not (isinstance(sid, str) and sid):
            return "a schedule needs an id"
        if (err := scheme_error(scheme)) is not None:
            return f"schedule {sid}: {err}"
    return None


def schemes() -> list[dict]:
    """Built-in schemes (or the project's edited copies), then the project's own, by name."""
    stored = _stored()
    out = []
    for s in BUILTIN:
        mine = stored.get(s["id"])
        out.append({**copy.deepcopy(mine or s), "id": s["id"], "builtin": True, "modified": mine is not None})
    custom = [{**copy.deepcopy(v), "id": k, "builtin": False, "modified": False} for k, v in stored.items() if k not in _BUILTIN]
    return out + sorted(custom, key=lambda s: (s.get("name") or "").lower())


def _field_error(field, where="field") -> str | None:
    """Why a field object cannot be used, or None. Shared by columns and condition fields."""
    if not isinstance(field, dict) or not isinstance(field.get("name"), str) or not field["name"].strip():
        return f"{where}: bad field"
    src = field.get("source")
    if src == "attribute" and field["name"] not in ATTRIBUTES:
        return f"{where}: unknown attribute {field['name']}"
    if src == "info" and field["name"] not in INFO:
        return f"{where}: unknown field {field['name']}"
    if src == "quantity" and field["name"] not in QUANTITIES:
        return f"{where}: unknown quantity {field['name']}"
    if src == "property" and not (isinstance(field.get("pset"), str) and field["pset"] and field["name"]):
        return f"{where}: a property field needs a property set and a name"
    if src == "formula" and (err := _formula_error(field["name"])) is not None:
        return f"{where}: {err}"
    if src not in ("attribute", "info", "quantity", "property", "formula"):
        return f"{where}: unknown field source {src}"
    return None


def _condition_error(rule, where: str, field_required: bool = True) -> str | None:
    if not isinstance(rule, dict):
        return f"{where}: a condition must be an object"
    if field_required:
        if (err := _field_error(rule.get("field"), f"{where}.field")) is not None:
            return err
    op = rule.get("op")
    if op not in FILTER_OPS:
        return f"{where}: unknown condition {op}"
    if op in ("is_empty", "is_not_empty", "is_true", "is_false"):
        if "value" in rule and rule["value"] not in (None, ""):
            return f"{where}: {op} takes no value"
        return None
    if "value" not in rule:
        return f"{where}: {op} needs a value"
    value = rule["value"]
    if op in ("gt", "gte", "lt", "lte"):
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return f"{where}: {op} needs a number"
    elif op in ("contains", "not_contains", "starts_with", "ends_with"):
        if not isinstance(value, str):
            return f"{where}: {op} needs text"
    elif not isinstance(value, (str, int, float, bool)) or value is None:
        return f"{where}: {op} needs text, a number or true/false"
    return None


def _filters_error(filters) -> str | None:
    if filters is None:
        return None
    if not isinstance(filters, dict):
        return "filters must be an object"
    op = filters.get("op", "and")
    if op not in ("and", "or"):
        return "filters.op must be and or or"
    rules = filters.get("rules", [])
    if not isinstance(rules, list):
        return "filters.rules must be a list"
    if len(rules) > MAX_FILTER_RULES:
        return f"a schedule may have at most {MAX_FILTER_RULES} filter rules"
    for i, rule in enumerate(rules):
        if (err := _condition_error(rule, f"filters.rules[{i}]")) is not None:
            return err
    return None


def _sort_error(sort) -> str | None:
    if sort is None:
        return None
    if not isinstance(sort, list):
        return "sort must be a list"
    if len(sort) > MAX_SORT_KEYS:
        return f"a schedule may have at most {MAX_SORT_KEYS} sort keys"
    seen = set()
    for i, item in enumerate(sort):
        if not isinstance(item, dict):
            return f"sort[{i}] must be an object"
        if (err := _field_error(item.get("field"), f"sort[{i}].field")) is not None:
            return err
        if not isinstance(item.get("descending", False), bool):
            return f"sort[{i}].descending must be true or false"
        key = field_key(item["field"])
        if key in seen:
            return f"sort[{i}]: {key} is sorted twice"
        seen.add(key)
    return None


def _grouping_error(grouping) -> str | None:
    if grouping is None:
        return None
    if not isinstance(grouping, dict):
        return "grouping must be an object"
    for key in ("headers", "footers", "totals"):
        if key in grouping and not isinstance(grouping[key], bool):
            return f"grouping.{key} must be true or false"
    return None


def _formatting_error(formatting, scheme) -> str | None:
    if formatting is None:
        return None
    if not isinstance(formatting, list):
        return "formatting must be a list"
    if len(formatting) > MAX_FORMAT_FIELDS:
        return f"a schedule may format at most {MAX_FORMAT_FIELDS} fields"
    columns = {field_key(f) for f in scheme.get("fields", [])}
    seen = set()
    for i, group in enumerate(formatting):
        if not isinstance(group, dict):
            return f"formatting[{i}] must be an object"
        field = group.get("field")
        if (err := _field_error(field, f"formatting[{i}].field")) is not None:
            return err
        key = field_key(field)
        if key not in columns:
            return f"formatting[{i}].field: {key} is not a schedule column"
        if key in seen:
            return f"formatting[{i}]: {key} is formatted twice"
        seen.add(key)
        rules = group.get("rules")
        if not isinstance(rules, list) or not rules:
            return f"formatting[{i}].rules must be a non-empty list"
        if len(rules) > MAX_FORMAT_RULES:
            return f"formatting[{i}] may have at most {MAX_FORMAT_RULES} rules"
        for j, rule in enumerate(rules):
            where = f"formatting[{i}].rules[{j}]"
            if (err := _condition_error(rule, where, field_required=False)) is not None:
                return err
            style = rule.get("style")
            if not isinstance(style, dict):
                return f"{where}.style must be an object"
            for name in ("fill", "text"):
                value = style.get(name, "")
                if value and (not isinstance(value, str) or not _HEX.fullmatch(value)):
                    return f"{where}.style.{name} must be #rrggbb or empty"
            if "bold" in style and not isinstance(style["bold"], bool):
                return f"{where}.style.bold must be true or false"
    return None


def scheme_error(s) -> str | None:
    if not isinstance(s, dict):
        return "a schedule must be an object"
    if not isinstance(s.get("name"), str) or not s["name"].strip():
        return "a schedule needs a name"
    classes = s.get("classes")
    if not (isinstance(classes, list) and classes and all(isinstance(c, str) and c.startswith("Ifc") for c in classes)):
        return "a schedule needs at least one IFC class"
    fields = s.get("fields")
    if not (isinstance(fields, list) and fields):
        return "a schedule needs at least one field"
    for i, f in enumerate(fields):
        if (err := _field_error(f, f"fields[{i}]")) is not None:
            return err
    group = s.get("group_by", [])
    if not (isinstance(group, list) and all(isinstance(g, str) for g in group)):
        return "group_by must be a list of field keys"
    mo = s.get("min_opening_area", 0)
    if not (isinstance(mo, (int, float)) and not isinstance(mo, bool) and mo >= 0):
        return "min_opening_area must be a number of square metres, 0 or more"
    if s.get("unit", "") not in ("", "m", "cm", "mm"):
        return f"unknown schedule unit {s.get('unit')}"
    embedded = s.get("embedded", "")
    if embedded not in ("", None) and not isinstance(embedded, str):
        return "embedded must be a schedule id"
    for key, check in (("filters", _filters_error), ("sort", _sort_error), ("grouping", _grouping_error)):
        if (err := check(s.get(key))) is not None:
            return err
    if (err := _formatting_error(s.get("formatting"), s)) is not None:
        return err
    return None


def _resolve(scheme) -> dict | None:
    """A scheme from its id (built-in or stored) or the scheme itself (a dict or JSON text)."""
    if isinstance(scheme, dict):
        return scheme
    text = str(scheme or "").strip()
    if text.startswith("{"):
        try:
            return json.loads(text)
        except ValueError:
            return None
    return next((s for s in schemes() if s["id"] == text), None)


def _slug(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "schedule"
    taken = {s["id"] for s in schemes()}
    out, n = base, 2
    while out in taken:
        out, n = f"{base}-{n}", n + 1
    return out


# ---------------------------------------------------------------- reading elements

class _Ctx:
    """Per-schedule caches: unit scale, storey elevations."""

    def __init__(self):
        unit = ifcopenshell.util.unit.calculate_unit_scale
        self.scale = unit(B._model)
        # Quantity sets are in the project's units, per kind (mm lengths often come with m² areas).
        self.kind_scale = {"length": self.scale, "area": unit(B._model, "AREAUNIT"),
                           "volume": unit(B._model, "VOLUMEUNIT")}
        self.elevations: dict = {}
        self._types: dict | None = None
        self._type_defs: dict = {}
        # D92: openings smaller than this are not deducted (schedule setting, 0 by default).
        self.min_opening_area = 0.0

    def type_of(self, e):
        """The element's type object, from one pass over the (few) type relations."""
        if self._types is None:
            self._types = {}
            for rel in B._model.by_type("IfcRelDefinesByType"):
                t = rel.RelatingType
                for o in rel.RelatedObjects:
                    self._types[o.id()] = t
        return self._types.get(e.id())

    def definitions(self, e) -> dict:
        """{name: [definitions]} for the element's property and quantity sets: its type's first, its own
        after (they override). Read from the element's relations (no file-wide index); the type's once."""
        t = self.type_of(e)
        out: dict = {}
        if t is not None:
            if t.id() not in self._type_defs:
                defs: dict = {}
                for d in getattr(t, "HasPropertySets", None) or ():
                    defs.setdefault(d.Name, []).append(d)
                self._type_defs[t.id()] = defs
            out = {k: list(v) for k, v in self._type_defs[t.id()].items()}
        for rel in getattr(e, "IsDefinedBy", None) or ():
            d = rel[5]  # RelatingPropertyDefinition (or RelatingType, for the type relation)
            for x in d if isinstance(d, tuple) else (d,):
                if x.is_a("IfcPropertySetDefinition"):
                    out.setdefault(x[2], []).append(x)
        return out

    def elevation(self, storey) -> float:
        if storey is None:
            return 0.0
        if storey.id() not in self.elevations:
            from . import authoring as A

            self.elevations[storey.id()] = A._elevation(storey)
        return self.elevations[storey.id()]


_values_cache: dict = {}


def _values(d) -> dict:
    """{name: value} of a property set (single values) or quantity set, read once per schedule."""
    got = _values_cache.get(d.id())
    if got is None:
        got = {}
        if d.is_a("IfcPropertySet"):
            for p in d.HasProperties:
                if p.is_a("IfcPropertySingleValue"):
                    got[p.Name] = p.NominalValue.wrappedValue if p.NominalValue is not None else None
        elif d.is_a("IfcElementQuantity"):
            for q in d.Quantities:
                got[q.Name] = q[3]  # LengthValue / AreaValue / VolumeValue / CountValue ...
        _values_cache[d.id()] = got
    return got


def _property(defs: dict, pset: str, name: str):
    """The value of pset.name (the element's own over its type's), or None."""
    value = None
    for d in defs.get(pset, ()):
        value = _values(d).get(name, value)
    return value


def _level(e):
    """The storey an element is on: its container (or its aggregate, for spaces), walking up."""
    node = ifcopenshell.util.element.get_container(e) or ifcopenshell.util.element.get_aggregate(e)
    for _ in range(8):
        if node is None or node.is_a("IfcBuildingStorey"):
            return node
        node = ifcopenshell.util.element.get_container(node) or ifcopenshell.util.element.get_aggregate(node)
    return None


# Qto names per class family: quantity -> [(quantity set, quantity name)]
_QTO = {
    "IfcWall": {"length": [("Qto_WallBaseQuantities", "Length")], "height": [("Qto_WallBaseQuantities", "Height")],
                "thickness": [("Qto_WallBaseQuantities", "Width")],
                "gross_side_area": [("Qto_WallBaseQuantities", "GrossSideArea")],
                "net_side_area": [("Qto_WallBaseQuantities", "NetSideArea")],
                "volume": [("Qto_WallBaseQuantities", "NetVolume")],
                "gross_volume": [("Qto_WallBaseQuantities", "GrossVolume")]},
    "IfcSlab": {"thickness": [("Qto_SlabBaseQuantities", "Depth"), ("Qto_SlabBaseQuantities", "Width")],
                "length": [("Qto_SlabBaseQuantities", "Length")], "perimeter": [("Qto_SlabBaseQuantities", "Perimeter")],
                "gross_area": [("Qto_SlabBaseQuantities", "GrossArea")], "area": [("Qto_SlabBaseQuantities", "NetArea")],
                "volume": [("Qto_SlabBaseQuantities", "NetVolume")],
                "gross_volume": [("Qto_SlabBaseQuantities", "GrossVolume")]},
    "IfcDoor": {"width": [("Qto_DoorBaseQuantities", "Width")], "height": [("Qto_DoorBaseQuantities", "Height")],
                "area": [("Qto_DoorBaseQuantities", "Area")], "perimeter": [("Qto_DoorBaseQuantities", "Perimeter")]},
    "IfcWindow": {"width": [("Qto_WindowBaseQuantities", "Width")], "height": [("Qto_WindowBaseQuantities", "Height")],
                  "area": [("Qto_WindowBaseQuantities", "Area")],
                  "perimeter": [("Qto_WindowBaseQuantities", "Perimeter")]},
    "IfcColumn": {"height": [("Qto_ColumnBaseQuantities", "Length")], "length": [("Qto_ColumnBaseQuantities", "Length")],
                  "area": [("Qto_ColumnBaseQuantities", "CrossSectionArea")],
                  "volume": [("Qto_ColumnBaseQuantities", "NetVolume")],
                  "gross_volume": [("Qto_ColumnBaseQuantities", "GrossVolume")]},
    "IfcBeam": {"length": [("Qto_BeamBaseQuantities", "Length")], "area": [("Qto_BeamBaseQuantities", "CrossSectionArea")],
                "volume": [("Qto_BeamBaseQuantities", "NetVolume")],
                "gross_volume": [("Qto_BeamBaseQuantities", "GrossVolume")]},
    "IfcSpace": {"area": [("Qto_SpaceBaseQuantities", "NetFloorArea")],
                 "gross_area": [("Qto_SpaceBaseQuantities", "GrossFloorArea")],
                 "perimeter": [("Qto_SpaceBaseQuantities", "NetPerimeter"), ("Qto_SpaceBaseQuantities", "GrossPerimeter")],
                 "height": [("Qto_SpaceBaseQuantities", "Height")],
                 "volume": [("Qto_SpaceBaseQuantities", "NetVolume")],
                 "gross_volume": [("Qto_SpaceBaseQuantities", "GrossVolume")]},
    "IfcCovering": {"area": [("Qto_CoveringBaseQuantities", "NetArea")],
                    "gross_area": [("Qto_CoveringBaseQuantities", "GrossArea")],
                    "thickness": [("Qto_CoveringBaseQuantities", "Width")]},
}


def _family(e) -> str:
    for c in _QTO:
        if e.is_a(c):
            return c
    return ""


def _rep(e, identifier: str):
    """The element's representation with this identifier (Body, Axis), in whatever context: imported
    files often lack NicBim's Model/Body/MODEL_VIEW context (e.g. Revit 2011 exports)."""
    shape = getattr(e, "Representation", None)
    for r in (shape.Representations if shape is not None else ()):
        if r.RepresentationIdentifier == identifier:
            return r
    return None


def _body_solids(e):
    """The extrusions the body is made of, or [] when it is anything else (a clipped wall, a brep, a
    mapped item): those are measured from their shape instead."""
    body = _rep(e, "Body")
    items = list(body.Items) if body is not None else []
    if not items or any(not i.is_a("IfcExtrudedAreaSolid") for i in items):
        return []
    return items


def _axis_length(e, s) -> float | None:
    """Length of the wall's axis (a polyline), in metres."""
    axis = _rep(e, "Axis")
    for item in (axis.Items if axis is not None else ()):
        if item.is_a("IfcPolyline") and len(item.Points) >= 2:
            pts = [p.Coordinates for p in item.Points]
            return sum(math.dist(a[:2], b[:2]) for a, b in zip(pts, pts[1:])) * s
        if item.is_a("IfcIndexedPolyCurve") and not item.Segments:
            pts = item.Points.CoordList
            return sum(math.dist(a[:2], b[:2]) for a, b in zip(pts, pts[1:])) * s
    return None


def _profile_area(profile, s) -> float | None:
    """Area of a profile in m², or None for kinds not handled here."""
    if profile.is_a("IfcRectangleProfileDef"):
        return float(profile.XDim) * float(profile.YDim) * s * s
    if profile.is_a("IfcCircleProfileDef"):
        return math.pi * (float(profile.Radius) * s) ** 2
    if profile.is_a("IfcArbitraryClosedProfileDef"):
        area = abs(_shoelace(_curve_points(profile.OuterCurve))) * s * s
        for inner in getattr(profile, "InnerCurves", None) or ():
            area -= abs(_shoelace(_curve_points(inner))) * s * s
        return area if area > 0 else None
    return None


def _curve_points(curve):
    if curve.is_a("IfcPolyline"):
        return [tuple(float(c) for c in p.Coordinates[:2]) for p in curve.Points]
    if curve.is_a("IfcIndexedPolyCurve") and not curve.Segments:
        return [tuple(float(c) for c in p[:2]) for p in curve.Points.CoordList]
    return []


def _shoelace(pts) -> float:
    n = len(pts)
    return sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n)) / 2 if n > 2 else 0.0


def _perimeter_of(profile, s) -> float | None:
    if profile.is_a("IfcRectangleProfileDef"):
        return 2 * (float(profile.XDim) + float(profile.YDim)) * s
    if profile.is_a("IfcCircleProfileDef"):
        return 2 * math.pi * float(profile.Radius) * s
    if profile.is_a("IfcArbitraryClosedProfileDef"):
        pts = _curve_points(profile.OuterCurve)
        if len(pts) > 2:
            return sum(math.dist(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))) * s
    return None


def _opening_area(opening, s) -> float:
    """The area an opening takes out of its host: its filling's size, else its body's two largest sizes."""
    for rel in getattr(opening, "HasFillings", None) or ():
        fill = rel.RelatedBuildingElement
        w, h = getattr(fill, "OverallWidth", None), getattr(fill, "OverallHeight", None)
        if w and h:
            return float(w) * float(h) * s * s
    for solid in _body_solids(opening):
        p = solid.SweptArea
        if p.is_a("IfcRectangleProfileDef"):
            dims = sorted([float(p.XDim), float(p.YDim), float(solid.Depth)])
            return dims[1] * dims[2] * s * s
        if p.is_a("IfcArbitraryClosedProfileDef"):
            return _profile_area(p, s) or 0.0
    return 0.0


def _deducted_openings(e, s, ctx: _Ctx) -> float:
    """The area of the host's openings that count: those at least `min_opening_area` (D92)."""
    total = 0.0
    for o in _openings(e):
        area = _opening_area(o, s)
        if area >= ctx.min_opening_area:
            total += area
    return total


def _layers_thickness(layer_set, s) -> float:
    return sum(float(layer.LayerThickness or 0.0) for layer in layer_set.MaterialLayers) * s


def _openings(e) -> list:
    return [rel.RelatedOpeningElement for rel in getattr(e, "HasOpenings", None) or ()]


def _parametric(e, family: str, ctx: _Ctx) -> dict:
    """Quantities from the element's parameters (no tessellation). Missing ones are left out."""
    from . import authoring as A

    s = ctx.scale
    q: dict = {}
    try:
        if family == "IfcWall":
            length = _axis_length(e, s)
            layer_set = A._layer_set(e)
            if length is not None:
                q["length"] = length
                # NicBim walls have square ends: both faces run the axis length (joins are a later refinement).
                q["inside_face_length"] = length
                q["outside_face_length"] = length
            if layer_set is not None:
                q["thickness"] = _layers_thickness(layer_set, s)
            q["opening_area"] = _deducted_openings(e, s, ctx)
            # A wall cut by a roof (or any clipping) is not a box: its height and areas come from its shape.
            solids = _body_solids(e)
            if solids:
                q["height"] = max(float(x.Depth) for x in solids) * s
            if "length" in q and "height" in q:
                gross = q["length"] * q["height"]
                openings = q["opening_area"]
                q.update(gross_side_area=gross, net_side_area=max(gross - openings, 0.0))
                if "thickness" in q:
                    q.update(gross_volume=gross * q["thickness"], volume=q["net_side_area"] * q["thickness"])
        elif family in ("IfcDoor", "IfcWindow"):
            w, h = getattr(e, "OverallWidth", None), getattr(e, "OverallHeight", None)
            if w and h:
                w, h = float(w) * s, float(h) * s
                q.update(width=w, height=h, area=w * h, perimeter=2 * (w + h))
            info = A._opening_info(e)  # D93: the sill height above the host wall's base
            if info is not None:
                q["sill"] = info[5]
        elif family in ("IfcSlab", "IfcSpace", "IfcCovering"):
            solids = _body_solids(e)
            if solids:
                solid = solids[0]
                depth = float(solid.Depth) * s
                gross = _profile_area(solid.SweptArea, s)
                t = ctx.type_of(e)
                layer_set = A._layer_set(e) or (A._layer_set(t) if t is not None else None)
                thickness = _layers_thickness(layer_set, s) if layer_set is not None else depth
                if family == "IfcSpace":
                    q["height"] = depth
                else:
                    q["thickness"] = thickness
                if gross is not None:
                    holes = _deducted_openings(e, s, ctx) if family == "IfcSlab" else 0.0
                    net = max(gross - holes, 0.0)
                    q.update(gross_area=gross, area=net)
                    if family == "IfcSlab":
                        q["opening_area"] = holes
                    q.update(gross_volume=gross * (depth if family == "IfcSpace" else thickness),
                             volume=net * (depth if family == "IfcSpace" else thickness))
                perimeter = _perimeter_of(solid.SweptArea, s)
                if perimeter is not None:
                    q["perimeter"] = perimeter
        elif family in ("IfcColumn", "IfcBeam"):
            solids = _body_solids(e)
            if solids:
                depth = float(solids[0].Depth) * s
                q["height" if family == "IfcColumn" else "length"] = depth
                if family == "IfcColumn":
                    q["length"] = depth
                area = _profile_area(solids[0].SweptArea, s)
                if area is not None:
                    q.update(area=area, volume=area * depth, gross_volume=area * depth)
    except Exception:  # an odd representation: leave it to the geometry pass
        pass
    return q


# Geometry pass, cached per model state: {guid: {quantity: value}}
_geo_cache: dict = {"key": None, "values": {}}


def _geometry(elements) -> dict:
    """Quantities from tessellated shapes (ifcopenshell.util.shape), one iterator over the elements.
    The footprint (slow) only for floor-like elements."""
    import multiprocessing

    import ifcopenshell.geom
    import ifcopenshell.util.shape as S

    key = (B._model, B._current_id())  # holds the model: its id can't be reused by another
    if _geo_cache["key"] is None or _geo_cache["key"][0] is not key[0] or _geo_cache["key"][1] != key[1]:
        _geo_cache.update(key=key, values={})
    cache = _geo_cache["values"]
    todo = [e for e in elements if e.GlobalId not in cache and getattr(e, "Representation", None)]
    floors = {e.GlobalId for e in todo if _family(e) in ("IfcSlab", "IfcSpace", "IfcCovering")}
    roofs = {e.GlobalId for e in todo if e.is_a("IfcRoof")}
    if todo:
        st = ifcopenshell.geom.settings()
        it = ifcopenshell.geom.iterator(st, B._model, max(1, min(8, multiprocessing.cpu_count())), include=todo)
        if it.initialize():
            while True:
                shape = it.get()
                g = shape.geometry
                try:
                    v = {"volume": abs(float(S.get_volume(g))), "height": float(S.get_z(g))}
                    v["gross_volume"] = v["volume"]
                    v["surface_area"] = float(S.get_area(g))
                    if shape.guid in roofs:  # D395: the slope's own area, not its plan
                        v["area"] = v["gross_area"] = float(S.get_side_area(g, axis="Z", angle=85))
                    if shape.guid in floors:
                        v["footprint"] = float(S.get_footprint_area(g))
                except Exception:
                    v = {}
                cache[shape.guid] = v
                if not it.next():
                    break
        for e in todo:
            cache.setdefault(e.GlobalId, {})
    return cache




def _field_from_key(key: str) -> dict | None:
    """The field a formula or group_by key names: ``quantity:volume``, ``property:Pset:Name``..."""
    text = str(key or "").strip()
    if not text:
        return None
    if text.startswith("property:"):
        pset, sep, name = text[len("property:"):].partition(":")
        return _field("property", name, pset=pset) if sep and pset and name else None
    source, sep, name = text.partition(":")
    if not sep or not name or source not in ("attribute", "info", "quantity", "formula"):
        return None
    return _field(source, name)


def _record_fields(scheme) -> list[dict]:
    """Every field the records need: the columns, the filter/sort/formatting fields, and the formula
    dependencies. A filter may use a field that is not displayed; it must still be collected."""
    fields: list[dict] = []
    seen: set[str] = set()

    def add(field):
        if not isinstance(field, dict):
            return
        source, name = field.get("source"), field.get("name")
        if source not in ("attribute", "info", "quantity", "property", "formula") or \
                not isinstance(name, str) or not name:
            return
        key = field_key(field)
        if key in seen:
            return
        seen.add(key)
        fields.append(dict(field))

    for f in scheme.get("fields") or []:
        add(f)
    filters = scheme.get("filters")
    if isinstance(filters, dict):
        for rule in filters.get("rules") or []:
            if isinstance(rule, dict):
                add(rule.get("field"))
    for item in scheme.get("sort") or []:
        if isinstance(item, dict):
            add(item.get("field"))
    for key in scheme.get("group_by") or []:
        add(_field_from_key(key))
    for group in scheme.get("formatting") or []:
        if isinstance(group, dict):
            add(group.get("field"))
    formulas = [f for f in fields if f.get("source") == "formula"]
    visited: set[str] = set()
    while formulas:
        formula = formulas.pop()
        key = field_key(formula)
        if key in visited:
            continue
        visited.add(key)
        for ref in _FIELD_REF.findall(str(formula.get("name", ""))):
            dependency = _field_from_key(ref)
            if dependency is None:
                continue
            add(dependency)
            if dependency.get("source") == "formula":
                formulas.append(dependency)
    return fields


def _collect(scheme, ctx: _Ctx, fields: list[dict] | None = None) -> list[dict]:
    """One record per element: {guid, values: {field key: value}, sort: {...}}."""
    _values_cache.clear()  # entity ids are reused after edits
    fields = fields if fields is not None else _record_fields(scheme)
    try:
        ctx.min_opening_area = float(scheme.get("min_opening_area") or 0.0)  # D92
    except (TypeError, ValueError):
        ctx.min_opening_area = 0.0
    seen, elements = set(), []
    for cls in scheme["classes"]:
        try:
            found = B._model.by_type(cls)
        except RuntimeError:  # a class this schema does not have
            continue
        for e in found:
            if e.id() not in seen and not e.is_a("IfcTypeObject"):
                seen.add(e.id())
                if e.is_a("IfcSlab") and _stair_part(e):
                    continue  # a stair's or ramp's landing is the stair's, not a floor slab (D88)
                elements.append(e)
    if scheme.get("takeoff"):
        return _takeoff(elements, fields, ctx)
    return collect_elements(elements, fields, ctx)


def _takeoff(elements, fields, ctx) -> list[dict]:
    """D96: one record per layer of a layered element (its material, the element's area, that area times
    the layer's thickness), one per other element (its material and volume)."""
    from . import materials

    extra = [Q_("net_side_area"), Q_("area"), Q_("volume"), Q_("thickness")]
    base = collect_elements(elements, fields + [f for f in extra if field_key(f) not in {field_key(x) for x in fields}], ctx)
    keys = {field_key(f) for f in fields}
    s = None
    out = []
    for e, rec in zip(elements, base):
        v = rec["values"]
        usage = ifcopenshell.util.element.get_material(e, should_skip_usage=True)
        if usage is not None and usage.is_a("IfcMaterialLayerSet") and usage.MaterialLayers:
            if s is None:
                s = ifcopenshell.util.unit.calculate_unit_scale(B._model)
            area = v.get("quantity:net_side_area") if e.is_a("IfcWall") else v.get("quantity:area")
            for layer in usage.MaterialLayers:
                t = float(layer.LayerThickness or 0.0) * s
                values = {k: v.get(k) for k in keys}
                values["info:material"] = layer.Material.Name if layer.Material is not None else ""
                values["quantity:thickness"] = t
                values["quantity:area"] = area
                values["quantity:volume"] = area * t if isinstance(area, (int, float)) else None
                values["quantity:count"] = 1
                out.append({**rec, "values": {k: values.get(k) for k in keys}})
        else:
            values = {k: v.get(k) for k in keys}
            values["quantity:count"] = 1
            out.append({**rec, "values": {k: values.get(k) for k in keys}})
    return out


def _stair_part(e) -> bool:
    whole = ifcopenshell.util.element.get_aggregate(e)
    return whole is not None and (whole.is_a("IfcStair") or whole.is_a("IfcRamp"))


def collect_elements(elements, fields, ctx: _Ctx | None = None, geometry: bool = True) -> list[dict]:
    """The field values of these elements (D87's tags use it): one record per element, as _collect.
    `geometry` false leaves out what only a tessellated shape could tell (D391: large selections)."""
    ctx = ctx or _Ctx()
    money = [f for f in fields if field_key(f) in ("quantity:price", "quantity:cost", "info:price_unit")]
    if money:  # D400: they come from the quantities the rates are for, before the formulas see them
        from . import costing

        rest = [f for f in fields if f not in money]
        extra = [f for f in costing.FIELDS if field_key(f) not in {field_key(x) for x in rest}]
        formulas = [f for f in rest if f.get("source") == "formula"]
        records = collect_elements(elements, [f for f in rest if f not in formulas] + extra, ctx, geometry)
        for e, rec in zip(elements, records):
            unit, price, amount = costing.priced(e, rec["values"], ctx.type_of(e))
            rec["values"].update({"info:price_unit": unit, "quantity:price": price,
                                  "quantity:cost": None if price is None or amount is None else price * amount})
            for f in formulas:
                rec["values"][field_key(f)] = _formula_value(f.get("name"), rec["values"])
            for f in extra:
                rec["values"].pop(field_key(f), None)
        return records
    _values_cache.clear()
    wanted_q = {f["name"] for f in fields if f.get("source") == "quantity"} - {"count"}
    records, missing = [], []
    for e in elements:
        defs = ctx.definitions(e)
        family = _family(e)
        values, quantities = {}, None
        storey = None
        for f in fields:
            k, src, name = field_key(f), f.get("source"), f.get("name")
            if src == "attribute":
                v = getattr(e, name, None) if hasattr(e, name) else None
                values[k] = v if isinstance(v, (str, int, float, bool)) or v is None else str(v)
            elif src == "info":
                if name == "class":
                    values[k] = e.is_a()
                elif name == "category":
                    from . import quantitysheets

                    values[k] = quantitysheets.category(e)
                elif name == "material":
                    from . import materials

                    m = materials.main_material(e)
                    values[k] = (m.Name or "") if m is not None else ""
                elif name == "key":
                    values[k] = _property(defs, "KIMBIM_Key", "Key")
                elif name == "key_schedule":
                    values[k] = _property(defs, "KIMBIM_Key", "Schedule")
                elif name == "type":
                    t = ctx.type_of(e)
                    # No type object: IFC's ObjectType names the type (how Revit 2011 exports walls).
                    values[k] = (t.Name or "") if t is not None else (getattr(e, "ObjectType", None) or "")
                else:
                    storey = storey or _level(e)
                    values[k] = (storey.Name or "") if storey is not None else ""
            elif src == "property":
                v = _property(defs, f.get("pset", ""), name)
                values[k] = v if isinstance(v, (str, int, float, bool)) or v is None else str(v)
            elif src == "quantity":
                if name == "count":
                    values[k] = 1
                    continue
                v = None
                for pset, prop in _QTO.get(family, {}).get(name, ()):
                    v = _property(defs, pset, prop)
                    if isinstance(v, (int, float)):
                        v = float(v) * _qto_scale(name, ctx)
                        break
                    v = None
                if v is None:
                    if quantities is None:
                        quantities = _parametric(e, family, ctx)
                    v = quantities.get(name)
                values[k] = v
            elif src == "formula":  # D181: evaluated after the geometry fallback below
                values[k] = None
        storey = storey or _level(e)
        rec = {"guid": e.GlobalId, "values": values, "elevation": ctx.elevation(storey)}
        records.append(rec)
        if any(values.get(f"quantity:{n}") is None for n in wanted_q & _geometric(family, e)):
            missing.append((e, rec, family, quantities or {}))
    if missing and geometry:  # the last resort: one geometry pass for every element still lacking a quantity
        geo = _geometry([m[0] for m in missing])
        for e, rec, family, q in missing:
            g = dict(geo.get(e.GlobalId, {}))
            if family == "IfcWall" and g.get("volume") and q.get("thickness") and q.get("length"):
                # A prism-like wall: net side area = net volume / thickness, the openings added back.
                net = g["volume"] / q["thickness"]
                gross = net + q.get("opening_area", 0.0)
                g.update(net_side_area=net, gross_side_area=gross, height=gross / q["length"],
                         gross_volume=gross * q["thickness"])
            elif family in ("IfcSlab", "IfcSpace", "IfcCovering") and g.get("footprint"):
                g.update(area=g["footprint"], gross_area=g["footprint"])
            for n in wanted_q & _geometric(family, e):
                k = f"quantity:{n}"
                if rec["values"].get(k) is None and g.get(n) is not None:
                    rec["values"][k] = g[n]
    formulas = [(field_key(f), f.get("name")) for f in fields if f.get("source") == "formula"]
    for rec in records:  # D181: calculated fields see every field, including the geometry fallback
        for key, expression in formulas:
            rec["values"][key] = _formula_value(expression, rec["values"])
    return records


def _geometric(family: str, e=None) -> set:
    """Quantities the geometry pass can supply for this kind of element."""
    if family == "IfcWall":
        return {"volume", "gross_volume", "height", "gross_side_area", "net_side_area", "surface_area"}
    if family in ("IfcSlab", "IfcSpace", "IfcCovering") or (e is not None and e.is_a("IfcRoof")):
        return {"volume", "gross_volume", "height", "area", "gross_area", "surface_area"}
    return {"volume", "gross_volume", "height", "surface_area"}


def _qto_scale(name: str, ctx: _Ctx) -> float:
    """Quantities are in the project's units: metres per length / area / volume unit."""
    return ctx.kind_scale.get(QUANTITIES[name][0], 1.0)


# ---------------------------------------------------------------- the schedule

def _natural(v):
    if v is None:
        return (2, ())
    if isinstance(v, bool):
        return (0, (int(v),))
    if isinstance(v, (int, float)):
        return (0, (float(v),))
    parts = re.split(r"(\d+)", str(v).lower())
    return (1, tuple((0, int(p)) if p.isdigit() else (1, p) for p in parts if p))


def _round(v):
    return round(v, 6) if isinstance(v, float) else v


def _columns(scheme) -> list[dict]:
    out = []
    for f in scheme["fields"]:
        k, src = field_key(f), f.get("source")
        if src == "quantity":
            kind, summed = QUANTITIES[f["name"]]
        elif src == "formula":
            kind, summed = "number", False
        else:
            kind, summed = "text", False
        editable = (src == "attribute" and f["name"] in EDITABLE_ATTRIBUTES) or src == "property"
        out.append({"key": k, "label": _label(f), "kind": kind, "sum": summed, "editable": editable, "field": f})
    return out


_records_cache: dict = {}


def _kind_of(field) -> str:
    source = field.get("source")
    if source == "quantity":
        return QUANTITIES.get(field.get("name"), ("text", False))[0]
    if source == "formula":
        return "number"
    return "text"


def _scale_records(records, fields, unit) -> list[dict]:
    """Copy the records with length/area/volume values in the schedule's unit. Formulas are plain
    numbers and stay as computed (D92: the table's numbers are what filters and formatting compare)."""
    factors = {}
    for field in fields:
        kind = _kind_of(field)
        if kind in ("length", "area", "volume"):
            factor = _kind_factor(kind, unit)
            if factor != 1.0:
                factors[field_key(field)] = factor
    if not factors:
        return records
    out = []
    for record in records:
        values = dict(record["values"])
        for key, factor in factors.items():
            value = values.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                values[key] = round(value * factor, 6)
        out.append({**record, "values": values})
    return out


def _matches(value, op: str, target=None) -> bool:
    if op == "is_empty":
        return value is None or value == ""
    if op == "is_not_empty":
        return not (value is None or value == "")
    if op == "is_true":
        return value is True
    if op == "is_false":
        return value is False
    if value is None:
        return False
    if op in ("gt", "gte", "lt", "lte"):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or isinstance(target, bool) or \
                not isinstance(target, (int, float)):
            return False
        return {"gt": value > target, "gte": value >= target, "lt": value < target, "lte": value <= target}[op]
    if op in ("contains", "not_contains", "starts_with", "ends_with"):
        text, needle = str(value).casefold(), str(target).casefold()
        if op == "contains":
            return needle in text
        if op == "not_contains":
            return needle not in text
        if op == "starts_with":
            return text.startswith(needle)
        return text.endswith(needle)
    # eq / ne
    if isinstance(value, bool) or isinstance(target, bool):
        return (value is target) if op == "eq" else (value is not target)
    if isinstance(value, (int, float)) and isinstance(target, (int, float)):
        return (value == target) if op == "eq" else (value != target)
    return (str(value).casefold() == str(target).casefold()) if op == "eq" else \
        (str(value).casefold() != str(target).casefold())


def _sort_rows(rows, sort, columns) -> list[dict]:
    """Stable multi-key sort. Values live in the internal `_values` map, so a key need not be a column."""
    if not sort:
        return rows
    first = columns[0]["key"] if columns else None
    rows = sorted(rows, key=lambda row: _natural((row.get("_values") or {}).get(first)))
    for item in reversed(sort):
        key = field_key(item["field"])
        rows = sorted(rows, key=lambda row: _natural((row.get("_values") or {}).get(key)),
                      reverse=bool(item.get("descending")))
    return rows


def _format_style(value, rules) -> dict | None:
    """The first matching rule's style for a cell, or None."""
    for rule in rules:
        if _matches(value, rule.get("op"), rule.get("value")):
            style = rule.get("style") or {}
            return {"fill": style.get("fill", ""), "text": style.get("text", ""),
                    "bold": bool(style.get("bold", False))}
    return None


def _filter_match(record, filters) -> bool:
    if not isinstance(filters, dict):
        return True
    rules = filters.get("rules") or []
    if not rules:
        return True
    results = []
    for rule in rules:
        field = rule.get("field") or {}
        value = record["values"].get(field_key(field))
        results.append(_matches(value, rule.get("op"), rule.get("value")))
    return all(results) if filters.get("op", "and") == "and" else any(results)


def preview_schedule(scheme_json: str) -> str:
    """A compact preview of a scheme: column labels and up to 50 rows, for the editor."""
    try:
        scheme = json.loads(scheme_json) if isinstance(scheme_json, str) else scheme_json
    except ValueError as ex:
        return B._dump({"ok": False, "error": f"bad scheme: {ex}"})
    data = compute(scheme)
    if not data.get("ok"):
        return B._dump(data)
    columns = [{"label": c.get("label") or c.get("key", ""), "kind": c.get("kind", "text")}
               for c in data.get("columns", [])]
    rows = [["" if v is None else str(v) for v in row.get("values", [])]
            for row in data.get("rows", [])[:50]]
    return B._dump({"ok": True, "columns": columns, "rows": rows, "count": data.get("count", 0)})


def compute(scheme, merge: bool = False) -> dict:
    """{columns, rows: [{guids, values, count}], totals, count, seconds}."""
    started = time.perf_counter()
    scheme = _resolve(scheme)
    if scheme is None:
        return {"ok": False, "error": "unknown schedule"}
    if (err := scheme_error(scheme)) is not None:
        return {"ok": False, "error": err}
    if B._model is None:
        return {"ok": True, "scheme": scheme, "columns": _columns(scheme), "rows": [], "totals": [], "count": 0,
                "seconds": 0.0, "unit": scheme.get("unit") or "m"}
    columns = _columns(scheme)
    keys = [c["key"] for c in columns]
    record_fields = _record_fields(scheme)
    # The same schedule of the same model state (merging toggled, the window reopened, a row clicked)
    # reuses its records; any edit is a new state. The key includes everything that changes a record:
    # fields (columns and filter-only ones), takeoff and the minimum opening area.
    cache_key = (id(B._model), B._current_id(),
                 json.dumps([scheme["classes"], record_fields, bool(scheme.get("takeoff")),
                             scheme.get("min_opening_area", 0)], sort_keys=True))
    for k in [k for k, v in _records_cache.items() if v[0] is not B._model]:
        del _records_cache[k]  # another model is open: let the old one go
    if _geo_cache["key"] is not None and _geo_cache["key"][0] is not B._model:
        _geo_cache.update(key=None, values={})
    entry = _records_cache.get(cache_key)
    records = entry[1] if entry is not None and entry[0] is B._model else None  # the entry holds its model: no id reuse
    if records is None:
        records = _collect(scheme, _Ctx(), record_fields)
        level_key = "info:level"

        def sort_key(rec):
            # Level (by elevation), then the first fields (Archicad sorts by the leading fields).
            return tuple([rec["elevation"]] if level_key in rec["values"] else []) + \
                tuple(_natural(rec["values"].get(k)) for k in keys[:4])

        records.sort(key=sort_key)
        if len(_records_cache) >= 8:
            _records_cache.pop(next(iter(_records_cache)))
        _records_cache[cache_key] = (B._model, records)
    # D92: the schedule's own unit (metres by default). Scale before filtering, sorting and formatting,
    # so a threshold is written in the unit the table shows (W5.1).
    unit = scheme.get("unit") or "m"
    records = _scale_records(records, record_fields, unit)
    records = [rec for rec in records if _filter_match(rec, scheme.get("filters"))]
    sort = scheme.get("sort") if isinstance(scheme.get("sort"), list) else []
    grouping = scheme.get("grouping") if isinstance(scheme.get("grouping"), dict) else {}
    all_keys = [field_key(f) for f in record_fields]
    if merge:
        group = [g for g in scheme.get("group_by", []) if g in keys] or [k for k, c in zip(keys, columns) if not c["sum"]]
        groups: dict = {}
        for rec in records:
            gk = tuple(json.dumps(_round(rec["values"].get(g)), default=str) for g in group)
            groups.setdefault(gk, []).append(rec)
        sums = {c["key"] for c in columns if c["sum"]}
        items = []
        for members in groups.values():
            values = []
            for c in columns:
                vs = [m["values"].get(c["key"]) for m in members]
                if c["sum"]:
                    nums = [v for v in vs if isinstance(v, (int, float)) and not isinstance(v, bool)]
                    values.append(_round(float(sum(nums))) if nums else None)
                else:
                    first = _round(vs[0]) if vs else None
                    values.append(first if all(_round(v) == first for v in vs) else None)
            all_values = {}
            for key in all_keys:
                vs = [m["values"].get(key) for m in members]
                if key in sums:
                    nums = [v for v in vs if isinstance(v, (int, float)) and not isinstance(v, bool)]
                    all_values[key] = _round(float(sum(nums))) if nums else None
                else:
                    first = _round(vs[0]) if vs else None
                    all_values[key] = first if all(_round(v) == first for v in vs) else None
            row = {"guids": [m["guid"] for m in members], "values": values, "count": len(members),
                   "varies": [v is None and not c["sum"] and any(m["values"].get(c["key"]) is not None for m in members)
                              for v, c in zip(values, columns)], "_values": all_values}
            items.append((members, row))
        if sort:
            order = {id(row): i for i, row in enumerate(_sort_rows([row for _, row in items], sort, columns))}
            items.sort(key=lambda item: order[id(item[1])])
        rows = []
        group_keys = set(group)
        for members, row in items:
            if grouping.get("headers"):
                rows.append({"kind": "group_header", "guids": [], "count": 0,
                             "values": [_round(members[0]["values"].get(c["key"])) if c["key"] in group_keys else None
                                        for c in columns],
                             "varies": [False] * len(columns)})
            rows.append(row)
            if grouping.get("footers"):
                footer = []
                for c in columns:
                    if grouping.get("totals") and c["sum"]:
                        nums = [m["values"].get(c["key"]) for m in members]
                        nums = [v for v in nums if isinstance(v, (int, float)) and not isinstance(v, bool)]
                        footer.append(_round(float(sum(nums))) if nums else None)
                    else:
                        footer.append(None)
                rows.append({"kind": "group_footer", "guids": [], "count": len(members),
                             "values": footer, "varies": [False] * len(columns)})
    else:
        rows = [{"guids": [r["guid"]], "values": [_round(r["values"].get(k)) for k in keys], "count": 1,
                 "varies": [False] * len(keys), "_values": dict(r["values"])} for r in records]
        rows = _sort_rows(rows, sort, columns)
    data_rows = [r for r in rows if r.get("kind", "data") == "data"]
    totals = []
    for i, c in enumerate(columns):
        nums = [r["values"][i] for r in data_rows if isinstance(r["values"][i], (int, float)) and not isinstance(r["values"][i], bool)]
        totals.append(_round(float(sum(nums))) if c["sum"] and nums else None)
    formatting = scheme.get("formatting") if isinstance(scheme.get("formatting"), list) else []
    rules_by_key = {field_key(group["field"]): group.get("rules", []) for group in formatting if isinstance(group, dict)
                    and isinstance(group.get("field"), dict)}
    for row in rows:
        if row.get("kind", "data") != "data":
            row["styles"] = [{"bold": True} for _ in columns]
        elif formatting:
            row["styles"] = [_format_style(row["values"][i], rules_by_key.get(c["key"], []))
                             for i, c in enumerate(columns)]
    for row in rows:
        row.pop("_values", None)
    return {"ok": True, "scheme": {k: v for k, v in scheme.items()}, "columns": columns, "rows": rows,
            "totals": totals, "count": len(records), "merged": bool(merge), "unit": unit,
            "seconds": round(time.perf_counter() - started, 4)}


def _cell_text(v, kind: str) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if kind == "count":
        return str(int(v))
    if isinstance(v, float):
        return f"{v:.3f}" if kind == "volume" else f"{v:.2f}"
    return str(v)


UNITS = {"length": " (m)", "area": " (m²)", "volume": " (m³)"}


def _unit_factor(unit: str) -> float:
    return {"m": 1.0, "cm": 100.0, "mm": 1000.0}.get(unit, 1.0)


def _kind_factor(kind: str, unit: str) -> float:
    f = _unit_factor(unit)
    return f if kind == "length" else f * f if kind == "area" else f * f * f if kind == "volume" else 1.0


def unit_suffix(kind: str, unit: str) -> str:
    """The column header's unit (D92: the schedule's own unit, metres by default)."""
    if kind == "length":
        return f" ({unit})"
    if kind == "area":
        return f" ({unit}²)"
    if kind == "volume":
        return f" ({unit}³)"
    if kind == "money" and (currency := str(settings.current().get("currency") or "")):
        return f" ({currency})"
    return ""


def export(scheme, merge: bool, path: str) -> dict:
    """CSV (UTF-8, comma-separated) or XLSX (by the file's extension), with a header and a total row.
    CSV has no cell styles; XLSX carries the conditional formatting (fill, text colour, bold)."""
    data = compute(scheme, merge)
    if not data.get("ok"):
        return data
    columns = data["columns"]
    unit = data.get("unit") or "m"
    header = [c["label"] + unit_suffix(c["kind"], unit) for c in columns] + (["Count"] if merge else [])
    body = [r["values"] + ([r["count"]] if merge else []) for r in data["rows"]]
    body_styles = [r.get("styles") for r in data["rows"]]
    totals = list(data["totals"]) + ([data["count"]] if merge else [])
    if totals and totals[0] is None:
        totals[0] = "Total"
    kinds = [c["kind"] for c in columns] + (["count"] if merge else [])
    try:
        if path.lower().endswith(".xlsx"):
            import openpyxl
            from openpyxl.styles import Font, PatternFill

            wb = openpyxl.Workbook()
            ws = wb.active
            title = re.sub(r"[\[\]:*?/\\]", " ", data["scheme"].get("name") or "Schedule").strip()
            ws.title = (title or "Schedule")[:31]
            ws.append(header)
            for cell in ws[1]:
                cell.font = Font(bold=True)
            for row in body + [totals]:
                ws.append([v if isinstance(v, (int, float, str)) or v is None else str(v) for v in row])
            for index, row_styles in enumerate(body_styles, start=2):
                if not row_styles:
                    continue
                for col, style in enumerate(row_styles, start=1):
                    if not style:
                        continue
                    cell = ws.cell(row=index, column=col)
                    if style.get("fill"):
                        colour = "FF" + style["fill"][1:]
                        cell.fill = PatternFill(start_color=colour, end_color=colour, fill_type="solid")
                    if style.get("text") or style.get("bold"):
                        colour = "FF" + style["text"][1:] if style.get("text") else None
                        cell.font = Font(bold=bool(style.get("bold")), color=colour)
            for col, kind in enumerate(kinds, start=1):
                fmt = {"length": "0.00", "area": "0.00", "volume": "0.000", "count": "0"}.get(kind)
                if fmt:
                    for r in range(2, len(body) + 3):
                        ws.cell(row=r, column=col).number_format = fmt
            for r in ws[len(body) + 2]:
                r.font = Font(bold=True)
            ws.freeze_panes = "A2"
            wb.save(path)
        else:
            with open(path, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(header)
                for row in body + [totals]:
                    w.writerow([_cell_text(v, k) for v, k in zip(row, kinds)])
    except (OSError, ImportError) as ex:
        return {"ok": False, "error": str(ex)}
    return {"ok": True, "path": path, "rows": len([r for r in data["rows"] if r.get("kind", "data") == "data"])}


# ---------------------------------------------------------------- bridge

def _truthy(v) -> bool:
    return v is True or str(v).strip().lower() in ("1", "true", "yes")


def schedule_schemes() -> str:
    return B._dump({"ok": True, "schemes": schemes(), "quantities": list(QUANTITIES), "attributes": ATTRIBUTES,
                    "info": INFO, "labels": LABELS})


def schedule(scheme: str, merge="false") -> str:
    try:
        return B._dump(compute(scheme, _truthy(merge)))
    except Exception as ex:
        return B._dump({"ok": False, "error": f"{type(ex).__name__}: {ex}"})


def _related_guids(parents: set) -> set:
    """Elements that belong to the parent rows: containers, aggregates, KIMBIM_Host links and
    door/window openings in the parents."""
    import ifcopenshell.util.element

    out = set()
    for element in B._model.by_type("IfcProduct"):
        container = ifcopenshell.util.element.get_container(element)
        aggregate = ifcopenshell.util.element.get_aggregate(element)
        if (container is not None and container.GlobalId in parents) or \
                (aggregate is not None and aggregate.GlobalId in parents):
            out.add(element.GlobalId)
            continue
        data = ifcopenshell.util.element.get_pset(element, "KIMBIM_Host") or {}
        if data.get("Host") in parents:
            out.add(element.GlobalId)
            continue
        if element.is_a("IfcDoor") or element.is_a("IfcWindow"):
            for rel in getattr(element, "FillsVoids", ()) or ():
                opening = rel.RelatingOpeningElement
                for void in getattr(opening, "VoidsElements", ()) or ():
                    if void.RelatingBuildingElement.GlobalId in parents:
                        out.add(element.GlobalId)
    return out


def embedded_schedule(parent: str, child: str, guids_json: str, merge="false") -> str:
    """The child schedule's rows for the components related to the selected parent rows."""
    if B._model is None:
        return B._dump({"ok": False, "error": "no model open"})
    try:
        parents = {str(guid) for guid in json.loads(guids_json)}
    except (TypeError, ValueError) as ex:
        return B._dump({"ok": False, "error": str(ex)})
    if _resolve(child) is None:
        return B._dump({"ok": False, "error": f"unknown schedule {child}"})
    try:
        data = compute(child, _truthy(merge))
    except Exception as ex:
        return B._dump({"ok": False, "error": f"{type(ex).__name__}: {ex}"})
    related = _related_guids(parents)
    rows = [row for row in data.get("rows", []) if set(row.get("guids", [])) & related]
    return B._dump({"ok": True, "columns": data.get("columns", []), "rows": rows,
                    "count": len(rows), "child": str(child)})


def export_schedule(scheme: str, merge, path: str) -> str:
    try:
        return B._dump(export(scheme, _truthy(merge), path))
    except Exception as ex:
        return B._dump({"ok": False, "error": f"{type(ex).__name__}: {ex}"})


def save_schedule_scheme(scheme_json: str) -> str:
    """Store a scheme in the project settings (a new one gets an id from its name)."""
    try:
        s = json.loads(scheme_json)
    except ValueError as ex:
        return B._dump({"ok": False, "error": f"bad input: {ex}"})
    if (err := scheme_error(s)) is not None:
        return B._dump({"ok": False, "error": err})
    sid = s.get("id") or _slug(s["name"])
    body = {k: v for k, v in s.items() if k in (
        "name", "classes", "fields", "group_by", "min_opening_area", "unit",
        "filters", "sort", "grouping", "formatting")}
    for key in ("filters", "sort", "grouping", "formatting"):
        value = body.get(key)
        if value in (None, {}, []):
            body.pop(key, None)
        elif key == "filters" and isinstance(value, dict) and not value.get("rules"):
            body.pop(key, None)
    r = json.loads(settings.set_project_settings(json.dumps({KEY: {**_stored(), sid: body}})))
    return B._dump({**r, "id": sid}) if r.get("ok") else B._dump(r)


def delete_schedule_scheme(sid: str) -> str:
    """A custom scheme goes; a built-in one goes back to its default."""
    stored = _stored()
    if sid not in stored:
        return B._dump({"ok": False, "error": "nothing to delete"})
    stored.pop(sid)
    return settings.set_project_settings(json.dumps({KEY: stored}))


def schedule_classes() -> str:
    """IFC classes in the model a schedule can list (elements and spaces), with counts."""
    counts: dict = {}
    if B._model is not None:
        for cls in ("IfcElement", "IfcSpatialElement" if B._model.schema != "IFC2X3" else "IfcSpatialStructureElement"):
            for e in B._model.by_type(cls):
                if not e.is_a("IfcOpeningElement") and not e.is_a("IfcVirtualElement"):
                    counts[e.is_a()] = counts.get(e.is_a(), 0) + 1
    return B._dump({"classes": [{"name": k, "count": v} for k, v in sorted(counts.items())]})


def schedule_fields(classes_json: str) -> str:
    """The fields available for these classes: attributes, info, quantities, and the properties found on
    (a sample of) their elements and types."""
    try:
        classes = json.loads(classes_json)
    except ValueError:
        classes = []
    props: dict = {}
    prop_kinds: dict[tuple[str, str], str] = {}
    if B._model is not None:
        sample = []
        for cls in classes:
            try:
                sample += B._model.by_type(cls)[:300]
            except RuntimeError:
                pass
        ctx = _Ctx()
        for e in sample:
            for name, defs in ctx.definitions(e).items():
                for d in defs:
                    items = d.HasProperties if d.is_a("IfcPropertySet") else (d.Quantities if d.is_a("IfcElementQuantity") else ())
                    for p in items:
                        if not d.is_a("IfcPropertySet") or p.is_a("IfcPropertySingleValue"):
                            props.setdefault(name, set()).add(p.Name)
                            if p.is_a("IfcPropertySingleValue"):
                                value = getattr(getattr(p, "NominalValue", None), "wrappedValue", None)
                                if value is not None and (name, p.Name) not in prop_kinds:
                                    prop_kinds[(name, p.Name)] = (
                                        "bool" if isinstance(value, bool) else
                                        "number" if isinstance(value, (int, float)) else
                                        "text" if isinstance(value, str) else "any")
    fields = [_field("attribute", a) for a in ATTRIBUTES] + [_field("info", i) for i in INFO] + \
        [_field("quantity", q) for q in QUANTITIES]
    fields += [_field("property", p, pset=ps) for ps in sorted(props) for p in sorted(props[ps])]
    for f in fields:
        source = f.get("source")
        if source == "property":
            f["kind"] = prop_kinds.get((f.get("pset", ""), f["name"]), "any")
        elif source in ("quantity", "formula"):
            f["kind"] = "number"
        else:
            f["kind"] = "text"
        f["key"], f["label"] = field_key(f), _label(f)
    return B._dump({"fields": fields})


def set_schedule_value(guids_json: str, field_json: str, value_json: str) -> str:
    """Edit a cell: an attribute (Name, Tag, ...) or a property of every element in the row, one undo step.
    Properties go through app_bridge.set_property (the Properties panel's path)."""
    if B._model is None:
        return B._dump({"ok": False, "error": "no model open"})
    try:
        f = json.loads(field_json)
        value = json.loads(value_json)
    except ValueError as ex:
        return B._dump({"ok": False, "error": f"bad input: {ex}"})
    src, name = f.get("source"), f.get("name")
    if src == "property":
        return B.set_property(guids_json, f.get("pset", ""), name, json.dumps(value))
    if src != "attribute" or name not in EDITABLE_ATTRIBUTES:
        return B._dump({"ok": False, "error": f"{_label(f)} can't be edited here"})
    elements = [e for e in B._elements(guids_json) if hasattr(e, name)]
    if not elements:
        return B._dump({"ok": False, "error": f"these elements have no {name}"})
    text = None if value is None or str(value) == "" else str(value)

    def action():
        for e in elements:
            ifcopenshell.api.attribute.edit_attributes(B._model, product=e, attributes={name: text})
        return len(elements)

    try:
        return B._dump(B._run(action))
    except Exception as ex:
        return B._dump({"ok": False, "error": f"{type(ex).__name__}: {ex}"})
