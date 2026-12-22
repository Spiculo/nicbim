# SPDX-License-Identifier: GPL-3.0-or-later
"""Manufacturer packages (W13.5): one import format and a QA checklist.

A package is one JSON file: a manifest (manufacturer, product, version, licence, source) and a list
of `.nicobj` object definitions. `check_package` validates the manifest and every object with the
same rules the library uses. `import_package` writes the objects as `.nicobj` files into a library
folder and reloads the active office library. Same protocol as app_bridge: strings in, JSON out.
"""
from __future__ import annotations

import json
import os
import pathlib

from . import objects

FORMAT = "kimbim-package/1"
REQUIRED = ("manufacturer", "product", "version", "licence")


def _fail(message: str) -> str:
    from . import app_bridge as B

    return B._dump({"ok": False, "error": message})


def _dump(report: dict) -> str:
    from . import app_bridge as B

    return B._dump(report)


def _read(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle), None
    except OSError as ex:
        return None, f"could not read the package: {ex}"
    except ValueError as ex:
        return None, f"the package is not JSON: {ex}"


def _validate(data) -> tuple[list, list, list]:
    """(validated object definitions, errors, warnings) for a package's data."""
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(data, dict):
        return [], ["the package is a JSON object"], warnings
    if data.get("format") != FORMAT:
        errors.append(f"format must be {FORMAT!r}")
    for key in REQUIRED:
        value = data.get(key)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{key} is required")
    raw_objects = data.get("objects")
    if not isinstance(raw_objects, list) or not raw_objects:
        errors.append("the package needs at least one object")
        raw_objects = []
    definitions = []
    seen = set()
    for index, raw in enumerate(raw_objects, start=1):
        try:
            obj = objects.ObjectDef(raw, source="package", check=True)
        except Exception as ex:  # noqa: BLE001 - a bad object is reported, never raised
            errors.append(f"object {index}: {type(ex).__name__}: {ex}")
            continue
        if obj.key in seen:
            errors.append(f"object {index}: the id {obj.key!r} is used twice")
            continue
        seen.add(obj.key)
        definitions.append(obj)
        if not obj.symbol:
            warnings.append(f"{obj.key}: no plan symbol")
        if not obj.materials:
            warnings.append(f"{obj.key}: no material slots")
    return definitions, errors, warnings


def check_package(path: str) -> str:
    """Validate a manufacturer package and return a QA report: manifest, objects, errors and warnings."""
    data, error = _read(path)
    if error is not None:
        return _dump({"ok": False, "error": error, "errors": [error], "warnings": []})
    definitions, errors, warnings = _validate(data)
    return _dump({
        "ok": not errors,
        "format": data.get("format") if isinstance(data, dict) else "",
        "manufacturer": (data.get("manufacturer") or "") if isinstance(data, dict) else "",
        "product": (data.get("product") or "") if isinstance(data, dict) else "",
        "version": (data.get("version") or "") if isinstance(data, dict) else "",
        "licence": (data.get("licence") or "") if isinstance(data, dict) else "",
        "source": (data.get("source") or "") if isinstance(data, dict) else "",
        "count": len(definitions),
        "ids": [obj.key for obj in definitions],
        "errors": errors,
        "warnings": warnings,
    })


def install_pack(path: str, folder: str = "") -> str:
    """Import a package and record it in the project's content-pack registry with its licence. One
    undoable settings change for the registry; the files are written as `import_package` does."""
    from . import app_bridge as B
    from . import settings as S

    if B._model is None:
        return _fail("no model open")
    report = json.loads(check_package(path))
    if not report.get("ok"):
        return _dump(report)
    imported = json.loads(import_package(path, folder))
    if not imported.get("ok"):
        return _dump(imported)
    entry = {"manufacturer": report.get("manufacturer") or "",
             "product": report.get("product") or "",
             "version": report.get("version") or "",
             "licence": report.get("licence") or "",
             "source": report.get("source") or "",
             "ids": report.get("ids") or [],
             "folder": imported.get("folder") or folder}
    table = dict(S.current().get("content_packs") or {})
    table[str(path)] = entry

    def action():
        result = json.loads(S.set_project_settings(json.dumps({"content_packs": table})))
        if not result.get("ok"):
            raise ValueError(result.get("error") or "bad content pack")
        return 0, [], []

    try:
        result = B._run_settings(action)
    except Exception as ex:  # noqa: BLE001
        return _fail(f"{type(ex).__name__}: {ex}")
    return _dump({**result, "path": str(path), "entry": entry,
                  "imported": imported.get("imported") or [],
                  "skipped": imported.get("skipped") or []})


def content_packs() -> str:
    """The project's registered content packs with their licence and object ids."""
    from . import app_bridge as B
    from . import settings as S

    packs = [{"path": path, **entry}
             for path, entry in sorted((S.current().get("content_packs") or {}).items())]
    return B._dump({"ok": True, "packs": packs, "count": len(packs)})


def remove_pack(path: str) -> str:
    """Remove a content pack from the project registry; the files stay in the library. One undo step."""
    from . import app_bridge as B
    from . import settings as S

    if B._model is None:
        return _fail("no model open")
    table = dict(S.current().get("content_packs") or {})
    if str(path) not in table:
        return _fail("no such content pack")
    table.pop(str(path))

    def action():
        result = json.loads(S.set_project_settings(json.dumps({"content_packs": table})))
        if not result.get("ok"):
            raise ValueError(result.get("error") or "bad content packs")
        return 0, [], []

    try:
        result = B._run_settings(action)
    except Exception as ex:  # noqa: BLE001
        return _fail(f"{type(ex).__name__}: {ex}")
    return _dump({**result, "path": str(path)})


def import_package(path: str, folder: str = "") -> str:
    """Write a valid package's objects as `.nicobj` files into a library folder and reload the
    active office library when that folder is the active one. Existing identical files are skipped;
    a different object with the same id is refused."""
    from . import documents, library

    report = json.loads(check_package(path))
    if not report.get("ok"):
        return _dump(report)
    data, error = _read(path)
    if error is not None:
        return _fail(error)
    destination = folder or library._office_paths.get("folder") or str(documents.data_dir() / "library")
    try:
        os.makedirs(destination, exist_ok=True)
    except OSError as ex:
        return _fail(str(ex))
    imported, skipped, errors = [], [], []
    for raw in data.get("objects") or []:
        key = str(raw.get("id") or "")
        target = pathlib.Path(destination) / f"{key}.nicobj"
        text = objects.canonical(raw)
        if target.exists():
            try:
                existing = target.read_text(encoding="utf-8")
                same = objects.canonical(json.loads(existing)) == text
            except (OSError, ValueError):
                same = False
            if same:
                skipped.append(key)
            else:
                errors.append(f"{key}: the library already has a different object with that id")
            continue
        try:
            target.write_text(text, encoding="utf-8")
        except OSError as ex:
            errors.append(f"{key}: {ex}")
            continue
        imported.append(key)
    active = library._office_paths.get("folder") or ""
    reloaded = False
    if os.path.abspath(destination) == os.path.abspath(active):
        library.load_office(active, library._office_paths.get("files") or ())
        reloaded = True
    return _dump({"ok": not errors, "folder": destination, "imported": imported,
                  "skipped": skipped, "errors": errors, "reloaded": reloaded,
                  "ids": report.get("ids") or []})
