# SPDX-License-Identifier: GPL-3.0-or-later
"""Global parameters (W1.3): named numeric project values usable in object formulas.

A global parameter is stored in the project settings (``global_parameters``) and merged into the
environment of every object formula, so a library object can write ``width / 600`` or
``wall_height * 2``. Parameter keys win over a global with the same name. Same protocol as app_bridge.
"""
from __future__ import annotations

import json
import math
import re

from . import app_bridge as B

KEY = "global_parameters"
_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
_RESERVED = {"i", "n", "pi", "and", "or", "not", "true", "false", "if"}


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _stored() -> dict:
    from . import settings

    data = settings.current().get(KEY) or {}
    return dict(data) if isinstance(data, dict) else {}


def global_parameters() -> str:
    """Every global parameter with its value."""
    return B._dump({"ok": True, "parameters": [{"name": name, "value": value}
                                               for name, value in sorted(_stored().items())]})


def set_global_parameter(name: str, value_json: str) -> str:
    """Create or replace a numeric global parameter. One undo step."""
    from . import settings

    name = (name or "").strip()
    if not _NAME.match(name) or name.lower() in _RESERVED:
        return _fail("a global parameter name starts with a letter and uses letters, digits or _")
    try:
        value = float(json.loads(value_json))
    except (TypeError, ValueError):
        return _fail("the global parameter value must be a number")
    if not math.isfinite(value):
        return _fail("the global parameter value must be finite")
    table = _stored()
    table[name] = value
    result = json.loads(settings.set_project_settings(json.dumps({KEY: table})))
    if not result.get("ok"):
        return _fail(result.get("error") or "could not save the global parameter")
    return B._dump({**result, "name": name, "value": value})


def delete_global_parameter(name: str) -> str:
    """Remove a global parameter. One undo step."""
    from . import settings

    table = _stored()
    if name not in table:
        return _fail("unknown global parameter")
    del table[name]
    result = json.loads(settings.set_project_settings(json.dumps({KEY: table})))
    if not result.get("ok"):
        return _fail(result.get("error") or "could not delete the global parameter")
    return B._dump(result)
