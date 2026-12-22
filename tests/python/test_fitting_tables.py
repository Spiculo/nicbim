# SPDX-License-Identifier: GPL-3.0-or-later
"""W6.5: project-editable fitting tables and a unified fitting-loss lookup."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def test_fitting_tables_are_project_editable():
    assert call("new_project", "Fitting tables")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    run = call("create_mep_run3d", level, "duct",
               json.dumps([[0, 0, 2.7], [4, 0, 2.7], [4, 3, 2.7]]), 0.3, 0.2)
    assert run["ok"] and run["fittings"], run
    fitting = run["fittings"][0]
    tables = call("fitting_tables")
    assert tables["tables"]["hvac"]["elbow"] == pytest.approx(0.3)
    assert tables["tables"]["plumbing"]["fittings_allowance"] == pytest.approx(0.3)
    loss = call("fitting_loss", fitting)
    assert loss["ok"] and loss["source"] == "hvac.elbow"
    assert loss["value"] == pytest.approx(0.3)
    assert call("set_fitting_table", "hvac", json.dumps({"elbow": 0.5}))["ok"]
    assert call("fitting_loss", fitting)["value"] == pytest.approx(0.5)
    assert call("set_fitting_loss", fitting, 1.5)["ok"]
    assert call("fitting_loss", fitting)["value"] == pytest.approx(1.5)
    assert call("fitting_tables")["tables"]["hvac"]["elbow"] == pytest.approx(0.5)
    assert call("set_fitting_table", "plumbing", json.dumps({"fittings_allowance": 0.4}))["ok"]
    assert call("fitting_tables")["tables"]["plumbing"]["fittings_allowance"] == pytest.approx(0.4)
    assert not call("set_fitting_table", "drainage", json.dumps({"elbow": 0.5}))["ok"]
    assert not call("set_fitting_table", "hvac", json.dumps({"unknown": 1}))["ok"]
    assert not call("set_fitting_table", "hvac", json.dumps({"elbow": -1}))["ok"]
    assert call("undo")["ok"]  # the plumbing table
    assert call("fitting_tables")["tables"]["plumbing"]["fittings_allowance"] == pytest.approx(0.3)
