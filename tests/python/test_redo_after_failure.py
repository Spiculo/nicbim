# SPDX-License-Identifier: GPL-3.0-or-later
"""A step that is rolled back leaves the steps before it: they can be undone and redone."""
import json

import pytest
from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def test_redo_after_a_step_that_failed():
    assert call("new_project", "Redo")["ok"]
    level, kind = call("storeys")["storeys"][0]["guid"], call("wall_types")["types"][0]["guid"]
    for y in (0, 5):
        assert call("create_wall", level, kind, 0, y, 5, y, 3.0, "", "")["ok"]
    assert call("undo")["ok"]

    def fails():
        b._model.create_entity("IfcWall")
        raise ValueError("no")

    with pytest.raises(ValueError):
        b._run(fails)
    assert len(b._model.by_type("IfcWall")) == 1
    assert call("state")["can_redo"] and call("redo")["ok"]
    assert len(b._model.by_type("IfcWall")) == 2
    assert call("undo")["ok"] and call("undo")["ok"]
    assert len(b._model.by_type("IfcWall")) == 0


def test_a_step_that_failed_does_not_cost_the_oldest_one():
    assert call("new_project", "Redo")["ok"]
    level, kind = call("storeys")["storeys"][0]["guid"], call("wall_types")["types"][0]["guid"]
    size, b._model.history_size = b._model.history_size, 2
    try:
        for y in (0, 5):
            assert call("create_wall", level, kind, 0, y, 5, y, 3.0, "", "")["ok"]
        b._begin()
        b._abort(ValueError("no"))
        assert len(b._model.history) == 2
    finally:
        b._model.history_size = size
