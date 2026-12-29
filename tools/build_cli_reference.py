# SPDX-License-Identifier: GPL-3.0-or-later
"""Write web/docs/command-reference.md from the command line's own catalogue.

The page lists what `kimbim help --markdown` prints, grouped by subject. Text that only makes sense to
people who work on NicBim (decision numbers, comparisons with other programs) is removed on the way, and
the script fails if any of it is left.

Usage (in the pixi environment, from the repository root):
    python tools/build_cli_reference.py
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "web" / "docs" / "command-reference.md"

# In development, not part of the public manual.
SKIP_GROUPS = {"live", "app"}

# Heading -> command groups, in the order of the page.
SECTIONS: list[tuple[str, list[str]]] = [
    ("Projects and versions", ["project", "versions", "task"]),
    ("Levels and grids", ["levels"]),
    ("Create elements", ["create", "face", "void"]),
    ("Generated buildings", ["generator"]),
    ("Edit elements", ["elements", "selection", "layers", "parts", "paint"]),
    ("Walls", ["walls"]),
    ("Curtain walls", ["curtain"]),
    ("Roofs", ["roof"]),
    ("Foundations", ["foundation"]),
    ("Steel connections", ["steel"]),
    ("Trusses", ["truss"]),
    ("Reinforcement", ["rebar"]),
    ("Precast", ["precast"]),
    ("Rooms and areas", ["rooms", "areas"]),
    ("Library objects", ["objects", "library", "parameters"]),
    ("Models and assemblies", ["models", "assembly", "spool"]),
    ("Site", ["terrain", "site", "parcel"]),
    ("2D drawing and sketches", ["draft", "sketch", "worksheets", "modellines", "symbolic"]),
    ("Annotation", ["annotation", "keynotes", "matchline"]),
    ("Drawings and sheets", ["drawings", "sheets", "fonts", "deliver", "legend", "viewfilters", "scope"]),
    ("Schedules", ["schedules", "keys"]),
    ("Cost and construction sequence", ["cost", "sequence"]),
    ("Graphics and materials", ["graphics", "materials", "attributes", "classifications"]),
    ("Views and pictures", ["view", "views", "snapshot", "walkthrough", "measure"]),
    ("Import, export and links", ["import", "export", "exchange", "links", "underlays"]),
    ("Checks and issues", ["checks", "rules", "issues"]),
    ("MEP", ["mep", "hvac", "plumbing", "drainage", "electrical", "fire", "engineering"]),
    ("Structural analysis", ["structure", "results"]),
    ("Scripts and plugins", ["script", "visual", "plugins"]),
]

ROW = re.compile(r"^\| `(?P<tool>\w+)` \| `kimbim (?P<group>[\w-]+) (?P<verb>[\w-]+)` \| (?P<text>.*) \| (?P<writes>yes)? ?\|$")
ASIDE = re.compile(r"\s*\([^()]*\b(?:Archicad|Revit|[DW]\d+(?:\.\d+)?)\b[^()]*\)")
INTERNAL = re.compile(r"\b(?:Archicad|Revit|D\d{2,}|W\d+\.\d+|spike)\b")

INTRO = """---
description: Every kimbim command that reads or changes a project, grouped by subject.
section: Automate
order: 630
---

# Command reference

These commands read or change a project. AI agents use the same commands as tools. A tool's name joins
the two words with an underscore: `kimbim elements find` is `elements_find`.

To see the parameters of a command:

```bash
pixi run kimbim elements find --help
```

Every command that changes the model accepts `--dry-run`. It reports the changes and does not make them.
See [Command line](command-line.md) for the common options and for the commands that only people use.
"""


def clean(text: str) -> str:
    text = ASIDE.sub("", text)
    text = re.sub(r",? e\.g\.$", ".", text)  # the catalogue keeps the first sentence, cut at "e.g."
    text = text.replace("the architect", "you")
    return text.replace("<", "&lt;").strip()


def rows() -> dict[str, list[tuple[str, str, bool]]]:
    done = subprocess.run([sys.executable, "-m", "kimbim", "help", "--markdown"], capture_output=True, text=True,
                          encoding="utf-8", check=True)
    groups: dict[str, list[tuple[str, str, bool]]] = {}
    for line in done.stdout.splitlines():
        if not line.startswith("| `"):
            continue
        match = ROW.match(line)
        if not match:
            raise SystemExit(f"unexpected row: {line}")
        groups.setdefault(match["group"], []).append(
            (f"{match['group']} {match['verb']}", clean(match["text"]), bool(match["writes"])))
    return groups


def main() -> int:
    groups = rows()
    known = {group for _, names in SECTIONS for group in names}
    if missing := sorted(set(groups) - known - SKIP_GROUPS):
        raise SystemExit(f"add these command groups to SECTIONS: {', '.join(missing)}")

    out = [INTRO]
    count = 0
    for title, names in SECTIONS:
        listed = [row for name in names for row in groups.get(name, [])]
        if not listed:
            continue
        out.append(f"## {title}\n")
        out.append("| Command | What it does | Changes the model |\n|---|---|---|")
        for command, text, writes in listed:
            out.append(f"| `{command}` | {text} | {'Yes' if writes else ''} |")
            count += 1
        out.append("")
    page = "\n".join(out).rstrip() + "\n"

    if left := sorted({match.group(0) for match in INTERNAL.finditer(page)}):
        raise SystemExit(f"internal text left in the page: {', '.join(left)}")
    PAGE.write_text(page, encoding="utf-8")
    print(f"{count} commands. Output: {PAGE.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
