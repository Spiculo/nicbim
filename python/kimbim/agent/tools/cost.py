# SPDX-License-Identifier: GPL-3.0-or-later
"""Cost tools (5D, D412): the bill of quantities, its prices, its cost over the construction schedule and its IFC export."""
from __future__ import annotations

import json

from ... import costing as C
from ..catalogue import bridge, tool

_PRICE = {"type": "number", "minimum": 0}


@tool("cost.estimate", {"properties": {"elements": {
    "type": "boolean", "description": "Give the GlobalIds of each row's elements, not only how many (default false)."}}})
def cost_estimate(session, elements=False):
    """The bill of quantities: a row for each type with its quantity, price for one unit (labour, material, equipment,
    other) and cost, and the totals. The total is not complete while unpriced or unmeasured have something: say so."""
    r = bridge(C.cost_estimate)
    rows = []
    for row in r["rows"]:
        ids = {k: row[k] if elements else len(row[k]) for k in ("elements", "unmeasured")}
        rows.append({**row, **ids})
    return {k: rows if k == "rows" else r[k] for k in ("rows", "total", "totals", "unpriced", "unmeasured", "currency")}


@tool("cost.set_prices", {"properties": {
    "prices": {"type": "array", "minItems": 1, "items": {"type": "object", "required": ["type"], "additionalProperties": False,
               "properties": {
                   "type": {"type": "string", "description": "The type's name, as cost.estimate gives it."},
                   "unit": {"type": "string", "enum": list(C.UNITS), "description": "What the price is for."},
                   "labour": _PRICE, "material": _PRICE, "equipment": _PRICE, "other": _PRICE,
                   "rate": {**_PRICE, "description": "The whole price, when it is not split."}}}},
    "currency": {"type": "string", "description": "The project's currency (UYU, USD, EUR...); \"\" for none."}}}, writes=True)
def cost_set_prices(session, prices=(), currency=None):
    """Set the prices of types and the project's currency. The parts that are given change and the others stay. Use prices
    the user gave or approved: don't invent them."""
    if currency is not None:
        bridge(C.set_cost_currency, currency)
    if prices:
        bridge(C.set_cost_rates, json.dumps(list(prices)))
    r = bridge(C.cost_estimate)
    return {k: r[k] for k in ("total", "totals", "unpriced", "unmeasured", "currency")}


@tool("cost.over_time", {"properties": {"period": {"type": "string", "enum": list(C.PERIODS),
                                                   "description": "Default month."}}})
def cost_over_time(session, period="month"):
    """The cost of the works in each period of the construction schedule, and the sum up to it. unscheduled is the cost of
    the elements that no task builds: it is in no period."""
    r = bridge(C.cost_over_time, period)
    return {k: r[k] for k in ("periods", "total", "unscheduled", "currency")}


@tool("cost.export", {"required": ["path"], "properties": {
    "path": {"type": "string", "description": "The IFC file to write."},
    "name": {"type": "string", "description": "The name of the cost schedule (default Cost estimate)."}}})
def cost_export(session, path, name=""):
    """Write a copy of the model with the bill in it as an IfcCostSchedule: an item for each type with its quantity, price
    and elements. It needs an IFC4 model and does not change the open one."""
    r = bridge(C.export_cost_ifc, path, name)
    return {k: r[k] for k in ("path", "items", "total", "unpriced", "unmeasured")}
