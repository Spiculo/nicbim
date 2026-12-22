# SPDX-License-Identifier: GPL-3.0-or-later
"""Plugins / add-ons (D212, doc 14 §20): user Python files in the app's `plugins` folder.

A plugin is a `.py` file in `<app data>/plugins`; it may define `register(api)`, where `api` is the
`kimbim.app_bridge` module (the same functions the app and the agent use). Files run when the app
starts and when Help > Plugins > Reload is pressed; an error in one is reported without stopping the
others.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import runpy
import shutil

from . import app_bridge as B

_loaded: dict[str, dict] = {}


def folder() -> pathlib.Path:
    from . import documents

    return documents.plugin_root()


def plugins_folder() -> str:
    """The plugins folder (created if needed)."""
    path = folder()
    path.mkdir(parents=True, exist_ok=True)
    return B._dump({"ok": True, "folder": str(path)})


def plugins_state() -> str:
    """The plugin files and whether the last load succeeded."""
    path = folder()
    files = sorted(path.glob("*.py")) if path.is_dir() else []
    out = []
    for f in files:
        state = _loaded.get(f.name, {})
        out.append({"name": f.name, "path": str(f), "loaded": state.get("ok") is True,
                    "error": state.get("error", "")})
    return B._dump({"ok": True, "folder": str(path), "plugins": out})


def _disabled_entries() -> set[str]:
    return {str(entry.get("entry") or "") for entry in _read_registry().values()
            if entry.get("enabled") is False}


def load_plugins() -> str:
    """Run every enabled plugin file, in name order; failures are reported but do not stop the rest."""
    path = folder()
    path.mkdir(parents=True, exist_ok=True)
    _loaded.clear()
    disabled = _disabled_entries()
    plugins, errors = [], []
    for f in sorted(path.glob("*.py")):
        if f.name in disabled:
            continue
        try:
            namespace = runpy.run_path(str(f), run_name=f"kimbim_plugin_{f.stem}")
            register = namespace.get("register")
            if callable(register):
                register(B)
            _loaded[f.name] = {"ok": True, "error": ""}
            plugins.append({"name": f.name, "path": str(f), "ok": True, "error": ""})
        except Exception as ex:  # a plugin must not take the others (or the app) down
            message = f"{type(ex).__name__}: {ex}"
            _loaded[f.name] = {"ok": False, "error": message}
            errors.append({"name": f.name, "path": str(f), "ok": False, "error": message})
    return B._dump({"ok": True, "folder": str(path), "plugins": plugins, "errors": errors})


# ---------------------------------------------------------------- registry (W11.7)

REGISTRY = "registry.json"


def _registry_path() -> pathlib.Path:
    return folder() / REGISTRY


def _read_registry() -> dict:
    path = _registry_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_registry(table: dict) -> None:
    path = _registry_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(table, indent=2, sort_keys=True), encoding="utf-8")


def _sha256(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def install_plugin(path: str, name: str = "", version: str = "1.0",
                   permissions_json: str = "[]") -> str:
    """Copy a plugin into the plugins folder and record its hash. One app-level change."""
    source = pathlib.Path(str(path)).expanduser()
    if not source.exists():
        return B._dump({"ok": False, "error": f"{path} does not exist"})
    folder().mkdir(parents=True, exist_ok=True)
    try:
        permissions = json.loads(permissions_json or "[]")
        if not isinstance(permissions, list):
            raise ValueError
    except (TypeError, ValueError):
        return B._dump({"ok": False, "error": "permissions must be a list of names"})
    manifest = {}
    if source.is_dir():
        manifest_path = source / "plugin.json"
        if not manifest_path.is_file():
            return B._dump({"ok": False, "error": "a plugin folder needs plugin.json"})
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as ex:
            return B._dump({"ok": False, "error": f"bad plugin.json: {ex}"})
        name = (name or manifest.get("name") or source.name).strip()
        version = str(version or manifest.get("version") or "1.0")
        permissions = manifest.get("permissions") or permissions
        target_dir = folder() / name
        shutil.copytree(source, target_dir, dirs_exist_ok=True)
        entry_name = str(manifest.get("entry") or "")
        entry_path = target_dir / entry_name
    else:
        if source.suffix.lower() != ".py":
            return B._dump({"ok": False, "error": "a plugin is a .py file or a folder with plugin.json"})
        name = (name or source.stem).strip()
        entry_path = folder() / source.name
        shutil.copy2(source, entry_path)
    if not name:
        return B._dump({"ok": False, "error": "the plugin needs a name"})
    if not entry_path.is_file() or entry_path.suffix.lower() != ".py":
        return B._dump({"ok": False, "error": "the plugin entry is not a .py file"})
    table = _read_registry()
    table[name] = {"name": name, "version": version, "entry": str(entry_path.relative_to(folder())),
                   "permissions": [str(p) for p in permissions], "source": str(source),
                   "sha256": _sha256(entry_path), "enabled": True}
    _write_registry(table)
    return B._dump({"ok": True, "name": name, "version": version, "entry": table[name]["entry"],
                    "sha256": table[name]["sha256"]})


def plugin_registry() -> str:
    """Installed plugins with their hash check and enabled state."""
    table = _read_registry()
    out = []
    registered = set()
    for name, entry in table.items():
        entry_name = str(entry.get("entry") or "")
        registered.add(entry_name)
        path = folder() / entry_name
        verified = path.is_file() and _sha256(path) == entry.get("sha256")
        out.append({"name": name, "version": entry.get("version") or "",
                    "entry": entry_name, "permissions": entry.get("permissions") or [],
                    "enabled": bool(entry.get("enabled", True)), "verified": verified,
                    "unregistered": False,
                    "error": "" if verified else "the file changed or is missing"})
    path = folder()
    if path.is_dir():
        for f in sorted(path.glob("*.py")):
            if f.name in registered:
                continue
            out.append({"name": f.stem, "version": "", "entry": f.name, "permissions": [],
                        "enabled": True, "verified": False, "unregistered": True,
                        "error": "not installed through the registry"})
    return B._dump({"ok": True, "plugins": out})


def set_plugin_enabled(name: str, enabled="true") -> str:
    """Enable or disable an installed plugin."""
    table = _read_registry()
    if name not in table:
        return B._dump({"ok": False, "error": "unknown plugin"})
    on = str(enabled).strip().lower() in ("1", "true", "yes", "on")
    table[name]["enabled"] = on
    _write_registry(table)
    return B._dump({"ok": True, "name": name, "enabled": on})


def uninstall_plugin(name: str) -> str:
    """Remove an installed plugin's file and registry entry."""
    table = _read_registry()
    entry = table.pop(name, None)
    if entry is None:
        return B._dump({"ok": False, "error": "unknown plugin"})
    path = folder() / str(entry.get("entry") or "")
    if path.is_file():
        path.unlink()
    _write_registry(table)
    return B._dump({"ok": True, "name": name})


def verify_plugins() -> str:
    """Check every installed plugin's hash; errors list the changed or missing files."""
    data = json.loads(plugin_registry())
    bad = [p for p in data.get("plugins", []) if not p.get("verified")]
    return B._dump({"ok": not bad, "plugins": data.get("plugins", []),
                    "errors": [f"{p['name']}: {p['error']}" for p in bad]})
