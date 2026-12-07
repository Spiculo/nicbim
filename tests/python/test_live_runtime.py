# SPDX-License-Identifier: GPL-3.0-or-later
"""The app-side live runtime: local step, remote apply, reload and checkpoint."""

from __future__ import annotations

import json
import time

import pytest

from kimbim import app_bridge as B
from kimbim import documents as D
from kimbim import live_client
from kimbim.live_client import LiveConnection
from kimbim.project import Project
from kimbim.records import canon


def call(fn, *args):
    return json.loads(getattr(B, fn)(*args))


def changed_wall(record: bytes, name: str) -> bytes:
    data = json.loads(record)
    data["a"]["Name"] = name
    return canon(data)


def test_live_tools_are_in_the_catalogue():
    from kimbim.agent import catalogue

    assert {"live.start", "live.join", "live.status", "live.stop", "live.checkpoint"} <= set(catalogue.TOOLS)


@pytest.fixture()
def app_project(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "_data_dir", tmp_path / "data")
    assert call("new_project", "Runtime project")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    wall = call("create_wall", level, wall_type, 0, 0, 5, 0, 3.0, "", "")["guid"]
    folder = tmp_path / "project"
    assert call("enable_versioning", str(folder), "Initial import")["ok"]
    return folder, wall


def test_runtime_sends_a_local_step_applies_a_remote_one_and_checkpoints(live_server, app_project):
    folder, wall = app_project
    status = json.loads(B.live_collab_start(live_server, "test"))
    assert status["ok"] and status["active"], status
    peer = None
    try:
        info = {"project": status["project"], "option": status["option"], "base_commit": status["base_commit"]}
        base_records = Project.open(folder)._records(status["base_commit"])
        peer = LiveConnection(
            live_client.ws_url(live_server), status["join_token"], status["session"], "p_2", info, base_records
        ).start()

        deadline = time.time() + 5
        while time.time() < deadline and "p_2" not in status.get("peers", []):
            status = json.loads(B.live_collab_pending())
            time.sleep(0.05)
        assert "p_2" in status["peers"], status

        assert call("set_name", json.dumps([wall]), "Runtime wall")["ok"]
        local = None
        deadline = time.time() + 5
        while time.time() < deadline and local is None:
            json.loads(B.live_collab_pending())
            for event in peer.poll_events(timeout=0.05):
                if event.kind == "op":
                    local = event
                    break
        assert local is not None
        assert local.author == status["peer"]
        assert "Runtime wall" in json.dumps(local.op)

        after = dict(base_records)
        after[f"o/{wall}"] = changed_wall(base_records[f"o/{wall}"], "Remote wall")
        peer.send_op(base_records, after)

        reload_path = ""
        deadline = time.time() + 5
        while time.time() < deadline and not reload_path:
            result = json.loads(B.live_collab_pending())
            reload_path = result.get("ui", {}).get("reload", "")
            time.sleep(0.05)
        assert reload_path, result
        assert json.loads(B.open_model(reload_path))["ok"]
        B.live_collab_reloaded()
        assert B._model.by_guid(wall).Name == "Remote wall"

        checkpoint = json.loads(B.live_collab_checkpoint("live/runtime", "Runtime wall"))
        assert checkpoint["ok"], checkpoint
        assert Project.open(folder).log("live/runtime", 1)[0].message.strip() == "Runtime wall"
    finally:
        B.live_collab_stop()
        if peer is not None:
            peer.close()
