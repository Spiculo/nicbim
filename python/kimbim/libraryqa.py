# SPDX-License-Identifier: GPL-3.0-or-later
"""Library QA (W13.6): one report over every bundled and office object.

The report checks unique ids, the IFC4 class, the category, the default shape and the plan symbol.
It also reports the content hash (the object's version) and whether optional metadata carries a
licence and a version. Same protocol as app_bridge.
"""
from __future__ import annotations

from . import library, objects


def qa(include_office: bool = True) -> str:
    """Check every library object and return errors, warnings, categories and content hashes."""
    from . import app_bridge as B

    errors: list[str] = []
    warnings: list[str] = []
    seen: dict[str, object] = {}

    def check(obj, source: str) -> None:
        ref = obj.ref
        if ref in seen:
            errors.append(f"{source}: the id {ref!r} is used twice")
            return
        seen[ref] = obj
        try:
            obj.shape(obj.values(), all_anchors=True)
        except Exception as ex:  # noqa: BLE001 - a broken object is reported, never raised
            errors.append(f"{source} {ref}: {type(ex).__name__}: {ex}")
        if obj.category not in objects.CATEGORIES and obj.category != "office":
            errors.append(f"{source} {ref}: unknown category {obj.category!r}")
        ifc = obj.ifc.get("IFC4") or ()
        if not ifc or not str(ifc[0]).startswith("Ifc"):
            errors.append(f"{source} {ref}: no IFC4 class")
        if not obj.params:
            warnings.append(f"{source} {ref}: no parameters")
        if not obj.symbol:
            warnings.append(f"{source} {ref}: no plan symbol")
        if not obj.materials:
            warnings.append(f"{source} {ref}: no material slots")
        meta = getattr(obj, "meta", {}) or {}
        if not meta.get("licence"):
            warnings.append(f"{source} {ref}: no licence metadata")
        if not meta.get("version"):
            warnings.append(f"{source} {ref}: no version metadata")

    for obj in library.OBJECTS.values():
        check(obj, "bundled")
    if include_office:
        for entry in library._office.values():
            if isinstance(entry, objects.ObjectDef):
                check(entry, "office")
    categories: dict[str, int] = {}
    for obj in seen.values():
        categories[obj.category] = categories.get(obj.category, 0) + 1
    return B._dump({"ok": not errors, "count": len(seen), "errors": errors, "warnings": warnings,
                    "categories": dict(sorted(categories.items())),
                    "versions": {ref: obj.hash for ref, obj in sorted(seen.items())}})
