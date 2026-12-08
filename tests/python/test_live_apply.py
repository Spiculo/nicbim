# SPDX-License-Identifier: GPL-3.0-or-later
"""Incremental live apply: record changes update the open model in place."""

from __future__ import annotations

import json

import pytest

from kimbim import app_bridge as B
from kimbim import documents as D
from kimbim import live
from kimbim import records
from kimbim.records import canon


def call(fn, *args):
    return json.loads(getattr(B, fn)(*args))


@pytest.fixture()
def wall(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "_data_dir", tmp_path / "data")
    assert call("new_project", "Incremental apply")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    guid = call("create_wall", level, wall_type, 0, 0, 5, 0, 3.0, "", "")["guid"]
    return level, wall_type, guid


def rooted(recs: dict[str, bytes]) -> dict[str, bytes]:
    return {key: value for key, value in recs.items() if not key.startswith("l/")}


def delta(before: dict[str, bytes], after: dict[str, bytes]) -> list[dict]:
    return live.build_delta(before, after)["changes"]


def decompose() -> dict[str, bytes]:
    return records.decompose(B._model)[0]


def test_a_rename_applies_in_place_and_is_undoable(wall):
    _, _, guid = wall
    before = decompose()
    after = dict(before)
    data = json.loads(after[f"o/{guid}"])
    data["a"]["Name"] = "Live rename"
    after[f"o/{guid}"] = canon(data)

    result = call("live_apply", json.dumps(delta(before, after)))
    assert result["ok"] and result["geometry"]["changed"] == [guid], result
    assert B._model.by_guid(guid).Name == "Live rename"

    assert call("undo")["ok"]
    assert B._model.by_guid(guid).Name != "Live rename"


def test_a_move_updates_the_placement_in_place(wall):
    _, _, guid = wall
    before = decompose()
    assert call("move_elements", json.dumps([guid]), "1", "0", "0")["ok"]
    after = decompose()
    assert call("undo")["ok"]
    assert decompose() == before

    result = call("live_apply", json.dumps(delta(before, after)))
    assert result["ok"], result
    assert decompose() == after
    assert call("undo")["ok"]
    assert decompose() == before


def test_an_added_and_deleted_wall_apply_in_place(wall):
    from kimbim.live_apply import apply_changes

    level, wall_type, guid = wall
    before = decompose()
    created = call("create_wall", level, wall_type, 0, 5, 5, 5, 3.0, "", "")
    assert created["ok"]
    after = decompose()
    assert call("undo")["ok"]
    assert decompose() == before

    # A fresh composed model is the clean peer state; no app undo or future entities are involved.
    model = records.compose(before)
    added = apply_changes(model, delta(before, after))
    assert created["guid"] in added["changed"], added
    assert model.by_guid(created["guid"]) is not None

    removed = apply_changes(model, delta(after, before))
    assert created["guid"] in removed["removed"], removed
    with pytest.raises(RuntimeError):
        model.by_guid(created["guid"])


def test_a_property_update_applies_in_place(wall):
    _, _, guid = wall
    before = decompose()
    assert call("set_property", json.dumps([guid]), "Pset_WallCommon", "FireRating",
                json.dumps("60"))["ok"]
    after = decompose()
    assert call("undo")["ok"]
    assert decompose() == before

    result = call("live_apply", json.dumps(delta(before, after)))
    assert result["ok"], result
    assert rooted(decompose()) == rooted(after)
    assert call("undo")["ok"]
    assert rooted(decompose()) == rooted(before)


def test_a_loose_record_asks_for_a_reload(wall):
    result = call("live_apply", json.dumps([{"key": "l/abc", "base": None, "next": {"e": {}, "n": 1}}]))
    assert result["ok"] is False and result["needs_reload"] is True, result
