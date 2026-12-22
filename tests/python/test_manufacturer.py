# SPDX-License-Identifier: GPL-3.0-or-later
"""W13.5: manufacturer packages are checked and imported into a library folder."""
import json

from kimbim import library, manufacturer


def package(objects):
    return {"format": "kimbim-package/1", "manufacturer": "Acme", "product": "Chairs",
            "version": "1.0", "licence": "CC-BY-4.0", "objects": objects}


def write(tmp_path, data, name="package.json"):
    path = tmp_path / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def chair():
    return json.loads(json.dumps(library.OBJECTS["chair"].data))


def test_a_package_is_checked_and_imported(tmp_path):
    path = write(tmp_path, package([chair()]))
    report = json.loads(manufacturer.check_package(str(path)))
    assert report["ok"], report
    assert report["count"] == 1 and report["ids"] == ["chair"]
    assert report["licence"] == "CC-BY-4.0"
    folder = tmp_path / "library"
    imported = json.loads(manufacturer.import_package(str(path), str(folder)))
    assert imported["ok"], imported
    assert imported["imported"] == ["chair"]
    assert (folder / "chair.nicobj").exists()
    library.load_office(str(folder))
    try:
        assert library.get("office:chair") is not None
        again = json.loads(manufacturer.import_package(str(path), str(folder)))
        assert again["ok"] and again["skipped"] == ["chair"]
    finally:
        library.load_office("")


def test_a_package_reports_bad_manifest_and_objects(tmp_path):
    bad = package([chair()])
    bad["format"] = "kimbim-package/2"
    report = json.loads(manufacturer.check_package(str(write(tmp_path, bad))))
    assert not report["ok"] and any("format" in error for error in report["errors"])

    missing = package([chair()])
    missing.pop("licence")
    report = json.loads(manufacturer.check_package(str(write(tmp_path, missing, "missing.json"))))
    assert not report["ok"] and any("licence" in error for error in report["errors"])

    duplicate = package([chair(), chair()])
    report = json.loads(manufacturer.check_package(str(write(tmp_path, duplicate, "dup.json"))))
    assert not report["ok"] and any("used twice" in error for error in report["errors"])

    broken = chair()
    broken.pop("ifc")
    report = json.loads(manufacturer.check_package(
        str(write(tmp_path, package([broken]), "broken.json"))))
    assert not report["ok"] and report["count"] == 0


def test_a_different_object_with_the_same_id_is_refused(tmp_path):
    folder = tmp_path / "library"
    folder.mkdir()
    first = chair()
    (folder / "chair.nicobj").write_text(json.dumps(first), encoding="utf-8")
    other = chair()
    other["name"] = "Other chair"
    path = write(tmp_path, package([other]), "other.json")
    imported = json.loads(manufacturer.import_package(str(path), str(folder)))
    assert not imported["ok"] and any("different object" in error for error in imported["errors"])
    assert json.loads((folder / "chair.nicobj").read_text(encoding="utf-8"))["name"] == first["name"]


def test_object_metadata_is_optional_and_typed():
    import pytest

    from kimbim import objects

    raw = chair()
    raw["meta"] = {"licence": "CC-BY-4.0", "manufacturer": "Acme", "version": "1.0"}
    obj = objects.ObjectDef(raw, source="package", check=True)
    assert obj.meta["licence"] == "CC-BY-4.0"
    raw["meta"] = {"licence": 4}
    with pytest.raises(objects.ObjectError):
        objects.ObjectDef(raw, source="package", check=True)


def test_a_content_pack_is_registered_with_its_licence(tmp_path):
    from kimbim import app_bridge as b

    assert json.loads(b.new_project("Content pack"))["ok"]
    path = write(tmp_path, package([chair()]))
    folder = tmp_path / "library"
    installed = json.loads(manufacturer.install_pack(str(path), str(folder)))
    assert installed["ok"], installed
    packs = json.loads(manufacturer.content_packs())["packs"]
    assert len(packs) == 1 and packs[0]["licence"] == "CC-BY-4.0"
    assert packs[0]["ids"] == ["chair"] and packs[0]["product"] == "Chairs"
    assert json.loads(manufacturer.remove_pack(str(path)))["ok"]
    assert json.loads(manufacturer.content_packs())["packs"] == []
    assert json.loads(manufacturer.install_pack(str(path), str(folder)))["ok"]
    assert len(json.loads(manufacturer.content_packs())["packs"]) == 1
    assert not json.loads(manufacturer.install_pack(str(tmp_path / "missing.json")))["ok"]
