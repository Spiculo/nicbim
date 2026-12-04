# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the two demo projects through the same `kimbim` commands an agent runs.

The point is a believable history, not a beautiful building: each stage is one version with a message an
architect would write, and each project ends with a design option and a milestone. If the live agents
misbehave in the demo, this script is the fallback; it is also the input of the end-to-end test.

    pixi run python tools/demo/build_demo_projects.py OUT_DIR [--push URL --owner ana]

Both projects are built from scratch (`project new`), so this also exercises the first-version path.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]


class Demo:
    def __init__(self, folder: pathlib.Path, quiet: bool = False):
        self.folder = folder
        self.quiet = quiet
        self.task = ""

    def run(self, *args: str, check: bool = True) -> dict:
        cmd = [sys.executable, "-m", "kimbim", "--project", str(self.folder), "--no-worker", "--json", *args]
        if self.task:
            cmd += ["--task", self.task]
        env = {**os.environ, "PYTHONPATH": str(ROOT / "python")}
        done = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=900, env=env)
        try:
            out = json.loads(done.stdout or "")
        except ValueError:
            out = {}
        if not isinstance(out, dict) or not out:
            raise SystemExit(f"kimbim {' '.join(args)} printed nothing usable (exit {done.returncode}):\n{done.stderr[-1000:]}")
        if check and not out.get("ok", True):
            raise SystemExit(f"kimbim {' '.join(args)} failed: {out.get('error')}\n{done.stderr[-1000:]}")
        return out

    def walls(self, level: str, lines: list[tuple[tuple[float, float], tuple[float, float]]]) -> list[str]:
        guids = []
        for (x0, y0), (x1, y1) in lines:
            out = self.run("create", "wall", "--level", level, "--start", f"[{x0},{y0}]", "--end", f"[{x1},{y1}]")
            guids += out.get("result", {}).get("guids", [])
        return guids

    def stage(self, title: str, summary: str, calls) -> str:
        """One task: the agent's writes in it, then one version when it finishes."""
        started = self.run("task", "start", "--title", title)
        self.task = started.get("result", {}).get("task", {}).get("id", "")
        try:
            calls()
        finally:
            out = self.run("task", "finish", "--task", self.task, "--summary", summary)
            self.task = ""
        version = out.get("result", {}).get("version", "")
        if isinstance(version, dict):
            version = version.get("id", "")
        if not self.quiet:
            print(f"  saved {version[:8]} {summary}")
        return version


def rectangle(x0: float, y0: float, x1: float, y1: float) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    return [((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))]


def casa_patio(out: pathlib.Path) -> pathlib.Path:
    """A one-storey courtyard house: 12 x 9 m, a court cut into the south side."""
    folder = out / "casa-patio"
    if folder.exists():
        raise SystemExit(f"{folder} exists; remove it first")
    print("casa-patio")
    d = Demo(folder)
    d.run("project", "new", "--name", "Casa Patio", "--agent-changes", "direct", "--message", "Site and level")

    def walls():
        d.walls("Level 1", rectangle(0, 0, 12, 9))
        d.walls("Level 1", [((0, 3.2), (3.4, 3.2)), ((3.4, 3.2), (3.4, 0))])

    d.stage("Walls on the ground floor", "Walls on the ground floor", walls)

    def shell():
        d.run("create", "slab", "--level", "Level 1", "--points", "[[0,0],[12,0],[12,9],[0,9]]")
        d.run("create", "roof", "--level", "Level 1", "--points", "[[-0.4,-0.4],[12.4,-0.4],[12.4,9.4],[-0.4,9.4]]",
              "--kind", "gable", "--pitch", "28", "--offset", "2.9")

    d.stage("Slab and roof", "Slab and a gable roof", shell)

    def rooms():
        for name, at in [("Living room", "[6,5]"), ("Kitchen", "[1.6,1.6]"), ("Bedroom", "[9,5]"), ("Court", "[1.7,7.6]")]:
            d.run("create", "room", "--level", "Level 1", "--at", at, "--name", name, check=False)
        walls = d.run("elements", "find", "--elements", "{\"kind\":\"wall\"}").get("result", {}).get("elements", [])
        for wall in walls[:3]:
            d.run("create", "opening", "--kind", "window", "--wall", wall["guid"], "--along", "1.6",
                  "--width", "1.4", "--height", "1.2", "--sill", "0.9", check=False)

    d.stage("Rooms and windows", "Rooms and windows", rooms)
    d.run("versions", "create-option", "--name", "Scheme B")

    def terrace():
        d.walls("Level 1", [((12, 6), (12, 9))])

    d.stage("Scheme B terrace", "Scheme B: a walled terrace", terrace)
    d.run("versions", "switch-option", "--name", "main")
    d.run("versions", "milestone-create", "--name", "concept-v1", "--message", "Concept design")

    def sheet():
        made = d.run("sheets", "create", "--title", "Ground floor", "--paper", "A3")
        number = made.get("result", {}).get("number", "A01")
        for drawing, scale in (("Level 1 Floor Plan", "50"), ("South Elevation", "100")):
            d.run("sheets", "place-drawing", "--sheet", number, "--drawing", drawing, "--scale", scale, check=False)

    d.stage("Sheet A01", "Ground floor sheet with the plan and the south elevation", sheet)
    return folder


def oficina_rambla(out: pathlib.Path) -> pathlib.Path:
    """A small two-storey office: 16 x 10 m, a core and a flat roof."""
    folder = out / "oficina-rambla"
    if folder.exists():
        raise SystemExit(f"{folder} exists; remove it first")
    print("oficina-rambla")
    d = Demo(folder)
    d.run("project", "new", "--name", "Oficina Rambla", "--agent-changes", "direct", "--message", "Site and level")
    d.run("levels", "add", "--name", "Level 2", "--elevation", "3.4")

    def ground():
        d.walls("Level 1", rectangle(0, 0, 16, 10))
        d.walls("Level 1", rectangle(6.5, 3.5, 9.5, 6.5))

    d.stage("Ground floor", "Ground floor walls and the core", ground)
    d.stage("Level 2 walls", "Level 2 walls", lambda: d.walls("Level 2", rectangle(0, 0, 16, 10)))

    def roof():
        d.run("create", "slab", "--level", "Level 2", "--points", "[[0,0],[16,0],[16,10],[0,10]]")
        d.run("create", "roof", "--level", "Level 2", "--points", "[[-0.3,-0.3],[16.3,-0.3],[16.3,10.3],[-0.3,10.3]]",
              "--kind", "flat", "--thickness", "0.4", "--offset", "2.9")

    d.stage("Slab and roof", "Floor slab and flat roof", roof)

    def rooms():
        for name, at in [("Studio", "[3,3]"), ("Meeting room", "[8,8]"), ("Office", "[12,4]")]:
            d.run("create", "room", "--level", "Level 1", "--at", at, "--name", name, check=False)

    d.stage("Rooms", "Rooms on the ground floor", rooms)
    d.run("versions", "milestone-create", "--name", "concept-v1", "--message", "Concept design")

    def sheet():
        made = d.run("sheets", "create", "--title", "Ground floor", "--paper", "A3")
        number = made.get("result", {}).get("number", "A01")
        for drawing, scale in (("Level 1 Floor Plan", "50"), ("South Elevation", "100")):
            d.run("sheets", "place-drawing", "--sheet", number, "--drawing", drawing, "--scale", scale, check=False)

    d.stage("Sheet A01", "Ground floor sheet with the plan and the south elevation", sheet)
    return folder


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build the two NicBim demo projects.")
    ap.add_argument("out", help="the folder the projects are written in")
    ap.add_argument("--push", default="", help="a NicGit server: create and push each project there")
    ap.add_argument("--owner", default="ana", help="the account that owns the pushed projects")
    ap.add_argument("--only", default="", help="casa-patio or oficina-rambla")
    args = ap.parse_args(argv)
    out = pathlib.Path(args.out).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    made = []
    if args.only in ("", "casa-patio"):
        made.append(casa_patio(out))
    if args.only in ("", "oficina-rambla"):
        made.append(oficina_rambla(out))
    for folder in made:
        if args.push:
            slug = folder.name
            done = subprocess.run([sys.executable, "-m", "kimbim", "nicgit", "create", f"{args.owner}/{slug}",
                                   "--project", str(folder), "--url", args.push, "--description", f"Demo: {slug}"],
                                  cwd=ROOT, capture_output=True, text=True)
            if done.returncode != 0:
                print(done.stderr or done.stdout, file=sys.stderr)
                return done.returncode
            print(done.stdout.strip())
    print(f"done: {', '.join(str(p) for p in made)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
