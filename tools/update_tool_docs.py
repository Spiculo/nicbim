# SPDX-License-Identifier: GPL-3.0-or-later
"""Write the agent tools again in the docs, after a tool or its description changed: the table of
docs/17-agent-tools.md, the number of tools, and web/docs/command-reference.md."""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "python"))

from kimbim.agent.catalogue import TOOLS  # noqa: E402
from kimbim.agent.cli import tools_markdown  # noqa: E402


def main() -> int:
    table = tools_markdown().strip().split("\n")
    path = ROOT / "docs" / "17-agent-tools.md"
    lines = path.read_text(encoding="utf-8").split("\n")
    start = end = next(i for i, line in enumerate(lines) if line.strip() == table[0])
    while end < len(lines) and lines[end].startswith("|"):
        end += 1
    lines[start:end] = table
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    for name in ("18-agent-tools-and-sessions.md", "22-moonshot-roadmap.md"):
        path = ROOT / "docs" / name
        text = re.sub(r"\b\d{3} tools\b", f"{len(TOOLS)} tools", path.read_text(encoding="utf-8"))
        path.write_text(text, encoding="utf-8", newline="\n")
    print(f"{len(TOOLS)} tools")
    return subprocess.run([sys.executable, str(ROOT / "tools" / "build_cli_reference.py")], check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
