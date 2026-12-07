# SPDX-License-Identifier: GPL-3.0-or-later
"""Live record deltas (docs/23, protocol/live-v0.md)."""

from __future__ import annotations

import pytest

from kimbim import live
from kimbim.records import canon


def rec(name: str, **attrs) -> bytes:
    return canon({"t": "IfcWall", "a": {"Name": name, **attrs}})


def test_build_delta_reports_added_modified_and_removed() -> None:
    before = {"o/a": rec("A"), "o/b": rec("B")}
    after = {"o/a": rec("A", FireRating="60"), "o/c": rec("C")}
    delta = live.build_delta(before, after)
    assert delta["format"] == live.FORMAT
    assert [change["key"] for change in delta["changes"]] == ["o/a", "o/b", "o/c"]
    assert delta["changes"][0]["base"] == {"t": "IfcWall", "a": {"Name": "A"}}
    assert delta["changes"][0]["next"]["a"]["FireRating"] == "60"
    assert delta["changes"][1]["next"] is None
    assert delta["changes"][2]["base"] is None


def test_build_delta_ignores_meta_and_unchanged_records() -> None:
    before = {"meta": b"{}", "o/a": rec("A")}
    after = {"meta": b"{}", "o/a": rec("A")}
    assert live.build_delta(before, after)["changes"] == []


def test_apply_delta_is_idempotent_and_clean() -> None:
    before = {"o/a": rec("A"), "o/b": rec("B")}
    after = {"o/a": rec("A", FireRating="60"), "o/c": rec("C")}
    delta = live.build_delta(before, after)
    applied, conflicts = live.apply_delta(before, delta)
    assert applied == after
    assert conflicts == []
    again, conflicts = live.apply_delta(applied, delta)
    assert again == after
    assert conflicts == []


def test_apply_delta_keeps_changes_to_different_records() -> None:
    base = {"o/a": rec("A"), "o/b": rec("B")}
    ours = {"o/a": rec("A", FireRating="60"), "o/b": rec("B")}
    theirs = {"o/a": rec("A"), "o/b": rec("B", FireRating="90")}
    applied, conflicts = live.apply_delta(ours, live.build_delta(base, theirs))
    assert applied["o/a"] == ours["o/a"]
    assert applied["o/b"] == theirs["o/b"]
    assert conflicts == []


def test_apply_delta_uses_last_writer_on_the_same_record() -> None:
    base = {"o/a": rec("A")}
    ours = {"o/a": rec("A", FireRating="60")}
    theirs = {"o/a": rec("A", FireRating="90")}
    applied, conflicts = live.apply_delta(ours, live.build_delta(base, theirs))
    assert applied["o/a"] == theirs["o/a"]
    assert conflicts == [{"key": "o/a", "kind": "overwrite"}]


def test_apply_delta_delete_wins_over_an_edit() -> None:
    base = {"o/a": rec("A")}
    ours = {"o/a": rec("A", FireRating="60")}
    theirs = {}
    applied, conflicts = live.apply_delta(ours, live.build_delta(base, theirs))
    assert "o/a" not in applied
    assert conflicts == [{"key": "o/a", "kind": "delete_wins"}]


def test_apply_delta_rejects_bad_payloads() -> None:
    with pytest.raises(live.DeltaError):
        live.apply_delta({}, {"format": "wrong", "changes": []})
    with pytest.raises(live.DeltaError):
        live.apply_delta({}, {"format": live.FORMAT, "changes": [{"key": "meta"}]})
    with pytest.raises(live.DeltaError):
        live.apply_delta(
            {},
            {
                "format": live.FORMAT,
                "changes": [
                    {"key": "o/a", "base": None, "next": None},
                    {"key": "o/a", "base": None, "next": None},
                ],
            },
        )


def test_operation_envelope_round_trips() -> None:
    before = {"o/a": rec("A")}
    after = {"o/a": rec("A", FireRating="60")}
    op = live.operation("o_1", "b3:abc", before, after)
    assert op["kind"] == "record.delta"
    applied, conflicts = live.apply_operation(before, op)
    assert applied == after
    assert conflicts == []
