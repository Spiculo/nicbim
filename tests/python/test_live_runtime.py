# SPDX-License-Identifier: GPL-3.0-or-later
"""The app-side live runtime: local step, remote apply, reload and checkpoint."""

from __future__ import annotations

import json
import time

import pytest

from kimbim import app_bridge as B
from kimbim import documents as D
from kimbim import live_client
from kimbim import live_runtime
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

    assert {"live.start", "live.join", "live.status", "live.push", "live.pull", "live.stop",
            "live.checkpoint"} <= set(catalogue.TOOLS)


def test_a_dirty_but_unchanged_working_copy_does_not_stop_a_session(monkeypatch):
    monkeypatch.setattr(live_runtime.V, "_unversioned", lambda: True)
    monkeypatch.setattr(live_runtime.V, "save_version",
                        lambda message: json.dumps({"ok": False, "error": "nothing changed since the last version"}))
    live_runtime._save_before_live()

    monkeypatch.setattr(live_runtime.V, "save_version",
                        lambda message: json.dumps({"ok": False, "error": "the store is locked"}))
    with pytest.raises(live_runtime.LiveRuntimeError, match="locked"):
        live_runtime._save_before_live()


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

        edit = {}
        deadline = time.time() + 5
        while time.time() < deadline and not edit:
            result = json.loads(B.live_collab_pending())
            edit = result.get("ui", {}).get("live_edit", {})
            assert not result.get("ui", {}).get("reload"), "a rename must not reload the IFC"
            time.sleep(0.05)
        assert edit and edit["ok"], result
        assert B._model.by_guid(wall).Name == "Remote wall"
        assert json.loads(B.live_collab_status())["last_apply"] == "in_place"

        checkpoint = json.loads(B.live_collab_checkpoint("live/runtime", "Runtime wall"))
        assert checkpoint["ok"], checkpoint
        assert Project.open(folder).log("live/runtime", 1)[0].message.strip() == "Runtime wall"
    finally:
        B.live_collab_stop()
        if peer is not None:
            peer.close()


def test_a_concurrent_same_record_edit_converges_on_the_server_order(live_server, app_project):
    """A's own operation echo is the later one: the app model must keep the local value, not the remote one."""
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

        # Record A's edit so its debounce starts, but do not give it time to send yet.
        assert call("set_name", json.dumps([wall]), "Local wall")["ok"]
        json.loads(B.live_collab_pending())

        # B's rename reaches the relay first (seq 1).
        after = dict(base_records)
        after[f"o/{wall}"] = changed_wall(base_records[f"o/{wall}"], "Remote wall")
        peer.send_op(base_records, after)
        deadline = time.time() + 5
        while time.time() < deadline and peer.session.last_seq < 1:
            peer.poll_events(timeout=0.05)
        assert peer.session.last_seq >= 1

        # A's socket has the remote operation queued, but its runtime has not applied it to the model.
        deadline = time.time() + 5
        while time.time() < deadline and live_runtime._runtime.connection.session.last_seq < 1:
            time.sleep(0.01)
        assert live_runtime._runtime.connection.session.last_seq >= 1
        assert live_runtime._runtime.connection.session.state_hash() == peer.session.state_hash()

        # Let A's debounce expire; one poll applies B's op and sends A's (seq 2).
        time.sleep(0.5)
        result = json.loads(B.live_collab_pending())
        reload_path = result.get("ui", {}).get("reload", "")
        if reload_path:  # the window would do this; the fixed runtime should not need it
            assert json.loads(B.open_model(reload_path))["ok"]
            B.live_collab_reloaded()

        assert B._model.by_guid(wall).Name == "Local wall"
        conflicts = json.loads(B.live_collab_status())["conflicts"]
        assert any(conflict.get("kind") == "overwrite" for conflict in conflicts), conflicts

        # B's mirror applies A's later operation and matches A's ordered and project state.
        deadline = time.time() + 5
        while time.time() < deadline:
            peer.poll_events(timeout=0.05)
            if peer.session.state_hash() == live_runtime._runtime.connection.session.state_hash():
                break
        assert peer.session.state_hash() == live_runtime._runtime.connection.session.state_hash()
        assert live_runtime._runtime.project.state_hash() == peer.session.state_hash()
    finally:
        B.live_collab_stop()
        if peer is not None:
            peer.close()


def test_manual_mode_holds_both_directions_and_locks(live_server, app_project):
    folder, wall = app_project
    status = json.loads(B.live_collab_start(live_server, "test", "", "", "manual"))
    assert status["ok"] and status["active"] and status["mode"] == "manual", status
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

        assert call("set_name", json.dumps([wall]), "Manual local")["ok"]
        json.loads(B.live_collab_pending())
        json.loads(B.live_collab_pending())
        status = json.loads(B.live_collab_status())
        assert status["pending_out"] is True and wall in status["local_locks"], status
        locks = [event for event in peer.poll_events(timeout=0.5) if event.kind == "lock"]
        assert locks and wall in locks[-1].data["guids"], locks
        assert not [event for event in peer.poll_events(timeout=0.2) if event.kind == "op"]

        pushed = json.loads(B.live_collab_push())
        assert pushed["ok"] and pushed["pending_out"] is False and not pushed["local_locks"], pushed
        deadline = time.time() + 5
        received = None
        while time.time() < deadline and received is None:
            for event in peer.poll_events(timeout=0.05):
                if event.kind == "op" and event.author == status["peer"]:
                    received = event
        assert received is not None and "Manual local" in json.dumps(received.op)

        after = dict(peer.session.records)
        data = json.loads(after[f"o/{wall}"])
        data["a"]["Name"] = "Manual remote"
        after[f"o/{wall}"] = canon(data)
        peer.send_op(peer.session.records, after)
        deadline = time.time() + 5
        while time.time() < deadline and json.loads(B.live_collab_status()).get("pending_in") != 1:
            json.loads(B.live_collab_pending())
            time.sleep(0.05)
        status = json.loads(B.live_collab_status())
        assert status["pending_in"] == 1, status
        assert B._model.by_guid(wall).Name == "Manual local"

        pulled = json.loads(B.live_collab_pull())
        assert pulled["ok"] and pulled["pending_in"] == 0, pulled
        pending = json.loads(B.live_collab_pending())
        edit = pending.get("ui", {}).get("live_edit", {})
        assert edit and edit["ok"], pending
        assert not pending.get("ui", {}).get("reload"), "a manual pull must not reload the IFC"
        assert B._model.by_guid(wall).Name == "Manual remote"
        assert json.loads(B.live_collab_status())["last_apply"] == "in_place"

        peer.send_lock([wall], True)
        deadline = time.time() + 5
        while time.time() < deadline and not json.loads(B.live_collab_status()).get("locks"):
            json.loads(B.live_collab_pending())
            time.sleep(0.05)
        with pytest.raises(RuntimeError, match="locked by a live peer"):
            call("set_name", json.dumps([wall]), "Must not apply")
        assert B._model.by_guid(wall).Name == "Manual remote"
        peer.send_lock([wall], False)
    finally:
        B.live_collab_stop()
        if peer is not None:
            peer.close()


def test_a_remote_operation_flushes_an_unsent_local_edit(live_server, app_project):
    """A remote op must not overtake a local edit that is still inside the debounce."""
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

        assert call("set_name", json.dumps([wall]), "Immediate local")["ok"]
        # Observe the local edit once so the debounce starts, but do not wait for it.
        json.loads(B.live_collab_pending())

        after = dict(base_records)
        after[f"o/{wall}"] = changed_wall(base_records[f"o/{wall}"], "Remote immediate")
        peer.send_op(base_records, after)

        local = None
        deadline = time.time() + 5
        while time.time() < deadline:
            json.loads(B.live_collab_pending())
            for event in peer.poll_events(timeout=0.05):
                if event.kind == "op" and event.author == status["peer"]:
                    local = event
                    break
            if local is not None:
                break
        assert local is not None, "the local edit was not flushed before the remote op"
        assert "Immediate local" in json.dumps(local.op)
        assert B._model.by_guid(wall).Name == "Immediate local"
        deadline = time.time() + 5
        while time.time() < deadline:
            peer.poll_events(timeout=0.05)
            if peer.session.state_hash() == live_runtime._runtime.connection.session.state_hash():
                break
        assert peer.session.state_hash() == live_runtime._runtime.connection.session.state_hash()
        assert live_runtime._runtime.project.state_hash() == peer.session.state_hash()
    finally:
        B.live_collab_stop()
        if peer is not None:
            peer.close()
