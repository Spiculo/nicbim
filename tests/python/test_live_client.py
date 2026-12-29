# SPDX-License-Identifier: GPL-3.0-or-later
"""End-to-end test of the Python live client against the real relay binary."""

from __future__ import annotations

import time

import pytest

from kimbim import live_client
from kimbim.live_client import LiveConnection
from kimbim.records import canon


def rec(name: str, **attrs) -> bytes:
    return canon({"t": "IfcWall", "a": {"Name": name, **attrs}})


def wait_event(connection: LiveConnection, kind: str, timeout: float = 5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        for event in connection.poll_events(timeout=0.1):
            if event.kind == kind:
                return event
    raise AssertionError(f"no {kind} event within {timeout}s")


def test_two_clients_exchange_an_operation_presence_and_checkpoint(live_server):
    info = {"project": "studio/house", "option": "main", "base_commit": "base"}
    created = live_client.create_session(live_server, "test", "studio/house", "main", "base")
    records = {"o/a": rec("A")}
    a = LiveConnection(created["ws"], created["join_token"], created["session"], "p_1", info, records).start()
    b = LiveConnection(created["ws"], created["join_token"], created["session"], "p_2", info, records).start()
    try:
        wait_event(a, "peer_joined")

        op = a.send_op(records, {"o/a": rec("A", FireRating="60")})
        received = wait_event(b, "op")
        assert received.seq == 1
        assert received.op["op_id"] == op["op_id"]
        assert b.session.records["o/a"] == rec("A", FireRating="60")

        b.send_presence(selection=["a"])
        presence = wait_event(a, "presence")
        assert presence.author == "p_2"
        assert presence.data["selection"] == ["a"]

        b.send_checkpoint("deadbeef")
        checkpoint = wait_event(a, "checkpoint")
        assert checkpoint.data == {"commit": "deadbeef", "seq": 1}
    finally:
        a.close()
        b.close()


def test_close_tells_the_relay_that_the_peer_left(live_server):
    info = {"project": "studio/house", "option": "main", "base_commit": "base"}
    created = live_client.create_session(live_server, "test", "studio/house", "main", "base")
    records = {"o/a": rec("A")}
    a = LiveConnection(created["ws"], created["join_token"], created["session"], "p_1", info, records).start()
    b = LiveConnection(created["ws"], created["join_token"], created["session"], "p_2", info, records).start()
    try:
        wait_event(a, "peer_joined")
        a.close()
        left = wait_event(b, "peer_left")
        assert left.author == "p_1"
        assert "p_1" not in b.session.peers
    finally:
        b.close()


def test_token_can_come_from_the_environment_or_a_file(tmp_path, monkeypatch):
    monkeypatch.delenv("LIVE_TOKEN_FILE", raising=False)
    monkeypatch.setenv("LIVE_TOKEN", "env-token")
    assert live_client.resolve_token("") == "env-token"
    path = tmp_path / "token"
    path.write_text("file-token\n", encoding="utf-8")
    monkeypatch.setenv("LIVE_TOKEN_FILE", str(path))
    assert live_client.resolve_token("") == "file-token"
    assert live_client.resolve_token("explicit") == "explicit"


def test_create_session_reports_a_bad_token(live_server):
    with pytest.raises(live_client.LiveClientError, match="refused"):
        live_client.create_session(live_server, "wrong", "studio/house", "main", "base")
