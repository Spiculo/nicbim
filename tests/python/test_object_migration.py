# SPDX-License-Identifier: GPL-3.0-or-later
"""W1.1: `.nicobj` format migration."""
import json
import pathlib

import pytest

from kimbim import objects


ROOT = pathlib.Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "python" / "kimbim" / "bundled_objects" / "bed_single.nicobj"


def test_a_missing_format_is_upgraded_and_parsed():
    data = json.loads(SAMPLE.read_text(encoding="utf-8"))
    legacy = {key: value for key, value in data.items() if key != "format"}
    migrated = objects.migrate(legacy)
    assert migrated["format"] == objects.FORMAT
    assert migrated["id"] == data["id"]
    parsed = objects.from_text(json.dumps(legacy), "test")
    assert parsed.key == data["id"]


def test_a_newer_format_is_refused():
    data = json.loads(SAMPLE.read_text(encoding="utf-8"))
    with pytest.raises(objects.ObjectError):
        objects.migrate({**data, "format": "kimbim-object/99"})
    with pytest.raises(objects.ObjectError):
        objects.migrate([])
