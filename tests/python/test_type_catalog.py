# SPDX-License-Identifier: GPL-3.0-or-later
"""W1.3: CSV type catalogs for library objects."""
import csv
import json

import ifcopenshell.util.element
import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def write_catalog(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def test_a_type_catalog_creates_types(tmp_path):
    assert call("new_project", "Catalog")["ok"]
    source = tmp_path / "chairs.csv"
    write_catalog(source, ["Width", "Legs"], [[0.6, 3], [0.8, 4]])
    loaded = call("load_type_catalog", "chair", str(source))
    assert loaded["ok"], loaded
    assert loaded["count"] == 2
    types = b._model.by_type("IfcFurnitureType")
    assert len(types) == 2
    assert len({t.Name for t in types}) == 2
    assert all(ifcopenshell.util.element.get_pset(t, "KIMBIM_LibraryObject") for t in types)
    saved = tmp_path / "saved.csv"
    result = call("save_type_catalog", "chair", str(saved))
    assert result["ok"], result
    with open(saved, newline="", encoding="utf-8") as handle:
        rows = list(csv.reader(handle))
    assert "Width" in rows[0] and "Legs" in rows[0]
    assert len(rows) >= 3
    assert call("undo")["ok"]
    assert not b._model.by_type("IfcFurnitureType")


def test_a_bad_catalog_is_refused(tmp_path):
    assert call("new_project", "Catalog")["ok"]
    source = tmp_path / "bad.csv"
    write_catalog(source, ["No such parameter"], [[1]])
    assert not call("load_type_catalog", "chair", str(source))["ok"]
    assert not call("load_type_catalog", "missing", str(source))["ok"]
    assert not call("save_type_catalog", "missing", str(tmp_path / "x.csv"))["ok"]
