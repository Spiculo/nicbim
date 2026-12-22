# SPDX-License-Identifier: GPL-3.0-or-later
"""W14.3: repeated local geometry is sent once with per-instance transforms."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def test_repeated_objects_send_one_geometry_and_an_instance():
    assert call("new_project", "Instancing")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    first = call("place_object", level, "chair", "", 0, 0)["guid"]
    second = call("place_object", level, "chair", "", 2, 0)["guid"]
    assert call("start_meshing", "1")["ok"]
    metas = []
    parts = b.next_mesh_chunk(200)
    while parts is not None:
        metas.append(json.loads(parts[0]))
        parts = b.next_mesh_chunk(200)
    guids = [guid for meta in metas for guid in meta.get("guids", [])]
    instances = [row for meta in metas for row in meta.get("instances", [])]
    assert len(guids) == 1 and guids[0] in (first, second)
    assert len(instances) == 1 and instances[0]["guid"] in (first, second)
    assert instances[0]["guid"] != guids[0]
    assert instances[0]["group"] == 0
    assert abs(abs(instances[0]["matrix"][3]) - 2.0) == pytest.approx(0.0, abs=1e-6)
