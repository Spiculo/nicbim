# SPDX-License-Identifier: GPL-3.0-or-later
"""Edit-latency benchmark (W14.4): move, edit, undo and drawing regeneration.

Run it through `pixi run bench-edit`. The defaults are budgets for a small model: 100 ms for a move,
a property edit and an undo, and 2 s for regenerating a plan after a change. Override them with
`--move-limit`, `--edit-limit`, `--undo-limit` and `--drawing-limit`.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "python"))

DEFAULTS = {"move_s": 0.10, "edit_s": 0.10, "undo_s": 0.10, "drawing_s": 2.0}


def call(fn, *args):
    return json.loads(getattr(__import__("kimbim.app_bridge", fromlist=["x"]), fn)(*args))


def problems(report: dict, limits: dict) -> list[str]:
    """Why a report fails its budgets, or []."""
    out = []
    for key, label in (("move_s", "move"), ("edit_s", "edit"), ("undo_s", "undo"),
                       ("drawing_s", "drawing regeneration")):
        value = float(report.get(key, -1))
        limit = float(limits.get(key, 0))
        if value < 0:
            out.append(f"{label} was not measured")
        elif value > limit:
            out.append(f"{label} {value:.3f}s exceeds {limit:.3f}s")
    return out


def measure(walls: int) -> dict:
    from kimbim import app_bridge as B

    def bridge(fn, *args):
        return json.loads(getattr(B, fn)(*args))

    assert bridge("new_project", "Edit benchmark")["ok"]
    level = bridge("storeys")["storeys"][0]["guid"]
    wall_type = bridge("wall_types")["types"][0]["guid"]
    wall = bridge("create_wall", level, wall_type, 0, 0, 4, 0, 3.0)["guid"]
    for i in range(1, walls):
        bridge("create_wall", level, wall_type, i * 5.0, 0, i * 5.0 + 4, 0, 3.0)
    assert bridge("create_drawings")["ok"]
    plan = next(d for d in bridge("drawings")["drawings"] if d["kind"] == "plan")["guid"]
    bridge("generate_drawing", plan, "")  # warm the drawing cache

    report = {}
    started = time.perf_counter()
    assert bridge("move_elements", json.dumps([wall]), "0.5", "0")["ok"]
    report["move_s"] = round(time.perf_counter() - started, 4)
    started = time.perf_counter()
    assert bridge("undo")["ok"]
    report["undo_s"] = round(time.perf_counter() - started, 4)

    started = time.perf_counter()
    assert bridge("set_property", json.dumps([wall]), "Pset_WallCommon", "IsExternal",
                  json.dumps(True))["ok"]
    report["edit_s"] = round(time.perf_counter() - started, 4)
    assert bridge("undo")["ok"]

    assert bridge("move_elements", json.dumps([wall]), "0.25", "0")["ok"]
    started = time.perf_counter()
    generated = bridge("generate_drawing", plan, "")
    report["drawing_s"] = round(time.perf_counter() - started, 4)
    assert generated["ok"], generated
    assert bridge("undo")["ok"]
    report["walls"] = walls
    report["elements"] = len(bridge("elements")["elements"]) if "elements" in dir(B) else walls
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--walls", type=int, default=200, help="walls in the benchmark model")
    parser.add_argument("--move-limit", type=float, default=DEFAULTS["move_s"])
    parser.add_argument("--edit-limit", type=float, default=DEFAULTS["edit_s"])
    parser.add_argument("--undo-limit", type=float, default=DEFAULTS["undo_s"])
    parser.add_argument("--drawing-limit", type=float, default=DEFAULTS["drawing_s"])
    args = parser.parse_args()
    if args.walls < 1:
        parser.error("--walls must be positive")
    limits = {"move_s": args.move_limit, "edit_s": args.edit_limit,
              "undo_s": args.undo_limit, "drawing_s": args.drawing_limit}
    report = measure(args.walls)
    failed = problems(report, limits)
    print(json.dumps({"ok": not failed, "timings": report, "limits": limits, "problems": failed}))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
