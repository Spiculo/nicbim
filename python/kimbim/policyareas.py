# SPDX-License-Identifier: GPL-3.0-or-later
"""What changed in the protected areas between two versions (D399, docs/33-organization-policy.md).

The app and NicGit's worker call `compare`, so both give the same answer for the same two versions. It
compares meaning, not records. A new wall also changes its level's list of elements, and a new true north is
in the context that every shape refers to: neither one changes a level or a type.

Each side is a version's records (key -> canonical JSON bytes, kimbim.records) and its settings. The model
data of an area becomes `{key: (name, {field: text})}` on both sides; the difference of the two is the result.
Lengths are in metres, so a change of the file's unit is not a change of every level.
"""
from __future__ import annotations

import functools
import hashlib
import json
import math
import re

import numpy as np

from . import records as R
from . import settings as S

# The settings of each area. View state (current pen, hidden layers) is in no area on purpose.
SETTINGS = {
    "levels": (),
    "project": ("sea_level", "length_unit", "area_unit"),
    "graphics": ("pen_sets", "line_types", "fill_patterns", "element_styles", "visibility_sets", "override_sets",
                 "layer_combinations", "purposes", "renovation_filters", "renovation_styles", "tag_styles"),
    "sheets": ("title_block_templates",),
    "types": ("wall_profiles", "mep_families"),
    "rules": ("precommit_checks", "ids_files", "clash_sets", "check_rules", "check_tolerance", "check_clearance",
              "check_ignore_joined", "check_partial_duplicates", "stair_rules", "agent_changes", "agent_scripts"),
}
AREAS = tuple(SETTINGS)
LABELS = {"levels": "Levels and grids", "project": "Project info and location", "graphics": "Graphic standards",
          "sheets": "Title blocks", "types": "Types and materials", "rules": "Rules"}
# "all": additions need approval too. "changes": only a change or a deletion does (to place a library object
# can add a type, so an addition there is daily work).
DEFAULT_MODES = {"levels": "all", "project": "all", "graphics": "changes", "sheets": "all", "types": "changes",
                 "rules": "all"}
MODES = ("changes", "all")
# Settings that are tables of named entries: compared entry by entry.
TABLES = {"pen_sets", "line_types", "fill_patterns", "element_styles", "visibility_sets", "override_sets",
          "layer_combinations", "purposes", "renovation_filters", "renovation_styles", "tag_styles",
          "title_block_templates", "wall_profiles", "mep_families", "ids_files", "clash_sets", "check_rules"}
TOLERANCE = 1e-6
MAX_ITEMS = 200  # per area in the answer; the counts are always complete

_STOREY, _BUILDING, _SITE, _PROJECT = "IfcBuildingStorey", "IfcBuilding", "IfcSite", "IfcProject"
_MODEL_PSET = "KIMBIM_Model"
_PREFIX = {"EXA": 1e18, "PETA": 1e15, "TERA": 1e12, "GIGA": 1e9, "MEGA": 1e6, "KILO": 1e3, "HECTO": 1e2, "DECA": 1e1,
           "DECI": 1e-1, "CENTI": 1e-2, "MILLI": 1e-3, "MICRO": 1e-6, "NANO": 1e-9, "PICO": 1e-12}
# The records worth parsing: every other one (walls, their shapes and relations) is skipped as bytes.
_WANTED = re.compile(
    rb'"t":"Ifc(?:BuildingStorey|Building|Site|Project|Grid|MapConversion\w*|Actor|RelAssignsToActor|RelAggregates|'
    rb'RelAssociatesMaterial|Material|MaterialLayerSet|SurfaceStyle|PresentationLayer\w*|(?!Rel)\w+Type|TypeObject|TypeProduct|'
    rb'DoorStyle|WindowStyle)"')
_CLASS = re.compile(rb'"t":"([^"]*)"')
_TYPE = re.compile(r"Ifc((?!Rel)\w+Type|TypeObject|TypeProduct|DoorStyle|WindowStyle)$")


class _Side:
    """One version: its records, the entities of interest wherever they are, and values with references resolved."""

    def __init__(self, records: dict[str, bytes]):
        self.raw = records
        self.parsed: dict[str, dict] = {}
        self.digests: dict[str, str] = {}
        self.roots: dict[str, dict] = {}  # guid -> record, of the rooted entities of interest
        self.found: dict[str, list[dict]] = {}  # class -> entities that are not rooted, in any record
        self.pset_rels: list[dict] = []
        for key, data in records.items():
            if not _WANTED.search(data):
                if b'"t":"IfcRelDefinesByProperties"' in data:
                    self.pset_rels.append(self.rec(key))
                continue
            rec = self.rec(key)
            if key.startswith("o/"):
                self.roots[key[2:]] = rec
                self._collect(rec)  # a material used once is stored inside its relation
            else:
                self._collect(rec.get("e") if key.startswith("l/") else rec)
        self.unit = self._unit()

    def rec(self, key: str) -> dict:
        out = self.parsed.get(key)
        if out is None:
            data = self.raw.get(key)
            out = self.parsed[key] = json.loads(data) if data is not None else {}
        return out

    def _collect(self, value) -> None:
        stack = [value]
        while stack:
            v = stack.pop()
            if isinstance(v, list):
                stack.extend(v)
            elif isinstance(v, dict):
                if "t" in v and "a" in v:
                    self.found.setdefault(v["t"], []).append(v)
                    stack.extend(v["a"].values())

    def of(self, *classes) -> dict[str, dict]:
        return {g: r for g, r in self.roots.items() if r.get("t") in classes}

    def go(self, v):
        """The entity or value behind a reference to a node or to another entity's attribute."""
        steps = 0
        while isinstance(v, dict):
            steps += 1
            if steps > 100:
                raise ValueError("the version has a reference that points to itself")
            if "@n" in v:
                v = self.rec("n/" + v["@n"])
            elif "@a" in v:
                guid, attribute = v["@a"].split("/", 1)
                v = (self.rec("o/" + guid).get("a") or {}).get(attribute)
            else:
                break
        return v

    def attrs(self, v) -> dict:
        v = self.go(v)
        return (v.get("a") or {}) if isinstance(v, dict) else {}

    def digest(self, v) -> str:
        """A hash of a value with its references resolved. The drawing context is left out: it belongs to the
        project, and holds the true north."""
        node = v.get("@n") if isinstance(v, dict) else None
        if node is not None and node in self.digests:
            return self.digests[node]
        x = self.go(v)
        if isinstance(x, dict) and "a" in x:
            out = [x.get("t"), [[k, self.digest(y)] for k, y in sorted(x["a"].items())
                                if k not in ("ContextOfItems", "OwnerHistory")]]
        elif isinstance(x, dict):
            out = [[k, self.digest(y)] for k, y in sorted(x.items())]
        elif isinstance(x, list):
            out = [self.digest(y) for y in x]
        else:
            out = x
        h = hashlib.blake2b(json.dumps(out).encode(), digest_size=12).hexdigest()
        if node is not None:
            self.digests[node] = h
        return h

    def text(self, v) -> str:
        """The words and numbers of a value, for a person."""
        x = self.go(v)
        if isinstance(x, dict):
            if "@o" in x:
                return ((self.rec("o/" + x["@o"]).get("a") or {}).get("Name")) or x["@o"]
            return self.text(x["v"]) if "@t" in x else ", ".join(filter(None, map(self.text, (x.get("a") or {}).values())))
        if isinstance(x, list):
            return ", ".join(filter(None, map(self.text, x)))
        return "" if x is None else f"{x:g}" if isinstance(x, float) else str(x)

    # ---- units and places ----
    def _unit(self) -> float:
        for project in self.of(_PROJECT).values():
            for u in self.attrs((project.get("a") or {}).get("UnitsInContext")).get("Units") or []:
                a = self.attrs(u)
                if a.get("UnitType") != "LENGTHUNIT":
                    continue
                if "ConversionFactor" in a:
                    factor = self.attrs(a["ConversionFactor"])
                    value = self.go(factor.get("ValueComponent"))
                    value = value.get("v") if isinstance(value, dict) else value
                    return float(value) * _PREFIX.get(self.attrs(factor.get("UnitComponent")).get("Prefix"), 1.0)
                return _PREFIX.get(a.get("Prefix"), 1.0)
        return 1.0

    def _direction(self, v, default) -> np.ndarray:
        ratios = self.attrs(v).get("DirectionRatios")
        d = np.array([float(x) for x in ratios] + [0.0] * (3 - len(ratios))) if ratios else np.array(default, float)
        n = np.linalg.norm(d)
        return d / n if n > 1e-12 else np.array(default, float)

    def matrix(self, placement, depth: int = 0) -> np.ndarray:
        """A local placement's matrix in the world, in the file's unit."""
        a = self.attrs(placement)
        if not a or depth > 60:
            return np.eye(4)
        local, m = self.attrs(a.get("RelativePlacement")), np.eye(4)
        z = self._direction(local.get("Axis"), (0, 0, 1))
        x = self._direction(local.get("RefDirection"), (1, 0, 0) if abs(z[0]) < 0.999 else (0, 0, 1))
        x = x - z * float(x @ z)
        x /= np.linalg.norm(x) or 1.0
        at = [float(c) for c in self.attrs(local.get("Location")).get("Coordinates") or []]
        m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = x, np.cross(z, x), z, at + [0.0] * (3 - len(at))
        return self.matrix(a["PlacementRelTo"], depth + 1) @ m if a.get("PlacementRelTo") else m

    def place(self, guid: str) -> np.ndarray:
        return self.matrix((self.rec("o/" + guid).get("a") or {}).get("ObjectPlacement"))

    def parents(self) -> dict[str, str]:
        out = {}
        for rel in self.of("IfcRelAggregates").values():
            a = rel.get("a") or {}
            whole = (a.get("RelatingObject") or {}).get("@o")
            for part in a.get("RelatedObjects") or []:
                if whole and "@o" in part:
                    out[part["@o"]] = whole
        return out

    def psets(self, wanted) -> dict[str, dict[str, str]]:
        """guid -> {"set.property": value} of the property sets on these entities, by relation or on a type."""
        out: dict[str, dict[str, str]] = {g: {} for g in wanted}
        pairs = [(g, p) for g in out for p in (self.rec("o/" + g).get("a") or {}).get("HasPropertySets") or []]
        for rel in self.pset_rels:
            a = rel.get("a") or {}
            pairs += [(o["@o"], a.get("RelatingPropertyDefinition")) for o in a.get("RelatedObjects") or []
                      if o.get("@o") in out]
        for guid, ref in pairs:
            pset = (self.rec("o/" + ref["@o"]).get("a") or {}) if isinstance(ref, dict) and "@o" in ref else self.attrs(ref)
            for p in pset.get("HasProperties") or []:
                a = self.attrs(p)
                rest = {k: v for k, v in a.items() if k not in ("Name", "Description")}
                out[guid][f"{pset.get('Name', '')}.{a.get('Name', '')}"] = self.text(list(rest.values()))
        return out


class _Numbers:
    """Lengths in metres and directions: equal within a thousandth of a millimetre, so the rounding of a placement
    that was calculated again is not a change. `text` is what a person reads."""

    def __init__(self, values, text: str = ""):
        self.values = [float(v) for v in values]
        self.text = text or ", ".join(map(_metres, self.values))

    def __eq__(self, other):
        return (isinstance(other, _Numbers) and len(self.values) == len(other.values)
                and all(abs(a - b) < TOLERANCE for a, b in zip(self.values, other.values)))

    def __str__(self):
        return self.text


def _metres(v: float) -> str:
    """3 -> "3.00", 4.5725 -> "4.5725"."""
    whole, part = f"{round(v, 6) + 0.0:.6f}".split(".")
    return f"{whole}.{part.rstrip('0').ljust(2, '0')}"


def _turn(m: np.ndarray, height: bool = False) -> _Numbers:
    """Where and how a thing stands: its position in plan (and its height), and its turn."""
    at = [m[0, 3], m[1, 3], *([m[2, 3]] if height else [])]
    angle = f"{round(math.degrees(math.atan2(m[1, 0], m[0, 0])), 4) + 0.0:g}°"
    return _Numbers([*m[:3, :2].ravel(), *at], ", ".join([*map(_metres, at), angle]))


def _within(side: _Side, guid: str, parents: dict[str, str], stop: str) -> np.ndarray:
    """The place of a level or grid relative to its building (metres), so a building that moves does not move
    its levels."""
    at, seen = parents.get(guid), set()
    while at and at not in seen and side.rec("o/" + at).get("t") != stop:
        seen.add(at)
        at = parents.get(at)
    if not at:  # a grid is contained, not aggregated: the only building, when there is one
        only = list(side.of(stop))
        at = only[0] if len(only) == 1 else None
    m = side.place(guid)
    m = np.linalg.inv(side.place(at)) @ m if at else m
    m[:3, 3] *= side.unit
    return m


# ---------------------------------------------------------------- the areas' model data

def _levels(side: _Side) -> dict:
    parents, out = side.parents(), {}
    storeys = side.of(_STOREY)
    psets = side.psets(storeys)
    for guid, rec in storeys.items():
        if psets[guid].get(f"{_MODEL_PSET}.IsModel", "").lower() in ("true", ".t.", "1"):
            continue  # a unit drawn once and placed on many levels: IFC holds it as a storey
        a, m = rec["a"], _within(side, guid, parents, _BUILDING)
        z = float(a["Elevation"]) * side.unit if a.get("Elevation") is not None else m[2, 3]
        out[guid] = (a.get("Name") or guid, {"name": a.get("Name") or "", "elevation": _Numbers([z]),
                                             "height": _Numbers([m[2, 3]]), "position": _turn(m)})
    for guid, rec in side.of("IfcGrid").items():
        a, m = rec["a"], _within(side, guid, parents, _BUILDING)
        name = a.get("Name") or "Grid"
        out[guid] = (name, {"name": a.get("Name") or "", "position": _turn(m)})  # its height follows its level
        seen: dict[str, int] = {}
        for ref in [*(a.get("UAxes") or []), *(a.get("VAxes") or []), *(a.get("WAxes") or [])]:
            axis = side.attrs(ref)
            tag = str(axis.get("AxisTag") or "")
            seen[tag] = seen.get(tag, 0) + 1
            curve = axis.get("AxisCurve")
            points = side.attrs(curve).get("Points") or []
            ends = [[float(c) * side.unit for c in side.attrs(p)["Coordinates"][:2]] for p in points] \
                if isinstance(points, list) else []
            line = _Numbers([c for end in ends for c in end], " - ".join(f"({', '.join(map(_metres, e))})" for e in ends)) \
                if ends else side.digest(curve)
            out[f"{guid}/{tag}/{seen[tag]}"] = (f"{name} {tag}".strip(), {"line": line})
    return out


def _project(side: _Side) -> dict:
    parents, out = side.parents(), {}
    actors = {}
    for rel in side.of("IfcRelAssignsToActor").values():
        actor = (rel["a"].get("RelatingActor") or {}).get("@o")
        for o in rel["a"].get("RelatedObjects") or []:
            if actor and side.rec("o/" + o.get("@o", "")).get("t") == _PROJECT:
                actors[actor] = side.text((side.rec("o/" + actor).get("a") or {}).get("TheActor"))
    wanted = side.of(_PROJECT, _SITE, _BUILDING)
    psets = side.psets(wanted)
    for guid, rec in wanted.items():
        a = rec["a"]
        fields = {k: side.text(a[k]) for k in ("Name", "LongName", "Description", "Phase", "RefLatitude", "RefLongitude",
                                              "RefElevation", "ElevationOfRefHeight", "ElevationOfTerrain",
                                              "LandTitleNumber", "SiteAddress", "BuildingAddress") if a.get(k) is not None}
        # IFC2X3 has no map conversion: buildingSMART's property sets hold it (ePSet_MapConversion...)
        fields.update({k: v for k, v in psets[guid].items() if k.lower().startswith("epset_")})
        if rec["t"] == _PROJECT:
            fields["units"] = side.digest(a.get("UnitsInContext"))
            fields["client"] = "; ".join(sorted(actors.values()))
            north = {side.text(side.attrs(c).get("TrueNorth")) for c in a.get("RepresentationContexts") or []}
            fields["true north"] = "; ".join(sorted(filter(None, north)))
        else:
            m = side.place(guid)
            if guid in parents and side.rec("o/" + parents[guid]).get("t") != _PROJECT:
                m = np.linalg.inv(side.place(parents[guid])) @ m
            m[:3, 3] *= side.unit
            fields["position"] = _turn(m, height=True)
        out[guid] = (a.get("Name") or rec["t"], fields)
    for cls in sorted(c for c in side.found if c.startswith("IfcMapConversion")):
        for i, e in enumerate(sorted(side.found[cls], key=side.digest)):
            fields = {k: side.text(v) for k, v in e["a"].items() if k != "SourceCRS"}
            out[f"{cls}/{i}"] = ("Georeference", fields)
    return out


def _types(side: _Side) -> dict:
    out = {}
    types = {g: r for g, r in side.roots.items() if _TYPE.match(r.get("t", ""))}
    psets = side.psets(types)
    made_of: dict[str, list] = {}
    for rel in side.of("IfcRelAssociatesMaterial").values():
        for o in rel["a"].get("RelatedObjects") or []:
            if o.get("@o") in types:
                made_of.setdefault(o["@o"], []).append(rel["a"].get("RelatingMaterial"))
    for guid, rec in types.items():
        a = rec["a"]
        fields = {k: side.text(v) for k, v in a.items()
                  if k not in ("GlobalId", "OwnerHistory", "HasPropertySets", "RepresentationMaps")}
        fields.update(psets[guid])
        fields["shape"] = side.digest(a.get("RepresentationMaps"))
        materials = made_of.get(guid, [])
        fields["material"] = "; ".join(sorted(side.text(m) for m in materials))
        out[guid] = (a.get("Name") or rec["t"], fields)
    # Not rooted: known by name. Several with one name are one entry with several values (_named).
    for cls, key in (("IfcMaterial", "Name"), ("IfcMaterialLayerSet", "LayerSetName"), ("IfcSurfaceStyle", "Name"),
                     ("IfcPresentationLayerAssignment", "Name"), ("IfcPresentationLayerWithStyle", "Name")):
        for e in side.found.get(cls, []):
            name = e["a"].get(key)
            if not name:
                continue
            value = "" if cls.startswith("IfcPresentationLayer") else side.digest(e)
            entry = out.setdefault(f"{cls}/{name}", (str(name), {"values": set()}))
            entry[1]["values"].add(value)
    return out


_MODEL = {"levels": _levels, "project": _project, "types": _types}


# ---------------------------------------------------------------- the difference

def _model_items(a: dict, b: dict) -> list[dict]:
    items = []

    def item(kind, key, name, field="", before="", after=""):
        out = {"kind": kind, "name": name}
        guid = key.split("/", 1)[0]
        if not guid.startswith("Ifc"):
            out["guid"] = guid
        if field:
            out.update(field=field, old=before, new=after)
        items.append(out)

    for key in sorted(set(a) | set(b)):
        if key not in b or key not in a:
            item("added" if key in b else "removed", key, (b if key in b else a)[key][0])
            continue
        (_, before), (name, after) = a[key], b[key]
        if "values" in before:  # by name: another value beside the old ones is an addition, not a change
            if not before["values"] <= after["values"] and not after["values"] < before["values"]:
                item("modified", key, name)
            elif before["values"] < after["values"]:
                item("added", key, name)
            continue
        changed = [f for f in sorted(set(before) | set(after)) if before.get(f, "") != after.get(f, "")]
        if "elevation" in changed and "height" in changed:
            changed.remove("height")  # one change, said once
        for f in changed:
            hidden = f in ("shape", "units")  # a hash says nothing to a person
            item("modified", key, name, f, *("" if hidden else str(side.get(f, "")) for side in (before, after)))
    return items


def _table(key: str, settings: dict) -> dict:
    """A settings table as it works: an empty one means the built-ins, so the first own entry of a table that
    held none is not twenty additions, and a customized built-in is a change."""
    from . import graphics, tags

    if key == "tag_styles":
        return tags.styles(settings)
    if key in graphics.TABLES:
        return graphics.effective(key, settings)
    value = settings.get(key)
    return value if isinstance(value, dict) else {}


def settings_items(area: str, old: dict, new: dict) -> list[dict]:
    """The changes of an area's project settings. Both sides have the defaults filled in (S.from_bytes)."""
    items = []
    for key in SETTINGS[area]:
        if old.get(key) == new.get(key):
            continue
        if key not in TABLES:
            items.append({"kind": "modified", "name": key, "setting": key})
            continue
        a, b = _table(key, old), _table(key, new)
        for name in sorted(set(a) | set(b), key=str):
            if a.get(name) != b.get(name):
                kind = "added" if name not in a else "removed" if name not in b else "modified"
                items.append({"kind": kind, "name": str(name), "setting": key})
    return items


def summary(found: dict[str, list[dict]]) -> dict:
    """{"areas": [{id, added, modified, removed, items}]}: changes and deletions first, at most MAX_ITEMS."""
    out = []
    for area in AREAS:
        items = found.get(area) or []
        if not items:
            continue
        counts = {k: sum(i["kind"] == k for i in items) for k in ("added", "modified", "removed")}
        out.append({"id": area, **counts, "items": sorted(items, key=lambda i: i["kind"] == "added")[:MAX_ITEMS]})
    return {"areas": out}


@functools.cache
def _classes() -> frozenset[bytes]:
    import ifcopenshell

    return frozenset(d.name().encode() for v in ("IFC2X3", "IFC4", "IFC4X3_ADD2")
                     for d in ifcopenshell.schema_by_name(v).declarations())


def _plain(old: dict[str, bytes], new: dict[str, bytes]) -> tuple[dict[str, bytes], dict[str, bytes]]:
    """Both sides with every changed record written the engine's way. NicGit compares versions that any program
    can have pushed: spaces, escapes or another case in a class name must not hide a level."""
    out = dict(old), dict(new)
    for key in {k for k, v in old.items() if new.get(k) != v} | {k for k in new if k not in old}:
        for side in out:
            if key in side:
                side[key] = data = R.canon(json.loads(side[key]))
                if odd := set(_CLASS.findall(data)) - _classes():
                    raise ValueError(f"{key} has an unknown class: {min(odd).decode(errors='replace')[:60]}")
    return out


def model_data(records: dict[str, bytes], areas=tuple(_MODEL)) -> dict[str, dict]:
    """{area: {key: (name, fields)}} of one version. Its records must be written the engine's way (`_plain`)."""
    side = _Side(records)
    return {area: _MODEL[area](side) for area in areas}


def difference(old: dict[str, dict], old_settings: dict, new: dict[str, dict], new_settings: dict) -> dict:
    """What changed in each area between two `model_data` and settings; an area that `new` does not hold is not
    compared."""
    return summary({area: (_model_items(old[area], new[area]) if area in new else [])
                    + settings_items(area, old_settings, new_settings) for area in AREAS})


def compare(old_records: dict[str, bytes], old_settings: bytes | dict | None,
            new_records: dict[str, bytes], new_settings: bytes | dict | None) -> dict:
    """What changed in each protected area between two versions."""
    settings = [s if isinstance(s, dict) else S.from_bytes(s) for s in (old_settings, new_settings)]
    if old_records == new_records:
        return difference({}, settings[0], {}, settings[1])
    old, new = map(model_data, _plain(old_records, new_records))
    return difference(old, settings[0], new, settings[1])


def compare_revs(project, rev_a: str | None, rev_b: str = "HEAD") -> dict:
    """`compare` for two versions of a project; `rev_a` None: everything is new."""
    first = ({}, None) if rev_a is None else (project._records(rev_a), project.settings_at(rev_a))
    return compare(*first, project._records(rev_b), project.settings_at(rev_b))


LIVE = ("levels", "project")  # the areas that `open_records` holds


class _Open(R.Decomposer):
    """Single entities of the open model as records, with everything that is not rooted written in place."""

    def __init__(self, f):
        super().__init__(f)
        self.values: dict[int, dict] = {}

    def ref(self, e, owner_id, attr):
        if e.is_a("IfcRoot"):
            return {"@o": e.GlobalId}
        if e.id() not in self.values:
            self.values[e.id()] = self.entity_value(e)
        return self.values[e.id()]

    def add(self, e) -> None:
        a = {}
        for name, i, t in self.schema.attrs(e.is_a()):
            if name not in ("Representation", "OwnerHistory") and (v := self.value(e[i], t, e.id(), name)) is not None:
                a[name] = v
        self.records[f"o/{e.GlobalId}"] = R.canon({"t": e.is_a(), "a": a})


def open_records(f) -> dict[str, bytes]:
    """The records of the LIVE areas from an open model. This is quick enough to run after each edit: the records
    of the whole model take seconds to minutes."""
    out = _Open(f)
    places = [e for cls in (_PROJECT, _SITE, _BUILDING, _STOREY) for e in f.by_type(cls)]
    for e in [*places, *f.by_type("IfcGrid"), *f.by_type("IfcRelAssignsToActor"), *f.by_type("IfcActor")]:
        out.add(e)
    for e in places:
        for rel in getattr(e, "IsDecomposedBy", ()) or ():
            if rel.is_a("IfcRelAggregates"):
                out.add(rel)
        for rel in getattr(e, "IsDefinedBy", ()) or ():
            if rel.is_a("IfcRelDefinesByProperties"):
                out.add(rel)
                if rel.RelatingPropertyDefinition.is_a("IfcPropertySet"):
                    out.add(rel.RelatingPropertyDefinition)
    for i, e in enumerate(f.by_type("IfcMapConversion") if f.schema != "IFC2X3" else ()):
        out.records[f"l/{i}"] = R.canon({"e": out.entity_value(e), "n": 1})
    return out.records


def needs_approval(result: dict, rule: dict[str, str]) -> list[dict]:
    """The areas of `result` that this rule ({area: mode}) protects, without the additions it allows."""
    out = []
    for area in result["areas"]:
        mode = rule.get(area["id"])
        if mode == "all" or (mode is not None and area["modified"] + area["removed"]):
            if mode == "changes":
                area = {**area, "added": 0, "items": [i for i in area["items"] if i["kind"] != "added"]}
            out.append({**area, "label": LABELS[area["id"]]})
    return out
