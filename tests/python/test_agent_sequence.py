# SPDX-License-Identifier: GPL-3.0-or-later
"""D411: the construction schedule's agent tools on the sample house. The pictures need the app binary."""
import shutil
import subprocess

import pytest

from kimbim.agent.catalogue import TOOLS

from test_agent_snapshot import needs_app, png_size, run, s  # noqa: F401  # the sample-house session fixture


def ok(s, tool, **args):  # noqa: F811
    r = run(s, tool, **args)
    assert r["ok"], r
    return r["result"]


def test_tools_are_registered():
    names = {n for n in TOOLS if n.startswith("sequence.")}
    assert names == {f"sequence.{n}" for n in ("list", "unscheduled", "add", "update", "delete", "assign", "unassign", "calendar",
                                               "generate", "import", "snapshot", "render")}
    assert {n for n in names if not TOOLS[n].writes} == {f"sequence.{n}" for n in ("list", "unscheduled", "snapshot", "render")}


def test_plan_by_task_number(s):  # noqa: F811
    assert ok(s, "sequence.list")["tasks"] == []
    assert ok(s, "sequence.add", name="Walls", days=5, start="2026-01-05")["code"] == "1"
    ok(s, "sequence.add", name="Windows", days=2, predecessors="1FS+1")
    n = ok(s, "sequence.assign", elements={"kind": "walls"}, task="1")["assigned"]
    assert n > 0
    r = ok(s, "sequence.update", task="1", days=6)
    assert (r["start"], r["finish"]) == ("2026-01-05", "2026-01-12")
    listed = ok(s, "sequence.list")
    assert [(t["name"], t["start"], t["elements"]) for t in listed["tasks"]] == [
        ("Walls", "2026-01-05", n), ("Windows", "2026-01-14", 0)]
    assert len(ok(s, "sequence.list", elements=True)["tasks"][0]["elements"]) == n
    assert ok(s, "sequence.calendar", workdays=[1, 2, 3, 4, 5, 6])["finish"] == "2026-01-14"
    assert ok(s, "sequence.unassign", elements={"kind": "walls"}, task="1")["unassigned"] == n
    assert not run(s, "sequence.update", task="7", days=1)["ok"]
    assert not run(s, "sequence.update", task="1", predecessors="2")["ok"]
    assert ok(s, "sequence.delete", tasks=["1", "2"])["deleted"] == 2


def test_a_dry_run_changes_nothing(s):  # noqa: F811
    assert run(s, "sequence.generate", start="2026-01-05", dry_run=True)["ok"]
    assert ok(s, "sequence.list")["tasks"] == []


def test_generate_covers_the_house(s):  # noqa: F811
    assert ok(s, "sequence.unscheduled")["count"] > 0
    n = ok(s, "sequence.generate", start="2026-01-05")["tasks"]
    assert len(ok(s, "sequence.list")["tasks"]) == n > 5
    assert ok(s, "sequence.unscheduled")["count"] == 0
    assert not run(s, "sequence.generate", start="2026-01-05")["ok"]
    assert ok(s, "sequence.generate", start="2026-02-02", replace=True)["tasks"] == n


def pixels(path):
    raw = subprocess.run([shutil.which("ffmpeg"), "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    return [raw[i:i + 3] for i in range(0, len(raw), 3)]


@pytest.mark.app
@needs_app
@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")
def test_pictures_of_the_works(s, tmp_path):  # noqa: F811
    ok(s, "sequence.generate", start="2026-01-05")
    listed = ok(s, "sequence.list")
    shots = {}
    for name, date in (("before", "2026-01-01"), ("first", "2026-01-05"), ("done", "2030-01-01")):
        r = ok(s, "sequence.snapshot", date=date, out=str(tmp_path / f"{name}.png"), size=[320, 240])
        assert png_size(r["path"]) == (320, 240)
        shots[name] = pixels(r["path"])
        assert (r["hidden"] == 0) == (name == "done")
    background = shots["before"][0]
    drawn = {k: sum(p != background for p in v) for k, v in shots.items()}
    assert drawn["done"] > drawn["first"] > drawn["before"]
    green = sum(p[1] > p[0] + 25 and p[1] > p[2] + 25 for p in shots["first"])
    assert green > 100  # what is being built has the construction colour
    video = tmp_path / "works.mp4"
    r = ok(s, "sequence.render", out=str(video), seconds=1, fps=10, size=[320, 240])
    assert video.stat().st_size > 0 and r["frames"] == 11
    assert r["start"] == listed["start"] and r["finish"] > listed["finish"]
