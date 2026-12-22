# SPDX-License-Identifier: GPL-3.0-or-later
"""COBie export (W9.2): a workbook of facility, floors, spaces, types, components and attributes.

The sheets follow COBie's names and core columns, so the workbook opens in COBie tools. Values come
from the IFC: names, types, levels, spaces, quantities and property sets. Same protocol as app_bridge.
"""
from __future__ import annotations

import ifcopenshell.util.element
import ifcopenshell.util.placement

from . import app_bridge as B
from . import authoring as A
from . import editing
from . import schedules


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _name(element, fallback="") -> str:
    if element is None:
        return fallback
    return getattr(element, "Name", None) or getattr(element, "LayerSetName", None) or fallback


def _area(points) -> float:
    n = len(points)
    return abs(sum(points[i][0] * points[(i + 1) % n][1]
                   - points[(i + 1) % n][0] * points[i][1] for i in range(n))) / 2


def _space_values(space):
    outline = editing._slab_outline_world(space)
    area = _area(outline) if len(outline) >= 3 else 0.0
    solid = editing._slab_solid(space)
    height = float(solid.Depth) * A._scale() if solid is not None else 0.0
    qto = ifcopenshell.util.element.get_pset(space, "Qto_SpaceBaseQuantities") or {}
    if qto.get("NetFloorArea"):
        area = float(qto["NetFloorArea"])
    if qto.get("Height"):
        height = float(qto["Height"])
    return area, area * height


def export_cobie(path: str) -> str:
    """Write the model as a COBie workbook. One file write."""
    if B._model is None:
        return _fail("no model open")
    try:
        import openpyxl
        from openpyxl.styles import Font
    except ImportError as ex:
        return _fail(f"openpyxl is not available: {ex}")
    model = B._model
    project = next(iter(model.by_type("IfcProject")), None)
    site = next(iter(model.by_type("IfcSite")), None)
    building = next(iter(model.by_type("IfcBuilding")), None)
    facility = _name(building) or _name(project) or "Facility"

    def start(ws, title, headers):
        ws.title = title
        ws.append(headers)
        for cell in ws[1]:
            cell.font = Font(bold=True)
        ws.freeze_panes = "A2"
        return ws

    wb = openpyxl.Workbook()
    start(wb.active, "Facility", ["Name", "Category", "ProjectName", "SiteName", "Description",
                                  "ProjectNumber"])
    wb.active.append([facility, "Building", _name(project), _name(site), "", ""])

    floors = start(wb.create_sheet("Floor"), "Floor", ["Name", "Category", "Description", "Elevation"])
    storeys = sorted(model.by_type("IfcBuildingStorey"), key=A._elevation)
    for storey in storeys:
        floors.append([_name(storey, "Level"), "Floor", "", round(A._elevation(storey), 3)])

    spaces = start(wb.create_sheet("Space"), "Space",
                   ["Name", "Floor", "Category", "Description", "Area", "Volume"])
    space_rows = {}
    for space in model.by_type("IfcSpace"):
        storey = schedules._level(space)
        area, volume = _space_values(space)
        name = space.LongName or space.Name or "Space"
        spaces.append([name, _name(storey), "Space", space.Description or space.Name or "",
                       round(area, 3), round(volume, 3)])
        space_rows[space.GlobalId] = name

    types = start(wb.create_sheet("Type"), "Type", ["Name", "Class", "Category", "Material"])
    seen = set()
    for element in model.by_type("IfcElement"):
        element_type = ifcopenshell.util.element.get_type(element)
        if element_type is None or element_type.id() in seen:
            continue
        seen.add(element_type.id())
        material = ifcopenshell.util.element.get_material(element_type, should_skip_usage=True)
        types.append([_name(element_type, element_type.is_a()), element_type.is_a(), "", _name(material)])

    components = start(wb.create_sheet("Component"), "Component",
                       ["Name", "Type", "Space", "Floor", "Description"])
    components_count = 0
    for element in model.by_type("IfcElement"):
        if element.is_a("IfcOpeningElement"):
            continue
        element_type = ifcopenshell.util.element.get_type(element)
        storey = schedules._level(element)
        container = ifcopenshell.util.element.get_container(element)
        space = space_rows.get(container.GlobalId, "") if container is not None else ""
        components.append([_name(element, element.is_a()), _name(element_type), space, _name(storey),
                           element.Description or ""])
        components_count += 1

    systems = start(wb.create_sheet("System"), "System",
                    ["Name", "Category", "Component", "Space", "Description"])
    system_rows = 0
    for group in model.by_type("IfcSystem"):
        members = [member for rel in (getattr(group, "IsGroupedBy", ()) or ())
                   for member in (rel.RelatedObjects or ())]
        if not members:
            systems.append([_name(group, group.is_a()), group.is_a(), "", "", group.Description or ""])
            system_rows += 1
            continue
        for member in members:
            container = ifcopenshell.util.element.get_container(member)
            space_name = ""
            if member.is_a("IfcSpace"):
                space_name = space_rows.get(member.GlobalId, "")
            elif container is not None and container.GlobalId in space_rows:
                space_name = space_rows[container.GlobalId]
            systems.append([_name(group, group.is_a()), group.is_a(), _name(member, member.is_a()),
                            space_name, group.Description or ""])
            system_rows += 1

    zones = start(wb.create_sheet("Zone"), "Zone",
                  ["Name", "Category", "Space", "Description"])
    zone_rows = 0
    for zone in model.by_type("IfcZone"):
        members = [member for rel in (getattr(zone, "IsGroupedBy", ()) or ())
                   for member in (rel.RelatedObjects or ())]
        if not members:
            zones.append([_name(zone, "Zone"), "Zone", "", zone.Description or ""])
            zone_rows += 1
            continue
        for member in members:
            container = ifcopenshell.util.element.get_container(member)
            space_name = ""
            if member.is_a("IfcSpace"):
                space_name = space_rows.get(member.GlobalId, "")
            elif container is not None and container.GlobalId in space_rows:
                space_name = space_rows[container.GlobalId]
            zones.append([_name(zone, "Zone"), "Zone", _name(member, member.is_a()) or space_name,
                          zone.Description or ""])
            zone_rows += 1

    contacts = start(wb.create_sheet("Contact"), "Contact",
                     ["Name", "Email", "Phone", "Company", "Category"])
    contact_rows = 0
    seen_contacts = set()

    def telecom(entity):
        emails, phones = [], []
        for address in (getattr(entity, "Addresses", None) or ()):
            if address.is_a("IfcTelecomAddress"):
                emails.extend(address.ElectronicMailAddresses or ())
                phones.extend(address.TelephoneNumbers or ())
        return emails, phones

    def add_contact(person=None, organization=None, category="Contact"):
        nonlocal contact_rows
        key = (person.id() if person is not None else 0, organization.id() if organization is not None else 0)
        if key in seen_contacts:
            return
        seen_contacts.add(key)
        emails, phones = [], []
        for entity in (person, organization):
            if entity is None:
                continue
            e, p = telecom(entity)
            emails.extend(e)
            phones.extend(p)
        name = ""
        if person is not None:
            name = person.Identification or " ".join(
                part for part in (person.GivenName, person.FamilyName) if part) or person.Name or ""
        company = _name(organization) if organization is not None else ""
        if not name:
            name = company or "Contact"
        contacts.append([name, "; ".join(dict.fromkeys(emails)), "; ".join(dict.fromkeys(phones)),
                         company, category])
        contact_rows += 1

    for actor in model.by_type("IfcActor"):
        the_actor = actor.TheActor
        if the_actor is None:
            continue
        if the_actor.is_a("IfcPersonAndOrganization"):
            add_contact(the_actor.ThePerson, the_actor.TheOrganization)
        elif the_actor.is_a("IfcPerson"):
            add_contact(person=the_actor)
        elif the_actor.is_a("IfcOrganization"):
            add_contact(organization=the_actor)
    for person in model.by_type("IfcPerson"):
        add_contact(person=person)
    for organization in model.by_type("IfcOrganization"):
        add_contact(organization=organization)

    documents = start(wb.create_sheet("Document"), "Document",
                      ["Name", "Category", "File", "Description", "SheetName", "RowName"])
    document_rows = 0
    for info in model.by_type("IfcDocumentInformation"):
        documents.append([_name(info, info.Identification or "Document"), "Document",
                          info.Location or info.Identification or "", info.Description or "", "", ""])
        document_rows += 1
    for reference in model.by_type("IfcDocumentReference"):
        documents.append([_name(reference, "Document reference"), "Reference",
                          reference.Location or "", reference.Description or "", "", ""])
        document_rows += 1

    attributes = start(wb.create_sheet("Attribute"), "Attribute",
                       ["Name", "SheetName", "RowName", "Value", "Unit"])
    for element in model.by_type("IfcElement"):
        if element.is_a("IfcOpeningElement"):
            continue
        row_name = _name(element, element.is_a())
        for pset_name, props in (ifcopenshell.util.element.get_psets(element) or {}).items():
            for prop, value in props.items():
                if prop in ("id", "type") or value in (None, ""):
                    continue
                attributes.append([prop, "Component", row_name, str(value), pset_name])

    try:
        wb.save(path)
    except OSError as ex:
        return _fail(str(ex))
    return B._dump({"ok": True, "path": path, "spaces": len(space_rows),
                    "components": components_count, "types": len(seen),
                    "systems": system_rows, "zones": zone_rows,
                    "contacts": contact_rows, "documents": document_rows})


REQUIRED = {
    "Facility": ["Name", "Category", "ProjectName", "SiteName"],
    "Floor": ["Name", "Category", "Elevation"],
    "Space": ["Name", "Floor", "Category", "Area"],
    "Type": ["Name", "Class", "Category"],
    "Component": ["Name", "Type", "Space", "Floor"],
    "Contact": ["Name", "Email"],
    "Attribute": ["Name", "SheetName", "RowName", "Value"],
}

OPTIONAL = {
    "System": ["Name", "Category", "Component"],
    "Zone": ["Name", "Category", "Space"],
    "Document": ["Name", "Category", "File"],
}


def validate_cobie(path: str) -> str:
    """Check a COBie workbook: required sheets, columns and non-empty keys."""
    try:
        import openpyxl
    except ImportError as ex:
        return _fail(f"openpyxl is not available: {ex}")
    try:
        wb = openpyxl.load_workbook(path, read_only=True)
    except (OSError, ValueError) as ex:
        return _fail(f"cannot read {path}: {ex}")
    errors, warnings, counts = [], [], {}
    for sheet, columns in REQUIRED.items():
        if sheet not in wb.sheetnames:
            errors.append(f"missing sheet {sheet}")
            continue
        ws = wb[sheet]
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            errors.append(f"{sheet} is empty")
            continue
        header = [str(value or "").strip() for value in rows[0]]
        missing = [column for column in columns if column not in header]
        if missing:
            errors.append(f"{sheet} is missing columns: {', '.join(missing)}")
            continue
        counts[sheet] = max(0, len(rows) - 1)
        index = {column: header.index(column) for column in columns}
        empty = 0
        for row in rows[1:]:
            if all(value in (None, "") for value in row):
                continue
            for column in columns:
                value = row[index[column]] if index[column] < len(row) else None
                if value in (None, ""):
                    empty += 1
        if empty:
            warnings.append(f"{sheet}: {empty} empty required value(s)")
    for sheet, columns in OPTIONAL.items():
        if sheet not in wb.sheetnames:
            continue
        ws = wb[sheet]
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            warnings.append(f"{sheet} is empty")
            continue
        header = [str(value or "").strip() for value in rows[0]]
        missing = [column for column in columns if column not in header]
        if missing:
            errors.append(f"{sheet} is missing columns: {', '.join(missing)}")
            continue
        counts[sheet] = max(0, len(rows) - 1)
    wb.close()
    return B._dump({"ok": not errors, "errors": errors, "warnings": warnings, "counts": counts})
