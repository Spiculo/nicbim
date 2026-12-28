# SPDX-License-Identifier: GPL-3.0-or-later
"""Modeling commands for the desktop app (M3): new project, levels, layered walls and their joins.

Same protocol as app_bridge (strings in, JSON out, never raise). Lengths cross the boundary in
metres; the model keeps its own unit (new projects: millimetres, D51). Every command is one
undoable transaction through app_bridge._run and reports which shapes changed so the app can
re-mesh only those. Wall geometry and joins reuse ifcopenshell.api.geometry (Bonsai's wall logic).
"""
from __future__ import annotations

import json
import math
import uuid

import ifcopenshell
import ifcopenshell.api.aggregate
import ifcopenshell.api.context
import ifcopenshell.api.feature
import ifcopenshell.api.geometry
import ifcopenshell.api.grid
import ifcopenshell.api.material
import ifcopenshell.api.project
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.api.type
import ifcopenshell.api.unit
import ifcopenshell.util.element
import ifcopenshell.util.placement
import ifcopenshell.util.representation
import ifcopenshell.util.unit
import numpy as np

from . import app_bridge as B
from . import drawgen
from . import layers
from . import materials
from . import renovation

# Default wall types created the first time a model without layered wall types needs one.
DEFAULT_WALL_TYPES = [
    ("Generic 200", [("Generic", 0.2)]),
    ("Exterior 300", [("Brick", 0.1), ("Insulation", 0.08), ("Block", 0.12)]),
]
DEFAULT_SLAB_TYPES = [
    ("Floor 200", [("Concrete", 0.2)]),
    ("Floor 300", [("Screed", 0.05), ("Insulation", 0.05), ("Concrete", 0.2)]),
]
# Doors and windows: (name, width, height, sill) in metres. IFC types have no size attributes, so
# the defaults live in a custom pset on the type (D53); occurrences carry OverallWidth/Height.
# (name, width, height, sill, operation (doors) or partitioning (windows)); D97: Archicad's door and
# window variety (double, sliding, several panels)
DEFAULT_OPENING_TYPES = {
    "door": [("Door 900x2100", 0.9, 2.1, 0.0, "SINGLE_SWING_LEFT"), ("Door 800x2100", 0.8, 2.1, 0.0, "SINGLE_SWING_LEFT"),
             ("Double door 1600x2100", 1.6, 2.1, 0.0, "DOUBLE_DOOR_SINGLE_SWING"),
             ("Sliding door 1800x2100", 1.8, 2.1, 0.0, "SLIDING_TO_LEFT"),
             ("Double sliding door 2400x2100", 2.4, 2.1, 0.0, "DOUBLE_DOOR_SLIDING")],
    "window": [("Window 1200x1200", 1.2, 1.2, 0.9, "SINGLE_PANEL"), ("Window 600x600", 0.6, 0.6, 1.5, "SINGLE_PANEL"),
               ("Window 2400x1200, two panels", 2.4, 1.2, 0.9, "DOUBLE_PANEL_VERTICAL"),
               ("Window 3000x1500, three panels", 3.0, 1.5, 0.9, "TRIPLE_PANEL_VERTICAL"),
               ("Storefront 3600x2700", 3.6, 2.7, 0.0, "TRIPLE_PANEL_VERTICAL")],  # D209: a glazed shopfront grid
}
OPENING_PSET = "KIMBIM_OpeningDefaults"
OPENING_CLASSES = {"door": ("IfcDoor", "IfcDoorType"), "window": ("IfcWindow", "IfcWindowType")}
MIN_WALL_LENGTH = 0.001  # metres; shorter clicks create nothing


def _scale() -> float:
    """Metres per model length unit."""
    return ifcopenshell.util.unit.calculate_unit_scale(B._model)


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _by_guid(guid: str):
    try:
        return B._model.by_guid(guid) if guid else None
    except RuntimeError:
        return None


# D160: a pinned element refuses moves, deletes and dimension edits; the flag is a property set so
# other IFC tools keep it and the model stays schema-valid.
LOCK_PSET = "KIMBIM_Lock"


class LockedError(Exception):
    """An edit would move or delete a locked element (D160)."""


def is_locked(element) -> bool:
    """Whether an element is pinned (D160)."""
    data = ifcopenshell.util.element.get_pset(element, LOCK_PSET) or {}
    return bool(data.get("Locked"))


def locked(elements) -> list:
    """The locked elements in `elements` (D160)."""
    return [e for e in elements if is_locked(e)]


def set_locked(guids_json: str, locked=True) -> str:
    """Lock or unlock products; locked elements refuse moves, deletes and dimension edits (D160)."""
    if B._model is None:
        return _fail("no model open")
    elements = [e for e in B._elements(guids_json) if e.is_a("IfcProduct")]
    if not elements:
        return _fail("nothing to lock")
    value = bool(_truthy(locked)) if not isinstance(locked, bool) else locked

    def action():
        f = B._model
        for e in elements:
            data = ifcopenshell.util.element.get_pset(e, LOCK_PSET)
            pset = f.by_id(data["id"]) if data else ifcopenshell.api.pset.add_pset(f, product=e, name=LOCK_PSET)
            ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={"Locked": value})
        return len(elements), [e.GlobalId for e in elements], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)


# D162: plain groups. The group id lives in a pset so other IFC tools keep it; moving or deleting one
# member takes the others along (the group behaves as one unit) until it is ungrouped.
GROUP_PSET = "KIMBIM_Group"


def group_of(element) -> str:
    data = ifcopenshell.util.element.get_pset(element, GROUP_PSET) or {}
    return str(data.get("Group") or "")


def _with_groups(elements) -> list:
    """`elements` plus every member of the groups they belong to (D162)."""
    groups = {group_of(e) for e in elements} - {""}
    if not groups:
        return elements
    out = list(elements)
    seen = {e.id() for e in out}
    for e in B._model.by_type("IfcProduct"):
        if e.id() not in seen and group_of(e) in groups:
            out.append(e)
            seen.add(e.id())
    return out


def group_elements(guids_json: str, name: str = "") -> str:
    """Put two or more products in a new group; moving or deleting one takes the others along (D162)."""
    if B._model is None:
        return _fail("no model open")
    elements = [e for e in B._elements(guids_json) if e.is_a("IfcProduct")]
    if len(elements) < 2:
        return _fail("select at least two elements to group")
    group = uuid.uuid4().hex

    def action():
        f = B._model
        for e in elements:
            data = ifcopenshell.util.element.get_pset(e, GROUP_PSET)
            pset = f.by_id(data["id"]) if data else ifcopenshell.api.pset.add_pset(f, product=e, name=GROUP_PSET)
            ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={"Group": group, "Name": name or "Group"})
        return len(elements), [e.GlobalId for e in elements], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "group": group})


def ungroup_elements(guids_json: str) -> str:
    """Break the groups of the selected products; they become independent again (D162)."""
    if B._model is None:
        return _fail("no model open")
    elements = [e for e in B._elements(guids_json) if e.is_a("IfcProduct")]
    groups = {group_of(e) for e in elements} - {""}
    if not groups:
        return _fail("the selection is not in a group")
    members = [e for e in B._model.by_type("IfcProduct") if group_of(e) in groups]

    def action():
        f = B._model
        for e in members:
            data = ifcopenshell.util.element.get_pset(e, GROUP_PSET)
            if data:
                ifcopenshell.api.pset.edit_pset(f, pset=f.by_id(data["id"]),
                                                properties={"Group": None, "Name": None})
        return len(members), [e.GlobalId for e in members], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)


# ---------------------------------------------------------------- project and levels

def new_project(name: str = "", schema: str = "") -> str:
    """Start an empty project in millimetres with one level, not yet saved anywhere. `schema`: "IFC4" (the
    default) or "IFC4X3" (D241, docs/02: chosen per project)."""
    from . import schemas

    schema = (schema or "IFC4").strip().upper()
    if schema not in schemas.TARGETS:
        return _fail("the schema must be IFC4 or IFC4X3")
    try:
        f = ifcopenshell.api.project.create_file(version=schemas.TARGETS[schema])
        project = ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name=name or "Project")
        ifcopenshell.api.unit.assign_unit(f)  # millimetres, square/cubic metres, radians
        model = ifcopenshell.api.context.add_context(f, context_type="Model")
        ifcopenshell.api.context.add_context(f, context_type="Model", context_identifier="Body",
                                             target_view="MODEL_VIEW", parent=model)
        plan = ifcopenshell.api.context.add_context(f, context_type="Plan")
        ifcopenshell.api.context.add_context(f, context_type="Plan", context_identifier="Axis",
                                             target_view="GRAPH_VIEW", parent=plan)
        site = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSite", name="Site")
        building = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuilding", name="Building")
        ifcopenshell.api.aggregate.assign_object(f, products=[site], relating_object=project)
        ifcopenshell.api.aggregate.assign_object(f, products=[building], relating_object=site)
        for product in (site, building):
            ifcopenshell.api.geometry.edit_object_placement(f, product=product)
        B._model = f
        for material_name in materials.CATALOGUE:  # D96: Archicad's template comes with its materials
            materials.ensure(material_name, f)
        _make_storey("Level 1", 0.0)
        from . import drawings

        drawings.create_plan(B._model.by_type("IfcBuildingStorey")[0].GlobalId, undoable=False)  # every story has one
        drawings.create_template_elevations()  # D61: like Archicad's default template
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    B._reset_history("")
    from . import settings

    if materials.texture_files():  # D96: the catalogue's pictures are part of the new project
        settings.load({**settings.current(), "texture_files": materials.texture_files()})
    return B._dump({"ok": True, "project": project.Name})


def _elevation(storey) -> float:
    """A storey's elevation in metres, from its placement (what geometry uses), else its attribute."""
    if storey.ObjectPlacement is not None:
        return float(ifcopenshell.util.placement.get_local_placement(storey.ObjectPlacement)[2][3]) * _scale()
    return float(storey.Elevation or 0.0) * _scale()


def storeys() -> str:
    if B._model is None:
        return B._dump({"storeys": []})
    from .levels import _shown

    from .worksheets import is_worksheet

    out = [{"guid": s.GlobalId, "name": s.Name or "", "elevation": round(_elevation(s), 6), "model": _is_model(s),
            "worksheet": is_worksheet(s),  # D98
            "sketch": bool(ifcopenshell.util.element.get_psets(s).get("KIMBIM_Sketch", {}).get("IsSketch")),  # W16
            "show": _shown(s)} for s in B._model.by_type("IfcBuildingStorey")]
    return B._dump({"storeys": sorted(out, key=lambda s: s["elevation"])})


def _make_storey(name: str, elevation: float):
    f = B._model
    storey = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuildingStorey", name=name)
    building = f.by_type("IfcBuilding")[0]
    ifcopenshell.api.aggregate.assign_object(f, products=[storey], relating_object=building)
    matrix = np.eye(4)
    matrix[2][3] = elevation
    ifcopenshell.api.geometry.edit_object_placement(f, product=storey, matrix=matrix, is_si=True)
    storey.Elevation = elevation / _scale()
    return storey


def add_storey(name: str, elevation) -> str:
    if B._model is None:
        return _fail("no model open")
    if not B._model.by_type("IfcBuilding"):
        return _fail("the model has no building to add a level to")
    try:
        elevation = float(elevation)
    except (TypeError, ValueError):
        return _fail(f"not a number: {elevation}")
    made = {}

    def action():
        from . import drawings

        made["storey"] = _make_storey(name or "Level", elevation)
        drawings.create_plan(made["storey"].GlobalId, undoable=False)  # Archicad: every story has a floor plan
        return 1

    r = B._run(action)
    return B._dump({**r, "guid": made["storey"].GlobalId})


# ---------------------------------------------------------------- wall types

def _layer_set(element):
    material = ifcopenshell.util.element.get_material(element, should_skip_usage=True)
    return material if material is not None and material.is_a("IfcMaterialLayerSet") else None


def _thickness(layer_set) -> float:
    """Total thickness of a layer set in metres."""
    return sum(float(layer.LayerThickness or 0.0) for layer in layer_set.MaterialLayers) * _scale()


def _layered_types(ifc_class: str) -> list:
    return [t for t in B._model.by_type(ifc_class) if _layer_set(t) is not None]


def _layered_wall_types() -> list:
    return _layered_types("IfcWallType")


def _create_default_wall_types():
    _create_layered_types("IfcWallType", DEFAULT_WALL_TYPES)


def _create_layered_types(ifc_class: str, defaults):
    """Library defaults. Not a user action: created outside any transaction (never undone)."""
    f = B._model
    for type_name, layers in defaults:
        wall_type = ifcopenshell.api.root.create_entity(f, ifc_class=ifc_class, name=type_name)
        layer_set = ifcopenshell.api.material.add_material_set(f, name=type_name, set_type="IfcMaterialLayerSet")
        for material_name, thickness in layers:
            material = materials.ensure(material_name, f)  # D96: with its surface and cut fill
            layer =ifcopenshell.api.material.add_layer(f, layer_set=layer_set, material=material)
            ifcopenshell.api.material.edit_layer(f, layer=layer, attributes={"LayerThickness": thickness / _scale()})
        materials.sync_priorities(layer_set)  # D96: Archicad's junction rule
        ifcopenshell.api.material.assign_material(f, products=[wall_type], material=layer_set)


def wall_types(create_defaults: bool = True) -> str:
    """Wall types; `create_defaults=False` (D102: read tools) lists what exists and creates nothing."""
    if B._model is None:
        return B._dump({"types": []})
    if create_defaults and not _layered_wall_types():
        _create_default_wall_types()
    from . import configure

    return B._dump({"types": [{"guid": t.GlobalId, "name": t.Name or "", "thickness": round(_thickness(_layer_set(t)), 6),
                               "centres": configure.centres(_layer_set(t))}  # D97: the preview's offset
                              for t in _layered_wall_types()]})


# ---------------------------------------------------------------- walls

def _body_context():
    """The Model/Body/MODEL_VIEW context walls are drawn in; created when the file lacks it (some
    exports, e.g. Revit 2011, only have other views). Call inside the action: it's part of the step."""
    f = B._model
    context = ifcopenshell.util.representation.get_context(f, "Model", "Body", "MODEL_VIEW")
    if context is None:
        model = ifcopenshell.util.representation.get_context(f, "Model") or             ifcopenshell.api.context.add_context(f, context_type="Model")
        context = ifcopenshell.api.context.add_context(f, context_type="Model", context_identifier="Body",
                                                       target_view="MODEL_VIEW", parent=model)
    return context


def _axis_world(wall):
    """The wall's reference (axis) line in world metres: ((x1, y1), (x2, y2)), or None."""
    line = ifcopenshell.util.representation.get_reference_line(wall)
    if line is None or len(line) < 2:
        return None
    m = ifcopenshell.util.placement.get_local_placement(wall.ObjectPlacement)
    s = _scale()
    pts = [(m @ np.array([float(p[0]), float(p[1]), 0.0, 1.0]))[:2] * s for p in (line[0], line[-1])]
    return tuple(pts[0]), tuple(pts[1])


def _connected_walls(wall) -> list:
    out = []
    for rel in list(getattr(wall, "ConnectedTo", ()) or ()) + list(getattr(wall, "ConnectedFrom", ()) or ()):
        if rel.is_a("IfcRelConnectsPathElements"):
            other = rel.RelatedElement if rel.RelatingElement == wall else rel.RelatingElement
            if other.is_a("IfcWall") and other not in out:
                out.append(other)
    return out


def _is_at_end(point, other) -> bool:
    """True when `point` (metres) is at one of `other`'s axis ends (within its thickness): an L join."""
    axis = _axis_world(other)
    layer_set = _layer_set(other)
    tolerance = max(_thickness(layer_set) if layer_set else 0.0, 0.01)
    return axis is not None and min(math.dist(point, axis[0]), math.dist(point, axis[1])) <= tolerance


def _centre_on_axis(wall, thickness_m: float):
    """Draw by the wall's centre line (like Revit/ArchiCAD defaults): offset the layers by half."""
    usage = ifcopenshell.util.element.get_material(wall, should_skip_usage=False)
    if usage is not None and usage.is_a("IfcMaterialLayerSetUsage"):
        ifcopenshell.api.material.edit_layer_usage(
            B._model, usage=usage, attributes={"OffsetFromReferenceLine": -thickness_m / 2 / _scale()})


def create_wall(storey_guid: str, type_guid: str, x1, y1, x2, y2, height, join_start_guid: str = "",
                join_end_guid: str = "", reference: str = "") -> str:
    """A wall of a layered type from (x1, y1) to (x2, y2) on a level, joined to the given walls.
    `reference` (D97): where the clicked line is in the wall (configure.REFERENCES); "" = its centre."""
    if B._model is None:
        return _fail("no model open")
    try:
        p1, p2 = (float(x1), float(y1)), (float(x2), float(y2))
        height = float(height)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    storey, wall_type = _by_guid(storey_guid), _by_guid(type_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("unknown level")
    if wall_type is None or _layer_set(wall_type) is None:
        return _fail("unknown or non-layered wall type")
    length = math.dist(p1, p2)
    if length < MIN_WALL_LENGTH:
        return _fail("the wall has no length")
    if height <= 0:
        return _fail("the wall height must be positive")
    from . import configure

    if reference and reference not in configure.REFERENCES:
        return _fail(f"unknown reference line {reference}")
    from . import curved_walls

    # D97: a curved wall is joined in NicBim's own mitre (the regenerator's joins are straight)
    curved_joins = [(w, point) for guid, point in ((join_start_guid, p1), (join_end_guid, p2))
                    if guid and (w := _by_guid(guid)) is not None and w.is_a("IfcWall") and curved_walls.is_curved(w)]
    joins = [(guid, point) for guid, point in ((join_start_guid, p1), (join_end_guid, p2))
             if guid and not any(w.GlobalId == guid for w, _ in curved_joins)]
    for guid, _ in joins:
        other = _by_guid(guid)
        if other is None or not other.is_a("IfcWall"):
            return _fail(f"cannot join to {guid}: not a wall")
    made = {}

    def action():
        f = B._model
        wall = _new_wall(storey, wall_type, p1, p2, height, reference)
        neighbours = []
        for guid, point in joins:
            other = B._model.by_guid(guid)
            ifcopenshell.api.geometry.connect_wall(f, wall1=wall, wall2=other, is_atpath=not _is_at_end(point, other))
            neighbours.append(other)
        for w in [wall, *neighbours]:
            _regenerate(f, w, length=length, height=height)
        for curved, point in curved_joins:
            if curved_walls.join_to_curved(wall, curved, np.asarray(point, dtype=float)):
                _regenerate(f, wall, length=length, height=height)
                curved_walls.rebuild(curved)
                neighbours.append(curved)
        layers.assign_active(wall)
        renovation.stamp_new(wall)
        made["wall"] = wall
        return 1, [wall.GlobalId, *(n.GlobalId for n in neighbours)], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["wall"].GlobalId})


def _new_wall(storey, wall_type, p1, p2, height: float, reference: str = "", usage_from=None):
    """Inside an action: a straight wall of a layered type from p1 to p2 (metres) on a level, built by
    the regenerator; its layers sit by `reference` ("" = centred), or as `usage_from` gives them
    ((offset metres, direction sense, reference name): a wall continuing another's faces)."""
    f = B._model
    thickness = _thickness(_layer_set(wall_type))
    wall = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWall", name=wall_type.Name)
    ifcopenshell.api.type.assign_type(f, related_objects=[wall], relating_type=wall_type)
    from . import configure

    if usage_from is not None:
        configure.set_usage(wall, *usage_from)
    elif reference:
        configure.apply_reference(wall, reference)
    else:
        _centre_on_axis(wall, thickness)
    representation = ifcopenshell.api.geometry.create_2pt_wall(
        f, element=wall, context=_body_context(), p1=tuple(p1), p2=tuple(p2),
        elevation=_elevation(storey), height=height, thickness=thickness, is_si=True)
    ifcopenshell.api.geometry.assign_representation(f, product=wall, representation=representation)
    ifcopenshell.api.spatial.assign_container(f, products=[wall], relating_structure=storey)
    _regenerate(f, wall, length=math.dist(p1, p2), height=height)
    return wall


def delete_elements(guids_json: str) -> str:
    """Delete products; walls that were joined to deleted walls are regenerated."""
    if B._model is None:
        return _fail("no model open")
    elements = [e for e in B._elements(guids_json) if e.is_a("IfcProduct")]
    from . import viewdraft

    # D393: deleting only what was drawn on a section or elevation keeps the generated drawings
    flat = bool(elements) and all(e.is_a("IfcAnnotation") and viewdraft.in_view(e) for e in elements)
    try:
        r = B._run(lambda: _delete_cascade(elements), affects_drawings=not flat)
    except LockedError as ex:
        return _fail(str(ex))
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "removed": len(elements)})


def _delete_cascade(elements) -> tuple:
    """Inside an action: delete products (`elements` grows with what they take along) and
    regenerate what was joined to them. Returns (count, geometry changed, geometry removed)."""
    # Cascade: a wall takes its openings and the doors/windows in them; a door/window takes its
    # opening, and its host wall gets its hole closed (re-meshed).
    from . import stairs

    elements = _with_groups(elements)  # D162: deleting one member deletes the group
    openings, hosts = stairs.cascade(elements)  # D88: a stair's parts, railings and floor opening
    for e in list(elements):
        for rel in getattr(e, "HasOpenings", ()) or ():
            opening = rel.RelatedOpeningElement
            openings.append(opening)
            for fill in getattr(opening, "HasFillings", ()) or ():
                if fill.RelatedBuildingElement not in elements:
                    elements.append(fill.RelatedBuildingElement)
        for fill in getattr(e, "FillsVoids", ()) or ():
            opening = fill.RelatingOpeningElement
            if opening not in openings:
                openings.append(opening)
            for void in getattr(opening, "VoidsElements", ()) or ():
                hosts.append(void.RelatingBuildingElement)
    from . import sheets, viewdraft

    for e in [e for e in elements if drawgen.is_drawing(e)]:  # D393: a drawing takes what was drawn on it
        elements += [a for a in viewdraft.drawn_on(e.GlobalId) if a not in elements]
    pinned = locked([*elements, *openings])
    if pinned:
        raise LockedError(f"{len(pinned)} element(s) are locked")

    for e in elements:
        if drawgen.is_drawing(e):  # deleting a section/elevation marker also takes it off its sheets
            sheets.remove_drawing_placements(e.GlobalId)
    removed = [e.GlobalId for e in elements]
    neighbours = []
    for e in elements:
        for other in _connected_walls(e) if e.is_a("IfcWall") else ():
            if other.GlobalId not in removed and other not in neighbours:
                neighbours.append(other)
    hosts = [h for h in dict.fromkeys(hosts) if h.GlobalId not in removed and h not in neighbours]

    def action():
        f = B._model
        gone = set()

        def remove(e):
            if e.id() in gone:
                return
            gone.add(e.id())
            ifcopenshell.api.root.remove_product(f, product=e)

        fillings = [e for e in elements if getattr(e, "FillsVoids", None)]
        # Doors/windows first, then the openings, then walls and the rest: removing a wall can
        # take its openings with it, so nothing is removed twice.
        for e in fillings:
            remove(e)
        for opening in openings:
            if opening.id() not in gone:
                remove(opening)
        for e in elements:
            if e.id() in gone:
                continue
            for rel in list(getattr(e, "ConnectedTo", ()) or ()) + list(getattr(e, "ConnectedFrom", ()) or ()):
                if rel.is_a("IfcRelConnectsPathElements"):
                    f.remove(rel)  # the join goes with the wall
            remove(e)
        for w in neighbours:
            _regenerate(f, w)
        return len(elements), [w.GlobalId for w in [*neighbours, *hosts]], removed

    return action()


def _mesh_vertex_points(storey) -> list:
    """Unique plan vertices of the level's element meshes (D92: mesh-vertex snaps; off by default, so
    computed only when the app asks). Rounded to the millimetre so shared corners are snapped once."""
    import ifcopenshell.geom

    products = [e for rel in (getattr(storey, "ContainsElements", ()) or ())
                for e in rel.RelatedElements if e.is_a("IfcProduct") and getattr(e, "Representation", None)]
    if not products:
        return []
    out, seen = [], set()
    try:
        it = ifcopenshell.geom.iterator(B._mesh_settings(), B._model, 1, include=products)
        if not it.initialize():
            return []
        while True:
            shape = it.get()
            verts = shape.geometry.verts
            for i in range(0, len(verts) - 2, 3):
                key = (round(verts[i], 3), round(verts[i + 1], 3))
                if key in seen:
                    continue
                seen.add(key)
                out.append({"x": key[0], "y": key[1], "kind": "endpoint", "guid": shape.guid})
            if not it.next():
                break
    except Exception:
        return []
    return out


def _body_centre(wall) -> float:
    """How far the wall body's middle lies from its axis, to the axis' left (metres; D97 reference lines)."""
    usage = ifcopenshell.util.element.get_material(wall, should_skip_usage=False)
    if usage is None or not usage.is_a("IfcMaterialLayerSetUsage"):
        return 0.0
    s = _scale()
    total = sum(float(l.LayerThickness or 0.0) for l in usage.ForLayerSet.MaterialLayers) * s
    off = float(usage.OffsetFromReferenceLine or 0.0) * s
    return off + total / 2 if usage.DirectionSense != "NEGATIVE" else off - total / 2


def _arc_world(wall) -> dict:
    """A curved wall's arc in world metres for the app (D97): centre, radius, start angle and sweep
    (radians, counter-clockwise positive)."""
    from . import curved_walls

    (cx, cy), radius, a0, sweep = curved_walls.frame(*curved_walls.arc_of(wall))
    m = ifcopenshell.util.placement.get_local_placement(wall.ObjectPlacement)
    s = _scale()
    c = (m @ np.array([cx / s, cy / s, 0.0, 1.0]))[:2] * s
    turn = math.atan2(m[1][0], m[0][0])
    return {"cx": round(float(c[0]), 6), "cy": round(float(c[1]), 6), "r": round(radius, 6),
            "a0": round(a0 + turn, 9), "sweep": round(sweep, 9)}


def snap_data(storey_guid: str, mesh_vertices: str = "") -> str:
    """Wall axes on a level, in world metres, for snapping while drawing. With `mesh_vertices`
    (D92, truthful), the level's element mesh vertices are added to the snapping points."""
    storey = _by_guid(storey_guid) if B._model is not None else None
    if storey is None:
        return B._dump({"walls": []})
    from . import curved_walls

    walls, openings = [], []
    for rel in getattr(storey, "ContainsElements", ()) or ():
        for e in rel.RelatedElements:
            if not e.is_a("IfcWall"):
                continue
            axis = _axis_world(e)
            layer_set = _layer_set(e)
            if axis is None:
                continue
            walls.append({"guid": e.GlobalId, "x1": axis[0][0], "y1": axis[0][1], "x2": axis[1][0], "y2": axis[1][1],
                          "thickness": round(_thickness(layer_set), 6) if layer_set else 0.0,
                          "centre": round(_body_centre(e), 6),  # D97: the body beside its reference line
                          **({"arc": _arc_world(e)} if curved_walls.is_curved(e) else {})})
            for void in getattr(e, "HasOpenings", ()) or ():
                opening = void.RelatedOpeningElement
                fill = next((r.RelatedBuildingElement for r in getattr(opening, "HasFillings", ()) or ()), None)
                info = _opening_info(fill) if fill is not None else None
                if info is None:
                    continue
                _, _, along, width, height, sill = info
                openings.append({"guid": fill.GlobalId, "wall": e.GlobalId, "along": round(along, 6), "width": round(width, 6),
                                 "height": round(height, 6), "sill": round(sill, 6)})
    from . import drafting  # D84: the drafting shapes' ends, middles and centres

    points = drafting.snap_points(storey)
    # D179: door/window jambs and wall layer lines are snap targets too (dimensions use them).
    from . import materials

    for opening in openings:
        wall = _by_guid(opening["wall"])
        axis = _axis_world(wall) if wall is not None else None
        if axis is None:
            continue
        a, b = (np.array(p, dtype=float) for p in axis)
        length = float(np.linalg.norm(b - a))
        if length < 1e-9:
            continue
        u = (b - a) / length
        for along in (opening["along"] - opening["width"] / 2, opening["along"] + opening["width"] / 2):
            p = a + u * along
            points.append({"x": round(float(p[0]), 6), "y": round(float(p[1]), 6),
                           "kind": "endpoint", "guid": opening["guid"]})
    for entry in walls:
        wall = _by_guid(entry["guid"])
        axis = _axis_world(wall) if wall is not None else None
        bands = materials.layer_bands(wall) if wall is not None else None
        if axis is None or not bands:
            continue
        a, b = (np.array(p, dtype=float) for p in axis)
        u = (b - a) / float(np.linalg.norm(b - a))
        left = np.array([-u[1], u[0]])
        for bound in bands["bounds"]:
            for end in (a, b):
                p = end + left * float(bound)
                points.append({"x": round(float(p[0]), 6), "y": round(float(p[1]), 6),
                               "kind": "endpoint", "guid": entry["guid"]})
    if str(mesh_vertices).lower() not in ("", "0", "false", "none"):
        points = points + _mesh_vertex_points(storey)
    from . import guides  # D202: permanent guide lines snap like grid lines

    return B._dump({"walls": walls, "openings": openings, "grid": _grid_lines(storey) + guides.lines(),
                    "points": points, "circles": drafting.snap_circles(storey)})


# ---------------------------------------------------------------- slabs (Slice 5)

def slab_types(create_defaults: bool = True) -> str:
    if B._model is None:
        return B._dump({"types": []})
    if create_defaults and not _layered_types("IfcSlabType"):
        _create_layered_types("IfcSlabType", DEFAULT_SLAB_TYPES)
    return B._dump({"types": [{"guid": t.GlobalId, "name": t.Name or "", "thickness": round(_thickness(_layer_set(t)), 6)}
                              for t in _layered_types("IfcSlabType")]})


def _segments_cross(a, b, c, d) -> bool:
    """Proper intersection of segments ab and cd (shared end points don't count)."""
    def orient(p, q, r):
        v = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return 0 if abs(v) < 1e-12 else (1 if v > 0 else -1)
    o1, o2, o3, o4 = orient(a, b, c), orient(a, b, d), orient(c, d, a), orient(c, d, b)
    return o1 * o2 < 0 and o3 * o4 < 0


def _clean_polygon(points) -> list | None:
    """Closed outline as [(x, y)...] without repeats, or None if it isn't a simple polygon."""
    pts = []
    for p in points:
        q = (float(p[0]), float(p[1]))
        if not pts or math.dist(q, pts[-1]) > 1e-6:
            pts.append(q)
    if len(pts) > 1 and math.dist(pts[0], pts[-1]) <= 1e-6:
        pts.pop()
    if len(pts) < 3:
        return None
    n = len(pts)
    for i in range(n):
        for j in range(i + 1, n):
            if j == i + 1 or (i == 0 and j == n - 1):
                continue  # neighbouring edges share a point
            if _segments_cross(pts[i], pts[(i + 1) % n], pts[j], pts[(j + 1) % n]):
                return None
    area = sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n)) / 2
    return pts if abs(area) > 1e-9 else None


def create_slab(storey_guid: str, type_guid: str, points_json: str, offset=0.0) -> str:
    """A slab of a layered type with this outline (metres); its top is at the level + offset."""
    if B._model is None:
        return _fail("no model open")
    storey, slab_type = _by_guid(storey_guid), _by_guid(type_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("unknown level")
    if slab_type is None or not slab_type.is_a("IfcSlabType") or _layer_set(slab_type) is None:
        return _fail("unknown or non-layered slab type")
    try:
        outline = _clean_polygon(json.loads(points_json))
        offset = float(offset or 0.0)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if outline is None:
        return _fail("the outline needs at least 3 points and must not cross itself")
    made = {}

    def action():
        f = B._model
        thickness = _thickness(_layer_set(slab_type))
        slab = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSlab", name=slab_type.Name, predefined_type="FLOOR")
        ifcopenshell.api.type.assign_type(f, related_objects=[slab], relating_type=slab_type)
        representation = ifcopenshell.api.geometry.add_slab_representation(
            f, context=_body_context(), depth=thickness, polyline=outline)
        ifcopenshell.api.geometry.assign_representation(f, product=slab, representation=representation)
        matrix = np.eye(4)
        matrix[2][3] = _elevation(storey) + offset - thickness  # top of slab at the level
        ifcopenshell.api.geometry.edit_object_placement(f, product=slab, matrix=matrix, is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[slab], relating_structure=storey)
        layers.assign_active(slab)
        renovation.stamp_new(slab)
        data = ifcopenshell.util.element.get_pset(slab, "KIMBIM_Slab")
        pset = f.by_id(data["id"]) if data else ifcopenshell.api.pset.add_pset(f, product=slab, name="KIMBIM_Slab")
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={
            "Points": json.dumps([[round(x, 6), round(y, 6)] for x, y in outline], separators=(",", ":")),
            "Bulges": "[]"})
        made["slab"] = slab
        return 1, [slab.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["slab"].GlobalId})


CEILING_PSET = "KIMBIM_Ceiling"


def create_ceiling(storey_guid: str, points_json: str, thickness=0.2, offset=2.7,
                   name: str = "Ceiling") -> str:
    """An `IfcCovering` CEILING over an outline (metres), `thickness` deep with its underside at the
    level + `offset` (default 2.7 m). One undo step."""
    if B._model is None:
        return _fail("no model open")
    storey = _by_guid(storey_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("unknown level")
    try:
        outline = _clean_polygon(json.loads(points_json))
        thickness, offset = float(thickness), float(offset)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if outline is None:
        return _fail("the outline needs at least 3 points and must not cross itself")
    if not 0.01 <= thickness <= 1.0:
        return _fail("the ceiling thickness must be between 1 cm and 1 m")
    if not -10.0 <= offset <= 50.0:
        return _fail("the ceiling offset is out of range")
    made = {}

    def action():
        f = B._model
        ceiling = ifcopenshell.api.root.create_entity(f, ifc_class="IfcCovering", name=name)
        ceiling.PredefinedType = "CEILING"
        representation = ifcopenshell.api.geometry.add_slab_representation(
            f, context=_body_context(), depth=thickness, polyline=outline)
        ifcopenshell.api.geometry.assign_representation(f, product=ceiling, representation=representation)
        matrix = np.eye(4)
        matrix[2][3] = _elevation(storey) + offset
        ifcopenshell.api.geometry.edit_object_placement(f, product=ceiling, matrix=matrix, is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[ceiling], relating_structure=storey)
        pset = ifcopenshell.api.pset.add_pset(f, product=ceiling, name=CEILING_PSET)
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={
            "Thickness": thickness, "Offset": offset})
        layers.assign_active(ceiling)
        renovation.stamp_new(ceiling)
        made["ceiling"] = ceiling
        return 1, [ceiling.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["ceiling"].GlobalId})


def ceiling_from_selection(guids_json: str, thickness=0.2, offset=2.7) -> str:
    """A ceiling over a selected slab's outline, or over the closed loop of selected walls. The level
    comes from the slab/wall's container, else the first storey."""
    if B._model is None:
        return _fail("no model open")
    try:
        elements = B._elements(guids_json)
    except ValueError as ex:
        return _fail(str(ex))
    if not elements:
        return _fail("select a slab or a closed loop of walls")
    storey = None
    outline = None
    slab = next((e for e in elements if e.is_a("IfcSlab")), None)
    if slab is not None:
        from . import editing

        outline = editing._slab_outline_world(slab)
        storey = ifcopenshell.util.element.get_container(slab)
    else:
        walls = [e for e in elements if e.is_a("IfcWall")]
        if not walls:
            return _fail("select a slab or walls")
        r = slab_outline_from_walls(json.dumps([w.GlobalId for w in walls]))
        data = json.loads(r)
        if not data.get("ok"):
            return _fail(data.get("error") or "the walls do not form one closed loop")
        outline = data["points"]
        storey = ifcopenshell.util.element.get_container(walls[0])
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("the selection is not on a level")
    return create_ceiling(storey.GlobalId, json.dumps(outline), thickness, offset)


def set_slab_slope(guids_json: str, slope_x=0.0, slope_y=0.0) -> str:
    """Tilt slabs: `slope_x`/`slope_y` are rise over run along the slab's local +X/+Y (0 = flat).

    The slab's base placement is kept in its `KIMBIM_Slab` pset, so editing the slope again tilts
    from the horizontal slab rather than compounding; `0, 0` returns it to flat.
    """
    if B._model is None:
        return _fail("no model open")
    try:
        sx, sy = float(slope_x or 0.0), float(slope_y or 0.0)
        slabs = [e for e in B._elements(guids_json) if e.is_a("IfcSlab")]
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if not slabs:
        return _fail("select at least one slab")
    if abs(sx) > 5 or abs(sy) > 5:
        return _fail("a slope over 5:1 is not a slab")

    def rotation(sx: float, sy: float):
        rx, ry = math.atan(sy), -math.atan(sx)
        cx, sx_, cy, sy_ = math.cos(rx), math.sin(rx), math.cos(ry), math.sin(ry)
        mx = np.array([[1, 0, 0, 0], [0, cx, -sx_, 0], [0, sx_, cx, 0], [0, 0, 0, 1]], dtype=float)
        my = np.array([[cy, 0, sy_, 0], [0, 1, 0, 0], [-sy_, 0, cy, 0], [0, 0, 0, 1]], dtype=float)
        return mx @ my

    def action():
        changed = []
        for slab in slabs:
            ps = next((d for d in getattr(slab, "IsDefinedBy", ()) or ()
                       if d.is_a("IfcRelDefinesByProperties") and d.RelatingPropertyDefinition.is_a("IfcPropertySet")
                       and d.RelatingPropertyDefinition.Name == "KIMBIM_Slab"), None)
            pset = ps.RelatingPropertyDefinition if ps is not None else ifcopenshell.api.pset.add_pset(
                B._model, product=slab, name="KIMBIM_Slab")
            values = ifcopenshell.util.element.get_pset(slab, "KIMBIM_Slab") or {}
            base = values.get("BaseMatrix")
            if isinstance(base, str) and base.startswith("m:") and len(base[2:].split(",")) == 16:
                matrix = np.array([float(v) for v in base[2:].split(",")], dtype=float).reshape(4, 4)
            else:
                matrix = ifcopenshell.util.placement.get_local_placement(slab.ObjectPlacement)
                base = "m:" + ",".join(f"{float(v):.9g}" for v in matrix.flatten())
            ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties={
                "SlopeX": sx, "SlopeY": sy, "BaseMatrix": base})
            ifcopenshell.api.geometry.edit_object_placement(
                B._model, product=slab, matrix=matrix @ rotation(sx, sy), is_si=False)
            changed.append(slab.GlobalId)
        return len(changed), changed, []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "slabs": [{"guid": s.GlobalId, "slope_x": sx, "slope_y": sy} for s in slabs]})


def slab_slope(guid: str) -> str:
    """A slab's slope (rise over run), or zeros."""
    slab = _by_guid(guid)
    if slab is None or not slab.is_a("IfcSlab"):
        return _fail("unknown slab")
    values = ifcopenshell.util.element.get_pset(slab, "KIMBIM_Slab") or {}
    return B._dump({"ok": True, "guid": guid, "slope_x": float(values.get("SlopeX", 0.0) or 0.0),
                    "slope_y": float(values.get("SlopeY", 0.0) or 0.0)})


def add_slab_edge(slab_guid: str, width=0.02, depth=0.2) -> str:
    """A 0.02 x 0.2 m edge member around a slab (one IfcMember per edge, aggregated to the slab)."""
    slab = _by_guid(slab_guid)
    if slab is None or not slab.is_a("IfcSlab"):
        return _fail("unknown slab")
    try:
        width, depth = float(width), float(depth)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if not (0.001 <= width <= 1 and 0.001 <= depth <= 2):
        return _fail("the slab edge width or depth is out of range")
    rep = ifcopenshell.util.representation.get_representation(slab, "Model", "Body", "MODEL_VIEW")
    points = []
    for item in getattr(rep, "Items", ()) or ():
        profile = getattr(item, "SweptArea", None)
        curve = getattr(profile, "OuterCurve", None) if profile is not None else None
        points = getattr(curve, "Points", None)
        if points is not None and getattr(points, "CoordList", None):
            points = [(float(x), float(y)) for x, y in points.CoordList]
            break
    if len(points) < 4:
        return _fail("the slab has no outline to put an edge on")
    storey = ifcopenshell.util.element.get_container(slab)
    if storey is None:
        return _fail("the slab is not on a level")
    matrix = ifcopenshell.util.placement.get_local_placement(slab.ObjectPlacement)
    top = float(matrix[2][3]) + _thickness(_layer_set(slab)) if _layer_set(slab) else float(matrix[2][3])
    made = []

    def action():
        f = B._model
        for i in range(len(points)):
            (x1, y1), (x2, y2) = points[i], points[(i + 1) % len(points)]
            length = math.dist((x1, y1), (x2, y2))
            if length < 0.01:
                continue
            member = ifcopenshell.api.root.create_entity(f, ifc_class="IfcMember", name="Slab edge")
            representation = ifcopenshell.api.geometry.add_wall_representation(
                f, context=_body_context(), length=length, height=depth, thickness=width)
            ifcopenshell.api.geometry.assign_representation(f, product=member, representation=representation)
            dx, dy = (x2 - x1) / length, (y2 - y1) / length
            m = np.array([[dx, -dy, 0, x1], [dy, dx, 0, y1], [0, 0, 1, top - depth], [0, 0, 0, 1]],
                         dtype=float)
            ifcopenshell.api.geometry.edit_object_placement(f, product=member, matrix=m, is_si=True)
            ifcopenshell.api.spatial.assign_container(f, products=[member], relating_structure=storey)
            try:
                ifcopenshell.api.aggregate.assign_object(f, products=[member], relating_object=slab)
            except Exception:
                pass
            ps = ifcopenshell.api.pset.add_pset(f, product=member, name="KIMBIM_SlabEdge")
            ifcopenshell.api.pset.edit_pset(f, pset=ps, properties={
                "Slab": slab.GlobalId, "Width": width, "Depth": depth})
            layers.assign_active(member)
            renovation.stamp_new(member)
            made.append(member.GlobalId)
        return len(made), made, []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "edges": made})


CURTAIN_PSET = "KIMBIM_CurtainWall"
PANEL_KINDS = ("glass", "vent", "solid", "open")  # vent (D406): glass with a part that opens


def _curtain_bounds(length: float, spacing: float, spacings=None) -> list:
    """Cumulative bay bounds from 0 to length; custom bay widths win over the uniform spacing."""
    if spacings:
        bounds = [0.0]
        for width in spacings:
            bounds.append(bounds[-1] + float(width))
        if bounds[-1] < length - 0.01:
            bounds.append(length)
        else:
            bounds[-1] = length
        return bounds
    step = max(float(spacing), 0.3)
    bounds, t = [0.0], step
    while t < length - 0.01:
        bounds.append(t)
        t += step
    bounds.append(length)
    return bounds


def _curtain_spacings(value, length: float) -> tuple[list, str]:
    """(custom bay widths, error) from a JSON list of widths in metres."""
    if value in (None, "", "[]", []):
        return [], ""
    try:
        data = json.loads(value) if isinstance(value, str) else value
        if not isinstance(data, list):
            raise ValueError
        widths = [float(v) for v in data]
    except (TypeError, ValueError):
        return [], "the custom spacings are a list of bay widths"
    if len(widths) > 200:
        return [], "the curtain wall allows at most 200 custom bays"
    if any(width < 0.1 or width > 100.0 for width in widths):
        return [], "each custom bay must be between 0.1 and 100 m"
    if sum(widths) > length + 0.001:
        return [], "the custom bays are longer than the curtain wall"
    return widths, ""


def _curtain_profile(value) -> tuple[str, str]:
    profile = str(value or "rectangle").strip().lower()
    if profile not in ("rectangle", "circle"):
        return "", "the mullion profile is rectangle or circle"
    return profile, ""


def _curtain_members(f, wall, p1, p2, base, height, spacing, mullion_width=0.05,
                     mullion_depth=0.05, rail_depth=0.05, spacings=None,
                     mullion_profile="rectangle") -> list:
    """Inside an action: mullions every `spacing` and top/bottom rails as IfcMembers of the wall."""
    length = math.dist(p1, p2)
    dx, dy = (p2[0] - p1[0]) / length, (p2[1] - p1[1]) / length
    parts = []

    def member(name, along, z, length_, height_, thickness_, profile="rectangle"):
        m = ifcopenshell.api.root.create_entity(f, ifc_class="IfcMember", name=name)
        if profile == "circle":
            unit = _scale()  # a profile is in the project's unit; centred where the rectangle would be
            origin = f.createIfcAxis2Placement2D(
                f.createIfcCartesianPoint((length_ / 2.0 / unit, thickness_ / 2.0 / unit)), None)
            circle = f.createIfcCircleProfileDef("AREA", None, origin, min(length_, thickness_) / 2.0 / unit)
            rep = ifcopenshell.api.geometry.add_profile_representation(
                f, context=_body_context(), profile=circle, depth=height_)
        else:
            rep = ifcopenshell.api.geometry.add_wall_representation(
                f, context=_body_context(), length=length_, height=height_, thickness=thickness_)
        ifcopenshell.api.geometry.assign_representation(f, product=m, representation=rep)
        matrix = np.array([[dx, -dy, 0, p1[0] + dx * along],
                           [dy, dx, 0, p1[1] + dy * along],
                           [0, 0, 1, z], [0, 0, 0, 1]], dtype=float)
        ifcopenshell.api.geometry.edit_object_placement(f, product=m, matrix=matrix, is_si=True)
        ifcopenshell.api.aggregate.assign_object(f, products=[m], relating_object=wall)
        layers.assign_active(m)
        renovation.stamp_new(m)
        parts.append(m.GlobalId)

    for t in _curtain_bounds(length, spacing, spacings)[:-1]:
        member("Curtain wall mullion", t, base, mullion_width, height, mullion_depth,
               mullion_profile)
    member("Curtain wall mullion", max(length - mullion_width, 0.0), base, mullion_width, height, mullion_depth,
           mullion_profile)
    member("Curtain wall bottom rail", 0.0, base, length, rail_depth, rail_depth)
    member("Curtain wall top rail", 0.0, base + height - rail_depth, length, rail_depth, rail_depth)
    return parts


def _curtain_bays(p1, p2, spacing: float, spacings=None) -> list:
    """The panel bays along a curtain wall: (from, to) distances from p1, one per mullion interval."""
    bounds = _curtain_bounds(math.dist(p1, p2), spacing, spacings)
    return [(bounds[k], bounds[k + 1]) for k in range(len(bounds) - 1)]


def _parse_panels(value) -> dict:
    """The per-bay overrides: {"1": {"kind": "solid", "thickness": 0.1}, ...}."""
    try:
        data = json.loads(value) if isinstance(value, str) else value
    except (TypeError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    out = {}
    for key, item in data.items():
        try:
            index = int(key)
        except (TypeError, ValueError):
            continue
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind") or "glass").lower()
        if kind not in PANEL_KINDS:
            kind = "glass"
        entry = {"kind": kind}
        if item.get("thickness") is not None:
            try:
                entry["thickness"] = float(item["thickness"])
            except (TypeError, ValueError):
                pass
        out[str(index)] = entry
    return out


def _panel_value(panels: dict, index: int, default_thickness: float) -> tuple[str, float]:
    entry = panels.get(str(index)) or {}
    kind = entry.get("kind", "glass")
    thickness = float(entry.get("thickness", default_thickness))
    if kind == "solid" and "thickness" not in entry:
        thickness = max(default_thickness, 0.1)
    return kind, thickness


def _curtain_panel_reps(f, wall, p1, p2, base, height, spacing, default_thickness, panels,
                        spacings=None) -> list:
    """One body representation with a solid item per closed bay (glass or solid); open bays get none.

    The wall's placement is set to p1 once; each bay's solid is shifted along the local X axis by its
    start distance, so the panels stay together in one representation. (`create_2pt_wall` moves the
    product's placement on every call, so it cannot be used per bay.)
    """
    length = math.dist(p1, p2)
    dx, dy = (p2[0] - p1[0]) / length, (p2[1] - p1[1]) / length
    matrix = np.array([[dx, -dy, 0, p1[0]], [dy, dx, 0, p1[1]],
                       [0, 0, 1, base], [0, 0, 0, 1]], dtype=float)
    ifcopenshell.api.geometry.edit_object_placement(f, product=wall, matrix=matrix, is_si=True)
    scale = ifcopenshell.util.unit.calculate_unit_scale(f)
    items = []
    for index, (start, end) in enumerate(_curtain_bays(p1, p2, spacing, spacings)):
        kind, thickness = _panel_value(panels, index, default_thickness)
        if kind == "open" or end - start < 0.001:
            continue
        representation = ifcopenshell.api.geometry.add_wall_representation(
            f, context=_body_context(), length=end - start, height=height, thickness=thickness)
        for item in representation.Items:
            point = item.Position.Location
            point.Coordinates = (start / scale, point.Coordinates[1], point.Coordinates[2])
            items.append(item)
    context = _body_context()
    return [f.createIfcShapeRepresentation(context, "Body", "SweptSolid", items)]


def _replace_bodies(product, representations: list) -> None:
    """Swap every Body representation of a product for the given list (same product, same GlobalId)."""
    f = B._model
    definition = product.Representation
    if definition is not None:
        for representation in list(definition.Representations or ()):
            ifcopenshell.api.geometry.unassign_representation(f, product=product, representation=representation)
            ifcopenshell.api.geometry.remove_representation(f, representation=representation)
    if not representations:
        representations = [f.createIfcShapeRepresentation(_body_context(), "Body", "SweptSolid", [])]
    for representation in representations:
        ifcopenshell.api.geometry.assign_representation(f, product=product, representation=representation)


def _curtain_parts(wall) -> list:
    """The IfcMembers aggregated to a curtain wall (the mullions and rails it owns)."""
    return [obj for rel in (getattr(wall, "IsDecomposedBy", ()) or ())
            for obj in (rel.RelatedObjects or ()) if obj.is_a("IfcMember")]


def _curtain_body_length(wall) -> float:
    """The panel's length along its axis (metres), read from its swept profile."""
    rep = ifcopenshell.util.representation.get_representation(wall, "Model", "Body", "MODEL_VIEW")
    for item in (getattr(rep, "Items", ()) or ()):
        curve = getattr(getattr(item, "SweptArea", None), "OuterCurve", None)
        if curve is None:
            continue
        if curve.is_a("IfcIndexedPolyCurve") and curve.Points is not None:
            coordinates = curve.Points.CoordList or ()
        elif curve.is_a("IfcPolyline"):
            coordinates = [p.Coordinates for p in curve.Points or ()]
        else:
            continue
        xs = [float(c[0]) for c in coordinates]
        if xs:
            return (max(xs) - min(xs)) * _scale()
    return 0.0


def _curtain_frame(wall, values) -> tuple:
    """(p1, p2, base) in world metres, from the pset, else the wall's placement and body."""
    p1 = p2 = None
    axis = values.get("Axis")
    try:
        data = json.loads(axis) if isinstance(axis, str) else axis
        if isinstance(data, (list, tuple)) and len(data) == 4:
            p1 = (float(data[0]), float(data[1]))
            p2 = (float(data[2]), float(data[3]))
    except (TypeError, ValueError):
        p1 = p2 = None
    if p1 is None or math.dist(p1, p2) < MIN_WALL_LENGTH:
        matrix = ifcopenshell.util.placement.get_local_placement(wall.ObjectPlacement)
        s = _scale()
        p1 = (float(matrix[0][3]) * s, float(matrix[1][3]) * s)
        length = _curtain_body_length(wall)
        p2 = (p1[0] + float(matrix[0][0]) * length, p1[1] + float(matrix[1][0]) * length)
    try:
        base = float(values.get("Base"))
    except (TypeError, ValueError):
        base = float(ifcopenshell.util.placement.get_local_placement(wall.ObjectPlacement)[2][3]) * _scale()
    return p1, p2, base


def _curtain_ranges(height, spacing, panel_thickness) -> str:
    """The shared creation/update validation; "" when valid."""
    if height <= 0:
        return "the curtain wall needs a positive height"
    if spacing <= 0.1 or not 0.005 <= panel_thickness <= 0.5:
        return "the mullion spacing and panel thickness are out of range"
    return ""


def create_curtain_wall(storey_guid: str, x1, y1, x2, y2, height, spacing=1.5,
                        panel_thickness=0.04, spacings_json="[]", mullion_profile="rectangle") -> str:
    """An IfcCurtainWall from (x1, y1) to (x2, y2) with a glazed panel of `panel_thickness`; the
    mullion spacing and the axis/base used to rebuild it are kept in `KIMBIM_CurtainWall`."""
    if B._model is None:
        return _fail("no model open")
    try:
        p1, p2 = (float(x1), float(y1)), (float(x2), float(y2))
        height, spacing, panel_thickness = float(height), float(spacing), float(panel_thickness)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    storey = _by_guid(storey_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("unknown level")
    length = math.dist(p1, p2)
    if length < MIN_WALL_LENGTH:
        return _fail("the curtain wall needs a length")
    error = _curtain_ranges(height, spacing, panel_thickness)
    if error:
        return _fail(error)
    mullion_profile, profile_error = _curtain_profile(mullion_profile)
    if profile_error:
        return _fail(profile_error)
    spacings, spacing_error = _curtain_spacings(spacings_json, length)
    if spacing_error:
        return _fail(spacing_error)
    mullion_profile, profile_error = _curtain_profile(mullion_profile)
    if profile_error:
        return _fail(profile_error)
    made = {}

    def action():
        f = B._model
        cw_type = next((t for t in f.by_type("IfcCurtainWallType") if (t.Name or "") == "Curtain Wall"), None)
        if cw_type is None:
            cw_type = ifcopenshell.api.root.create_entity(f, ifc_class="IfcCurtainWallType",
                                                          name="Curtain Wall")
        wall = ifcopenshell.api.root.create_entity(f, ifc_class="IfcCurtainWall", name="Curtain Wall",
                                                   predefined_type="USERDEFINED")
        wall.ObjectType = "Curtain Wall"  # USERDEFINED requires it (IfcCurtainWall.CorrectPredefinedType)
        ifcopenshell.api.type.assign_type(f, related_objects=[wall], relating_type=cw_type)
        base = _elevation(storey)
        representation = ifcopenshell.api.geometry.create_2pt_wall(
            f, element=wall, context=_body_context(), p1=tuple(p1), p2=tuple(p2),
            elevation=base, height=height, thickness=panel_thickness, is_si=True)
        ifcopenshell.api.geometry.assign_representation(f, product=wall, representation=representation)
        ifcopenshell.api.spatial.assign_container(f, products=[wall], relating_structure=storey)
        ps = ifcopenshell.api.pset.add_pset(f, product=wall, name=CURTAIN_PSET)
        ifcopenshell.api.pset.edit_pset(f, pset=ps, properties={
            "Height": height, "MullionSpacing": spacing, "PanelThickness": panel_thickness,
            "Axis": json.dumps([p1[0], p1[1], p2[0], p2[1]]), "Base": base,
            "Spacings": json.dumps(spacings) if spacings else "",
            "MullionProfile": mullion_profile})
        parts = _curtain_members(f, wall, p1, p2, base, height, spacing, spacings=spacings,
                                 mullion_profile=mullion_profile)
        layers.assign_active(wall)
        renovation.stamp_new(wall)
        made["wall"] = wall
        made["parts"] = parts
        return 1 + len(parts), [wall.GlobalId, *parts], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["wall"].GlobalId, "parts": made.get("parts", []),
                    "spacings": spacings, "mullion_profile": mullion_profile})


def update_curtain_wall(guid: str, changes_json: str) -> str:
    """Change a curtain wall's height, mullion spacing and/or panel thickness and rebuild it.

    `changes_json` is {"height": m, "spacing": m, "panel_thickness": m}; omitted keys keep their
    value. The panel and every mullion/rail are rebuilt from the axis/base kept at creation. One
    undo step.
    """
    if B._model is None:
        return _fail("no model open")
    wall = _by_guid(guid)
    if wall is None or not wall.is_a("IfcCurtainWall"):
        return _fail("unknown curtain wall")
    try:
        changes = json.loads(changes_json)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if not isinstance(changes, dict):
        return _fail("changes must be an object")
    values = ifcopenshell.util.element.get_pset(wall, CURTAIN_PSET)
    if not values:
        return _fail("not a NicBim curtain wall")
    try:
        height = float(changes.get("height", values.get("Height")))
        spacing = float(changes.get("spacing", values.get("MullionSpacing")))
        panel_thickness = float(changes.get("panel_thickness", values.get("PanelThickness")))
        mullion_width = float(changes.get("mullion_width", values.get("MullionWidth", 0.05)))
        mullion_depth = float(changes.get("mullion_depth", values.get("MullionDepth", 0.05)))
        rail_depth = float(changes.get("rail_depth", values.get("RailDepth", 0.05)))
        panel_material = str(changes.get("panel_material", values.get("PanelMaterial") or "")).strip()
        mullion_profile = str(changes.get("mullion_profile",
                                          values.get("MullionProfile") or "rectangle")).strip().lower()
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    error = _curtain_ranges(height, spacing, panel_thickness)
    if error:
        return _fail(error)
    if not all(0.01 <= v <= 0.5 for v in (mullion_width, mullion_depth, rail_depth)):
        return _fail("the mullion and rail sizes must be between 1 and 50 cm")
    p1, p2, base = _curtain_frame(wall, values)
    length = math.dist(p1, p2)
    if length < MIN_WALL_LENGTH:
        return _fail("the curtain wall has no length")
    spacings, spacing_error = _curtain_spacings(values.get("Spacings"), length)
    if spacing_error:
        return _fail(spacing_error)
    if changes.get("spacings") is not None:
        spacings, spacing_error = _curtain_spacings(json.dumps(changes["spacings"]), length)
        if spacing_error:
            return _fail(spacing_error)
    panels = _parse_panels(values.get("Panels"))
    if changes.get("panels") is not None:
        if not isinstance(changes["panels"], dict):
            return _fail("panels must be an object keyed by bay index")
        bays = len(_curtain_bays(p1, p2, spacing, spacings))
        for key, entry in changes["panels"].items():
            try:
                index = int(key)
            except (TypeError, ValueError):
                return _fail(f"panel bay is not a whole number: {key}")
            if not 0 <= index < bays:
                return _fail(f"panel bay {index} is outside this wall (0-{bays - 1})")
            if not isinstance(entry, dict):
                return _fail("a panel override must be an object")
            kind = str(entry.get("kind") or (panels.get(str(index)) or {}).get("kind") or "glass").lower()
            if kind not in PANEL_KINDS:
                return _fail("a panel kind is glass, vent, solid or open")
            update = {"kind": kind}
            if entry.get("thickness") is not None:
                try:
                    thickness = float(entry["thickness"])
                except (TypeError, ValueError):
                    return _fail("the panel thickness must be a number")
                if not 0.005 <= thickness <= 0.5:
                    return _fail("the panel thickness must be between 5 mm and 50 cm")
                update["thickness"] = thickness
            elif str(index) in panels and "thickness" in panels[str(index)]:
                update["thickness"] = panels[str(index)]["thickness"]
            panels[str(index)] = update
    old_parts = _curtain_parts(wall)
    made = {}

    def action():
        f = B._model
        for member in old_parts:
            ifcopenshell.api.root.remove_product(f, product=member)
        if panels:
            _replace_bodies(wall, _curtain_panel_reps(
                f, wall, p1, p2, base, height, spacing, panel_thickness, panels, spacings))
        else:
            representation = ifcopenshell.api.geometry.create_2pt_wall(
                f, element=wall, context=_body_context(), p1=tuple(p1), p2=tuple(p2),
                elevation=base, height=height, thickness=panel_thickness, is_si=True)
            _replace_body(wall, representation)
        parts = _curtain_members(f, wall, p1, p2, base, height, spacing,
                                 mullion_width, mullion_depth, rail_depth, spacings,
                                 mullion_profile)
        if panel_material:  # D169: the panels' building material
            from . import materials

            material = materials.ensure(panel_material, f)
            ifcopenshell.api.material.unassign_material(f, products=[wall])
            ifcopenshell.api.material.assign_material(f, products=[wall], material=material)
        ps = next((rel.RelatingPropertyDefinition for rel in (getattr(wall, "IsDefinedBy", ()) or ())
                   if rel.is_a("IfcRelDefinesByProperties")
                   and rel.RelatingPropertyDefinition.is_a("IfcPropertySet")
                   and rel.RelatingPropertyDefinition.Name == CURTAIN_PSET), None)
        if ps is None:
            ps = ifcopenshell.api.pset.add_pset(f, product=wall, name=CURTAIN_PSET)
        ifcopenshell.api.pset.edit_pset(f, pset=ps, properties={
            "Height": height, "MullionSpacing": spacing, "PanelThickness": panel_thickness,
            "MullionWidth": mullion_width, "MullionDepth": mullion_depth, "RailDepth": rail_depth,
            "Panels": json.dumps(panels), "Axis": json.dumps([p1[0], p1[1], p2[0], p2[1]]),
            "Base": base, "PanelMaterial": panel_material,
            "Spacings": json.dumps(spacings) if spacings else "",
            "MullionProfile": mullion_profile})
        made["parts"] = parts
        return 1 + len(parts), [wall.GlobalId, *parts], [m.GlobalId for m in old_parts]

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": guid, "height": height, "spacing": spacing,
                    "panel_thickness": panel_thickness, "mullion_width": mullion_width,
                    "mullion_depth": mullion_depth, "rail_depth": rail_depth,
                    "spacings": spacings, "mullion_profile": mullion_profile,
                    "parts": len(made.get("parts", [])), "panels": len(panels)})


def curtain_wall_info(guid: str) -> str:
    wall = _by_guid(guid)
    if wall is None or not wall.is_a("IfcCurtainWall"):
        return _fail("unknown curtain wall")
    values = ifcopenshell.util.element.get_pset(wall, CURTAIN_PSET) or {}
    info = {"ok": True, "guid": guid, "height": values.get("Height"),
            "spacing": values.get("MullionSpacing"), "panel_thickness": values.get("PanelThickness"),
            "mullion_width": values.get("MullionWidth", 0.05),
            "mullion_depth": values.get("MullionDepth", 0.05), "rail_depth": values.get("RailDepth", 0.05),
            "mullion_profile": values.get("MullionProfile") or "rectangle",
            "panel_material": values.get("PanelMaterial") or "",
            "material_choices": [m.Name for m in B._model.by_type("IfcMaterial") if m.Name]}
    if values:
        p1, p2, base = _curtain_frame(wall, values)
        overrides = _parse_panels(values.get("Panels"))
        spacing = float(values.get("MullionSpacing") or 1.5)
        thickness = float(values.get("PanelThickness") or 0.04)
        spacings, _spacing_error = _curtain_spacings(values.get("Spacings"), math.dist(p1, p2))
        panels = []
        for index, (start, end) in enumerate(_curtain_bays(p1, p2, spacing, spacings)):
            kind, panel_thickness = _panel_value(overrides, index, thickness)
            panels.append({"index": index, "from": round(start, 6), "to": round(end, 6),
                           "kind": kind, "thickness": round(panel_thickness, 6),
                           "overridden": str(index) in overrides})
        info.update({"axis": [p1[0], p1[1], p2[0], p2[1]], "base": base,
                     "spacings": spacings, "panels": panels})
    return B._dump(info)


def set_curtain_panel(guid: str, index, changes_json: str) -> str:
    """Change one bay of a curtain wall: kind (glass, solid or open) and/or its panel thickness.
    One undo step; the rest of the wall keeps its settings."""
    if B._model is None:
        return _fail("no model open")
    wall = _by_guid(guid)
    if wall is None or not wall.is_a("IfcCurtainWall"):
        return _fail("unknown curtain wall")
    try:
        bay = int(index)
        changes = json.loads(changes_json) if isinstance(changes_json, str) else changes_json
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if not isinstance(changes, dict):
        return _fail("the panel change must be an object")
    change = {str(bay): changes}
    return update_curtain_wall(guid, json.dumps({"panels": change}))


def copy_curtain_panel(guid: str, from_index, targets_json: str) -> str:
    """Copy one bay's kind and thickness to other bays (D170). One undo step."""
    if B._model is None:
        return _fail("no model open")
    wall = _by_guid(guid)
    if wall is None or not wall.is_a("IfcCurtainWall"):
        return _fail("unknown curtain wall")
    values = ifcopenshell.util.element.get_pset(wall, CURTAIN_PSET)
    if not values:
        return _fail("not a NicBim curtain wall")
    try:
        source = int(from_index)
        data = json.loads(targets_json) if isinstance(targets_json, str) else targets_json
        targets = [int(i) for i in data]
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    panels = _parse_panels(values.get("Panels"))
    spacing = float(values.get("MullionSpacing") or 1.5)
    default_thickness = float(values.get("PanelThickness") or 0.04)
    p1, p2, _base = _curtain_frame(wall, values)
    spacings, _spacing_error = _curtain_spacings(values.get("Spacings"), math.dist(p1, p2))
    bays = len(_curtain_bays(p1, p2, spacing, spacings))
    if not 0 <= source < bays:
        return _fail("the source bay is outside this wall")
    kind, thickness = _panel_value(panels, source, default_thickness)
    for target in targets:
        if not 0 <= target < bays:
            return _fail(f"panel bay {target} is outside this wall")
        panels[str(target)] = {"kind": kind, "thickness": thickness}
    return update_curtain_wall(guid, json.dumps({"panels": panels}))


def swap_curtain_panels(guid: str, a, b) -> str:
    """Swap the kind and thickness of two bays (D170). One undo step."""
    if B._model is None:
        return _fail("no model open")
    wall = _by_guid(guid)
    if wall is None or not wall.is_a("IfcCurtainWall"):
        return _fail("unknown curtain wall")
    values = ifcopenshell.util.element.get_pset(wall, CURTAIN_PSET)
    if not values:
        return _fail("not a NicBim curtain wall")
    try:
        first, second = int(a), int(b)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    panels = _parse_panels(values.get("Panels"))
    spacing = float(values.get("MullionSpacing") or 1.5)
    default_thickness = float(values.get("PanelThickness") or 0.04)
    p1, p2, _base = _curtain_frame(wall, values)
    spacings, _spacing_error = _curtain_spacings(values.get("Spacings"), math.dist(p1, p2))
    bays = len(_curtain_bays(p1, p2, spacing, spacings))
    if not (0 <= first < bays and 0 <= second < bays):
        return _fail("a panel bay is outside this wall")
    kind_a, thick_a = _panel_value(panels, first, default_thickness)
    kind_b, thick_b = _panel_value(panels, second, default_thickness)
    panels[str(first)] = {"kind": kind_b, "thickness": thick_b}
    panels[str(second)] = {"kind": kind_a, "thickness": thick_a}
    return update_curtain_wall(guid, json.dumps({"panels": panels}))


def slab_outline_from_walls(walls_json: str) -> str:
    """Outline at the outer faces of walls that form one closed loop (metres)."""
    if B._model is None:
        return _fail("no model open")
    walls = [w for w in B._elements(walls_json) if w.is_a("IfcWall")]
    segments = []
    for w in walls:
        axis = _axis_world(w)
        layer_set = _layer_set(w)
        if axis is None:
            return _fail(f"wall {w.GlobalId} has no axis")
        segments.append((np.array(axis[0]), np.array(axis[1]), _thickness(layer_set) if layer_set else 0.0))
    if len(segments) < 3:
        return _fail("select at least 3 walls that form a closed loop")
    tolerance = max(max(s[2] for s in segments), 0.01)
    # Chain the axes end to end.
    remaining = list(range(1, len(segments)))
    a, b, t = segments[0]
    chain = [(a, b, t)]
    current = b
    while remaining:
        nxt = None
        for k in remaining:
            p, q, th = segments[k]
            if np.linalg.norm(p - current) <= tolerance:
                nxt = (k, p, q, th)
            elif np.linalg.norm(q - current) <= tolerance:
                nxt = (k, q, p, th)
            if nxt:
                break
        if nxt is None:
            return _fail("the selected walls don't form one closed loop")
        k, p, q, th = nxt
        remaining.remove(k)
        chain.append((p, q, th))
        current = q
    if np.linalg.norm(current - chain[0][0]) > tolerance:
        return _fail("the selected walls don't form one closed loop")
    n = len(chain)
    corners = [(chain[i][0] + chain[i - 1][1]) / 2 for i in range(n)]  # corner i: start of edge i
    area = sum(corners[i][0] * corners[(i + 1) % n][1] - corners[(i + 1) % n][0] * corners[i][1] for i in range(n)) / 2
    sign = 1.0 if area > 0 else -1.0  # counter-clockwise: outward normal of (dx, dy) is (dy, -dx)
    lines = []
    for i in range(n):
        p, q = corners[i], corners[(i + 1) % n]
        d = (q - p) / np.linalg.norm(q - p)
        normal = np.array([d[1], -d[0]]) * sign
        lines.append((p + normal * chain[i][2] / 2, d))
    points = []
    for i in range(n):
        (p1, d1), (p2, d2) = lines[i - 1], lines[i]
        det = d1[0] * (-d2[1]) - d1[1] * (-d2[0])
        if abs(det) < 1e-12:  # collinear walls: just the offset point
            points.append(p2)
            continue
        rhs = p2 - p1
        s1 = (rhs[0] * (-d2[1]) - rhs[1] * (-d2[0])) / det
        points.append(p1 + d1 * s1)
    return B._dump({"ok": True, "points": [[round(float(x), 6), round(float(y), 6)] for x, y in points]})


def wall_join_at(storey_guid: str, x, y) -> str:
    """{"ok": true, "guid": ...} the wall on a level that a new wall starting or ending at (x, y) metres joins
    (D102): one with an axis end within 1 cm of the point, else one whose axis passes within 1 cm of it
    (a T join); "" when none."""
    if B._model is None:
        return _fail("no model open")
    storey = _by_guid(storey_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("unknown level")
    try:
        p = (float(x), float(y))
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    middle = ""
    for wall in B._model.by_type("IfcWall"):
        container = ifcopenshell.util.element.get_container(wall)
        axis = _axis_world(wall)
        if not axis or container is None or container.GlobalId != storey.GlobalId:
            continue
        a, b = axis
        if min(math.dist(p, a), math.dist(p, b)) <= 0.01:
            return B._dump({"ok": True, "guid": wall.GlobalId})
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = dx * dx + dy * dy
        t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n if n else -1
        if not middle and 0 < t < 1 and math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy)) <= 0.01:
            middle = wall.GlobalId
    return B._dump({"ok": True, "guid": middle})


# ---------------------------------------------------------------- doors and windows (Slice 5)

def _opening_defaults(t) -> tuple[float, float, float]:
    psets = ifcopenshell.util.element.get_psets(t)
    d = psets.get(OPENING_PSET, {})
    s = _scale()
    return (float(d.get("Width", 0.9 / s)) * s, float(d.get("Height", 2.1 / s)) * s, float(d.get("SillHeight", 0.0)) * s)


def opening_types(kind: str, create_defaults: bool = True) -> str:
    if B._model is None or kind not in OPENING_CLASSES:
        return B._dump({"types": []})
    _, type_class = OPENING_CLASSES[kind]
    f = B._model
    if create_defaults and not f.by_type(type_class):
        import ifcopenshell.api.pset
        for name, width, height, sill, operation in DEFAULT_OPENING_TYPES[kind]:
            t = ifcopenshell.api.root.create_entity(f, ifc_class=type_class, name=name,
                                                    predefined_type="DOOR" if kind == "door" else "WINDOW")
            if kind == "door":
                t.OperationType = operation
            else:
                t.PartitioningType = operation
            pset = ifcopenshell.api.pset.add_pset(f, product=t, name=OPENING_PSET)
            ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={
                "Width": f.createIfcPositiveLengthMeasure(width / _scale()),
                "Height": f.createIfcPositiveLengthMeasure(height / _scale()),
                "SillHeight": f.createIfcLengthMeasure(sill / _scale())})
    out = []
    for t in f.by_type(type_class):
        w, h, sill = _opening_defaults(t)
        out.append({"guid": t.GlobalId, "name": t.Name or "", "width": round(w, 6), "height": round(h, 6), "sill": round(sill, 6)})
    return B._dump({"types": out})


def _wall_frame(wall):
    """placed(along, across, up) -> placement matrix (project units) in the wall's frame: `along`
    from the axis start, `across` to the left of the axis, `up` from the wall base (all metres)."""
    s = _scale()
    wm = ifcopenshell.util.placement.get_local_placement(wall.ObjectPlacement)
    from . import curved_walls

    if curved_walls.is_curved(wall):  # D97: along the arc, across it radially
        (cx, cy), radius, a0, sweep = curved_walls.frame(*curved_walls.arc_of(wall))
        turn = 1.0 if sweep > 0 else -1.0

        def placed_on_arc(along_m, across_m, up_m):
            angle = a0 + turn * along_m / radius
            tangent = np.array([-math.sin(angle), math.cos(angle)]) * turn
            left = np.array([-tangent[1], tangent[0]])
            local = (np.array([cx, cy]) + radius * np.array([math.cos(angle), math.sin(angle)]) + left * across_m) / s
            matrix = wm.copy()
            matrix[:3, 3] = wm[:3, 3] + wm[:3, :3] @ np.array([local[0], local[1], up_m / s])
            matrix[:3, 0] = wm[:3, :3] @ np.array([tangent[0], tangent[1], 0.0])
            matrix[:3, 1] = wm[:3, :3] @ np.array([left[0], left[1], 0.0])
            return matrix

        return placed_on_arc
    line = ifcopenshell.util.representation.get_reference_line(wall)
    start = np.array([float(line[0][0]), float(line[0][1])])
    direction = np.array([float(line[-1][0]), float(line[-1][1])]) - start
    direction = direction / np.linalg.norm(direction)

    def placed(along_m, across_m, up_m):
        local = start + direction * (along_m / s)
        matrix = wm.copy()
        point = np.array([local[0], local[1], 0.0]) + np.array([-direction[1], direction[0], 0.0]) * (across_m / s)
        point[2] = up_m / s
        matrix[:3, 3] = wm[:3, 3] + wm[:3, :3] @ point
        matrix[:3, 0] = wm[:3, :3] @ np.array([direction[0], direction[1], 0.0])
        matrix[:3, 1] = wm[:3, :3] @ np.array([-direction[1], direction[0], 0.0])
        return matrix

    return placed


def _filling_representation(kind, element_type, width, height):
    f, s = B._model, _scale()
    if kind == "door":
        representation = ifcopenshell.api.geometry.add_door_representation(
            f, context=_body_context(), overall_height=height / s, overall_width=width / s,
            operation_type=getattr(element_type, "OperationType", None) or "SINGLE_SWING_LEFT")
    else:
        partition = getattr(element_type, "PartitioningType", None) or "SINGLE_PANEL"
        panels = 3 if partition.startswith("TRIPLE") else 2 if partition.startswith("DOUBLE") else 1
        representation = ifcopenshell.api.geometry.add_window_representation(
            f, context=_body_context(), overall_height=height / s, overall_width=width / s,
            partition_type=partition, panel_properties=[{} for _ in range(panels)],  # one per panel
            lining_properties={"FirstMullionOffset": width / panels / s,  # equal panels
                               "SecondMullionOffset": 2 * width / 3 / s,
                               "FirstTransomOffset": height / panels / s, "SecondTransomOffset": 2 * height / 3 / s})
    materials.style_filling(kind, representation, element_type)  # D96: frame, glass, leaf in 3D
    return representation


def _patch_regenerator():
    """ifcopenshell's wall regenerator writes a junction's priority overrides (IfcRelConnectsPathElements
    Relating/RelatedPriorities) into namedtuples, which raises: D97 uses them, so fix that here."""
    import importlib

    R = importlib.import_module("ifcopenshell.api.geometry.regenerate_wall_representation")
    if not hasattr(R, "Regenerator"):  # the package exports the function under the module's name
        import sys

        R = sys.modules["ifcopenshell.api.geometry.regenerate_wall_representation"]

    if getattr(R.Regenerator, "_kimbim_patched", False):
        return
    original = R.Regenerator.combine_layers

    def combine_layers(self, layers, override_priorities):
        if override_priorities:
            layers = [R.PrioritisedLayer(int(p), l.thickness) for p, l in zip(override_priorities, layers)]                 + list(layers[len(override_priorities):])
        return original(self, layers, None)

    R.Regenerator.combine_layers = combine_layers
    R.Regenerator._kimbim_patched = True


def _regenerate(f, wall, **kwargs):
    """Rebuild a layered wall's body and axis (ifcopenshell's wall regenerator). Imported walls whose
    body is not on the Model/Body/MODEL_VIEW context (e.g. Revit IFC2X3 puts it on the Model context)
    keep their own geometry: moving them moves their placement only. A wall with no body yet gets one."""
    ours = ifcopenshell.util.representation.get_representation(wall, "Model", "Body", "MODEL_VIEW")
    bodies = [r for r in (wall.Representation.Representations if wall.Representation else ())
              if r.RepresentationIdentifier == "Body"]
    if ours is None and bodies:
        return None
    from . import configure, curved_walls

    if curved_walls.is_curved(wall):  # D97: its arc's body, rebuilt from its layers
        done = curved_walls.rebuild(wall)
        _refit_openings(wall)
        for j in curved_walls.arc_joins(wall):  # the straight walls mitred into it follow
            partner = curved_walls._partner(j)
            if not curved_walls.is_curved(partner):
                _regenerate(f, partner, length=_wall_length(partner), height=_wall_height(partner) or 3.0)
        return done
    if configure.is_double_slanted(wall):  # D97: its own swept section, rebuilt at the new length
        done = configure.rebuild_double_slant(wall, kwargs.get("length"))
        _refit_openings(wall)
        return done
    _body_context()  # the regenerator needs the Body/MODEL_VIEW context
    _patch_regenerator()
    body = ifcopenshell.api.geometry.regenerate_wall_representation(f, wall=wall, **kwargs)
    if curved_walls.arc_joins(wall):  # D97: mitred into curved walls; they follow this wall
        curved_walls.adjust_straight(wall)
        for j in curved_walls.arc_joins(wall):
            curved_walls.rebuild(curved_walls._partner(j))
            _refit_openings(curved_walls._partner(j))
    _refit_openings(wall)  # D97: doors and windows follow the body (reference line, flip, composite)
    return body


def _replace_body(product, representation):
    """Swap a product's body representation (keeps the product and its GlobalId)."""
    f = B._model
    old = ifcopenshell.util.representation.get_representation(product, "Model", "Body", "MODEL_VIEW")
    if old is not None:
        layers.carry_layers(old, representation)  # the element stays on its layer
        ifcopenshell.api.geometry.unassign_representation(f, product=product, representation=old)
        ifcopenshell.api.geometry.remove_representation(f, representation=old)
    ifcopenshell.api.geometry.assign_representation(f, product=product, representation=representation)


def _wall_height(wall) -> float:
    """Extrusion depth of the wall body in metres (0 if unknown); a swept section's own height (D97)."""
    from . import configure

    if configure.is_double_slanted(wall):
        return float(configure._pset(wall, configure.WALL_PSET).get("Height") or 0.0)
    representation = ifcopenshell.util.representation.get_representation(wall, "Model", "Body", "MODEL_VIEW")
    depths = [float(e.Depth) for e in B._model.traverse(representation) if e.is_a("IfcExtrudedAreaSolid")] if representation else []
    return max(depths, default=0.0) * _scale()


def _make_filling(kind: str, wall, opening_type, along, width, height, sill):
    """Inside an action: an opening through `wall` filled by a new door/window, centred `along` metres
    from the wall axis start and `sill` above its base. Returns the element."""
    f = B._model
    s = _scale()
    element_class = OPENING_CLASSES[kind][0]
    opening = ifcopenshell.api.root.create_entity(f, ifc_class="IfcOpeningElement", name=f"{kind} opening")
    ifcopenshell.api.feature.add_feature(f, feature=opening, element=wall)
    element = ifcopenshell.api.root.create_entity(f, ifc_class=element_class, name=opening_type.Name,
                                                  predefined_type="DOOR" if kind == "door" else "WINDOW")
    element.OverallWidth, element.OverallHeight = width / s, height / s
    ifcopenshell.api.type.assign_type(f, related_objects=[element], relating_type=opening_type)
    representation = _filling_representation(kind, opening_type, width, height)
    ifcopenshell.api.geometry.assign_representation(f, product=element, representation=representation)
    _place_opening(element, opening, wall, along, width, height, sill)  # D97: through the body as it lies
    ifcopenshell.api.feature.add_filling(f, opening=opening, element=element)
    container = ifcopenshell.util.element.get_container(wall)
    if container is not None:
        ifcopenshell.api.spatial.assign_container(f, products=[element], relating_structure=container)
    layers.assign_active(element)
    return element


def insert_opening(kind: str, wall_guid: str, type_guid: str, along, width, height, sill) -> str:
    """A door or window in a wall: an opening through the wall filled by the door/window, centred
    `along` metres from the wall axis start, with its bottom `sill` metres above the wall base."""
    if B._model is None:
        return _fail("no model open")
    if kind not in OPENING_CLASSES:
        return _fail(f"unknown kind {kind}")
    element_class, type_class = OPENING_CLASSES[kind]
    wall, opening_type = _by_guid(wall_guid), _by_guid(type_guid)
    if wall is None or not wall.is_a("IfcWall"):
        return _fail("not a wall")
    if opening_type is None or not opening_type.is_a(type_class):
        return _fail(f"not a {kind} type")
    try:
        along, width, height, sill = float(along), float(width), float(height), float(sill)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    axis = _axis_world(wall)
    layer_set = _layer_set(wall)
    if axis is None or layer_set is None:
        return _fail("the wall has no axis or layers")
    length = _wall_length(wall)
    if width <= 0 or height <= 0 or along - width / 2 < -1e-6 or along + width / 2 > length + 1e-6:
        return _fail("the opening doesn't fit in the wall")
    wall_height = _wall_height(wall)
    if wall_height and sill + height > wall_height + 1e-6:
        return _fail("the opening is taller than the wall")
    thickness = _thickness(layer_set)
    made = {}

    def action():
        made["element"] = _make_filling(kind, wall, opening_type, along, width, height, sill)
        return 1, [wall.GlobalId, made["element"].GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["element"].GlobalId})


def create_corner_window(wall_a_guid: str, wall_b_guid: str, type_guid: str, width, height,
                         sill=0.0) -> str:
    """D210: a corner window: two windows of `width` × `height` (sill above the wall base) meeting at
    the corner where two walls join, one on each wall. One undo step; returns both ids."""
    if B._model is None:
        return _fail("no model open")
    a, b = _by_guid(wall_a_guid), _by_guid(wall_b_guid)
    for e, what in ((a, "the first wall"), (b, "the second wall")):
        if e is None or not e.is_a("IfcWall"):
            return _fail(f"{what} is not a wall")
    if a.GlobalId == b.GlobalId:
        return _fail("pick two different walls")
    opening_type = _by_guid(type_guid)
    if opening_type is None or not opening_type.is_a("IfcWindowType"):
        return _fail("not a window type")
    try:
        width, height, sill = float(width), float(height), float(sill or 0.0)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if width <= 0 or height <= 0 or sill < 0:
        return _fail("the corner window needs a positive width and height")
    la, lb = _axis_world(a), _axis_world(b)
    if la is None or lb is None:
        return _fail("corner windows need straight walls")
    pairs = [(math.dist(pa, pb), i, j) for i, pa in enumerate(la) for j, pb in enumerate(lb)]
    distance, ia, ib = min(pairs)
    if distance > 0.05:
        return _fail("the two walls do not meet at a corner")
    length_a, length_b = math.dist(*la), math.dist(*lb)
    along_a = width / 2 if ia == 0 else length_a - width / 2
    along_b = width / 2 if ib == 0 else length_b - width / 2
    for wall, along in ((a, along_a), (b, along_b)):
        error = _opening_fit_error(wall, along, width, height, sill)
        if error:
            return _fail(error)
    made = {}

    def action():
        made["a"] = _make_filling("window", a, opening_type, along_a, width, height, sill)
        made["b"] = _make_filling("window", b, opening_type, along_b, width, height, sill)
        return 2, [a.GlobalId, b.GlobalId, made["a"].GlobalId, made["b"].GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["a"].GlobalId,
                    "guids": [made["a"].GlobalId, made["b"].GlobalId]})


def create_wall_opening(wall_guid: str, along, width, height, sill, name: str = "Wall opening") -> str:
    """A rectangular hole through a wall with no door or window filling it, centred `along` metres
    from the wall axis start, `sill` metres above the wall base. One undo step."""
    if B._model is None:
        return _fail("no model open")
    wall = _by_guid(wall_guid)
    if wall is None or not wall.is_a("IfcWall"):
        return _fail("not a wall")
    try:
        along, width, height, sill = float(along), float(width), float(height), float(sill)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    error = _opening_fit_error(wall, along, width, height, sill)
    if error:
        return _fail(error)
    made = {}

    def action():
        f = B._model
        opening = ifcopenshell.api.root.create_entity(f, ifc_class="IfcOpeningElement", name=name)
        ifcopenshell.api.feature.add_feature(f, feature=opening, element=wall)
        _place_bare_opening(opening, wall, along, width, height, sill)
        made["opening"] = opening
        return 1, [wall.GlobalId, opening.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["opening"].GlobalId})


# ---------------------------------------------------------------- columns and beams (Slice 6)

# (name, profile class, width, depth) in metres; circles use width as the diameter.
DEFAULT_COLUMN_TYPES = [("Column 300x300", "IfcRectangleProfileDef", 0.3, 0.3), ("Column D300", "IfcCircleProfileDef", 0.3, 0.3)]
DEFAULT_BEAM_TYPES = [("Beam 200x400", "IfcRectangleProfileDef", 0.2, 0.4)]


def _profile_set(element):
    material = ifcopenshell.util.element.get_material(element, should_skip_usage=True)
    return material if material is not None and material.is_a("IfcMaterialProfileSet") else None


def _profile(element):
    profile_set = _profile_set(element)
    profiles = list(profile_set.MaterialProfiles or ()) if profile_set else []
    return profiles[0].Profile if profiles else None


def _profile_size(profile) -> tuple[float, float]:
    s = _scale()
    if profile.is_a("IfcCircleProfileDef"):
        return 2 * float(profile.Radius) * s, 2 * float(profile.Radius) * s
    if profile.is_a("IfcRectangleProfileDef"):
        return float(profile.XDim) * s, float(profile.YDim) * s
    return 0.0, 0.0


def _scale_profile(f, profile, scale: float):
    """A copy of a profile with its size multiplied (the type's profile stays untouched)."""
    if abs(scale - 1.0) < 1e-9:
        return profile
    if profile.is_a("IfcCircleProfileDef"):
        return f.create_entity("IfcCircleProfileDef", ProfileType="AREA", ProfileName=profile.ProfileName,
                               Position=profile.Position, Radius=float(profile.Radius) * scale)
    if profile.is_a("IfcRectangleProfileDef"):
        return f.create_entity("IfcRectangleProfileDef", ProfileType="AREA", ProfileName=profile.ProfileName,
                               Position=profile.Position,
                               XDim=float(profile.XDim) * scale, YDim=float(profile.YDim) * scale)
    raise ValueError("only rectangular and round profiles can taper")


def _member_representation(f, profile, depth_m: float, start_scale: float, end_scale: float, cardinal: int):
    """The body of a column or beam: its profile extruded `depth_m` (tapered when the scales differ)."""
    if abs(start_scale - 1.0) < 1e-9 and abs(end_scale - 1.0) < 1e-9:
        return ifcopenshell.api.geometry.add_profile_representation(
            f, context=_body_context(), profile=profile, depth=depth_m, cardinal_point=cardinal)
    start = _scale_profile(f, profile, start_scale)
    end = _scale_profile(f, profile, end_scale)
    if abs(start_scale - end_scale) < 1e-9 or f.schema == "IFC2X3":
        if abs(start_scale - end_scale) > 1e-9:
            raise ValueError("tapered columns and beams need IFC4")
        return ifcopenshell.api.geometry.add_profile_representation(
            f, context=_body_context(), profile=start, depth=depth_m, cardinal_point=cardinal)
    point = f.createIfcCartesianPoint((0.0, 0.0, 0.0))
    if cardinal == 8:  # a beam's top centre at the placement: the profile sits below it
        y = 2 * float(start.Radius) if start.is_a("IfcCircleProfileDef") else float(start.YDim)
        point = f.createIfcCartesianPoint((0.0, -y / 2, 0.0))
    solid = f.createIfcExtrudedAreaSolidTapered(
        start, f.createIfcAxis2Placement3D(point, None, None), f.createIfcDirection((0.0, 0.0, 1.0)),
        depth_m / _scale(), end)
    return f.createIfcShapeRepresentation(_body_context(), "Body", "SweptSolid", [solid])


def _member_matrix(origin, axis, rotation: float = 0.0):
    """Placement with local Z along `axis`, local Y up (perpendicular to it) and the profile turned
    `rotation` radians about the axis."""
    z = np.asarray(axis, dtype=float)
    z = z / float(np.linalg.norm(z))
    up = np.array([0.0, 0.0, 1.0])
    y = up - z * float(up @ z)
    if float(np.linalg.norm(y)) < 1e-9:
        fallback = np.array([0.0, 1.0, 0.0])
        y = fallback - z * float(fallback @ z)
    y = y / float(np.linalg.norm(y))
    x = np.cross(y, z)
    if rotation:
        c, s = math.cos(rotation), math.sin(rotation)
        x, y = x * c + y * s, -x * s + y * c
    matrix = np.eye(4)
    matrix[:3, 0], matrix[:3, 1], matrix[:3, 2] = x, y, z
    matrix[:3, 3] = np.asarray(origin, dtype=float)
    return matrix


def _profile_types(ifc_class: str, defaults, create_defaults: bool = True) -> list:
    f = B._model
    if create_defaults and not [t for t in f.by_type(ifc_class) if _profile(t) is not None]:
        s = _scale()
        for name, profile_class, width, depth in defaults:
            t = ifcopenshell.api.root.create_entity(f, ifc_class=ifc_class, name=name)
            # Position is optional in IFC4, but some readers (web-ifc) need it: write the origin.
            origin = f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0)))
            if profile_class == "IfcCircleProfileDef":
                profile = f.create_entity(profile_class, ProfileType="AREA", ProfileName=name, Position=origin, Radius=width / 2 / s)
            else:
                profile = f.create_entity(profile_class, ProfileType="AREA", ProfileName=name, Position=origin,
                                          XDim=width / s, YDim=depth / s)
            profile_set = ifcopenshell.api.material.add_material_set(f, name=name, set_type="IfcMaterialProfileSet")
            material_name = "Concrete" if ifc_class == "IfcColumnType" else "Steel"
            material = materials.ensure(material_name, f)
            ifcopenshell.api.material.add_profile(f, profile_set=profile_set, material=material, profile=profile)
            ifcopenshell.api.material.assign_material(f, products=[t], material=profile_set)
    out = []
    for t in f.by_type(ifc_class):
        profile = _profile(t)
        if profile is None:
            continue
        width, depth = _profile_size(profile)
        out.append({"guid": t.GlobalId, "name": t.Name or "", "width": round(width, 6), "depth": round(depth, 6)})
    return out


def column_types(create_defaults: bool = True) -> str:
    return B._dump({"types": _profile_types("IfcColumnType", DEFAULT_COLUMN_TYPES, create_defaults) if B._model is not None else []})


def beam_types(create_defaults: bool = True) -> str:
    return B._dump({"types": _profile_types("IfcBeamType", DEFAULT_BEAM_TYPES, create_defaults) if B._model is not None else []})


def _profile_element(storey_guid, type_guid, type_class):
    storey, element_type = _by_guid(storey_guid), _by_guid(type_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return None, None, "unknown level"
    if element_type is None or not element_type.is_a(type_class) or _profile(element_type) is None:
        return None, None, "unknown type or type without a profile"
    return storey, element_type, ""


def create_column(storey_guid: str, type_guid: str, x, y, height, rotation=0.0,
                  lean_x=0.0, lean_y=0.0, top_scale=1.0, segments=1) -> str:
    """A column standing on the level at (x, y), `height` m tall, turned `rotation` radians. D205:
    the top can lean by (`lean_x`, `lean_y`) metres, taper to `top_scale` of the base size (IFC4),
    and the column can be built as `segments` stacked precast pieces."""
    if B._model is None:
        return _fail("no model open")
    storey, column_type, error = _profile_element(storey_guid, type_guid, "IfcColumnType")
    if error:
        return _fail(error)
    try:
        x, y, height, rotation = float(x), float(y), float(height), float(rotation or 0.0)
        lean_x, lean_y = float(lean_x or 0.0), float(lean_y or 0.0)
        top_scale = 1.0 if top_scale in (None, "") else float(top_scale)
        segments = 1 if segments in (None, "") else int(segments)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if height <= 0:
        return _fail("the column height must be positive")
    if not 0.05 <= top_scale <= 1.0:
        return _fail("the taper must be between 0.05 and 1")
    if not 1 <= segments <= 20:
        return _fail("the segments must be between 1 and 20")
    profile = _profile(column_type)
    if profile is None:
        return _fail("the column type has no profile")
    axis = np.array([lean_x, lean_y, height], dtype=float)
    total = float(np.linalg.norm(axis))
    base = np.array([x, y, _elevation(storey)], dtype=float)
    made = []

    def action():
        f = B._model
        for i in range(segments):
            t0, t1 = i / segments, (i + 1) / segments
            origin = base + axis * t0
            start_scale = 1.0 + (top_scale - 1.0) * t0
            end_scale = 1.0 + (top_scale - 1.0) * t1
            column = ifcopenshell.api.root.create_entity(f, ifc_class="IfcColumn", name=column_type.Name)
            ifcopenshell.api.type.assign_type(f, related_objects=[column], relating_type=column_type)
            representation = _member_representation(
                f, profile, total / segments, start_scale, end_scale, 5)
            ifcopenshell.api.geometry.assign_representation(f, product=column, representation=representation)
            matrix = _member_matrix(origin, axis, rotation)
            ifcopenshell.api.geometry.edit_object_placement(f, product=column, matrix=matrix, is_si=True)
            ifcopenshell.api.spatial.assign_container(f, products=[column], relating_structure=storey)
            layers.assign_active(column)
            renovation.stamp_new(column)
            made.append(column.GlobalId)
        return len(made), made, []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made[0], "guids": made})


MASSING_PSET = "KIMBIM_Massing"  # D201


def create_massing(storey_guid: str, x, y, width, depth, height, name: str = "Massing") -> str:
    """D201: a conceptual massing box on a level (IfcBuildingElementProxy), for massing studies and
    floor-area totals. Width and depth are the plan footprint and height the rise, in metres."""
    if B._model is None:
        return _fail("no model open")
    storey = _by_guid(storey_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("unknown level")
    try:
        x, y, width, depth, height = (float(v) for v in (x, y, width, depth, height))
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if width <= 0 or depth <= 0 or height <= 0:
        return _fail("the massing box needs a positive width, depth and height")
    name = (name or "Massing").strip() or "Massing"
    made = {}

    def action():
        f = B._model
        s = _scale()
        box = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuildingElementProxy", name=name)
        profile = f.createIfcRectangleProfileDef(
            "AREA", None, f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0)), None),
            width / s, depth / s)
        representation = ifcopenshell.api.geometry.add_profile_representation(
            f, context=_body_context(), profile=profile, depth=height)
        ifcopenshell.api.geometry.assign_representation(f, product=box, representation=representation)
        matrix = np.eye(4)
        matrix[0][3], matrix[1][3], matrix[2][3] = x, y, _elevation(storey)
        ifcopenshell.api.geometry.edit_object_placement(f, product=box, matrix=matrix, is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[box], relating_structure=storey)
        pset = ifcopenshell.api.pset.add_pset(f, product=box, name=MASSING_PSET)
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={
            "Role": "massing", "Width": width, "Depth": depth, "Height": height})
        layers.assign_active(box)
        renovation.stamp_new(box)
        made["box"] = box
        return 1, [box.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["box"].GlobalId})


def create_beam(storey_guid: str, type_guid: str, x1, y1, x2, y2, top, top2=None,
                top_scale=1.0, segments=1) -> str:
    """A beam from (x1, y1) to (x2, y2) whose top is at `top` (absolute metres). D205: the other
    end's top can be `top2` (a sloped beam), the section can taper to `top_scale` (IFC4), and the
    beam can be built as `segments` pieces."""
    if B._model is None:
        return _fail("no model open")
    storey, beam_type, error = _profile_element(storey_guid, type_guid, "IfcBeamType")
    if error:
        return _fail(error)
    try:
        x1, y1, x2, y2, top = float(x1), float(y1), float(x2), float(y2), float(top)
        top2 = top if top2 in (None, "") else float(top2)
        top_scale = 1.0 if top_scale in (None, "") else float(top_scale)
        segments = 1 if segments in (None, "") else int(segments)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if not 0.05 <= top_scale <= 1.0:
        return _fail("the taper must be between 0.05 and 1")
    if not 1 <= segments <= 20:
        return _fail("the segments must be between 1 and 20")
    profile = _profile(beam_type)
    if profile is None:
        return _fail("the beam type has no profile")
    axis = np.array([x2 - x1, y2 - y1, top2 - top], dtype=float)
    length = float(np.linalg.norm(axis))
    if length < MIN_WALL_LENGTH:
        return _fail("the beam has no length")
    start = np.array([x1, y1, top], dtype=float)
    made = []

    def action():
        f = B._model
        for i in range(segments):
            t0, t1 = i / segments, (i + 1) / segments
            origin = start + axis * t0
            start_scale = 1.0 + (top_scale - 1.0) * t0
            end_scale = 1.0 + (top_scale - 1.0) * t1
            beam = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBeam", name=beam_type.Name)
            ifcopenshell.api.type.assign_type(f, related_objects=[beam], relating_type=beam_type)
            representation = _member_representation(
                f, profile, length / segments, start_scale, end_scale, 8)
            ifcopenshell.api.geometry.assign_representation(f, product=beam, representation=representation)
            matrix = _member_matrix(origin, axis)
            ifcopenshell.api.geometry.edit_object_placement(f, product=beam, matrix=matrix, is_si=True)
            ifcopenshell.api.spatial.assign_container(f, products=[beam], relating_structure=storey)
            layers.assign_active(beam)
            renovation.stamp_new(beam)
            made.append(beam.GlobalId)
        return len(made), made, []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made[0], "guids": made})


# ---------------------------------------------------------------- grids (Slice 6)

def _level_grid(storey):
    for rel in getattr(storey, "ContainsElements", ()) or ():
        for e in rel.RelatedElements:
            if e.is_a("IfcGrid"):
                return e
    return None


def _grid_axes(grid) -> list:
    """All axes of a grid in creation order."""
    axes = list(grid.UAxes or ()) + list(grid.VAxes or ()) + list(getattr(grid, "WAxes", None) or ())
    return sorted(axes, key=lambda a: a.id())


def _next_tag(existing: set, letters: bool) -> str:
    n = 0
    while True:
        n += 1
        if letters:
            tag, k = "", n
            while k > 0:
                k, r = divmod(k - 1, 26)
                tag = chr(ord("A") + r) + tag
        else:
            tag = str(n)
        if tag not in existing:
            return tag


def _create_axis(storey, p1, p2, tag: str, letters: bool):
    """One grid axis from p1 to p2 (world metres) on the level's IfcGrid (made on first use); an
    empty tag takes the next free letter or number. Inside an action. Returns (grid, tag)."""
    f = B._model
    grid = _level_grid(storey)
    if grid is None:
        grid = ifcopenshell.api.root.create_entity(f, ifc_class="IfcGrid", name="Grid")
        matrix = np.eye(4)
        matrix[2][3] = _elevation(storey)
        ifcopenshell.api.geometry.edit_object_placement(f, product=grid, matrix=matrix, is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[grid], relating_structure=storey)
    existing = {a.AxisTag for a in _grid_axes(grid)}
    axis_tag = tag or _next_tag(existing, letters=letters)
    vertical = abs(p2[1] - p1[1]) >= abs(p2[0] - p1[0])
    axis = ifcopenshell.api.grid.create_grid_axis(f, grid=grid, axis_tag=axis_tag, uvw_axes="UAxes" if vertical else "VAxes")
    origin = ifcopenshell.util.placement.get_local_placement(grid.ObjectPlacement)[:3, 3] * _scale()
    ifcopenshell.api.grid.create_axis_curve(f, p1=np.array([p1[0] - origin[0], p1[1] - origin[1], 0.0]),
                                            p2=np.array([p2[0] - origin[0], p2[1] - origin[1], 0.0]), grid_axis=axis, is_si=True)
    return grid, axis_tag


def add_grid_system(storey_guid: str, x, y, angle, across_json: str, along_json: str, extension=1.5,
                    across_labels: str = "numbers", along_labels: str = "letters") -> str:
    """Archicad's Grid System (D98): a rectangular set of grid axes in one undo step. From the corner
    (x, y) metres, turned `angle` degrees: `across` = distances between successive lines that cross
    the x direction (drawn along y; labelled 1, 2, 3... by default), `along` = the same for the lines
    that run along x (A, B, C...). Lines reach `extension` metres past the outermost lines."""
    if B._model is None:
        return _fail("no model open")
    storey = _by_guid(storey_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("unknown level")
    try:
        x, y, angle, extension = float(x), float(y), math.radians(float(angle or 0.0)), float(extension)
        across = [float(v) for v in json.loads(across_json or "[]")]
        along = [float(v) for v in json.loads(along_json or "[]")]
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if any(v <= 0 for v in across + along):
        return _fail("grid spacings must be more than 0")
    if extension < 0:
        return _fail("the extension can't be negative")
    if across_labels not in ("numbers", "letters") or along_labels not in ("numbers", "letters"):
        return _fail("labels are numbers or letters")
    xs = [0.0] + list(np.cumsum(across)) if across else [0.0]
    ys = [0.0] + list(np.cumsum(along)) if along else [0.0]
    if len(xs) + len(ys) < 2:
        return _fail("a grid system needs at least one spacing")
    c, s = math.cos(angle), math.sin(angle)

    def world(u, v):
        return (x + u * c - v * s, y + u * s + v * c)

    lo_u, hi_u = xs[0] - extension, xs[-1] + extension
    lo_v, hi_v = ys[0] - extension, ys[-1] + extension
    if min(hi_u - lo_u, hi_v - lo_v) < MIN_WALL_LENGTH:
        return _fail("the grid lines have no length: give spacings both ways or an extension")
    made = {"tags": []}

    def action():
        for u in xs:  # lines crossing x: numbered
            grid, t = _create_axis(storey, world(u, lo_v), world(u, hi_v), "", letters=across_labels == "letters")
            made["grid"] = grid
            made["tags"].append(t)
        for v in ys:  # lines along x: lettered
            grid, t = _create_axis(storey, world(lo_u, v), world(hi_u, v), "", letters=along_labels == "letters")
            made["grid"] = grid
            made["tags"].append(t)
        return len(made["tags"]), [], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["grid"].GlobalId, "tags": made["tags"]})


def add_grid_axis(storey_guid: str, x1, y1, x2, y2, tag: str = "") -> str:
    """A grid line on a level (its IfcGrid is created on first use). Without a tag, axes closer to
    vertical get letters (A, B, ...) and the others numbers (1, 2, ...)."""
    if B._model is None:
        return _fail("no model open")
    storey = _by_guid(storey_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("unknown level")
    try:
        x1, y1, x2, y2 = float(x1), float(y1), float(x2), float(y2)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if math.hypot(x2 - x1, y2 - y1) < MIN_WALL_LENGTH:
        return _fail("the grid line has no length")
    vertical = abs(y2 - y1) >= abs(x2 - x1)
    made = {}

    def action():
        made["grid"], made["tag"] = _create_axis(storey, (x1, y1), (x2, y2), tag, letters=vertical)
        return 1, [], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["grid"].GlobalId, "tag": made["tag"]})


def _grid_lines(storey) -> list:
    grid = _level_grid(storey)
    if grid is None:
        return []
    m = ifcopenshell.util.placement.get_local_placement(grid.ObjectPlacement)
    s = _scale()
    out = []
    for axis in _grid_axes(grid):
        curve = axis.AxisCurve
        points = list(curve.Points) if curve is not None and curve.is_a("IfcPolyline") else []
        if len(points) < 2:
            continue
        ends = []
        for p in (points[0], points[-1]):
            c = list(p.Coordinates) + [0.0] * (3 - len(p.Coordinates))
            ends.append((m @ np.array([c[0], c[1], c[2], 1.0]))[:2] * s)
        out.append({"guid": grid.GlobalId, "tag": axis.AxisTag, "x1": round(float(ends[0][0]), 6), "y1": round(float(ends[0][1]), 6),
                    "x2": round(float(ends[1][0]), 6), "y2": round(float(ends[1][1]), 6)})
    return out


def grid_axes(storey_guid: str) -> str:
    """The level's grid axes: tag and world endpoints."""
    if B._model is None:
        return _fail("no model open")
    storey = _by_guid(storey_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("unknown level")
    return B._dump({"ok": True, "axes": _grid_lines(storey)})


# ---------------------------------------------------------------- editing geometry (Slice 6)

def _path_joins(wall) -> list:
    return [r for r in list(getattr(wall, "ConnectedTo", ()) or ()) + list(getattr(wall, "ConnectedFrom", ()) or ())
            if r.is_a("IfcRelConnectsPathElements")]


def _hosted(element) -> list:
    """Openings in an element and the doors/windows filling them (they move with it)."""
    out = []
    for rel in getattr(element, "HasOpenings", ()) or ():
        opening = rel.RelatedOpeningElement
        out.append(opening)
        out += [r.RelatedBuildingElement for r in getattr(opening, "HasFillings", ()) or ()]
    return out


def _placement_parent(element):
    placement = getattr(element, "ObjectPlacement", None)
    rel_to = getattr(placement, "PlacementRelTo", None) if placement is not None else None
    places = getattr(rel_to, "PlacesObject", None) if rel_to is not None else None
    return places[0] if places else None


def _transform(guids_json: str, transform_si, detach=False) -> str:
    """Apply a rigid world transform (4x4, metres) to the elements and what they host.

    Walls joined at an end to a moved wall are dragged along: their joined end slides along their
    own line to meet the moved wall (D54), so corners stay closed and the walls stay straight. With `detach`, those joins are dropped instead and
    the moved walls go alone."""
    if B._model is None:
        return _fail("no model open")
    elements = [e for e in B._elements(guids_json) if e.is_a("IfcProduct") and getattr(e, "ObjectPlacement", None)]
    elements = _with_groups(elements)  # D162: a group moves as one unit
    if not elements:
        return _fail("nothing to move")
    moved = set(elements)
    for e in list(elements):
        moved.update(_hosted(e))

    def has_moving_ancestor(e):
        parent = _placement_parent(e)
        while parent is not None:
            if parent in moved:
                return True
            parent = _placement_parent(parent)
        return False

    t = np.array(transform_si, dtype=float)
    roots = [e for e in elements if not has_moving_ancestor(e)]
    walls = [e for e in elements if e.is_a("IfcWall")]
    broken, neighbours = [], []
    dragged = {}  # neighbour -> [new start, new end] (metres), ends joined to moved walls follow
    for w in walls:
        for rel in _path_joins(w):
            other = rel.RelatedElement if rel.RelatingElement == w else rel.RelatingElement
            if other in moved:
                continue
            if other not in neighbours:
                neighbours.append(other)
            if detach:
                broken.append(rel)
                continue
            theirs = rel.RelatedConnectionType if rel.RelatingElement == w else rel.RelatingConnectionType
            axis = _axis_world(other)
            if theirs not in ("ATSTART", "ATEND") or axis is None:
                continue  # the moved wall ends on the other's path: the join just regenerates
            ends = dragged.setdefault(other, [np.array(axis[0], dtype=float), np.array(axis[1], dtype=float)])
            k = 0 if theirs == "ATSTART" else 1
            ends[k] = _follow_end(np.array(axis[k], dtype=float), np.array(axis[1 - k], dtype=float), w, t)
    for n, (p1, p2) in dragged.items():
        if float(np.linalg.norm(p2 - p1)) < MIN_WALL_LENGTH:
            return _fail(f"moving this would shrink wall {n.GlobalId} to nothing")

    pinned = locked([*moved, *dragged])
    if pinned:
        return _fail(f"{len(pinned)} element(s) are locked")

    def action():
        f = B._model
        s = _scale()
        t_units = t.copy()
        t_units[:3, 3] = t[:3, 3] / s
        for rel in dict.fromkeys(broken):
            f.remove(rel)  # detached: joins to walls that stay put no longer hold
        for e in roots:
            world = ifcopenshell.util.placement.get_local_placement(e.ObjectPlacement)
            ifcopenshell.api.geometry.edit_object_placement(
                f, product=e, matrix=t_units @ world, is_si=False, should_transform_children=True)
            if drawgen.is_drawing(e):
                drawgen.release(f, e)  # a moved template elevation stays where it was put (D61)
        for n, (p1, p2) in dragged.items():
            _reaxis(n, p1, p2)
        for w in [*walls, *neighbours]:
            if _axis_world(w) is not None and _layer_set(w) is not None:
                _regenerate(f, w)
        changed = [e.GlobalId for e in moved if not e.is_a("IfcOpeningElement")] + [n.GlobalId for n in neighbours]
        return len(roots), changed, []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)


def _follow_end(end, other_end, moved_wall, t):
    """Where a joined wall's end goes when the wall it joins moves by `t` (metres): it slides along
    its own line to meet the moved wall's new axis line, so it stays straight (D54). Only when the
    two are parallel does it follow the full movement."""
    axis = _axis_world(moved_wall)
    q1 = (t @ np.array([axis[0][0], axis[0][1], 0.0, 1.0]))[:2]
    q2 = (t @ np.array([axis[1][0], axis[1][1], 0.0, 1.0]))[:2]
    d_own, d_moved = end - other_end, q2 - q1

    def cross(a, b):
        return a[0] * b[1] - a[1] * b[0]

    denom = cross(d_own, d_moved)
    if abs(denom) < 1e-9 * max(np.linalg.norm(d_own) * np.linalg.norm(d_moved), 1e-12):
        return (t @ np.array([end[0], end[1], 0.0, 1.0]))[:2]
    return other_end + d_own * (cross(q1 - other_end, d_moved) / denom)


def _world(element):
    """An element's placement origin in world metres (x, y, z)."""
    m = ifcopenshell.util.placement.get_local_placement(element.ObjectPlacement)
    return tuple(float(v) for v in m[:3, 3] * _scale())


def _truthy(value) -> bool:
    return str(value).strip().lower() in ("1", "true", "yes")


def move_elements(guids_json: str, dx, dy, dz=0.0, detach=False) -> str:
    """Move elements (and the doors/windows they host) by (dx, dy, dz) metres; joined walls follow
    unless `detach`."""
    try:
        t = np.eye(4)
        t[:3, 3] = [float(dx), float(dy), float(dz or 0.0)]
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    return _transform(guids_json, t, _truthy(detach))


def rotate_elements(guids_json: str, cx, cy, angle, detach=False) -> str:
    """Rotate elements by `angle` radians around the vertical line through (cx, cy); joined walls
    follow unless `detach`."""
    try:
        cx, cy, angle = float(cx), float(cy), float(angle)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    c, s = math.cos(angle), math.sin(angle)
    rotation = np.array([[c, -s, 0, 0], [s, c, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]], dtype=float)
    to_origin, back = np.eye(4), np.eye(4)
    to_origin[:2, 3] = [-cx, -cy]
    back[:2, 3] = [cx, cy]
    return _transform(guids_json, back @ rotation @ to_origin, _truthy(detach))


def set_wall_axis(wall_guid: str, x1, y1, x2, y2) -> str:
    """Stretch/extend a wall to a new axis (metres). Joins at an end that moved are dropped; its
    doors and windows keep their place; the wall keeps its GlobalId."""
    if B._model is None:
        return _fail("no model open")
    wall = _by_guid(wall_guid)
    if wall is None or not wall.is_a("IfcWall") or _axis_world(wall) is None:
        return _fail("not a wall with an axis")
    from . import curved_walls

    try:
        p1, p2 = np.array([float(x1), float(y1)]), np.array([float(x2), float(y2)])
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if curved_walls.is_curved(wall):  # D97: its ends move round its circle
        return curved_walls.set_ends(wall, p1, p2)
    length = float(np.linalg.norm(p2 - p1))
    if length < MIN_WALL_LENGTH:
        return _fail("the wall has no length")
    a0, a1 = (np.array(p) for p in _axis_world(wall))
    start_moved, end_moved = np.linalg.norm(p1 - a0) > 1e-6, np.linalg.norm(p2 - a1) > 1e-6
    height = _wall_height(wall) or 3.0
    dropped, neighbours = [], []
    for rel in _path_joins(wall):
        mine = rel.RelatingConnectionType if rel.RelatingElement == wall else rel.RelatedConnectionType
        other = rel.RelatedElement if rel.RelatingElement == wall else rel.RelatingElement
        if (mine == "ATSTART" and start_moved) or (mine == "ATEND" and end_moved):
            dropped.append(rel)
        neighbours.append(other)

    def action():
        f = B._model
        for rel in dropped:
            f.remove(rel)
        _reaxis(wall, p1, p2)
        _regenerate(f, wall, length=length, height=height)
        for n in neighbours:
            _regenerate(f, n)
        return 1, [wall.GlobalId, *(n.GlobalId for n in neighbours), *(e.GlobalId for e in _hosted(wall) if not e.is_a("IfcOpeningElement"))], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)


def _reaxis(wall, p1, p2):
    """Give a wall a new axis from p1 to p2 (world metres) inside an action: placement at p1 along
    the axis (its doors/windows keep their place) and a new Plan/Axis line of the new length.
    The caller regenerates the body."""
    f = B._model
    s = _scale()
    p1, p2 = np.asarray(p1, dtype=float), np.asarray(p2, dtype=float)
    length = float(np.linalg.norm(p2 - p1))
    z = float(ifcopenshell.util.placement.get_local_placement(wall.ObjectPlacement)[2][3])
    d = (p2 - p1) / length
    matrix = np.array([[d[0], -d[1], 0, p1[0] / s], [d[1], d[0], 0, p1[1] / s], [0, 0, 1, z], [0, 0, 0, 1]], dtype=float)
    ifcopenshell.api.geometry.edit_object_placement(f, product=wall, matrix=matrix, is_si=False)
    # A new axis of the new length (in the wall's own frame): the wall's
    # geometry is rebuilt from it; without one it would be rebuilt from the old body.
    context = ifcopenshell.util.representation.get_context(f, "Plan", "Axis", "GRAPH_VIEW")
    if context is None:
        plan = ifcopenshell.util.representation.get_context(f, "Plan") or ifcopenshell.api.context.add_context(
            f, context_type="Plan")
        context = ifcopenshell.api.context.add_context(f, context_type="Plan", context_identifier="Axis",
                                                       target_view="GRAPH_VIEW", parent=plan)
    new_axis = ifcopenshell.api.geometry.add_axis_representation(f, context=context, axis=((0.0, 0.0), (length, 0.0)))  # metres
    old_axis = ifcopenshell.util.representation.get_representation(wall, "Plan", "Axis", "GRAPH_VIEW")
    if old_axis is not None:
        ifcopenshell.api.geometry.unassign_representation(f, product=wall, representation=old_axis)
        ifcopenshell.api.geometry.remove_representation(f, representation=old_axis)
    ifcopenshell.api.geometry.assign_representation(f, product=wall, representation=new_axis)


def set_wall_height(guids_json: str, height) -> str:
    """Change the height of walls (metres)."""
    if B._model is None:
        return _fail("no model open")
    try:
        height = float(height)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if height <= 0:
        return _fail("the wall height must be positive")
    walls = [w for w in B._elements(guids_json) if w.is_a("IfcWall")]
    if not walls:
        return _fail("no walls selected")

    def action():
        f = B._model
        for w in walls:
            body = ifcopenshell.util.representation.get_representation(w, "Model", "Body", "MODEL_VIEW")
            for solid in (f.traverse(body) if body is not None else ()):
                if solid.is_a("IfcExtrudedAreaSolid"):
                    solid.Depth = height / _scale()
            if _axis_world(w) is not None and _layer_set(w) is not None:
                _regenerate(f, w, height=height)
        return len(walls), [w.GlobalId for w in walls], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)


def _opening_info(element):
    """(opening, wall, along, width, height, sill) of a door/window in a wall (metres), or None."""
    fills = list(getattr(element, "FillsVoids", ()) or ()) if element is not None else []
    if not fills:
        return None
    opening = fills[0].RelatingOpeningElement
    voids = list(getattr(opening, "VoidsElements", ()) or ())
    wall = voids[0].RelatingBuildingElement if voids else None
    axis = _axis_world(wall) if wall is not None else None
    if axis is None:
        return None
    s = _scale()
    width = float(element.OverallWidth or 0.0) * s
    height = float(element.OverallHeight or 0.0) * s
    m = ifcopenshell.util.placement.get_local_placement(opening.ObjectPlacement)
    wm = ifcopenshell.util.placement.get_local_placement(wall.ObjectPlacement)
    corner = np.array([m[0][3], m[1][3]]) * s
    from . import curved_walls

    if curved_walls.is_curved(wall):  # D97: how far round the arc its middle is
        (cx, cy), radius, a0, sweep = curved_walls.frame(*curved_walls.arc_of(wall))
        middle = corner + np.array([m[0][0], m[1][0]]) * (width / 2)
        centre = (wm @ np.array([cx / s, cy / s, 0.0, 1.0]))[:2] * s
        turned = math.atan2(middle[1] - centre[1], middle[0] - centre[0]) - (a0 + math.atan2(wm[1][0], wm[0][0]))
        turned = (turned * (1 if sweep > 0 else -1)) % (2 * math.pi)
        along = radius * turned
    else:
        u = np.array(axis[1]) - np.array(axis[0])
        u = u / np.linalg.norm(u)
        along = float(np.dot(corner - np.array(axis[0]), u)) + width / 2
    sill = float(m[2][3] - wm[2][3]) * s
    return opening, wall, along, width, height, sill


def _wall_length(wall) -> float:
    """Along the wall's axis (metres): its line's length, or a curved wall's arc (D97)."""
    from . import curved_walls

    if curved_walls.is_curved(wall):
        return curved_walls.length(wall)
    axis = _axis_world(wall)
    return math.dist(axis[0], axis[1]) if axis else 0.0


def _opening_fit_error(wall, along, width, height, sill) -> str:
    axis = _axis_world(wall)
    if axis is None or _layer_set(wall) is None:
        return "the host wall has no axis or layers"
    length = _wall_length(wall)
    if width <= 0 or height <= 0 or along - width / 2 < -1e-6 or along + width / 2 > length + 1e-6:
        return "the opening doesn't fit in the wall"
    wall_height = _wall_height(wall)
    if wall_height and sill + height > wall_height + 1e-6:
        return "the opening is taller than the wall"
    return ""


def _set_wall_height(e, metres: float):
    """Inside an action: a wall `metres` high (its body's depth; swept and curved walls keep theirs)."""
    from . import configure

    f = B._model
    if configure.is_double_slanted(e) or configure._pset(e, configure.WALL_PSET).get("Arc"):
        # D97: swept and curved walls keep their height themselves (the depth is their length)
        configure._write_pset(e, configure.WALL_PSET, {"Height": float(metres)})
        _regenerate(f, e, height=metres)
        return
    body = ifcopenshell.util.representation.get_representation(e, "Model", "Body", "MODEL_VIEW")
    for solid in (f.traverse(body) if body is not None else ()):
        if solid.is_a("IfcExtrudedAreaSolid"):
            solid.Depth = metres / _scale()
    _regenerate(f, e, height=metres)


def _apply_opening_edit(element, opening, wall, along, width, height, sill):
    """Inside an action: re-place and resize a door/window and its opening."""
    f = B._model
    s = _scale()
    thickness = _thickness(_layer_set(wall))
    kind = "door" if element.is_a("IfcDoor") else "window"
    _replace_body(element, _filling_representation(kind, ifcopenshell.util.element.get_type(element), width, height))
    _place_opening(element, opening, wall, along, width, height, sill)
    element.OverallWidth, element.OverallHeight = width / s, height / s


def _place_bare_opening(opening, wall, along, width, height, sill):
    """Inside an action: an opening through the wall's body as it is now, with no door or window
    filling it (D157)."""
    f = B._model
    thickness = _thickness(_layer_set(wall))
    side = _body_centre(wall) - thickness / 2
    placed = _wall_frame(wall)
    start, depth = _opening_band(wall, width, side, thickness)
    _replace_body(opening, ifcopenshell.api.geometry.add_wall_representation(
        f, context=_body_context(), length=width, height=height, thickness=depth))
    ifcopenshell.api.geometry.edit_object_placement(
        f, product=opening, matrix=_corner(placed, along, width, start, sill), is_si=False)
    _regenerate(f, wall)


def _place_opening(element, opening, wall, along, width, height, sill):
    """Inside an action: an opening through the wall's body as it is now (its thickness and where it lies
    from the reference line, D97) and its door/window in it, `along` its axis and `sill` up."""
    f = B._model
    thickness = _thickness(_layer_set(wall))
    side = _body_centre(wall) - thickness / 2
    placed = _wall_frame(wall)
    start, depth = _opening_band(wall, width, side, thickness)
    _replace_body(opening, ifcopenshell.api.geometry.add_wall_representation(
        f, context=_body_context(), length=width, height=height, thickness=depth))
    ifcopenshell.api.geometry.edit_object_placement(
        f, product=opening, matrix=_corner(placed, along, width, start, sill), is_si=False)
    ifcopenshell.api.geometry.edit_object_placement(
        f, product=element, matrix=_corner(placed, along, width, side, sill), is_si=False)


def _corner(placed, along, width, across, sill):
    """The placement of a straight box `width` long centred `along` the wall (its left front corner):
    on an arc the box is square to the arc at its middle, so the corner is half a width back along
    that tangent (on a straight wall the same as placed(along - width / 2, ...))."""
    m = placed(along, across, sill)
    m[:3, 3] = m[:3, 3] - m[:3, 0] * (width / 2 / _scale())
    return m


def _opening_band(wall, width, side, thickness):
    """(start across, depth) of an opening box through the body: 1 cm past each face, and on an arc
    deeper by the bulge of the inner face over the opening's width (towards the arc's centre)."""
    from . import curved_walls

    if not curved_walls.is_curved(wall):
        return side - 0.01, thickness + 0.02
    _c, radius, _a0, sweep = curved_walls.frame(*curved_walls.arc_of(wall))
    left = 1.0 if sweep > 0 else -1.0  # where the centre is, across the axis
    inner = max(radius - left * (side + (thickness if left > 0 else 0.0)), 0.01)
    half = width / 2
    bulge = inner - math.sqrt(max(inner * inner - half * half, 0.0)) if half < inner else inner
    return (side - 0.01 if left > 0 else side - 0.01 - bulge), thickness + 0.02 + bulge


def _refit_openings(wall):
    """Inside an action: a wall's doors and windows follow its body after a change of reference line,
    flip or composite (the opening's depth and side), each keeping its place along the wall."""
    if _layer_set(wall) is None:
        return
    for void in list(getattr(wall, "HasOpenings", ()) or ()):
        opening = void.RelatedOpeningElement
        fill = next((r.RelatedBuildingElement for r in getattr(opening, "HasFillings", ()) or ()), None)
        info = _opening_info(fill) if fill is not None else None
        if info is None:
            continue
        _, _, along, width, height, sill = info
        if not _opening_fits(fill, opening, wall, along, width, sill):
            _place_opening(fill, opening, wall, along, width, height, sill)


def _opening_fits(element, opening, wall, along, width, sill) -> bool:
    """True when an opening already goes through the wall's body as it is (depth and side) and its
    door/window sits in it: nothing to redo (most regenerations)."""
    thickness = _thickness(_layer_set(wall))
    side = _body_centre(wall) - thickness / 2
    placed = _wall_frame(wall)
    start, depth = _opening_band(wall, width, side, thickness)
    want_opening = _corner(placed, along, width, start, sill)[:3, 3]
    want_element = _corner(placed, along, width, side, sill)[:3, 3]
    have_opening = ifcopenshell.util.placement.get_local_placement(opening.ObjectPlacement)[:3, 3]
    have_element = ifcopenshell.util.placement.get_local_placement(element.ObjectPlacement)[:3, 3]
    tol = 1e-6 / _scale()
    if not (np.allclose(want_opening, have_opening, atol=tol) and np.allclose(want_element, have_element, atol=tol)):
        return False
    body = ifcopenshell.util.representation.get_representation(opening, "Model", "Body", "MODEL_VIEW")
    for item in (body.Items if body is not None else ()):
        curve = getattr(getattr(item, "SweptArea", None), "OuterCurve", None)
        if curve is not None and curve.is_a("IfcPolyline"):
            ys = [float(p.Coordinates[1]) for p in curve.Points]
            return abs((max(ys) - min(ys)) * _scale() - depth) < 1e-6
    return False


def edit_opening(guid: str, along, width, height, sill) -> str:
    """Move a door/window along its wall and/or resize it (metres); keeps its GlobalId."""
    if B._model is None:
        return _fail("no model open")
    element = _by_guid(guid)
    info = _opening_info(element)
    if info is None:
        return _fail("not a door or window in a wall")
    opening, wall = info[0], info[1]
    try:
        along, width, height, sill = float(along), float(width), float(height), float(sill)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    error = _opening_fit_error(wall, along, width, height, sill)
    if error:
        return _fail(error)

    def action():
        _apply_opening_edit(element, opening, wall, along, width, height, sill)
        return 1, [wall.GlobalId, element.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)


def slide_openings(guids_json: str, dx, dy) -> str:
    """Slide doors/windows along their walls by the along-wall part of (dx, dy); one undo step."""
    if B._model is None:
        return _fail("no model open")
    try:
        d = np.array([float(dx), float(dy)])
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    plan = []
    for element in B._elements(guids_json):
        info = _opening_info(element)
        if info is None:
            return _fail("only doors and windows in walls can slide")
        opening, wall, along, width, height, sill = info
        axis = _axis_world(wall)
        u = np.array(axis[1]) - np.array(axis[0])
        u = u / np.linalg.norm(u)
        new_along = along + float(np.dot(d, u))
        error = _opening_fit_error(wall, new_along, width, height, sill)
        if error:
            return _fail(error)
        plan.append((element, opening, wall, new_along, width, height, sill))
    if not plan:
        return _fail("nothing to slide")

    def action():
        for element, opening, wall, along, width, height, sill in plan:
            _apply_opening_edit(element, opening, wall, along, width, height, sill)
        return len(plan), [x for e, _, w, *_ in plan for x in (w.GlobalId, e.GlobalId)], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)


# ---------------------------------------------------------------- two-storey houses (Slice 7)

def _copy_shape(source, target):
    for identifier in ("Body", "Axis"):
        if ifcopenshell.util.representation.get_representation(source, "Model" if identifier == "Body" else "Plan", identifier):
            ifcopenshell.api.geometry.copy_representation(B._model, source=source, target=target, context_identifier=identifier)


def _place_like(source, target, transform_units, parent=None):
    """Give `target` the world placement of `source` moved by a 4x4 transform (project units),
    optionally relative to `parent` (so hosted copies follow their copied host)."""
    world = transform_units @ ifcopenshell.util.placement.get_local_placement(source.ObjectPlacement)
    if parent is not None and target.ObjectPlacement is not None:
        target.ObjectPlacement.PlacementRelTo = parent.ObjectPlacement
    ifcopenshell.api.geometry.edit_object_placement(B._model, product=target, matrix=world, is_si=False)


def _copy_elements(elements, target, transform_units, *, tag=None) -> list:
    """Inside an action: copy elements into a storey with a world transform (project units).
    Walls bring their openings and the doors/windows in them; joins between copied walls are
    copied. Returns [(source, copy)] for every copied product (fillings included). `tag(source,
    copy)` is called for each pair (e.g. to link model instances)."""
    f = B._model
    copies = {}
    pairs = []
    for e in elements:
        c = ifcopenshell.api.root.copy_class(f, product=e)
        _copy_shape(e, c)
        if c.is_a("IfcAnnotation"):  # plan annotations and drafting shapes (D59, D84): from their pset
            from . import annotations

            annotations.rebuild(c)
        layers.copy_layer(e, c)
        renovation.copy_status(e, c)
        _place_like(e, c, transform_units)
        ifcopenshell.api.spatial.assign_container(f, products=[c], relating_structure=target)
        copies[e] = c
        pairs.append((e, c))
        # copy_class may duplicate the openings (same order); give them shapes and their fillings.
        originals = [r.RelatedOpeningElement for r in getattr(e, "HasOpenings", ()) or ()]
        duplicates = [r.RelatedOpeningElement for r in getattr(c, "HasOpenings", ()) or ()]
        if len(duplicates) != len(originals):  # copy_class didn't duplicate them: do it here
            for d in duplicates:
                ifcopenshell.api.root.remove_product(f, product=d)
            duplicates = []
            for opening in originals:
                opening_copy = ifcopenshell.api.root.copy_class(f, product=opening)
                ifcopenshell.api.feature.add_feature(f, feature=opening_copy, element=c)
                duplicates.append(opening_copy)
        for opening, opening_copy in zip(originals, duplicates):
            if not opening_copy.Representation:
                _copy_shape(opening, opening_copy)
            _place_like(opening, opening_copy, transform_units, parent=c)
            for fill in getattr(opening, "HasFillings", ()) or ():
                element = fill.RelatedBuildingElement
                element_copy = ifcopenshell.api.root.copy_class(f, product=element)
                _copy_shape(element, element_copy)
                layers.copy_layer(element, element_copy)
                renovation.copy_status(element, element_copy)
                ifcopenshell.api.feature.add_filling(f, opening=opening_copy, element=element_copy)
                _place_like(element, element_copy, transform_units, parent=opening_copy)
                ifcopenshell.api.spatial.assign_container(f, products=[element_copy], relating_structure=target)
                pairs.append((element, element_copy))
    for e in elements:  # joins between copied walls, as between the originals
        for rel in getattr(e, "ConnectedTo", ()) or ():
            if rel.is_a("IfcRelConnectsPathElements") and rel.RelatedElement in copies:
                ifcopenshell.api.geometry.connect_path(
                    f, relating_element=copies[e], related_element=copies[rel.RelatedElement],
                    relating_connection=rel.RelatingConnectionType, related_connection=rel.RelatedConnectionType)
    for c in copies.values():
        if c.is_a("IfcWall") and _axis_world(c) is not None and _layer_set(c) is not None:
            _regenerate(f, c)
    from . import stairs

    stairs.after_copy(pairs)  # D88: copied stairs get their own flights; railings follow their copy
    if tag is not None:
        for source, copy in pairs:
            tag(source, copy)
    return pairs


def _copyable(guids_json: str) -> list:
    from . import stairs

    return [e for e in stairs.drop_parts(B._elements(guids_json)) if e.is_a("IfcProduct")
            and not getattr(e, "FillsVoids", None) and not e.is_a("IfcOpeningElement")
            and stairs.whole_of(e) is None]  # a flight or landing comes with its stair (D88)


def copy_to_storey(guids_json: str, storey_guid: str) -> str:
    """Copy elements to another level, at the same plan position and the same height above their
    level. Walls bring their openings and the doors/windows in them; joins between copied walls are
    copied too. Doors/windows on their own are copied only with their wall."""
    if B._model is None:
        return _fail("no model open")
    target = _by_guid(storey_guid)
    if target is None or not target.is_a("IfcBuildingStorey"):
        return _fail("unknown level")
    elements = _copyable(guids_json)
    if not elements:
        return _fail("select the walls, slabs, columns or beams to copy (doors and windows come with their wall)")
    for e in elements:
        container = ifcopenshell.util.element.get_container(e)
        if container is None or not container.is_a("IfcBuildingStorey"):
            return _fail(f"{e.GlobalId} is not on a level")
    made = {}

    def action():
        pairs = []
        by_level = {}
        for e in elements:
            by_level.setdefault(ifcopenshell.util.element.get_container(e), []).append(e)
        for level, group in by_level.items():
            t = np.eye(4)
            t[2][3] = (_elevation(target) - _elevation(level)) / _scale()
            pairs += _copy_elements(group, target, t)
        made["copies"] = [c.GlobalId for e, c in pairs if e in elements]
        return len(made["copies"]), [c.GlobalId for _, c in pairs], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guids": made["copies"]})


def create_stair(storey_guid: str, x, y, angle, width, height, options_json: str = "") -> str:
    """A stair (D88: kimbim.stairs, which has the shapes, landings and railings)."""
    from . import stairs

    return stairs.create_stair(storey_guid, x, y, angle, width, height, options_json)


def add_slab_opening(slab_guid: str, points_json: str) -> str:
    """A hole through a slab with this outline (plan metres), e.g. for a stair."""
    if B._model is None:
        return _fail("no model open")
    slab = _by_guid(slab_guid)
    if slab is None or not slab.is_a("IfcSlab"):
        return _fail("not a slab")
    try:
        outline = _clean_polygon(json.loads(points_json))
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if outline is None:
        return _fail("the outline needs at least 3 points and must not cross itself")

    def action():
        _cut_slab(slab, outline)
        return 1, [slab.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)


def create_skylight(slab_guid: str, x, y, width, depth, type_guid: str = "") -> str:
    """D209: a horizontal window filling a rectangular opening in a slab (a skylight). The window
    lies in the slab's top, its width along +X and its depth along +Y from (x, y)."""
    if B._model is None:
        return _fail("no model open")
    slab = _by_guid(slab_guid)
    if slab is None or not slab.is_a("IfcSlab"):
        return _fail("not a slab")
    try:
        x, y, width, depth = float(x), float(y), float(width), float(depth)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if width <= 0 or depth <= 0:
        return _fail("the skylight needs a positive width and depth")
    storey = ifcopenshell.util.element.get_container(slab)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("the slab is not on a level")
    if not B._model.by_type("IfcWindowType"):
        opening_types("window")  # the defaults, outside the undo step
    window_type = _by_guid(type_guid) if type_guid else next(iter(B._model.by_type("IfcWindowType")), None)
    if window_type is None:
        return _fail("no window type")
    bottom = float(ifcopenshell.util.placement.get_local_placement(slab.ObjectPlacement)[2][3]) * _scale()
    top = bottom + (_extrusion_depth(slab) or 0.3)
    made = {}

    def action():
        f = B._model
        s = _scale()
        outline = [[x, y], [x + width, y], [x + width, y + depth], [x, y + depth]]
        opening = _cut_slab(slab, outline, "Skylight opening")
        window = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWindow", name=window_type.Name)
        ifcopenshell.api.type.assign_type(f, related_objects=[window], relating_type=window_type)
        window.PredefinedType = "WINDOW"
        window.PartitioningType = getattr(window_type, "PartitioningType", None) or "SINGLE_PANEL"
        window.OverallWidth = width / s
        window.OverallHeight = depth / s
        representation = _filling_representation("window", window_type, width, depth)
        ifcopenshell.api.geometry.assign_representation(f, product=window, representation=representation)
        matrix = np.eye(4)
        matrix[:3, 0] = [1.0, 0.0, 0.0]
        matrix[:3, 1] = [0.0, 0.0, 1.0]
        matrix[:3, 2] = [0.0, -1.0, 0.0]
        matrix[:3, 3] = [x, y + depth, top]
        ifcopenshell.api.geometry.edit_object_placement(f, product=window, matrix=matrix, is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[window], relating_structure=storey)
        ifcopenshell.api.feature.add_filling(f, opening=opening, element=window)
        layers.assign_active(window)
        renovation.stamp_new(window)
        made["window"], made["opening"] = window, opening
        return 1, [slab.GlobalId, window.GlobalId, opening.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["window"].GlobalId, "opening": made["opening"].GlobalId})


def _cut_slab(slab, outline, name="Slab opening"):
    """Inside an action: an opening through a slab with this outline (plan metres). Returns it."""
    f = B._model
    slab_type = ifcopenshell.util.element.get_type(slab)
    layer_set = _layer_set(slab_type) if slab_type else None
    thickness = _thickness(layer_set) if layer_set else _extrusion_depth(slab) or 0.3
    bottom = float(ifcopenshell.util.placement.get_local_placement(slab.ObjectPlacement)[2][3]) * _scale()
    opening = ifcopenshell.api.root.create_entity(f, ifc_class="IfcOpeningElement", name=name)
    representation = ifcopenshell.api.geometry.add_slab_representation(
        f, context=_body_context(), depth=thickness + 0.02, polyline=outline)
    ifcopenshell.api.geometry.assign_representation(f, product=opening, representation=representation)
    matrix = np.eye(4)
    matrix[2][3] = bottom - 0.01
    ifcopenshell.api.geometry.edit_object_placement(f, product=opening, matrix=matrix, is_si=True)
    ifcopenshell.api.feature.add_feature(f, feature=opening, element=slab)
    return opening


# ---------------------------------------------------------------- dimensions in the Properties panel

DIMENSIONS = "Dimensions"


def _extrusion_depth(element) -> float:
    representation = ifcopenshell.util.representation.get_representation(element, "Model", "Body", "MODEL_VIEW")
    depths = [float(e.Depth) for e in B._model.traverse(representation) if e.is_a("IfcExtrudedAreaSolid")] if representation else []
    return max(depths, default=0.0) * _scale()


def element_dimensions(e) -> list[tuple[str, float, bool]]:
    """(name, metres, editable) shown in the Properties panel's Dimensions group."""
    from . import curved_walls

    if e.is_a("IfcWall") and curved_walls.is_curved(e):  # D97: the arc's length, set by its points
        layer_set = _layer_set(e)
        return [("Length", curved_walls.length(e), True), ("Height", _wall_height(e), True),
                ("Thickness", _thickness(layer_set) if layer_set else 0.0, False)]
    if e.is_a("IfcWall") and _axis_world(e) is not None:
        a, b = _axis_world(e)
        layer_set = _layer_set(e)
        return [("Length", math.dist(a, b), True), ("Height", _wall_height(e), True),
                ("Thickness", _thickness(layer_set) if layer_set else 0.0, False)]
    if e.is_a("IfcDoor") or e.is_a("IfcWindow"):
        info = _opening_info(e)
        if info is not None:
            _, _, _, width, height, sill = info
            return [("Width", width, True), ("Height", height, True), ("Sill height", sill, True)]
    if e.is_a("IfcColumn"):
        return [("Height", _extrusion_depth(e), True)]
    if e.is_a("IfcBeam"):
        return [("Length", _extrusion_depth(e), True)]
    if e.is_a("IfcSlab"):
        t = ifcopenshell.util.element.get_type(e)
        layer_set = _layer_set(t) if t is not None else None
        return [("Thickness", _thickness(layer_set) if layer_set else _extrusion_depth(e), False)]
    if e.is_a("IfcStair") or e.is_a("IfcRamp") or e.is_a("IfcRailing"):
        from . import stairs

        return stairs.dimensions(e)  # D88: their parameters, rebuilt when edited
    return []


def _stretch_plan(wall, p1, p2):
    """Joins dropped and neighbours to regenerate when a wall gets the axis p1-p2 (metres)."""
    a0, a1 = (np.array(p) for p in _axis_world(wall))
    start_moved, end_moved = np.linalg.norm(p1 - a0) > 1e-6, np.linalg.norm(p2 - a1) > 1e-6
    dropped, neighbours = [], []
    for rel in _path_joins(wall):
        mine = rel.RelatingConnectionType if rel.RelatingElement == wall else rel.RelatedConnectionType
        other = rel.RelatedElement if rel.RelatingElement == wall else rel.RelatingElement
        if (mine == "ATSTART" and start_moved) or (mine == "ATEND" and end_moved):
            dropped.append(rel)
        neighbours.append(other)
    return dropped, neighbours


def set_dimension(guids_json: str, name: str, value) -> str:
    """Change a dimension of the selected elements (metres): wall Length (from its start) or Height,
    door/window Width, Height or Sill height, column Height, beam Length (from its start)."""
    if B._model is None:
        return _fail("no model open")
    try:
        metres = float(str(value).strip().replace(",", "."))
    except ValueError:
        return _fail(f"not a number: {value}")
    if name != "Sill height" and metres <= 0:
        return _fail(f"{name} must be more than 0")
    from . import stairs

    elements = stairs.drop_parts(B._elements(guids_json))
    pinned = locked(elements)
    if pinned:
        return _fail(f"{len(pinned)} element(s) are locked")
    from . import curved_walls

    parametric = stairs.set_dimension(elements, name, metres)  # D88: stairs, ramps, railings
    if isinstance(parametric, str):
        return _fail(parametric)
    plan = []
    for e in elements:
        if stairs.kind_of(e) is not None:
            continue
        current = {n: (v, editable) for n, v, editable in element_dimensions(e)}
        if name not in current:
            continue
        if not current[name][1]:
            from . import curved_walls

            if name == "Length" and (why := curved_walls.refusal([e])) is not None:
                return _fail(why)
            return _fail(f"{name} can't be changed here (it comes from the type)")
        if e.is_a("IfcDoor") or e.is_a("IfcWindow"):
            opening, wall, along, width, height, sill = _opening_info(e)
            width, height, sill = (metres if name == "Width" else width, metres if name == "Height" else height,
                                   metres if name == "Sill height" else sill)
            error = _opening_fit_error(wall, along, width, height, sill)
            if error:
                return _fail(error)
            plan.append(("opening", e, (opening, wall, along, width, height, sill)))
        elif e.is_a("IfcWall") and name == "Length" and curved_walls.is_curved(e):
            if len(elements) > 1:
                return _fail("change a curved wall's length on its own")
            return curved_walls.set_length(e, metres)  # D97: its end goes round its circle
        elif e.is_a("IfcWall") and name == "Length":
            a, b = (np.array(p, dtype=float) for p in _axis_world(e))
            p2 = a + (b - a) / np.linalg.norm(b - a) * metres
            plan.append(("wall-length", e, (a, p2, _stretch_plan(e, a, p2))))
        elif e.is_a("IfcWall"):
            from . import configure

            if configure.profile_of(e):
                return _fail(f"{e.Name or 'the wall'} takes its height from its profile")
            plan.append(("wall-height", e, metres))
        elif e.is_a("IfcColumn") or e.is_a("IfcBeam"):
            element_type = ifcopenshell.util.element.get_type(e)
            if element_type is None or _profile(element_type) is None:
                return _fail(f"{e.Name or e.GlobalId} has no profile type")
            plan.append(("profile", e, (_profile(element_type), metres, e.is_a("IfcBeam"))))
    if not plan and parametric is None:
        return _fail(f"no selected element has a {name}")

    def action():
        f = B._model
        changed = []
        if parametric is not None:
            changed += parametric[1]()
        for kind, e, data in plan:
            if kind == "opening":
                opening, wall, along, width, height, sill = data
                _apply_opening_edit(e, opening, wall, along, width, height, sill)
                changed += [wall.GlobalId, e.GlobalId]
            elif kind == "wall-length":
                p1, p2, (dropped, neighbours) = data
                for rel in dropped:
                    if rel.id():
                        f.remove(rel)
                height = _wall_height(e) or 3.0
                _reaxis(e, p1, p2)
                _regenerate(f, e, length=float(np.linalg.norm(p2 - p1)), height=height)
                for n in neighbours:
                    _regenerate(f, n)
                changed += [e.GlobalId, *(n.GlobalId for n in neighbours),
                            *(x.GlobalId for x in _hosted(e) if not x.is_a("IfcOpeningElement"))]
            elif kind == "wall-height":
                from . import configure

                configure._write_pset(e, configure.WALL_PSET, {"TopLink": None})  # typed: no longer linked
                _set_wall_height(e, data)
                changed.append(e.GlobalId)
            else:  # column height / beam length: a new extrusion of the type's profile
                profile, metres_, beam = data
                representation = ifcopenshell.api.geometry.add_profile_representation(
                    f, context=_body_context(), profile=profile, depth=metres_, cardinal_point=8 if beam else 5)
                _replace_body(e, representation)
                changed.append(e.GlobalId)
        return len(plan) + (parametric[0] if parametric else 0), changed, []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)


# ---------------------------------------------------------------- models (owner feedback, Slice 12)

MODEL_PSET = "KIMBIM_Model"
INSTANCE_PSET = "KIMBIM_ModelInstance"
MODEL_DEPTH = 10.0  # metres below the lowest level where new model containers go


def _is_model(storey) -> bool:
    return bool(ifcopenshell.util.element.get_psets(storey).get(MODEL_PSET, {}).get("IsModel"))


def _contained(storey) -> list:
    return [e for rel in getattr(storey, "ContainsElements", ()) or () for e in rel.RelatedElements]


def _instance_info(e) -> dict:
    return ifcopenshell.util.element.get_psets(e).get(INSTANCE_PSET, {})


def _instances() -> dict:
    """instance id -> [elements]; reads only NicBim's instance property sets (reading every
    product's psets takes seconds on real files)."""
    out = {}
    if not any(_is_model(s) for s in B._model.by_type("IfcBuildingStorey")):
        return out  # no models, no instances (most files): skip the scan
    for rel in B._model.by_type("IfcRelDefinesByProperties"):
        pset = rel.RelatingPropertyDefinition
        if not hasattr(pset, "is_a") or not pset.is_a("IfcPropertySet") or pset.Name != INSTANCE_PSET:
            continue
        instance = next((p.NominalValue.wrappedValue for p in pset.HasProperties
                         if p.Name == "Instance" and p.is_a("IfcPropertySingleValue") and p.NominalValue), None)
        if instance:
            out.setdefault(instance, []).extend(e for e in rel.RelatedObjects if e.is_a("IfcProduct"))
    return out


def create_model(name: str) -> str:
    """A model container ("Apartment A"): a level below the building, marked as a NicBim model,
    where a unit is drawn once and then placed on many levels."""
    if B._model is None:
        return _fail("no model open")
    name = (name or "").strip()
    if not name:
        return _fail("a model needs a name")
    levels = B._model.by_type("IfcBuildingStorey")
    if any((l.Name or "") == name for l in levels):
        return _fail(f"there is already a level or model called {name}")
    from .worksheets import is_worksheet

    elevation = min([_elevation(l) for l in levels if not is_worksheet(l)] + [0.0]) - MODEL_DEPTH
    made = {}

    def action():
        storey = _make_storey(name, elevation)
        pset = ifcopenshell.api.pset.add_pset(B._model, product=storey, name=MODEL_PSET)
        ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties={"IsModel": True})
        made["storey"] = storey
        return 1

    r = B._run(action)
    return B._dump({**r, "guid": made["storey"].GlobalId, "elevation": elevation})


def models() -> str:
    if B._model is None:
        return B._dump({"models": []})
    instances = _instances()
    out = []
    for storey in B._model.by_type("IfcBuildingStorey"):
        if not _is_model(storey):
            continue
        count = len({i for i, els in instances.items() if _instance_info(els[0]).get("Model") == storey.GlobalId})
        out.append({"guid": storey.GlobalId, "name": storey.Name or "", "elevation": round(_elevation(storey), 6),
                    "instances": count})
    return B._dump({"models": out})


def _instance_transform(model, target, x, y, angle):
    """Model plan origin -> (x, y) on the target level, turned by angle (project units)."""
    s = _scale()
    c, sn = math.cos(angle), math.sin(angle)
    t = np.array([[c, -sn, 0, x / s], [sn, c, 0, y / s], [0, 0, 1, _elevation(target) / s], [0, 0, 0, 1]], dtype=float)
    down = np.eye(4)
    down[2][3] = -_elevation(model) / s
    return t @ down


def _place_instance(model, target, transform, instance_id, keep_guids=None):
    """Inside an action: copy the model's content as one linked instance (4x4 transform from the
    model to the level, project units); returns the pairs."""
    s = _scale()
    placed = transform @ np.linalg.inv(_instance_transform(model, target, 0.0, 0.0, 0.0))
    x, y = placed[0][3] * s, placed[1][3] * s
    angle = math.atan2(placed[1][0], placed[0][0])
    elements = [e for e in _contained(model) if not getattr(e, "FillsVoids", None) and not e.is_a("IfcOpeningElement")
                and not e.is_a("IfcGrid")]

    def tag(source, copy):
        if keep_guids and source.GlobalId in keep_guids:
            copy.GlobalId = keep_guids[source.GlobalId]  # same element of the same instance: same identity
        # D237: a nested model's copy already carries the inner instance's link: it now belongs to this one
        existing = ifcopenshell.util.element.get_pset(copy, INSTANCE_PSET)
        pset = B._model.by_id(existing["id"]) if existing else ifcopenshell.api.pset.add_pset(
            B._model, product=copy, name=INSTANCE_PSET)
        ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties={
            "Model": model.GlobalId, "Instance": instance_id, "Source": source.GlobalId,
            "X": float(x), "Y": float(y), "Angle": float(angle)})

    return _copy_elements(elements, target, transform, tag=tag)


def place_model(model_guid: str, storey_guid: str, x, y, angle=0.0) -> str:
    """Place a model on a level: its elements are copied there (real IFC elements other tools can
    read), each linked to its model element and this instance."""
    import uuid

    if B._model is None:
        return _fail("no model open")
    model, target = _by_guid(model_guid), _by_guid(storey_guid)
    if model is None or not _is_model(model):
        return _fail("not a model")
    if target is None or not target.is_a("IfcBuildingStorey"):
        return _fail("place models on a level of the building or inside another model")
    if _is_model(target) and _contains_model(model, target):  # D237: nesting, never a loop
        return _fail("a model cannot be placed inside itself or a model inside it")
    try:
        x, y, angle = float(x), float(y), float(angle or 0.0)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if not _contained(model):
        return _fail("the model is empty: draw the unit in it first")
    instance_id = uuid.uuid4().hex
    made = {}

    def action():
        pairs = _place_instance(model, target, _instance_transform(model, target, x, y, angle), instance_id)
        made["guids"] = [c.GlobalId for _, c in pairs]
        return len(pairs), made["guids"], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "instance": instance_id, "guids": made["guids"]})


def _nested_models(model) -> set:
    """D237: the GlobalIds of the models placed (directly or deeper) inside `model`."""
    out, todo = set(), [model]
    while todo:
        m = todo.pop()
        for e in _contained(m):
            inner = _instance_info(e).get("Model")
            if inner and inner not in out:
                out.add(inner)
                inner_model = _by_guid(inner)
                if inner_model is not None:
                    todo.append(inner_model)
    return out


def _contains_model(outer, inner) -> bool:
    """Whether placing `outer` inside `inner` would make a loop (`inner` is, or is inside, `outer`)."""
    return inner == outer or inner.GlobalId in _nested_models(outer)


def _remove_products(elements) -> None:
    """Inside an action: remove products with their openings, fillings and wall joins."""
    f = B._model
    gone = set()
    elements = list(elements)
    openings = [r.RelatedOpeningElement for e in elements for r in getattr(e, "HasOpenings", ()) or ()]
    ordered = [e for e in elements if getattr(e, "FillsVoids", None)] + openings + \
        [e for e in elements if not getattr(e, "FillsVoids", None)]
    for e in ordered:
        if e.id() in gone:
            continue
        for rel in list(getattr(e, "ConnectedTo", ()) or ()) + list(getattr(e, "ConnectedFrom", ()) or ()):
            if rel.is_a("IfcRelConnectsPathElements") and rel.id():
                f.remove(rel)
        gone.add(e.id())
        ifcopenshell.api.root.remove_product(f, product=e)


def _current_transform(model, target, elements, info):
    """Where an instance is now (it may have been moved or rotated as a whole): the transform
    from a model element to its copy; the stored placement if no model element is left."""
    for e in elements:
        source = _by_guid(_instance_info(e).get("Source", ""))
        if source is None or getattr(e, "FillsVoids", None) or e.ObjectPlacement is None:
            continue
        world = ifcopenshell.util.placement.get_local_placement
        return world(e.ObjectPlacement) @ np.linalg.inv(world(source.ObjectPlacement))
    return _instance_transform(model, target, info["X"], info["Y"], info["Angle"])


def _instance_plans(model) -> list:
    """(instance id, elements, target level, transform, keep) for every placement of `model`."""
    plans = []
    for instance_id, elements in _instances().items():
        info = _instance_info(elements[0])
        if info.get("Model") != model.GlobalId:
            continue
        target = ifcopenshell.util.element.get_container(next(e for e in elements if not getattr(e, "FillsVoids", None)))
        keep = {_instance_info(e)["Source"]: e.GlobalId for e in elements}
        plans.append((instance_id, elements, target, _current_transform(model, target, elements, info), keep))
    return plans


def _update_model_in_action(model) -> list:
    """Inside the running action: re-copy every placement. The old and new GlobalIds are returned so
    the app can re-mesh what exists and remove what the model no longer has."""
    changed = []
    for instance_id, elements, target, transform, keep in _instance_plans(model):
        old = [e.GlobalId for e in elements]
        _remove_products(elements)
        pairs = _place_instance(model, target, transform, instance_id, keep_guids=keep)
        changed += old + [c.GlobalId for _, c in pairs]
    return changed


def update_model_instances(model_guid: str) -> str:
    """Re-apply the model's current content to every instance; elements that still exist in the
    model keep their GlobalIds in each instance (identity for versioning)."""
    if B._model is None:
        return _fail("no model open")
    model = _by_guid(model_guid)
    if model is None or not _is_model(model):
        return _fail("not a model")
    if not _instance_plans(model):
        return _fail("the model has no instances")

    def action():
        changed = _update_model_in_action(model)
        return len(changed), changed, []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)


def _follow_model_edits(changed, removed) -> list:
    """AFTER_ACTION: a model is a unit drawn once and placed on many levels. Editing its content (or
    deleting a source element) refreshes every placement in the same undo step, so the floors follow
    without asking for *Update model instances* again."""
    if B._model is None or not changed and not removed:
        return []
    stores = [s for s in B._model.by_type("IfcBuildingStorey") if _is_model(s)]
    if not stores:
        return []
    models = {}
    for guid in changed:
        e = _by_guid(guid)
        if e is None:
            continue
        container = ifcopenshell.util.element.get_container(e)
        if container is not None and _is_model(container):
            models[container.GlobalId] = container
    if removed:
        gone = set(removed)
        for _instance_id, elements in _instances().items():
            if any(_instance_info(e).get("Source") in gone for e in elements):
                info = _instance_info(elements[0])
                model = _by_guid(info.get("Model", ""))
                if model is not None and _is_model(model):
                    models[model.GlobalId] = model
    out = []
    done = set()
    todo = list(models.values())
    while todo:  # D237: a nested model's update changes the models it is placed in: they follow too
        model = todo.pop(0)
        if model.GlobalId in done:
            continue
        done.add(model.GlobalId)
        try:
            changed_now = _update_model_in_action(model)
        except Exception:  # noqa: BLE001  (the edit's own result is the one to report)
            continue
        out += changed_now
        for guid in changed_now:
            e = _by_guid(guid)
            container = ifcopenshell.util.element.get_container(e) if e is not None else None
            if container is not None and _is_model(container) and container.GlobalId not in done:
                todo.append(container)
    return out


B.AFTER_ACTION.append(_follow_model_edits)


def explode_instance(instance_id: str) -> str:
    """Unlink an instance: its elements become ordinary elements (no longer follow the model)."""
    if B._model is None:
        return _fail("no model open")
    elements = _instances().get(instance_id, [])
    if not elements:
        return _fail("no such instance")

    def action():
        for e in elements:
            for rel in list(getattr(e, "IsDefinedBy", ()) or ()):
                d = rel.RelatingPropertyDefinition if rel.is_a("IfcRelDefinesByProperties") else None
                if d is not None and d.Name == INSTANCE_PSET:
                    ifcopenshell.api.pset.remove_pset(B._model, product=e, pset=d)
        return len(elements)

    return B._dump(B._run(action))


def model_elements() -> str:
    """Everything drawn inside model containers (with the doors/windows in it), per model."""
    out = {}
    if B._model is not None:
        for storey in B._model.by_type("IfcBuildingStorey"):
            if not _is_model(storey):
                continue
            guids = []
            for e in _contained(storey):
                guids.append(e.GlobalId)
                for rel in getattr(e, "HasOpenings", ()) or ():
                    for fill in getattr(rel.RelatedOpeningElement, "HasFillings", ()) or ():
                        guids.append(fill.RelatedBuildingElement.GlobalId)
            out[storey.GlobalId] = sorted(set(guids))
    return B._dump({"models": out, "guids": sorted({g for v in out.values() for g in v})})


def instance_members() -> str:
    if B._model is None:
        return B._dump({"instances": {}})
    return B._dump({"instances": {i: [e.GlobalId for e in els] for i, els in _instances().items()}})
