# SPDX-License-Identifier: GPL-3.0-or-later
"""W1.3: global parameters and their use in object formulas."""
import json

import pytest

from kimbim import app_bridge as b
from kimbim import objects


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def test_global_parameters_feed_formulas():
    assert call("new_project", "Globals")["ok"]
    assert call("set_global_parameter", "wall_height", json.dumps(3.2))["ok"]
    listing = call("global_parameters")["parameters"]
    assert listing[0] == {"name": "wall_height", "value": 3.2}
    param = objects.ParamDef({"key": "height", "kind": "length", "label": "Height",
                              "default": "wall_height * 2"}, "params[0]")
    assert objects._values([param], {})["height"] == pytest.approx(6.4)
    assert call("set_global_parameter", "height", json.dumps(99))["ok"]
    assert objects._values([param], {})["height"] == pytest.approx(6.4)  # the parameter wins
    assert call("delete_global_parameter", "height")["ok"]
    assert call("delete_global_parameter", "wall_height")["ok"]
    assert call("global_parameters")["parameters"] == []


def test_global_parameters_refuse_bad_input():
    assert call("new_project", "Globals")["ok"]
    assert not call("set_global_parameter", "1bad", json.dumps(1))["ok"]
    assert not call("set_global_parameter", "pi", json.dumps(1))["ok"]
    assert not call("set_global_parameter", "height", json.dumps("tall"))["ok"]
    assert not call("delete_global_parameter", "missing")["ok"]
