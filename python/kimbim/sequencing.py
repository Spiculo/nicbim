# SPDX-License-Identifier: GPL-3.0-or-later
"""The construction schedule (4D, D411): tasks with dates and links, the elements each one builds, and what stands
on a given day.

Everything is in the model, as IFC keeps it, so it is undone, versioned, merged and exported with the building:

* one ``IfcWorkSchedule`` and its ``IfcTask`` objects; a task inside another is nested (``IfcRelNests``);
* ``IfcTaskTime`` has the planned dates, the duration in working days, the slack and the critical flag (IFC2X3 has no
  such entity: the dates are in ``KIMBIM_Task``);
* ``IfcRelSequence`` links a task to the ones it waits for (FS, SS, FF, SF, with a lag);
* what a task builds is its output (``IfcRelAssignsToProduct``); what it demolishes, puts up for a while or works on is
  its input (``IfcRelAssignsToProcess``). Other 4D tools read them the same way.

``KIMBIM_Task`` keeps what IFC has no place for: the working days (Days), the user's date (NotBefore) and the id in the
file a task was imported from (Source). ``KIMBIM_WorkCalendar`` on the schedule has the working weekdays and holidays.

Dates are always calculated (schedulecalc) and never typed: a user's start is a "not before". The dated phases of D214
(the ``construction_phases`` setting and ``KIMBIM_Construction``) are read as tasks and converted by the first edit.
"""
from __future__ import annotations

import collections
import dataclasses
import datetime as dt
import json
import math
import re

import ifcopenshell.api.control
import ifcopenshell.api.nest
import ifcopenshell.api.project
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.util.date
import ifcopenshell.util.element
import ifcopenshell.util.sequence

from . import app_bridge as B
from . import authoring as A
from . import schedulecalc as C

TASK_PSET = "KIMBIM_Task"
CALENDAR_PSET = "KIMBIM_WorkCalendar"
PHASE_KEY = "construction_phases"  # D214
PHASE_PSET = "KIMBIM_Construction"  # D214
KINDS = ("construct", "demolish", "temporary", "work")
OUTPUT = "Construction"  # the name of the relations made here: a tag uses the same IFC class for its element
IFC_TYPE = {"construct": "CONSTRUCTION", "demolish": "DEMOLITION", "temporary": "USERDEFINED", "work": "OPERATION"}
KIND_OF = {"DEMOLITION": "demolish", "REMOVAL": "demolish", "DISMANTLE": "demolish", "DISPOSAL": "demolish",
           "MAINTENANCE": "work", "OPERATION": "work", "RENOVATION": "work", "ATTENDANCE": "work", "MOVE": "work"}
IFC_LINK = {"FS": "FINISH_START", "SS": "START_START", "FF": "FINISH_FINISH", "SF": "START_FINISH"}
LINK_OF = {v: k for k, v in IFC_LINK.items()}
DAY_SECONDS = 86400.0
# What the views show on a day; "built" is how the element normally looks.
COLOURS = {"construct": "#3caa5a", "demolish": "#c82828", "temporary": "#eba01e", "work": "#4682d2"}
HIDDEN = ("future", "gone")


@dataclasses.dataclass
class Row:
    """A task as the schedule reads it."""

    id: str
    entity: object
    code: str = ""
    name: str = ""
    kind: str = "construct"
    parent: str = ""
    summary: bool = False
    days: int = 1
    not_before: dt.date | None = None
    links: list = dataclasses.field(default_factory=list)  # (task id, FS|SS|FF|SF, lag)
    elements: list = dataclasses.field(default_factory=list)
    source: str = ""
    start: dt.date | None = None  # stored, from the last calculation
    finish: dt.date | None = None


# ------------------------------------------------------------------ reading

def _date(text) -> dt.date | None:
    """A date from an ISO date or date-time; None when there is none."""
    try:
        return dt.date.fromisoformat(str(text)[:10]) if text else None
    except ValueError:
        return None


def _typed_date(value, what: str) -> dt.date:
    try:
        day = dt.date.fromisoformat(str(value).strip())
    except ValueError:
        raise ValueError(f"{what} is a date, YYYY-MM-DD") from None
    if not C.FIRST <= day <= dt.date(2150, 1, 1):
        raise ValueError(f"{what} is out of range")
    return day


def _old() -> bool:
    return B._model.schema == "IFC2X3"


def _find_schedule():
    """The model's work schedule: the one with NicBim's calendar, else the first with tasks, else the first."""
    found = B._model.by_type("IfcWorkSchedule")
    if len(found) < 2:
        return found[0] if found else None
    return next((s for s in found if ifcopenshell.util.element.get_pset(s, CALENDAR_PSET)),
                next((s for s in found if ifcopenshell.util.sequence.get_root_tasks(s)), found[0]))


def _calendar_text(calendar: C.Calendar) -> dict:
    return {"WorkDays": ",".join(map(str, calendar.workdays)), "Holidays": ",".join(h.isoformat() for h in calendar.holidays)}


def _calendar(schedule) -> C.Calendar:
    data = ifcopenshell.util.element.get_pset(schedule, CALENDAR_PSET) if schedule is not None else None
    if not data:  # another tool's: it works weekends if a task begins or ends on one
        times = [t.TaskTime for t in ifcopenshell.util.sequence.get_work_schedule_tasks(schedule)
                 if getattr(t, "TaskTime", None)] if schedule is not None else []
        days = [_date(d) for t in times for d in (t.ScheduleStart, t.ScheduleFinish)]
        return C.Calendar(range(1, 8)) if any(d is not None and d.isoweekday() > 5 for d in days) else C.Calendar()
    try:
        return C.Calendar([int(d) for d in str(data.get("WorkDays") or "1,2,3,4,5").split(",")],
                          [dt.date.fromisoformat(h) for h in str(data.get("Holidays") or "").split(",") if h])
    except ValueError:
        return C.Calendar()


def _kind(task) -> str:
    own = str(task.ObjectType or "").lower()
    return own if own in KINDS else KIND_OF.get(getattr(task, "PredefinedType", None) or "", "construct")


def _lag_days(sequence) -> int:
    """The lag in working days, from an IfcLagTime (a duration or a share) or IFC2X3's seconds."""
    lag = sequence.TimeLag
    if lag is None:
        return 0
    if isinstance(lag, (int, float)):
        return round(lag / DAY_SECONDS)
    value = lag.LagValue.wrappedValue
    if isinstance(value, (int, float)):
        return round(value * _days(sequence.RelatingProcess, None, C.Calendar()))
    return round(_duration_days(value))


def _duration_days(text) -> float:
    """Days in an ISO 8601 duration (P10D, P2W, PT16H of 8-hour days, with an optional sign)."""
    m = re.fullmatch(r"([+-]?)P(?:(\d+(?:\.\d+)?)Y)?(?:(\d+(?:\.\d+)?)M)?(?:(\d+(?:\.\d+)?)W)?(?:(\d+(?:\.\d+)?)D)?"
                     r"(?:T(?:(\d+(?:\.\d+)?)H)?(?:(\d+(?:\.\d+)?)M)?(?:(\d+(?:\.\d+)?)S)?)?", str(text or "").strip())
    if not m:
        return 0.0
    years, months, weeks, days, hours, minutes, seconds = (float(v or 0) for v in m.groups()[1:])
    total = years * 260 + months * 21 + weeks * 5 + days + (hours + minutes / 60 + seconds / 3600) / 8
    return -total if m.group(1) == "-" else total


def _days(task, data: dict | None, calendar: C.Calendar) -> int:
    """A task's working days: NicBim's own, else from its dates, else from its duration."""
    data = data if data is not None else ifcopenshell.util.element.get_pset(task, TASK_PSET) or {}
    if isinstance(data.get("Days"), (int, float)):
        return max(0, int(data["Days"]))
    if task.IsMilestone:
        return 0
    time = getattr(task, "TaskTime", None)
    if time is None:
        return 1
    start, finish = _date(time.ScheduleStart), _date(time.ScheduleFinish)
    if start and finish:
        return max(1, calendar.count(start, finish))
    return max(1, math.ceil(_duration_days(time.ScheduleDuration)))


def _elements_of(task) -> list:
    out = [rel.RelatingProduct for rel in task.HasAssignments or ()
           if rel.is_a("IfcRelAssignsToProduct") and rel.RelatingProduct is not None and rel.RelatingProduct.is_a("IfcProduct")]
    out += [o for rel in task.OperatesOn or () for o in rel.RelatedObjects or () if o.is_a("IfcProduct")]
    return sorted({e.id(): e for e in out}.values(), key=lambda e: e.GlobalId)  # IFC keeps them in no order


def _read(schedule, calendar: C.Calendar) -> dict[str, Row]:
    """Every task of the schedule by id, parents before their tasks."""
    rows: dict[str, Row] = {}
    if schedule is None:
        return rows
    queue = collections.deque((t, "") for t in ifcopenshell.util.sequence.get_root_tasks(schedule) if t.is_a("IfcTask"))
    while queue:
        task, parent = queue.popleft()
        if task.GlobalId in rows:
            continue
        inside = [t for t in ifcopenshell.util.sequence.get_nested_tasks(task) if t.is_a("IfcTask")]
        data = ifcopenshell.util.element.get_pset(task, TASK_PSET) or {}
        time = getattr(task, "TaskTime", None)
        start = _date(time.ScheduleStart if time is not None else data.get("Start"))
        finish = _date(time.ScheduleFinish if time is not None else data.get("Finish"))
        rows[task.GlobalId] = Row(
            id=task.GlobalId, entity=task, code=str((task.TaskId if _old() else task.Identification) or ""),
            name=task.Name or "", kind=_kind(task), parent=parent, summary=bool(inside), days=_days(task, data, calendar),
            # a task from another tool keeps its own planned start
            not_before=_date(data.get("NotBefore")) if data else start,
            elements=_elements_of(task), source=str(data.get("Source") or ""), start=start, finish=finish)
        queue.extend((t, task.GlobalId) for t in inside)
    for row in rows.values():
        for rel in row.entity.IsSuccessorFrom or ():
            before = rel.RelatingProcess
            if before is not None and before.GlobalId in rows and not row.summary and not rows[before.GlobalId].summary:
                row.links.append((before.GlobalId, LINK_OF.get(rel.SequenceType, "FS"), _lag_days(rel)))
    return rows


def _phases() -> list[dict]:
    """The dated phases of D214 that no edit has converted yet."""
    from . import settings

    data = settings.current().get(PHASE_KEY)
    return [p for p in data if isinstance(p, dict)] if isinstance(data, list) else []


def _phase_rows() -> dict[str, Row]:
    rows = {p["id"]: Row(id=p["id"], entity=None, code=str(n), name=p["name"], not_before=_date(p["start"]),
                         days=(_date(p["end"]) - _date(p["start"])).days + 1)
            for n, p in enumerate(sorted(_phases(), key=lambda p: (p["start"], p["name"])), start=1)}
    for pset in B._model.by_type("IfcPropertySet"):
        if pset.Name == PHASE_PSET:
            phase = next((p.NominalValue.wrappedValue for p in pset.HasProperties if p.Name == "Phase" and p.NominalValue), "")
            if phase in rows:
                rows[phase].elements += [e for e in B._pset_users(pset) if e.is_a("IfcProduct")]
    return rows


def _load() -> tuple[object, C.Calendar, dict[str, Row]]:
    schedule = _find_schedule()
    if schedule is None and _phases():
        return None, C.Calendar(range(1, 8)), _phase_rows()  # a phase counted every day
    calendar = _calendar(schedule)
    return schedule, calendar, _read(schedule, calendar)


def _solve(rows: dict[str, Row], calendar: C.Calendar) -> dict[str, C.Dates]:
    """The dates of every task; a task that holds others spans them."""
    leaves = {i: C.Task(i, r.days, r.not_before or (r.start if not r.links else None), r.links, r.name)
              for i, r in rows.items() if not r.summary}
    dates = C.solve(leaves, calendar, dt.date.today())
    inside: dict[str, list[str]] = {}
    for i, r in rows.items():
        inside.setdefault(r.parent, []).append(i)

    def span(i: str) -> C.Dates:
        if i not in dates:
            parts = [span(c) for c in inside[i]]
            dates[i] = C.Dates(min(p.start for p in parts), max(p.finish for p in parts), min(p.slack for p in parts),
                               any(p.critical for p in parts), min(p.begin for p in parts))
        return dates[i]

    for i in rows:
        span(i)
    return dates


def _natural(text: str) -> list:
    return [(0, int(p), "") if p.isdigit() else (1, 0, p.lower()) for p in re.findall(r"\d+|\D+", text)]


def _in_order(rows: dict[str, Row], dates: dict[str, C.Dates]) -> list[tuple[Row, int]]:
    """(task, depth) as the table lists them: by start date and number, each task's own tasks under it."""
    inside: dict[str, list[Row]] = {}
    for r in rows.values():
        inside.setdefault(r.parent, []).append(r)
    out = []

    def walk(parent: str, depth: int) -> None:
        for r in sorted(inside.get(parent, ()), key=lambda r: (dates[r.id].start, _natural(r.code), r.name)):
            out.append((r, depth))
            walk(r.id, depth + 1)

    walk("", 0)
    return out


def _link_text(row: Row, rows: dict[str, Row]) -> str:
    """The links as a planner types them: "3, 5SS+2"."""
    return ", ".join(rows[b].code + ("" if link == "FS" and not lag else link) + (f"{lag:+d}" if lag else "")
                     for b, link, lag in sorted(row.links, key=lambda x: _natural(rows[x[0]].code)))


def parse_links(text: str, rows: dict[str, Row]) -> list[tuple]:
    """"3, 5SS+2" as links. A code can have letters, so the longest one that is a task wins."""
    codes = {r.code: r for r in rows.values()}
    out = []
    for item in filter(None, (p.strip() for p in re.split(r"[,;]", str(text or "")))):
        match = (item, None, None) if item in codes else None
        if match is None:
            m = re.fullmatch(r"(.+?)\s*(FS|SS|FF|SF)?\s*([+-]\s*\d+)?\s*d?", item, re.IGNORECASE)
            match = m.groups() if m else None
        if match is None or match[0] not in codes:
            raise ValueError(f"there is no task {match[0] if match else item}")
        out.append((codes[match[0]].id, (match[1] or "FS").upper(), int((match[2] or "0").replace(" ", ""))))
    return out


# ------------------------------------------------------------------ writing (inside an action)

def _set_pset(entity, name: str, values: dict) -> None:
    data = ifcopenshell.util.element.get_pset(entity, name)
    if data and all(data.get(k) == v for k, v in values.items()):
        return
    pset = B._model.by_id(data["id"]) if data else ifcopenshell.api.pset.add_pset(B._model, product=entity, name=name)
    ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties=values)


def _old_time(moment: dt.datetime):
    """IFC2X3 has entities for a date and a time."""
    f, convert = B._model, ifcopenshell.util.date.datetime2ifc
    return f.create_entity("IfcDateAndTime", f.create_entity("IfcCalendarDate", **convert(moment, "IfcCalendarDate")),
                           f.create_entity("IfcLocalTime", **convert(moment, "IfcLocalTime")))


def _ensure_schedule(calendar: C.Calendar | None = None):
    schedule = _find_schedule()
    if schedule is None:
        f = B._model
        schedule = ifcopenshell.api.root.create_entity(f, ifc_class="IfcWorkSchedule", name="Construction schedule")
        now, begin = dt.datetime.now().replace(microsecond=0), dt.datetime.combine(dt.date.today(), dt.time(8))
        if _old():
            schedule.Identifier = "1"
            schedule.CreationDate, schedule.StartTime = _old_time(now), _old_time(begin)
        else:
            schedule.PredefinedType = "PLANNED"
            schedule.CreationDate, schedule.StartTime = now.isoformat(), begin.isoformat()
            ifcopenshell.api.project.assign_declaration(f, definitions=[schedule], relating_context=f.by_type("IfcProject")[0])
    if not ifcopenshell.util.element.get_pset(schedule, CALENDAR_PSET):
        _set_pset(schedule, CALENDAR_PSET, _calendar_text(calendar or _calendar(schedule)))
    return schedule


def _drop(rel) -> None:
    history = rel.OwnerHistory
    B._model.remove(rel)
    if history is not None:
        ifcopenshell.util.element.remove_deep2(B._model, history)


def _set_kind(task, kind: str) -> None:
    if _kind(task) == kind and (_old() or task.PredefinedType not in (None, "NOTDEFINED")):
        return  # another tool's finer type (INSTALLATION, DISMANTLE) stays
    task.ObjectType = kind.upper() if _old() or kind == "temporary" else None
    if not _old():
        task.PredefinedType = IFC_TYPE[kind]


def _new_task(schedule, parent, code: str, name: str, kind: str, days: int, not_before: dt.date | None, source: str = ""):
    f = B._model
    task = ifcopenshell.api.root.create_entity(f, ifc_class="IfcTask", name=name)
    task.IsMilestone = days == 0
    _set_code(task, code)
    _set_kind(task, kind)
    if parent is not None:
        ifcopenshell.api.nest.assign_object(f, related_objects=[task], relating_object=parent)
    else:
        ifcopenshell.api.control.assign_control(f, relating_control=schedule, related_objects=[task])
    _set_pset(task, TASK_PSET, {"Days": days, "NotBefore": not_before.isoformat() if not_before else "", "Source": source})
    return task


def _set_code(task, code: str) -> None:
    if _old():
        task.TaskId = code
    else:
        task.Identification = code


def _set_links(task, links) -> None:
    for rel in list(task.IsSuccessorFrom or ()):
        lag = rel.TimeLag
        _drop(rel)
        if not _old() and lag is not None and not B._model.get_total_inverses(lag):
            B._model.remove(lag)
    for before, link, lag in links:
        rel = ifcopenshell.api.root.create_entity(B._model, ifc_class="IfcRelSequence")
        rel.RelatingProcess, rel.RelatedProcess = B._model.by_guid(before), task
        rel.SequenceType = IFC_LINK[link]
        if _old():
            rel.TimeLag = lag * DAY_SECONDS
        elif lag:
            rel.TimeLag = B._model.create_entity("IfcLagTime", LagValue=B._model.create_entity(
                "IfcDuration", f"{'-' if lag < 0 else ''}P{abs(lag)}D"), DurationType="WORKTIME")


def _detach(elements, task=None, only_kind: str = "") -> None:
    """Take elements out of a task, or of every task (of one kind)."""
    wanted = {e.id() for e in elements}

    def leaves(t) -> bool:
        return t.is_a("IfcTask") and (task is None or t == task) and (not only_kind or _kind(t) == only_kind)

    for e in elements:
        for rel in list(e.ReferencedBy or ()):
            kept = [o for o in rel.RelatedObjects if not leaves(o)]
            if len(kept) == len(rel.RelatedObjects):
                continue
            if kept:
                rel.RelatedObjects = kept
            else:
                _drop(rel)
    for rel in {r.id(): r for e in elements for r in e.HasAssignments or () if r.is_a("IfcRelAssignsToProcess")}.values():
        if not leaves(rel.RelatingProcess):
            continue
        kept = [o for o in rel.RelatedObjects if o.id() not in wanted]
        if kept:
            rel.RelatedObjects = kept
        else:
            _drop(rel)


def _attach(elements, task) -> None:
    """Give elements to a task. An element is built once (and demolished once): it leaves the task it had."""
    kind = _kind(task)
    if kind in ("construct", "demolish"):
        _detach(elements, only_kind=kind)
    else:
        _detach(elements, task)
    if kind == "construct":
        for e in elements:
            rel = ifcopenshell.api.root.create_entity(B._model, ifc_class="IfcRelAssignsToProduct", name=OUTPUT)
            rel.RelatedObjects, rel.RelatingProduct = [task], e
        return
    rel = next(iter(task.OperatesOn or ()), None)
    if rel is None:
        rel = ifcopenshell.api.root.create_entity(B._model, ifc_class="IfcRelAssignsToProcess", name=OUTPUT)
        rel.RelatingProcess, rel.RelatedObjects = task, list(elements)
    else:
        rel.RelatedObjects = [*rel.RelatedObjects, *elements]


def _delete_task(task) -> None:
    f = B._model
    for t in ifcopenshell.util.sequence.get_nested_tasks(task):
        _delete_task(t)
    _set_links(task, ())
    for rel in list(task.IsPredecessorTo or ()):
        _drop(rel)
    _detach(_elements_of(task), task)
    for rel in list(task.OperatesOn or ()):
        _drop(rel)
    for rel in list(task.HasAssignments or ()):
        others = [o for o in rel.RelatedObjects if o != task]
        if others:
            rel.RelatedObjects = others
        else:
            _drop(rel)
    if any(rel.is_a("IfcRelNests") for rel in (task.Decomposes if _old() else task.Nests) or ()):
        ifcopenshell.api.nest.unassign_object(f, related_objects=[task])
    for data in ifcopenshell.util.element.get_psets(task).values():
        ifcopenshell.api.pset.remove_pset(f, product=task, pset=f.by_id(data["id"]))
    time = getattr(task, "TaskTime", None)
    history = task.OwnerHistory
    f.remove(task)
    if time is not None and not f.get_total_inverses(time):
        f.remove(time)
    if history is not None:
        ifcopenshell.util.element.remove_deep2(f, history)


def _convert_phases() -> dict[str, str]:
    """Make the D214 phases tasks; {phase id: task id}. Their settings and property sets go."""
    from . import settings

    if _find_schedule() is not None or not _phases():
        return {}
    rows = _phase_rows()
    schedule = _ensure_schedule(C.Calendar(range(1, 8)))
    ids = {}
    for row in rows.values():
        task = _new_task(schedule, None, row.code, row.name, "construct", row.days, row.not_before)
        if row.elements:
            _attach(row.elements, task)
        ids[row.id] = task.GlobalId
    for pset in [p for p in B._model.by_type("IfcPropertySet") if p.Name == PHASE_PSET]:
        for e in B._pset_users(pset):
            ifcopenshell.api.pset.remove_pset(B._model, product=e, pset=pset)
    settings.set_project_settings(json.dumps({PHASE_KEY: []}))
    return ids


def _settle(schedule) -> tuple[dict[str, Row], dict[str, C.Dates]]:
    """Calculate the schedule and write the dates that changed."""
    calendar = _calendar(schedule)
    rows = _read(schedule, calendar)
    for r in rows.values():
        if not r.summary and not r.links and r.not_before is None and r.start is not None:
            r.not_before = r.start  # its last link went: it stays where it was
            _set_pset(r.entity, TASK_PSET, {"NotBefore": r.start.isoformat()})
    dates = _solve(rows, calendar)
    for i, d in dates.items():
        r = rows[i]
        days = calendar.count(d.start, d.finish) if r.summary else r.days
        r.entity.IsMilestone = days == 0
        if _old():
            _set_pset(r.entity, TASK_PSET, {"Start": d.start.isoformat(), "Finish": d.finish.isoformat()})
            continue
        time = r.entity.TaskTime
        if time is None:
            time = r.entity.TaskTime = B._model.create_entity("IfcTaskTime")
        values = {"DurationType": "WORKTIME", "ScheduleDuration": f"P{days}D",
                  "ScheduleStart": f"{d.start.isoformat()}T{'17' if days == 0 else '08'}:00:00",
                  "ScheduleFinish": f"{d.finish.isoformat()}T17:00:00", "TotalFloat": f"P{max(0, d.slack)}D",
                  "IsCritical": d.critical}
        for key, value in values.items():
            if getattr(time, key) != value:
                setattr(time, key, value)
    if dates and not _old():
        first, last = min(d.start for d in dates.values()), max(d.finish for d in dates.values())
        for key, value in (("StartTime", f"{first.isoformat()}T08:00:00"), ("FinishTime", f"{last.isoformat()}T17:00:00")):
            if getattr(schedule, key) != value:
                setattr(schedule, key, value)
    return rows, dates


def _edit(action) -> str:
    """Run `action(schedule, ids)` as one undo step and calculate the schedule. `ids` finds a converted phase."""
    if B._model is None:
        return A._fail("no model open")
    extra: dict = {}

    def run():
        ids = _convert_phases()
        schedule = _ensure_schedule()
        extra.update(action(schedule, ids) or {})
        _settle(schedule)
        return 1, [], []

    try:
        r = B._run_settings(run) if _phases() else B._run(run, affects_drawings=False)
    except (ValueError, RuntimeError) as ex:
        return A._fail(str(ex))
    except Exception as ex:  # noqa: BLE001
        return A._fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, **extra})


def _task(rows: dict[str, Row], ids: dict[str, str], id: str) -> Row:
    row = rows.get(ids.get(id, id))
    if row is None:
        raise ValueError(f"unknown task {id}")
    return row


def _products(guids_json) -> list:
    elements = [e for e in B._elements(guids_json) if e.is_a("IfcProduct") and not e.is_a("IfcSpatialElement")
                and not e.is_a("IfcSpatialStructureElement") and not e.is_a("IfcAnnotation")
                and not e.is_a("IfcFeatureElement") and not e.is_a("IfcOpeningElement")] if guids_json else []
    if not elements:
        raise ValueError("select model elements")
    return elements


# ------------------------------------------------------------------ the bridge: the schedule

def construction_schedule() -> str:
    """The tasks in the order the table lists them, with their dates, links, elements, slack and critical path."""
    if B._model is None:
        return A._fail("no model open")
    try:
        _schedule, calendar, rows = _load()
        dates = _solve(rows, calendar)
    except ValueError as ex:  # another tool's file can hold a loop
        return A._fail(str(ex))
    tasks = []
    for r, depth in _in_order(rows, dates):
        d = dates[r.id]
        tasks.append({"id": r.id, "code": r.code, "name": r.name, "kind": r.kind, "parent": r.parent, "depth": depth,
                      "summary": r.summary, "days": calendar.count(d.start, d.finish) if r.summary else r.days,
                      "start": d.start.isoformat(), "finish": d.finish.isoformat(),
                      "not_before": r.not_before.isoformat() if r.not_before and r.links else "",
                      "slack": max(0, d.slack), "critical": d.critical, "links": _link_text(r, rows),
                      "predecessors": [{"id": b, "link": link, "lag": lag} for b, link, lag in r.links],
                      "elements": [e.GlobalId for e in r.elements]})
    return B._dump({"ok": True, "tasks": tasks, "start": min((t["start"] for t in tasks), default=""),
                    "finish": max((t["finish"] for t in tasks), default=""), "workdays": list(calendar.workdays),
                    "holidays": [h.isoformat() for h in calendar.holidays]})


def save_construction_task(data_json) -> str:
    """Add a task, or change the given fields of one ({"id"}). Fields: name, code, kind (construct, demolish,
    temporary, work), days (0: a milestone), start (the task does not begin before it; "" for none), finish (sets the
    days), predecessors ("3, 5SS+2"), parent (a task's id, "" for none)."""
    try:
        data = json.loads(data_json) if isinstance(data_json, str) else dict(data_json)
        if not isinstance(data, dict):
            raise ValueError("a task is a table")
        unknown = set(data) - {"id", "name", "code", "kind", "days", "start", "finish", "predecessors", "parent"}
        if unknown:
            raise ValueError(f"unknown task field {sorted(unknown)[0]}")
    except (TypeError, ValueError) as ex:
        return A._fail(str(ex))

    def action(schedule, ids):
        calendar = _calendar(schedule)
        rows = _read(schedule, calendar)
        codes = {r.code: r.id for r in rows.values()}
        if data.get("id"):
            row = _task(rows, ids, data["id"])
        else:
            if not str(data.get("name") or "").strip():
                raise ValueError("type a task name")
            code = str(max((int(c) for c in codes if c.isdigit()), default=0) + 1)
            first = min((r.start for r in rows.values() if r.start), default=None) or dt.date.today()
            begin = None if data.get("start") or data.get("predecessors") else calendar.date(calendar.index(first))
            task = _new_task(schedule, None, code, "", "construct", 5, begin)
            row = Row(task.GlobalId, task, code=code, days=5, not_before=begin)
            rows[row.id] = row
        task = row.entity
        if row.summary and any(k in data for k in ("days", "start", "finish", "predecessors", "kind")):
            raise ValueError("this task holds other tasks: its dates come from them")
        if "name" in data:
            name = str(data["name"] or "").strip()
            if not name:
                raise ValueError("type a task name")
            task.Name = row.name = name
        if "code" in data:
            code = str(data["code"] or "").strip()
            if not code or re.search(r"[,;]", code):
                raise ValueError("a task number has no commas and is not empty")
            if codes.get(code, row.id) != row.id:
                raise ValueError(f"there is already a task {code}")
            _set_code(task, code)
            row.code = code
        if "kind" in data and data["kind"] != row.kind:
            if data["kind"] not in KINDS:
                raise ValueError(f"a task's kind is one of {', '.join(KINDS)}")
            _detach(row.elements, task)
            _set_kind(task, data["kind"])
            if row.elements:
                _attach(row.elements, task)
        if "parent" in data:
            _move(schedule, rows, row, ids.get(data["parent"], data["parent"]) or "")
        if "predecessors" in data:
            links = parse_links(data["predecessors"], rows)
            if len({b for b, _l, _g in links}) < len(links):
                raise ValueError("a task waits for another one once")
            for before, _link, _lag in links:
                if before == row.id:
                    raise ValueError("a task can't wait for itself")
                if rows[before].summary:
                    raise ValueError(f"task {rows[before].code} holds other tasks: link to one of them")
            _set_links(task, links)
            row.links = links
        if "start" in data:
            row.not_before = _typed_date(data["start"], "the start") if data["start"] else None
            row.start = row.not_before or row.start
        if "days" in data:
            days = data["days"]
            if isinstance(days, bool) or not isinstance(days, (int, float)) or days != int(days) or not 0 <= days <= C.MAX_DAYS:
                raise ValueError(f"the days are a whole number, 0 to {C.MAX_DAYS}")
            row.days = int(days)
        if data.get("finish"):
            finish = _typed_date(data["finish"], "the finish")
            begin = _solve(rows, calendar)[row.id].start
            if finish < begin:
                raise ValueError("a task can't finish before it starts")
            row.days = max(1, calendar.count(begin, finish))
        if row.links and row.not_before:  # a date the links already keep is not a limit
            begin = {i: d.begin for i, d in _solve(rows, calendar).items()}
            leaves = {i: C.Task(i, r.days, None, r.links) for i, r in rows.items() if not r.summary}
            if C.earliest_by_links(leaves[row.id], begin, leaves) >= calendar.index(row.not_before):
                row.not_before = None
        if not row.summary:
            _set_pset(task, TASK_PSET, {"Days": row.days, "NotBefore": row.not_before.isoformat() if row.not_before else ""})
        return {"id": row.id, "code": row.code}

    return _edit(action)


def _move(schedule, rows: dict[str, Row], row: Row, parent: str) -> None:
    """Put a task inside another one, or at the top."""
    if parent == row.parent:
        return
    if parent:
        target = rows.get(parent)
        if target is None:
            raise ValueError(f"unknown task {parent}")
        above = target
        while above is not None:
            if above.id == row.id:
                raise ValueError("a task can't be inside itself")
            above = rows.get(above.parent)
        if target.links or target.elements or any(b == parent for r in rows.values() for b, _l, _g in r.links):
            raise ValueError(f"task {target.code} has elements or links: it can't hold other tasks")
    f = B._model
    if row.parent:
        ifcopenshell.api.nest.unassign_object(f, related_objects=[row.entity])
    else:
        ifcopenshell.api.control.unassign_control(f, relating_control=schedule, related_objects=[row.entity])
    if parent:
        ifcopenshell.api.nest.assign_object(f, related_objects=[row.entity], relating_object=rows[parent].entity)
        rows[parent].summary = True
    else:
        ifcopenshell.api.control.assign_control(f, relating_control=schedule, related_objects=[row.entity])
    if row.parent and not any(r.parent == row.parent for r in rows.values() if r is not row):
        rows[row.parent].summary = False
    row.parent = parent


def delete_construction_tasks(ids_json) -> str:
    """Delete tasks, with the tasks inside them. Their elements stay in the model."""
    try:
        wanted = json.loads(ids_json) if isinstance(ids_json, str) else list(ids_json)
    except ValueError:
        return A._fail("bad list of tasks")
    if not isinstance(wanted, list) or not wanted:
        return A._fail("select a task")

    def action(schedule, ids):
        rows = _read(schedule, _calendar(schedule))
        chosen = {_task(rows, ids, i).id for i in wanted}

        def inside(row: Row) -> bool:
            while row.parent:
                if row.parent in chosen:
                    return True
                row = rows[row.parent]
            return False

        for i in [i for i in chosen if not inside(rows[i])]:
            _delete_task(rows[i].entity)
        return {"deleted": len(chosen)}

    return _edit(action)


def assign_construction_task(guids_json: str, id: str) -> str:
    """Give elements to a task: it builds them, demolishes them, puts them up for a while or works on them."""
    def action(schedule, ids):
        row = _task(_read(schedule, _calendar(schedule)), ids, id)
        if row.summary:
            raise ValueError("this task holds other tasks: give the elements to one of them")
        elements = _products(guids_json)
        _attach(elements, row.entity)
        return {"assigned": len(elements)}

    return _edit(action)


def unassign_construction_task(guids_json: str, id: str = "") -> str:
    """Take elements out of a task, or out of every task."""
    def action(schedule, ids):
        elements = _products(guids_json)
        _detach(elements, _task(_read(schedule, _calendar(schedule)), ids, id).entity if id else None)
        return {"unassigned": len(elements)}

    return _edit(action)


def set_construction_calendar(workdays_json, holidays_json="[]") -> str:
    """The weekdays people work (1 Monday ... 7 Sunday) and the holidays (YYYY-MM-DD). The dates follow."""
    try:
        workdays = json.loads(workdays_json) if isinstance(workdays_json, str) else workdays_json
        holidays = json.loads(holidays_json) if isinstance(holidays_json, str) else holidays_json
        calendar = C.Calendar(workdays, [_typed_date(h, "a holiday") for h in holidays])
    except (TypeError, ValueError) as ex:
        return A._fail(str(ex))
    return _edit(lambda schedule, ids: _set_pset(schedule, CALENDAR_PSET, _calendar_text(calendar)))


def _prune(_changed, _removed):
    """AFTER_ACTION: a deleted element can leave a demolition task's relation empty, which IFC doesn't allow."""
    for rel in B._model.by_type("IfcRelAssignsToProcess"):
        if not rel.RelatedObjects:
            _drop(rel)


B.AFTER_ACTION.append(_prune)


# ------------------------------------------------------------------ a schedule from the model

# (key, name, IFC classes, days for one element): the trades of a level in the order they work.
TRADES = (
    ("foundations", "Foundations", ("IfcFooting", "IfcPile"), 2),
    ("slabs", "Slabs", ("IfcSlab",), 4),
    ("frame", "Columns and beams", ("IfcColumn", "IfcBeam", "IfcMember", "IfcPlate", "IfcElementAssembly",
                                    "IfcReinforcingElement"), 1),
    ("walls", "Walls", ("IfcWall",), 1.5),
    ("stairs", "Stairs and ramps", ("IfcStair", "IfcStairFlight", "IfcRamp", "IfcRampFlight", "IfcRailing"), 2),
    ("roof", "Roof", ("IfcRoof",), 8),
    ("openings", "Doors, windows and facades", ("IfcDoor", "IfcWindow", "IfcCurtainWall"), 1),
    ("services", "Services", ("IfcDistributionElement",), 1),
    ("finishes", "Finishes", ("IfcCovering",), 1.5),
    ("fittings", "Furniture and equipment", ("IfcElement",), 0.5),  # and whatever is left
)
STRUCTURE = ("foundations", "slabs", "frame", "walls", "stairs", "roof")
DEMOLITION_DAYS = 1


def _guess(one: float, count: int) -> int:
    """The days of a task, before anybody says better: a bigger job also has a bigger crew."""
    return max(1, math.ceil(one * math.sqrt(count) - 1e-9))


def _trade(element) -> str:
    if element.is_a("IfcSlab") and getattr(element, "PredefinedType", None) == "ROOF":
        return "roof"
    return next(key for key, _name, classes, _one in TRADES if any(element.is_a(c) for c in classes))


def _building_elements() -> list:
    """The elements someone builds: not openings, parts of other elements, or the content of drawn-once models."""
    out = []
    for e in B._model.by_type("IfcElement"):
        if e.is_a("IfcFeatureElement") or e.is_a("IfcOpeningElement") or e.is_a("IfcVirtualElement"):
            continue
        if not e.Representation and not e.IsDecomposedBy:
            continue
        if ifcopenshell.util.element.get_aggregate(e) is not None:
            continue
        storey = ifcopenshell.util.element.get_container(e, ifc_class="IfcBuildingStorey")
        if storey is not None and A._is_model(storey):
            continue
        out.append((e, storey))
    return out


def _unscheduled(rows: dict[str, Row]) -> list:
    """The new elements that no task has and that no scheduled element takes along."""
    from . import renovation

    have = {e.id() for r in rows.values() for e in r.elements}
    out = []
    for e, _storey in _building_elements():
        host = _host(e)
        if e.id() not in have and not (host is not None and host.id() in have) and renovation.status_of(e) != "existing":
            out.append(e)
    return out


def construction_unscheduled() -> str:
    """The GlobalIds of the new elements no task builds: they stand from the first day."""
    if B._model is None:
        return A._fail("no model open")
    return B._dump({"ok": True, "guids": [e.GlobalId for e in _unscheduled(_load()[2])]})


def generate_construction_schedule(start: str, options_json: str = "") -> str:
    """Make a schedule from the model: a task for each trade on each level, linked in building order, with the
    elements it builds. The days are a first guess from the number of elements. Options: {"replace": bool (delete the
    tasks there are), "names": {trade: name, "demolition": name}}."""
    from . import renovation

    try:
        first = _typed_date(start, "the start")
        options = json.loads(options_json) if options_json else {}
        if not isinstance(options, dict) or not isinstance(options.get("names", {}), dict):
            raise ValueError("bad options")
    except ValueError as ex:
        return A._fail(str(ex))
    names = {key: name for key, name, _classes, _one in TRADES} | {"demolition": "Demolition"}
    names |= {k: str(v) for k, v in options.get("names", {}).items() if k in names and str(v).strip()}
    one = {key: days for key, _name, _classes, days in TRADES}

    def action(schedule, _ids):
        rows = _read(schedule, _calendar(schedule))
        if rows and not options.get("replace"):
            raise ValueError("the model already has a construction schedule")
        for row in [r for r in rows.values() if not r.parent]:
            _delete_task(row.entity)
        levels: dict[str, dict] = {}
        demolished = []
        for e, storey in _building_elements():
            status = renovation.status_of(e)
            if status == "demolish":
                demolished.append(e)
            if status not in ("new", "auxiliary"):
                continue
            key = storey.GlobalId if storey is not None else ""
            level = levels.setdefault(key, {"storey": storey, "trades": {}})
            level["trades"].setdefault(_trade(e), []).append(e)
        if not levels and not demolished:
            raise ValueError("the model has no elements to build")
        order = sorted(levels.values(), key=lambda v: (float(v["storey"].Elevation or 0.0) if v["storey"] is not None
                                                       else -math.inf, (v["storey"].Name or "") if v["storey"] else ""))
        count = 0

        def add(parent, name, elements, kind, days, after):
            nonlocal count
            count += 1
            links = list(dict.fromkeys(t.GlobalId for t in after if t is not None))
            task = _new_task(schedule, parent, str(count), name, kind, _guess(days, len(elements)),
                             None if links else first)
            _attach(elements, task)
            _set_links(task, [(i, "FS", 0) for i in links])
            return task

        last = add(None, names["demolition"], demolished, "demolish", DEMOLITION_DAYS, ()) if demolished else None
        made = []
        for level in order:  # the structure goes up in one chain
            parent = None
            if len(order) > 1:
                count += 1
                name = (level["storey"].Name if level["storey"] is not None else "") or "-"
                parent = _new_task(schedule, None, str(count), name, "construct", 1, None)
            tasks = {}
            for key in STRUCTURE:
                if elements := level["trades"].get(key):
                    last = tasks[key] = add(parent, names[key], elements, "construct", one[key], (last,))
            made.append((parent, level, tasks, last))
        before: dict = {}
        for k, (parent, level, tasks, own_last) in enumerate(made):  # the other trades follow, level by level
            above = made[k + 1] if k + 1 < len(made) else (None, None, {}, None)
            covered = above[2].get("slabs") or own_last or above[3]
            for key, waits in (("openings", ()), ("services", ()), ("finishes", ("openings", "services")),
                               ("fittings", ("finishes", "openings", "services"))):
                if elements := level["trades"].get(key):
                    own = [tasks[w] for w in waits if w in tasks]
                    tasks[key] = add(parent, names[key], elements, "construct", one[key],
                                     (*(own or [covered]), before.get(key)))
                    before[key] = tasks[key]
        return {"tasks": count}

    return _edit(action)


# ------------------------------------------------------------------ importing a planner's file

def import_construction_schedule(path: str) -> str:
    """Bring in the tasks of a Microsoft Project XML or Primavera P6 XER file. Importing it again updates its tasks and
    keeps their elements; tasks that went from the file go here too."""
    from . import scheduleimport

    try:
        plan = scheduleimport.read(path)
    except (OSError, ValueError) as ex:
        return A._fail(str(ex))
    calendar = C.Calendar(plan["workdays"], plan["holidays"])

    def action(schedule, _ids):
        rows = _read(schedule, _calendar(schedule))
        known = {r.source: r for r in rows.values() if r.source}
        _set_pset(schedule, CALENDAR_PSET, _calendar_text(calendar))
        wanted = {t["source"] for t in plan["tasks"]}
        gone = [r for r in known.values() if r.source not in wanted]
        # out of their old places first, so that no order of moves makes a loop
        for r in rows.values():
            if r.source and r.parent:
                ifcopenshell.api.nest.unassign_object(B._model, related_objects=[r.entity])
                ifcopenshell.api.control.assign_control(B._model, relating_control=schedule, related_objects=[r.entity])
        for r in gone:
            _delete_task(r.entity)
        used = {r.code for r in rows.values() if not r.source}
        made: dict[str, object] = {}
        summaries = {t["parent"] for t in plan["tasks"] if t["parent"]}
        for t in plan["tasks"]:  # parents come first
            code, n = t["code"], 1
            while code in used:
                n += 1
                code = f"{t['code']}-{n}"
            used.add(code)
            row = known.get(t["source"])
            parent = made.get(t["parent"])
            if row is None:
                task = _new_task(schedule, parent, code, t["name"], "construct", t["days"], t["start"], t["source"])
            else:
                task = row.entity
                task.Name = t["name"]
                _set_code(task, code)
                if parent is not None:
                    ifcopenshell.api.control.unassign_control(B._model, relating_control=schedule, related_objects=[task])
                    ifcopenshell.api.nest.assign_object(B._model, related_objects=[task], relating_object=parent)
                if t["source"] in summaries and row.elements:
                    _detach(row.elements, task)
                _set_pset(task, TASK_PSET, {"Days": t["days"], "NotBefore": t["start"].isoformat()})
            made[t["source"]] = task
        for t in plan["tasks"]:
            _set_links(made[t["source"]], [(made[b].GlobalId, link, lag) for b, link, lag in t["links"]])
        # a date that a link already gives is not a limit: the task follows when the one before it moves
        leaves = {t["source"]: C.Task(t["source"], t["days"], t["start"], t["links"], t["name"])
                  for t in plan["tasks"] if t["source"] not in summaries}
        dates = C.solve(leaves, calendar, dt.date.today())
        begin = {i: d.begin for i, d in dates.items()}
        moved = 0
        for i, leaf in leaves.items():
            moved += dates[i].start != leaf.not_before and calendar.is_work(leaf.not_before)
            by_links = C.earliest_by_links(leaf, begin, leaves)
            if by_links is not None and by_links >= calendar.index(leaf.not_before):
                _set_pset(made[i], TASK_PSET, {"NotBefore": ""})
        return {"tasks": len(plan["tasks"]), "added": sum(t["source"] not in known for t in plan["tasks"]),
                "removed": len(gone), "moved": moved, "warnings": plan["warnings"]}

    return _edit(action)


# ------------------------------------------------------------------ what stands on a day

def _host(element):
    """The element a door or window sits in."""
    from . import renovation

    return renovation._host(element)


def _spans(rows: dict[str, Row], dates: dict[str, C.Dates]) -> dict[str, list]:
    """GlobalId -> [(kind, start, finish)]. Parts follow their whole, and doors and windows without a task their wall."""
    own: dict[int, list] = {}
    entities: dict[int, object] = {}
    for r in rows.values():
        d = dates[r.id]
        for e in r.elements:
            entities[e.id()] = e
            own.setdefault(e.id(), []).append((r.kind, d.start, d.finish, r.days == 0))
    out: dict[str, list] = {}

    def give(element, spans) -> None:
        out[element.GlobalId] = spans
        for rel in element.IsDecomposedBy or ():
            for part in rel.RelatedObjects:
                if part.is_a("IfcProduct") and part.id() not in own:
                    give(part, spans)
        for voids in getattr(element, "HasOpenings", None) or ():
            for fills in getattr(voids.RelatedOpeningElement, "HasFillings", None) or ():
                if fills.RelatedBuildingElement.id() not in own:
                    give(fills.RelatedBuildingElement, spans)

    for i, spans in own.items():
        give(entities[i], spans)
    return out


def state_on(spans: list, day: dt.date) -> str:
    """future, gone, built, or the kind of the task at work on the element that day."""
    build = [s for s in spans if s[0] == "construct"]
    demolish = [s for s in spans if s[0] == "demolish"]
    temporary = [s for s in spans if s[0] == "temporary"]
    if demolish:
        _kind, start, finish, milestone = demolish[0]
        if day > finish or (milestone and day >= start):
            return "gone"
        if day >= start:
            return "demolish"
    if build:
        _kind, start, finish, milestone = build[0]
        if day < start:
            return "future"
        if day <= finish and not milestone:
            return "construct"
    elif temporary and not demolish:
        if any(s[1] <= day <= s[2] for s in temporary):
            return "temporary"
        return "future" if day < min(s[1] for s in temporary) else "gone"
    if any(s[0] == "work" and s[1] <= day <= s[2] for s in spans):
        return "work"
    return "built"


def _timeline(rows: dict[str, Row], dates: dict[str, C.Dates]) -> list[dict]:
    """[{date, states}]: the first step has every scheduled element, the others only what changes that day."""
    one = dt.timedelta(days=1)
    changes: dict[dt.date, dict[str, str]] = {}
    first = min(d.start for d in dates.values()) - one
    changes[first] = {}
    same: dict[tuple, list] = {}  # the elements of a task have the same spans: work them out once
    for guid, spans in _spans(rows, dates).items():
        steps = same.get(tuple(spans))
        if steps is None:
            days = sorted({first, *(d for s in spans for d in (s[1], s[2] + one))})
            steps, previous = [], None
            for day in days:
                state = state_on(spans, day)
                if state != previous:
                    steps.append((day, state))
                previous = state
            same[tuple(spans)] = steps
        for day, state in steps:
            changes.setdefault(day, {})[guid] = state
    return [{"date": day.isoformat(), "states": changes[day]} for day in sorted(changes)]


def construction_timeline() -> str:
    """For playing the schedule: {start, finish, steps, colours, hidden}. Each step has the elements whose state changes
    on its date; the state on a day is the last one up to it. An element with no task always stands."""
    if B._model is None:
        return A._fail("no model open")
    try:
        _schedule, calendar, rows = _load()
        if not rows:
            return A._fail("there are no tasks")
        dates = _solve(rows, calendar)
    except ValueError as ex:
        return A._fail(str(ex))
    return B._dump({"ok": True, "start": min(d.start for d in dates.values()).isoformat(),
                    "finish": max(d.finish for d in dates.values()).isoformat(), "steps": _timeline(rows, dates),
                    "colours": COLOURS, "hidden": list(HIDDEN)})


def construction_day(date: str = "") -> str:
    """The model on a day: {hidden: [GlobalIds], colours: {GlobalId: colour}, tasks: names at work}. The end of the
    schedule by default."""
    timeline = json.loads(construction_timeline())
    if not timeline["ok"]:
        return B._dump(timeline)
    try:
        day = _typed_date(date, "the date").isoformat() if date else ""
    except ValueError as ex:
        return A._fail(str(ex))
    day = day or (dt.date.fromisoformat(timeline["finish"]) + dt.timedelta(days=1)).isoformat()
    # before the schedule begins nothing of it stands
    states: dict[str, str] = dict(timeline["steps"][0]["states"])
    for step in timeline["steps"]:
        if step["date"] <= day:
            states.update(step["states"])
    tasks = json.loads(construction_schedule())["tasks"]
    return B._dump({"ok": True, "date": day, "hidden": [g for g, s in states.items() if s in HIDDEN],
                    "colours": {g: COLOURS[s] for g, s in states.items() if s in COLOURS},
                    "tasks": [t["name"] for t in tasks if not t["summary"] and t["start"] <= day <= t["finish"]]})


def construction_frames(seconds, fps) -> str:
    """The date of each frame of a video of the schedule: an even speed, then the finished building for a moment."""
    from . import walkthrough

    timeline = json.loads(construction_timeline())
    if not timeline["ok"]:
        return B._dump(timeline)
    try:
        n = walkthrough._count(float(seconds), int(fps), False)
    except (TypeError, ValueError) as ex:
        return A._fail(str(ex))
    first = dt.date.fromisoformat(timeline["start"])
    days = (dt.date.fromisoformat(timeline["finish"]) - first).days + 1  # and the day after the end
    moving = max(1, n - max(1, n // 10))
    dates = [(first + dt.timedelta(days=min(days, i * days // moving))).isoformat() for i in range(n)]
    return B._dump({"ok": True, "dates": dates, "fps": int(fps)})
