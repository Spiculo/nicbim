# SPDX-License-Identifier: GPL-3.0-or-later
"""Project rules (D413): the limits of a building code or an office, that checks.run and the app check."""
from __future__ import annotations

import json

from ... import rules as R
from ..catalogue import bridge, tool

_FIELD = {"type": "object", "required": ["source", "name"], "properties": {
    "source": {"type": "string", "enum": ["measure", "quantity", "property", "attribute", "info"]},
    "name": {"type": "string", "description": "As rules.fields gives it; for a property, its name."},
    "pset": {"type": "string", "description": "A property's property set."}}}
_VALUE = {"description": "The limit: m, m2, m3 or % for a measured field, else text or true/false."}
_OP = {"type": "string", "enum": list(R.OPS)}


@tool("rules.fields", {"properties": {}})
def rules_fields(session):
    """What a rule can ask of each subject (rooms, doors, stairs, building...): its fields, with their kind (length in m,
    area in m2, percent, count or text)."""
    return {"subjects": bridge(R.rule_choices)["subjects"], "ops": list(R.OPS)}


@tool("rules.list", {"properties": {}})
def rules_list(session):
    """The project's rules by name. checks.run with "rules" checks them."""
    return {"rules": R._stored()}


@tool("rules.set", {"required": ["name", "subject", "field", "op"], "properties": {
    "name": {"type": "string", "description": "A rule with this name is replaced."},
    "subject": {"description": "A subject of rules.fields, or {\"classes\": [\"IfcCovering\"]}."},
    "field": {**_FIELD, "description": "What is measured or read."}, "op": _OP, "value": _VALUE,
    "when": {"type": "array", "description": "Conditions that pick the elements; all must hold.", "items": {
        "type": "object", "required": ["field", "op"], "properties": {"field": _FIELD, "op": _OP, "value": _VALUE}}},
    "severity": {"type": "string", "enum": list(R.SEVERITIES), "description": "Default error."},
    "reference": {"type": "string", "description": "The article or document the limit comes from."},
    "enabled": {"type": "boolean"}}}, writes=True)
def rules_set(session, name, subject, field, op, value=None, when=(), severity="error", reference="", enabled=True):
    """Add or replace a rule: every element of the subject (that meets `when`) must have field op value. Use limits the
    user gave or an official text they approved: don't write a limit from memory."""
    rule = {"subject": subject, "when": list(when), "field": field, "op": op, "severity": severity,
            "reference": reference, "enabled": enabled}
    if value is not None:
        rule["value"] = value
    bridge(R.save_rule, name, json.dumps(rule), name)
    return {"name": name, "rule": R._stored()[name.strip()]}


@tool("rules.delete", {"required": ["name"], "properties": {"name": {"type": "string"}}}, writes=True)
def rules_delete(session, name):
    """Delete a rule of the project."""
    bridge(R.delete_rule, name)
    return {"rules": list(R._stored())}


@tool("rules.import", {"required": ["path"], "properties": {"path": {"type": "string"}}}, writes=True)
def rules_import(session, path):
    """Add the rules of a file made with rules.export. One with the name of a rule there is takes its place."""
    return {"imported": bridge(R.import_rules, path)["rules"], "rules": list(R._stored())}


@tool("rules.export", {"required": ["path"], "properties": {"path": {"type": "string"}}})
def rules_export(session, path):
    """Write the project's rules as a JSON file, for another project."""
    r = bridge(R.export_rules, path)
    return {k: r[k] for k in ("path", "rules")}
