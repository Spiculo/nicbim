# SPDX-License-Identifier: GPL-3.0-or-later
"""W14.4: edit-latency budgets for move, edit, undo and drawing regeneration."""
import importlib.util
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]


def load():
    spec = importlib.util.spec_from_file_location("bench_edit", ROOT / "tools" / "bench_edit.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_edit_budgets_pass_and_fail():
    tool = load()
    limits = {"move_s": 0.1, "edit_s": 0.1, "undo_s": 0.1, "drawing_s": 2.0}
    good = {"move_s": 0.05, "edit_s": 0.08, "undo_s": 0.04, "drawing_s": 1.0}
    assert tool.problems(good, limits) == []
    bad = {**good, "move_s": 0.2, "drawing_s": 3.0}
    problems = tool.problems(bad, limits)
    assert any("move" in problem for problem in problems)
    assert any("drawing" in problem for problem in problems)
    assert tool.problems({"move_s": -1, "edit_s": 0, "undo_s": 0, "drawing_s": 0}, limits)


def test_the_cli_exposes_the_budgets():
    result = subprocess.run([sys.executable, str(ROOT / "tools" / "bench_edit.py"), "--help"],
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    for flag in ("--walls", "--move-limit", "--edit-limit", "--undo-limit", "--drawing-limit"):
        assert flag in result.stdout
