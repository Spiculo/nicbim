# SPDX-License-Identifier: GPL-3.0-or-later
"""W13.6: the library QA report over every bundled object."""
import json

from kimbim import libraryqa


def test_every_bundled_object_passes_library_qa():
    report = json.loads(libraryqa.qa())
    assert report["ok"], report["errors"]
    assert report["count"] >= 28
    assert report["categories"].get("furniture", 0) > 0
    assert len(report["versions"]) == report["count"]
    assert all(report["versions"].values())
    assert all(isinstance(error, str) for error in report["errors"])
