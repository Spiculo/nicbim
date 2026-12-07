# SPDX-License-Identifier: GPL-3.0-or-later
"""A real record delta travels through the relay, lands in a project, writes IFC and a checkpoint."""

from __future__ import annotations

import json
import time

import ifcopenshell
import pytest

from kimbim import app_bridge as b
from kimbim import live, live_client
from kimbim.live_client import LiveConnection
from kimbim.live_project import LiveProject
from kimbim.records import canon


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def changed_wall(record: bytes, name: str) -> bytes:
    data = json.loads(record)
    data["a"]["Name"] = name
    return canon(data)


def wait_event(connection: LiveConnection, kind: str, timeout: float = 5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        for event in connection.poll_events(timeout=0.1):
            if event.kind == kind:
                return event
    raise AssertionError(f"no {kind} event within {timeout}s")


@pytest.fixture()
def live_project(tmp_path):
    assert call("new_project", "Live e2e")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    wall = call("create_wall", level, wall_type, 0, 0, 5, 0, 3.0, "", "")["guid"]
    folder = tmp_path / "project"
    assert call("enable_versioning", str(folder), "Initial import")["ok"]
    return folder, wall, tmp_path


def test_an_operation_travels_from_one_project_to_the_other(live_server, live_project):
    folder, wall, tmp_path = live_project
    a = LiveProject(folder, work=tmp_path / "work-a")
    b = LiveProject(folder, work=tmp_path / "work-b")
    info = {"project": "studio/house", "option": "main", "base_commit": a.project.repo.head()}
    created = live_client.create_session(live_server, "test", "studio/house", "main", info["base_commit"])
    a_conn = LiveConnection(created["ws"], created["join_token"], created["session"], "p_1", info, a.records).start()
    b_conn = LiveConnection(created["ws"], created["join_token"], created["session"], "p_2", info, b.records).start()
    try:
        wait_event(a_conn, "peer_joined")

        before = dict(a.records)
        after = dict(before)
        after[f"o/{wall}"] = changed_wall(before[f"o/{wall}"], "Live wall")
        a_conn.send_op(before, after)

        event = wait_event(b_conn, "op")
        assert b.apply(event.op) == []
        assert b.state_hash() == a_conn.session.state_hash()

        written = b.write_ifc(tmp_path / "received.ifc")
        assert ifcopenshell.open(str(written)).by_guid(wall).Name == "Live wall"

        cid = b.checkpoint("live/e2e", "Live wall", author=("Tester", "test@example.com"))
        assert cid
        assert b.project.log("live/e2e", 1)[0].message.strip() == "Live wall"
    finally:
        a_conn.close()
        b_conn.close()
