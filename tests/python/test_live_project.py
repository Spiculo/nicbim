# SPDX-License-Identifier: GPL-3.0-or-later
"""Live operations applied to a real versioned project (docs/23)."""

from __future__ import annotations

import json

import ifcopenshell
import pytest

from kimbim import app_bridge as b
from kimbim import live
from kimbim.live_project import LiveProject
from kimbim.records import canon


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture()
def live_folder(tmp_path):
    assert call("new_project", "Live project")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    wall = call("create_wall", level, wall_type, 0, 0, 5, 0, 3.0, "", "")["guid"]
    folder = tmp_path / "project"
    assert call("enable_versioning", str(folder), "Initial import")["ok"]
    return folder, wall


def changed_wall(record: bytes, name: str) -> bytes:
    data = json.loads(record)
    data["a"]["Name"] = name
    return canon(data)


def test_two_live_projects_apply_the_same_operation_to_the_same_hash(live_folder):
    folder, wall = live_folder
    a = LiveProject(folder)
    b = LiveProject(folder)
    before = dict(a.records)
    after = dict(before)
    after[f"o/{wall}"] = changed_wall(before[f"o/{wall}"], "Live wall")
    op = live.operation("o_1", a.state_hash(), before, after)
    assert a.apply(op) == []
    assert b.apply(op) == []
    assert a.state_hash() == b.state_hash()


def test_live_project_writes_a_model_and_a_checkpoint_commit(live_folder, tmp_path):
    folder, wall = live_folder
    project = LiveProject(folder, work=tmp_path / "session-work")
    before = dict(project.records)
    after = dict(before)
    after[f"o/{wall}"] = changed_wall(before[f"o/{wall}"], "Live wall")
    op = live.operation("o_1", project.state_hash(), before, after)
    assert project.apply(op) == []

    written = project.write_ifc(tmp_path / "live.ifc")
    model = ifcopenshell.open(str(written))
    assert model.by_guid(wall).Name == "Live wall"

    cid = project.checkpoint("live/session-1", "Live wall", author=("Tester", "test@example.com"))
    assert cid
    assert project.project.repo.current_branch() == "live/session-1"
    assert project.project.log("live/session-1", 1)[0].message.strip() == "Live wall"
    # A second checkpoint of the same state is the existing commit, not an error.
    assert project.checkpoint("live/session-1", "Again", author=("Tester", "test@example.com")) == cid
    # The app's own checkout is still on its option.
    from kimbim.project import Project

    assert Project.open(folder).repo.current_branch() == "main"
