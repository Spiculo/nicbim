# SPDX-License-Identifier: GPL-3.0-or-later
"""Client-side live session state (docs/23)."""

from __future__ import annotations

import pytest

from kimbim import live
from kimbim.live_session import LiveSession, LiveSessionError
from kimbim.records import canon


def rec(name: str, **attrs) -> bytes:
    return canon({"t": "IfcWall", "a": {"Name": name, **attrs}})


def session(records=None) -> LiveSession:
    return LiveSession(
        "s_1",
        "p_1",
        {"project": "studio/house", "option": "main", "base_commit": "base"},
        records or {"o/a": rec("A")},
    )


def op(seq: int, author: str, before: dict, after: dict, op_id: str = "op") -> dict:
    return {"type": "op", "seq": seq, "author": author, "op": live.operation(op_id, "base", before, after)}


def test_welcome_applies_replay_in_order() -> None:
    base = {"o/a": rec("A")}
    one = live.operation("o_1", "base", base, {"o/a": rec("A", FireRating="60")})
    two = live.operation("o_2", "base", {"o/a": rec("A", FireRating="60")},
                         {"o/a": rec("A", FireRating="90")})
    s = session(base)
    events = s.join({
        "type": "welcome", "session": "s_1", "seq": 2, "peers": ["p_1", "p_2"],
        "info": s.info, "checkpoint": None, "resync_required": False,
        "replay": [{"seq": 1, "author": "p_2", "op": one}, {"seq": 2, "author": "p_2", "op": two}],
    })
    assert s.last_seq == 2
    assert s.peers == ["p_1", "p_2"]
    assert [e.seq for e in events] == [1, 2]
    assert s.records["o/a"] == rec("A", FireRating="90")


def test_welcome_requires_resync_when_replay_is_incomplete() -> None:
    s = session()
    with pytest.raises(LiveSessionError, match="resync"):
        s.join({
            "type": "welcome", "session": "s_1", "seq": 3, "peers": ["p_1"],
            "info": s.info, "checkpoint": {"commit": "abc", "seq": 1},
            "resync_required": True, "replay": [],
        })


def test_operation_gap_is_refused() -> None:
    s = session()
    before = {"o/a": rec("A")}
    after = {"o/a": rec("A", FireRating="60")}
    with pytest.raises(LiveSessionError, match="expected 1"):
        s.apply(op(2, "p_2", before, after))


def test_duplicate_sequence_is_ignored() -> None:
    s = session()
    before = {"o/a": rec("A")}
    after = {"o/a": rec("A", FireRating="60")}
    first = s.apply(op(1, "p_2", before, after))[0]
    again = s.apply(op(1, "p_2", before, after))[0]
    assert first.kind == "op"
    assert again.kind == "duplicate"
    assert s.last_seq == 1


def test_local_operation_updates_the_mirror_and_echo_is_idempotent() -> None:
    s = session()
    before = dict(s.records)
    after = {"o/a": rec("A", FireRating="60")}
    local = s.local_operation("o_1", before, after)
    assert s.records == after
    echo = s.apply({"type": "op", "seq": 1, "author": "p_1", "op": local})[0]
    assert echo.kind == "op"
    assert s.records == after
    assert s.last_seq == 1


def test_presence_and_checkpoint_do_not_touch_records() -> None:
    s = session()
    records = dict(s.records)
    events = s.apply({"type": "presence", "peer": "p_2", "presence": {"selection": ["a"]}})
    assert events[0].kind == "presence"
    assert s.records == records
    message = s.checkpoint_message("abc")
    assert message["commit"] == "abc" and message["seq"] == 0
    events = s.apply({"type": "checkpoint", "commit": "def", "seq": 0})
    assert events[0].kind == "checkpoint"
    assert s.checkpoint == {"commit": "def", "seq": 0}
    assert s.records == records


def test_error_message_raises() -> None:
    with pytest.raises(LiveSessionError, match="bad token"):
        session().apply({"type": "error", "code": "bad_token", "message": "bad token"})
