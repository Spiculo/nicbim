# SPDX-License-Identifier: GPL-3.0-or-later
"""D411: the construction schedule in the model: tasks, links, elements, dates, and what stands on a day."""
import json
import os
import subprocess
import sys
from pathlib import Path

import ifcopenshell
import ifcopenshell.api.owner
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.sequence as api
import ifcopenshell.api.unit
import ifcopenshell.guid
import ifcopenshell.util.element
import ifcopenshell.validate
import pytest

from kimbim import app_bridge as b
from kimbim import sequencing as S


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def ok(fn, *args):
    r = call(fn, *args)
    assert r["ok"], r
    return r


def g(*guids):
    return json.dumps(list(guids))


def save(**data):
    return ok("save_construction_task", json.dumps(data))["id"]


def tasks():
    return {t["name"]: t for t in ok("construction_schedule")["tasks"]}


def span(name):
    t = tasks()[name]
    return t["start"], t["finish"]


def day(date):
    r = ok("construction_day", date)
    return set(r["hidden"]), r["colours"], r["tasks"]


@pytest.fixture
def walls():
    assert call("new_project", "4D")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    kind = next(t for t in call("wall_types")["types"] if t["name"] == "Exterior 300")["guid"]
    return [call("create_wall", level, kind, 0, y, 10, y, 3.0, "", "")["guid"] for y in (0, 5, 10)]


def add_door(wall):
    kind = next(t for t in call("opening_types", "door")["types"] if t["name"] == "Door 900x2100")["guid"]
    return ok("insert_opening", "door", wall, kind, 3.0, 0.9, 2.1, 0.0)["guid"]


def problems():
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(b._model, logger, express_rules=True)
    return [s for s in logger.statements if any(n in str(s) for n in ("Task", "Work", "Sequence", "RelAssigns", "RelNests"))]


def test_loading_the_engine_prints_nothing():
    """The CLI and the MCP server talk on stdout; ifcopenshell.api.sequence prints when it is imported."""
    code = "import sys; from kimbim import app_bridge; assert 'ifcopenshell.api.sequence' not in sys.modules"
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          env={**os.environ, "PYTHONPATH": str(Path(S.__file__).parents[1])})
    assert done.returncode == 0, done.stderr
    assert done.stdout == ""


def test_a_task_is_kept_as_ifc(walls):
    first = save(name="Foundations", days=5, start="2026-01-05")
    second = save(name="Walls", days=3, predecessors="1FS+2")
    ok("assign_construction_task", g(walls[0]), second)
    assert span("Foundations") == ("2026-01-05", "2026-01-09")
    assert span("Walls") == ("2026-01-14", "2026-01-16")
    assert tasks()["Walls"]["links"] == "1FS+2" and tasks()["Walls"]["elements"] == [walls[0]]
    task = b._model.by_guid(second)
    assert task.is_a("IfcTask") and task.PredefinedType == "CONSTRUCTION" and task.Identification == "2"
    assert task.TaskTime.ScheduleStart == "2026-01-14T08:00:00" and task.TaskTime.ScheduleDuration == "P3D"
    rel, = task.IsSuccessorFrom
    assert rel.RelatingProcess.GlobalId == first and rel.SequenceType == "FINISH_START"
    assert rel.TimeLag.LagValue.wrappedValue == "P2D"
    assert [r.RelatingProduct.GlobalId for r in task.HasAssignments if r.is_a("IfcRelAssignsToProduct")] == [walls[0]]
    assert problems() == []


def test_the_schedule_survives_a_saved_file(walls, tmp_path):
    one = save(name="Walls", days=4, start="2026-01-05")
    save(name="Handover", days=0, predecessors="1SS+1")
    ok("assign_construction_task", g(*walls), one)
    before = ok("construction_schedule")
    path = tmp_path / "4d.ifc"
    ok("export_ifc", str(path))
    ok("open_model", str(path))
    assert ok("construction_schedule") == before
    assert len(ifcopenshell.open(str(path)).by_type("IfcTask")) == 2


def test_a_later_task_follows_and_undo_brings_it_back(walls):
    first = save(name="A", days=5, start="2026-01-05")
    save(name="B", days=5, predecessors="1")
    save(name="C", days=1, start="2026-01-05")
    assert span("B") == ("2026-01-12", "2026-01-16")
    save(id=first, days=6)
    assert span("B") == ("2026-01-13", "2026-01-19") and span("C") == ("2026-01-05", "2026-01-05")
    t = tasks()
    assert t["A"]["critical"] and t["B"]["critical"] and not t["C"]["critical"] and t["C"]["slack"] == 10
    ok("undo")
    assert span("B") == ("2026-01-12", "2026-01-16")
    ok("redo")
    assert span("B") == ("2026-01-13", "2026-01-19")


def test_dates_typed_on_a_linked_task(walls):
    save(name="A", days=5, start="2026-01-05")
    second = save(name="B", days=2, predecessors="1")
    save(id=second, start="2026-01-20")  # later than the link: a limit
    assert span("B")[0] == "2026-01-20" and tasks()["B"]["not_before"] == "2026-01-20"
    save(id=second, start="2026-01-06")  # earlier than the link lets it: the link wins and no limit stays
    assert span("B")[0] == "2026-01-12" and tasks()["B"]["not_before"] == ""
    save(id=second, finish="2026-01-19")
    assert span("B") == ("2026-01-12", "2026-01-19") and tasks()["B"]["days"] == 6
    assert not call("save_construction_task", json.dumps({"id": second, "finish": "2026-01-01"}))["ok"]
    save(id=second, predecessors="")  # without its link it stays where it was
    assert span("B") == ("2026-01-12", "2026-01-19")


def test_deleting_a_task_leaves_the_next_one_in_place(walls):
    first = save(name="A", days=5, start="2026-01-05")
    second = save(name="B", days=2, predecessors="1")
    ok("assign_construction_task", g(*walls), first)
    ok("delete_construction_tasks", g(first))
    assert span("B") == ("2026-01-12", "2026-01-13") and list(tasks()) == ["B"]
    assert all(b._model.by_guid(w) for w in walls)
    ok("delete_construction_tasks", g(second))
    assert tasks() == {} and not b._model.by_type("IfcTask") and not b._model.by_type("IfcRelAssignsToProduct")
    assert not b._model.by_type("IfcTaskTime") and not b._model.by_type("IfcRelSequence")
    assert problems() == []


def test_bad_input_changes_nothing(walls):
    a = save(name="A", days=5, start="2026-01-05")
    second = save(name="B", days=5, predecessors="1")
    before = ok("construction_schedule")
    for data in ({"id": a, "predecessors": "2"}, {"id": a, "predecessors": "1"}, {"id": a, "predecessors": "9"},
                 {"id": a, "days": -1}, {"id": a, "days": 1.5}, {"id": a, "days": True}, {"id": a, "start": "soon"},
                 {"id": a, "start": "0001-01-01"}, {"id": a, "kind": "paint"}, {"id": a, "name": " "}, {"name": ""},
                 {"id": a, "code": "2"}, {"id": a, "code": "1,2"}, {"id": "nope", "days": 1}, {"id": a, "colour": "red"},
                 {"id": a, "parent": a}, {"id": second, "parent": a}, {"id": second, "predecessors": "1, 1SS"}):
        r = call("save_construction_task", json.dumps(data))
        assert not r["ok"] and r["error"], data
        assert ok("construction_schedule") == before, data
    assert "wait for each other" in call("save_construction_task", json.dumps({"id": a, "predecessors": "2"}))["error"]
    assert not call("save_construction_task", "[]")["ok"] and not call("save_construction_task", "{")["ok"]
    assert not call("delete_construction_tasks", "[]")["ok"] and not call("delete_construction_tasks", g("nope"))["ok"]
    assert not call("assign_construction_task", "[]", a)["ok"] and not call("assign_construction_task", g(walls[0]), "x")["ok"]


def test_groups_span_their_tasks(walls):
    group = save(name="Level 1", days=1, start="2026-01-05")
    a = save(name="A", days=5, start="2026-01-05", parent=group)
    save(name="B", days=2, predecessors=tasks()["A"]["code"], parent=group)
    t = tasks()
    assert t["Level 1"]["summary"] and span("Level 1") == ("2026-01-05", "2026-01-13") and t["A"]["depth"] == 1
    assert t["Level 1"]["days"] == 7
    for data in ({"id": group, "days": 3}, {"id": group, "predecessors": "2"}, {"id": group, "parent": a}):
        assert not call("save_construction_task", json.dumps(data))["ok"]
    assert not call("assign_construction_task", g(walls[0]), group)["ok"]
    save(id=group, name="Ground floor")
    save(id=a, parent="")
    assert tasks()["A"]["depth"] == 0 and tasks()["B"]["depth"] == 1 and problems() == []
    ok("delete_construction_tasks", g(group))
    assert list(tasks()) == ["A"]


def test_task_numbers_with_letters(walls):
    a = save(name="A", days=2, start="2026-01-05")
    save(id=a, code="A10SS")
    save(name="B", days=1, predecessors="A10SS")
    assert tasks()["B"]["links"] == "A10SS" and span("B")[0] == "2026-01-07"
    save(id=tasks()["B"]["id"], predecessors="A10SSss + 1")
    assert tasks()["B"]["links"] == "A10SSSS+1" and span("B")[0] == "2026-01-06"


def test_calendar(walls):
    save(name="A", days=6, start="2026-01-05")
    ok("set_construction_calendar", "[1,2,3,4,5,6]", '["2026-01-06"]')
    assert span("A") == ("2026-01-05", "2026-01-12")
    r = ok("construction_schedule")
    assert r["workdays"] == [1, 2, 3, 4, 5, 6] and r["holidays"] == ["2026-01-06"]
    for bad in (("[]", "[]"), ("[8]", "[]"), ("[1]", '["x"]'), ("x", "[]")):
        assert not call("set_construction_calendar", *bad)["ok"]


def test_an_element_is_built_once(walls):
    a, second = save(name="A", start="2026-01-05"), save(name="B", start="2026-01-05")
    ok("assign_construction_task", g(*walls), a)
    ok("assign_construction_task", g(walls[0]), second)
    assert set(tasks()["A"]["elements"]) == set(walls[1:]) and tasks()["B"]["elements"] == [walls[0]]
    gone = save(name="Demolish", kind="demolish", days=1, start="2026-03-02")
    ok("assign_construction_task", g(walls[0]), gone)  # built, and demolished later
    assert tasks()["B"]["elements"] == [walls[0]] == tasks()["Demolish"]["elements"]
    ok("unassign_construction_task", g(walls[0]), second)
    assert tasks()["B"]["elements"] == [] and tasks()["Demolish"]["elements"] == [walls[0]]
    ok("unassign_construction_task", g(*walls))
    assert all(not t["elements"] for t in tasks().values()) and problems() == []


def test_changing_the_kind_keeps_the_elements(walls):
    a = save(name="A", start="2026-01-05")
    ok("assign_construction_task", g(*walls), a)
    for kind in ("demolish", "temporary", "work", "construct"):
        save(id=a, kind=kind)
        t = tasks()["A"]
        assert t["kind"] == kind and set(t["elements"]) == set(walls) and problems() == [], kind


def test_a_deleted_element_leaves_a_valid_schedule(walls):
    a = save(name="Demolish", kind="demolish", start="2026-01-05")
    ok("assign_construction_task", g(walls[0]), a)
    ok("delete_elements", g(walls[0]))
    assert tasks()["Demolish"]["elements"] == [] and problems() == []
    ok("undo")
    assert tasks()["Demolish"]["elements"] == [walls[0]]


def test_a_tag_on_an_element_is_not_a_task(walls):
    """A tag points at its element with the same IFC class of relation as a task's output."""
    rel = b._model.create_entity("IfcRelAssignsToProduct", GlobalId=ifcopenshell.guid.new(),
                                 RelatedObjects=[b._model.by_type("IfcProject")[0]], RelatingProduct=b._model.by_guid(walls[0]))
    a = save(name="A", start="2026-01-05")
    ok("assign_construction_task", g(walls[0]), a)
    assert len(rel.RelatedObjects) == 1
    ok("unassign_construction_task", g(walls[0]))
    assert rel in b._model.by_type("IfcRelAssignsToProduct")


def test_what_stands_on_a_day(walls):
    build = save(name="Build", days=2, start="2026-01-05")
    ok("assign_construction_task", g(walls[0]), build)
    ok("assign_construction_task", g(walls[0]), save(name="Demolish", kind="demolish", days=1, start="2026-02-02"))
    ok("assign_construction_task", g(walls[1]), save(name="Scaffold", kind="temporary", days=2, start="2026-01-06"))
    ok("assign_construction_task", g(walls[2]), save(name="Paint", kind="work", days=1, start="2026-01-08"))
    green, red, amber, blue = (S.COLOURS[k] for k in S.KINDS)
    assert day("2025-06-01") == ({walls[0], walls[1]}, {}, [])
    assert day("2026-01-05") == ({walls[1]}, {walls[0]: green}, ["Build"])
    assert day("2026-01-06") == (set(), {walls[0]: green, walls[1]: amber}, ["Build", "Scaffold"])
    assert day("2026-01-08") == ({walls[1]}, {walls[2]: blue}, ["Paint"])
    assert day("2026-02-02") == ({walls[1]}, {walls[0]: red}, ["Demolish"])
    assert day("") == ({walls[0], walls[1]}, {}, [])
    assert not call("construction_day", "never")["ok"]


def test_a_milestone_builds_at_once(walls):
    ok("assign_construction_task", g(walls[0]), save(name="Delivered", days=0, start="2026-01-07"))
    assert day("2026-01-06")[0] == {walls[0]}
    assert day("2026-01-07")[:2] == (set(), {})


def test_doors_follow_their_wall_and_parts_their_whole(walls):
    door = add_door(walls[0])
    a = save(name="A", days=1, start="2026-01-05")
    ok("assign_construction_task", g(walls[0]), a)
    assert door in day("2026-01-02")[0]
    assert door not in ok("construction_unscheduled")["guids"] and walls[1] in ok("construction_unscheduled")["guids"]
    ok("assign_construction_task", g(door), save(name="Doors", days=1, start="2026-01-20"))
    assert day("2026-01-12")[0] == {door}


def test_the_timeline_only_has_changes(walls):
    ok("assign_construction_task", g(*walls), save(name="A", days=5, start="2026-01-05"))
    r = ok("construction_timeline")
    assert [s["date"] for s in r["steps"]] == ["2026-01-04", "2026-01-05", "2026-01-10"]
    assert [set(s["states"].values()) for s in r["steps"]] == [{"future"}, {"construct"}, {"built"}]
    frames = ok("construction_frames", 2, 10)
    assert len(frames["dates"]) == 21 and frames["dates"][0] == "2026-01-05" and frames["dates"][-1] == "2026-01-10"
    assert frames["dates"] == sorted(frames["dates"])
    assert not call("construction_frames", 0, 10)["ok"]


def test_without_tasks(walls):
    assert ok("construction_schedule")["tasks"] == []
    assert not call("construction_timeline")["ok"] and not call("construction_day", "")["ok"]


def test_generate_from_the_model():
    ok("new_project", "4D")
    kind = next(t for t in call("wall_types")["types"] if t["name"] == "Exterior 300")["guid"]
    slab = call("slab_types")["types"][0]["guid"]
    ok("add_storey", "Level 2", 3.0)
    levels = sorted(call("storeys")["storeys"], key=lambda s: s["elevation"])[:2]
    assert len(levels) == 2
    built = {}
    for n, level in enumerate(levels):
        square = json.dumps([[0, 0], [10, 0], [10, 10], [0, 10]])
        s = ok("create_slab", level["guid"], slab, square)["guid"]
        w = [ok("create_wall", level["guid"], kind, 0, y, 10, y, 3.0, "", "")["guid"] for y in (0, 10)]
        d = add_door(w[0])
        built[n] = (s, w, d)
    ok("set_status", g(built[0][1][1]), "existing")
    r = ok("generate_construction_schedule", "2026-01-05", json.dumps({"names": {"walls": "Muros"}}))
    listed = ok("construction_schedule")["tasks"]
    assert r["tasks"] == len(listed) == 8 and listed[0]["start"] == "2026-01-05"
    groups = [t for t in listed if t["summary"]]
    assert [t["name"] for t in groups] == [s["name"] for s in levels]
    by = {(t["parent"], t["name"]): t for t in listed}
    low, high = groups[0]["id"], groups[1]["id"]
    order = [by[low, "Slabs"], by[low, "Muros"], by[high, "Slabs"], by[high, "Muros"]]
    assert all(a["finish"] < c["start"] for a, c in zip(order, order[1:]))
    assert by[low, "Muros"]["elements"] == [built[0][1][0]]  # the existing wall is not built
    assert by[low, "Doors, windows and facades"]["start"] > by[high, "Slabs"]["finish"]
    assert by[high, "Doors, windows and facades"]["start"] > by[low, "Doors, windows and facades"]["finish"]
    assert ok("construction_unscheduled")["guids"] == [] and problems() == []
    assert not call("generate_construction_schedule", "2026-01-05")["ok"]  # there is one already
    ok("generate_construction_schedule", "2026-02-02", json.dumps({"replace": True}))
    assert ok("construction_schedule")["start"] == "2026-02-02" and len(b._model.by_type("IfcTask")) == 8
    ok("undo")
    assert ok("construction_schedule")["tasks"] == listed


def test_generate_starts_with_the_demolition(walls):
    ok("set_status", g(walls[0]), "demolish")
    ok("generate_construction_schedule", "2026-01-05")
    t = tasks()
    assert t["Demolition"]["kind"] == "demolish" and t["Demolition"]["elements"] == [walls[0]]
    assert t["Walls"]["start"] > t["Demolition"]["finish"]
    ok("new_project", "Empty")
    assert not call("generate_construction_schedule", "2026-01-05")["ok"]


def old_phases(walls):
    """A project saved with D214: dated phases in the settings and a property set on each element."""
    ok("set_project_settings", json.dumps({"construction_phases": [
        {"id": "p1", "name": "Foundations", "start": "2026-01-05", "end": "2026-01-18", "color": ""},
        {"id": "p2", "name": "Walls", "start": "2026-01-17", "end": "2026-02-01", "color": ""}]}))
    pset = ifcopenshell.api.pset.add_pset(b._model, product=b._model.by_guid(walls[0]), name="KIMBIM_Construction")
    ifcopenshell.api.pset.edit_pset(b._model, pset=pset, properties={"Phase": "p2", "Name": "Walls",
                                                                     "Start": "2026-01-17", "End": "2026-02-01"})


def test_old_phases_become_tasks(walls):
    old_phases(walls)
    before = ok("construction_schedule")["tasks"]
    assert [(t["name"], t["start"], t["finish"]) for t in before] == [
        ("Foundations", "2026-01-05", "2026-01-18"), ("Walls", "2026-01-17", "2026-02-01")]  # weekends too, as typed
    assert before[1]["elements"] == [walls[0]] and not b._model.by_type("IfcTask")  # looking changes nothing
    ok("assign_construction_task", g(walls[1]), "p2")  # an id from before the change still works
    after = ok("construction_schedule")["tasks"]
    assert [(t["name"], t["start"], t["finish"]) for t in after] == [(t["name"], t["start"], t["finish"]) for t in before]
    assert set(after[1]["elements"]) == set(walls[:2]) and len(b._model.by_type("IfcTask")) == 2
    assert ifcopenshell.util.element.get_pset(b._model.by_guid(walls[0]), "KIMBIM_Construction") is None
    assert ok("project_settings")["settings"]["construction_phases"] == []
    ok("undo")
    assert ok("construction_schedule")["tasks"] == before


def test_another_tools_schedule_is_read(walls):
    """As ifcopenshell.api (Bonsai) writes it: no NicBim property sets."""
    f = b._model
    schedule = api.add_work_schedule(f, name="Theirs")
    one = api.add_task(f, work_schedule=schedule, name="One", identification="C", predefined_type="CONSTRUCTION")
    two = api.add_task(f, work_schedule=schedule, name="Two", identification="D", predefined_type="REMOVAL")
    for task, start, finish in ((one, "2026-01-05", "2026-01-09"), (two, "2026-01-14", "2026-01-15")):
        time = api.add_task_time(f, task=task)
        api.edit_task_time(f, task_time=time, attributes={"ScheduleStart": start, "ScheduleFinish": finish})
    api.assign_sequence(f, relating_process=one, related_process=two)
    assert (tasks()["Two"]["start"], tasks()["Two"]["finish"]) == ("2026-01-10", "2026-01-11")  # their weekend
    two.TaskTime.ScheduleStart, two.TaskTime.ScheduleFinish = "2026-01-14T09:00:00", "2026-01-15T17:00:00"
    api.assign_product(f, relating_product=f.by_guid(walls[0]), related_object=one)
    api.assign_process(f, relating_process=two, related_object=f.by_guid(walls[1]))
    t = tasks()
    assert (t["One"]["start"], t["One"]["finish"]) == ("2026-01-05", "2026-01-09")
    assert (t["Two"]["start"], t["Two"]["days"], t["Two"]["kind"]) == ("2026-01-14", 2, "demolish")
    assert t["Two"]["links"] == "C" and t["One"]["elements"] == [walls[0]] and t["Two"]["elements"] == [walls[1]]
    save(id=t["Two"]["id"], days=3)
    assert two.PredefinedType == "REMOVAL"  # their finer type stays


def test_ifc2x3(tmp_path):
    f = ifcopenshell.file(schema="IFC2X3")
    person = ifcopenshell.api.owner.add_person(f)
    org = ifcopenshell.api.owner.add_organisation(f)
    ifcopenshell.api.owner.add_person_and_organisation(f, person=person, organisation=org)
    ifcopenshell.api.owner.add_application(f)
    ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="Old")
    ifcopenshell.api.unit.assign_unit(f)
    wall = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWallStandardCase", name="W").GlobalId
    path = tmp_path / "old.ifc"
    f.write(str(path))
    ok("open_model", str(path))
    a = save(name="A", days=5, start="2026-01-05")
    gone = save(name="B", kind="demolish", days=2, predecessors="1SS-1")
    save(id=gone, predecessors="1FS+1")
    ok("assign_construction_task", g(wall), a)
    ok("assign_construction_task", g(wall), gone)
    assert span("B") == ("2026-01-13", "2026-01-14") and tasks()["B"]["kind"] == "demolish"
    assert b._model.by_type("IfcRelSequence")[0].TimeLag == 86400.0 and problems() == []
    assert day("2026-01-05")[1] == {wall: S.COLOURS["construct"]} and day("2026-01-20")[0] == {wall}
    group = save(name="Group", days=1)
    save(id=a, parent=group)
    assert tasks()["Group"]["summary"] and tasks()["A"]["parent"] == group and problems() == []
    ok("delete_construction_tasks", g(group, gone))
    assert not b._model.by_type("IfcTask") and problems() == []


# ------------------------------------------------------------------ importing

MSP = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Project xmlns="http://schemas.microsoft.com/project"><Name>House</Name><CalendarUID>1</CalendarUID>
<MinutesPerDay>480</MinutesPerDay>
<Calendars><Calendar><UID>1</UID><Name>Standard</Name><WeekDays>
<WeekDay><DayType>1</DayType><DayWorking>0</DayWorking></WeekDay>
<WeekDay><DayType>7</DayType><DayWorking>0</DayWorking></WeekDay></WeekDays>
<Exceptions><Exception><TimePeriod><FromDate>2026-01-06T00:00:00</FromDate><ToDate>2026-01-06T23:59:00</ToDate></TimePeriod>
<Occurrences>1</Occurrences><Type>1</Type><DayWorking>0</DayWorking></Exception></Exceptions></Calendar></Calendars>
<Tasks>
<Task><UID>0</UID><ID>0</ID><Name>House</Name><OutlineLevel>0</OutlineLevel><Start>2026-01-05T08:00:00</Start></Task>
<Task><UID>11</UID><ID>1</ID><Name>Structure</Name><OutlineLevel>1</OutlineLevel><Summary>1</Summary>
<Start>2026-01-05T08:00:00</Start><Finish>2026-01-15T17:00:00</Finish></Task>
<Task><UID>12</UID><ID>2</ID><Name>Slab</Name><OutlineLevel>2</OutlineLevel><Milestone>0</Milestone>
<Start>2026-01-05T08:00:00</Start><Finish>2026-01-12T17:00:00</Finish></Task>
<Task><UID>13</UID><ID>3</ID><Name>{walls}</Name><OutlineLevel>2</OutlineLevel>
<Start>2026-01-14T08:00:00</Start><Finish>2026-01-15T17:00:00</Finish>
<PredecessorLink><PredecessorUID>12</PredecessorUID><Type>1</Type><LinkLag>4800</LinkLag><LagFormat>7</LagFormat></PredecessorLink></Task>
{more}</Tasks></Project>"""
MORE = """<Task><UID>14</UID><ID>4</ID><Name>Done</Name><OutlineLevel>1</OutlineLevel><Milestone>1</Milestone>
<Start>2026-01-15T17:00:00</Start><Finish>2026-01-15T17:00:00</Finish>
<PredecessorLink><PredecessorUID>13</PredecessorUID><Type>1</Type><LinkLag>0</LinkLag></PredecessorLink>
<PredecessorLink><PredecessorUID>11</PredecessorUID><Type>1</Type></PredecessorLink></Task>
<Task><UID>15</UID><ID>5</ID><Name>Off</Name><OutlineLevel>1</OutlineLevel><Active>0</Active>
<Start>2026-01-15T17:00:00</Start><Finish>2026-01-15T17:00:00</Finish></Task>"""


def test_import_microsoft_project(walls, tmp_path):
    path = tmp_path / "plan.xml"
    path.write_text(MSP.format(walls="Walls", more=MORE), encoding="utf-8")
    r = ok("import_construction_schedule", str(path))
    assert (r["tasks"], r["added"], r["moved"], r["removed"]) == (4, 4, 0, 0) and len(r["warnings"]) == 2
    t = tasks()
    assert span("Slab") == ("2026-01-05", "2026-01-12") and t["Slab"]["days"] == 5  # the 6th is a holiday
    assert span("Walls") == ("2026-01-14", "2026-01-15") and t["Walls"]["links"] == "2FS+1"
    assert t["Done"]["days"] == 0 and span("Done")[0] == "2026-01-15" and t["Done"]["links"] == "3"
    assert t["Structure"]["summary"] and t["Walls"]["parent"] == t["Structure"]["id"] and problems() == []
    # the link moves the task, because the date from the file is not kept as a limit
    save(id=t["Slab"]["id"], days=4)
    assert span("Walls")[0] == "2026-01-13"
    # importing again updates the tasks and keeps their elements
    ok("assign_construction_task", g(*walls), t["Walls"]["id"])
    mine = save(name="Mine", days=1, start="2026-01-05")
    path.write_text(MSP.format(walls="Brick walls", more=""), encoding="utf-8")
    r = ok("import_construction_schedule", str(path))
    assert (r["tasks"], r["added"], r["removed"]) == (3, 0, 1)
    t = tasks()
    assert set(t) == {"Structure", "Slab", "Brick walls", "Mine"} and t["Mine"]["id"] == mine
    assert set(t["Brick walls"]["elements"]) == set(walls) and span("Brick walls")[0] == "2026-01-14"
    assert t["Brick walls"]["parent"] == t["Structure"]["id"] and problems() == []


CALENDAR = ("(0||CalendarData()((0||DaysOfWeek()((0||1()())(0||2()((0||0(s|08:00|f|16:00)())))(0||3()((0||0(s|08:00|f|16:00)())))"
            "(0||4()((0||0(s|08:00|f|16:00)())))(0||5()((0||0(s|08:00|f|16:00)())))(0||6()((0||0(s|08:00|f|16:00)())))(0||7()())))"
            "(0||VIEW(ShowTotal|N)())(0||Exceptions()((0||0(d|46028)())(0||1(d|46032)((0||0(s|08:00|f|12:00)())))))))")


def xer(*tables) -> str:
    out = ["ERMHDR\t19.12\t2026-01-01\tProject\tadmin"]
    for name, fields, *rows in tables:
        out += [f"%T\t{name}", "%F\t" + "\t".join(fields), *("%R\t" + "\t".join(r) for r in rows)]
    return "\r\n".join([*out, "%E", ""])


def test_import_primavera(walls, tmp_path):
    path = tmp_path / "plan.xer"
    path.write_text(xer(
        ("PROJECT", ["proj_id", "proj_short_name", "clndr_id"], ["1", "HOUSE", "5"]),
        ("CALENDAR", ["clndr_id", "default_flag", "day_hr_cnt", "clndr_data"], ["5", "Y", "8", CALENDAR]),
        ("PROJWBS", ["wbs_id", "proj_id", "proj_node_flag", "wbs_short_name", "wbs_name", "parent_wbs_id"],
         ["10", "1", "Y", "HOUSE", "House", ""], ["11", "1", "N", "S", "Structure", "10"], ["12", "1", "N", "E", "Empty", "10"]),
        ("TASK", ["task_id", "proj_id", "wbs_id", "task_type", "task_code", "task_name", "target_start_date",
                  "target_end_date", "act_start_date"],
         ["100", "1", "11", "TT_Task", "A1000", "Losa", "2026-01-05 08:00", "2026-01-12 16:00", ""],
         ["101", "1", "11", "TT_Task", "A1010", "Muros", "2026-01-08 08:00", "2026-01-14 16:00", "2026-01-13 08:00"],
         ["102", "1", "10", "TT_FinMile", "A1020", "Fin", "", "2026-01-14 16:00", ""],
         ["103", "1", "10", "TT_LOE", "A1030", "Gestión", "2026-01-05 08:00", "2026-01-14 16:00", ""]),
        ("TASKPRED", ["task_pred_id", "task_id", "pred_task_id", "pred_type", "lag_hr_cnt"],
         ["1", "101", "100", "PR_FS", "0"], ["2", "102", "101", "PR_FF", "0"], ["3", "102", "103", "PR_FS", "0"]),
    ), encoding="cp1252", newline="")
    r = ok("import_construction_schedule", str(path))
    assert (r["tasks"], r["moved"]) == (4, 0) and len(r["warnings"]) == 2
    t = tasks()
    assert set(t) == {"Structure", "Losa", "Muros", "Fin"}
    s = ok("construction_schedule")
    assert s["workdays"] == [1, 2, 3, 4, 5] and s["holidays"] == ["2026-01-06"]
    assert span("Losa") == ("2026-01-05", "2026-01-12") and t["Losa"]["code"] == "A1000"
    assert span("Muros") == ("2026-01-13", "2026-01-14") and t["Muros"]["links"] == "A1000"
    assert span("Fin") == ("2026-01-14", "2026-01-14") and t["Fin"]["links"] == "A1010FF" and problems() == []


def test_import_refuses_what_it_cannot_read(walls, tmp_path):
    before = ok("construction_schedule")
    for name, data in (("a.xml", b"<html/>"), ("b.xml", b"not xml"), ("c.mpp", b"\xd0\xcf\x11\xe0rest"), ("d.xer", b"ERMHDR\t1\r\n"),
                       ("e.xml", b'<!DOCTYPE x [<!ENTITY a "b">]><Project xmlns="http://schemas.microsoft.com/project"/>'),
                       ("f.xml", b'<Project xmlns="http://schemas.microsoft.com/project"/>')):
        path = tmp_path / name
        path.write_bytes(data)
        r = call("import_construction_schedule", str(path))
        assert not r["ok"] and r["error"], name
    assert not call("import_construction_schedule", str(tmp_path / "none.xml"))["ok"]
    assert ok("construction_schedule") == before
