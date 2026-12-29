# SPDX-License-Identifier: GPL-3.0-or-later
"""Construction schedule tools (4D, D411): tasks, links, the elements each one builds, a schedule made from the model or
imported from a planning program, and pictures and videos of the building on its dates."""
from __future__ import annotations

import json
import pathlib
import shutil
import tempfile

from ... import app_bridge as B
from ... import sequencing as S
from ... import walkthrough as W
from ..catalogue import SELECTOR, AgentError, bridge, tool
from .snapshot import _POINT, PRESETS, _camera, _out_path, _renderer

_TASK = {"type": "string", "description": "The task's number (its code in sequence.list) or id."}
_DATE = {"type": "string", "description": "YYYY-MM-DD."}
_CAMERA = {"oneOf": [{"type": "string", "enum": PRESETS},
                     {"type": "object", "required": ["eye", "target"], "additionalProperties": False, "properties": {
                         "eye": _POINT, "target": _POINT, "up": {"type": "array", "items": {"type": "number"}},
                         "fov": {"type": "number", "minimum": 0, "maximum": 179}}}],
           "description": "A view-cube preset (default iso-se, framed on the whole building) or {eye, target (project "
                          "units), up, fov (degrees; 0 or none: orthographic)}."}
_SIZE = {"type": "array", "items": {"type": "integer"}, "minItems": 2, "maxItems": 2, "description": "[w, h] in pixels."}
_FIELDS = {
    "kind": {"type": "string", "enum": list(S.KINDS), "description": "construct builds its elements, demolish removes them, "
             "temporary has them only while it runs (a scaffold, a crane), work changes nothing that stands."},
    "days": {"type": "integer", "minimum": 0, "description": "Working days; 0 is a milestone."},
    "start": {"type": "string", "description": "The task does not start before this date (YYYY-MM-DD); \"\" for no limit."},
    "finish": {"type": "string", "description": "Sets the days so that the task ends on this date (YYYY-MM-DD)."},
    "predecessors": {"type": "string", "description": "The tasks it waits for, as a planner writes them: \"3\", "
                     "\"3FS+2, 5SS\" (FS, SS, FF, SF and a lag in working days); \"\" for none."},
    "parent": {"type": "string", "description": "The task that holds it (number or id); \"\" for the top."}}


def _id(task: str) -> str:
    """A task's id from its number or its id."""
    if not task:
        return ""
    for t in bridge(S.construction_schedule)["tasks"]:
        if task in (t["code"], t["id"]):
            return t["id"]
    raise AgentError("bad_input", hint=f"there is no task {task}: sequence.list has them")


@tool("sequence.list", {"properties": {"elements": {
    "type": "boolean", "description": "Give the GlobalIds of each task's elements, not only how many (default false)."}}})
def sequence_list(session, elements=False):
    """List the construction schedule: every task with its number, dates, working days, links, slack, whether it is on the
    critical path and its elements, and the work calendar."""
    r = bridge(S.construction_schedule)
    tasks = []
    for t in r["tasks"]:
        row = {k: t[k] for k in ("code", "id", "name", "kind", "start", "finish", "days", "depth", "summary", "links",
                                 "slack", "critical")}
        row["elements"] = t["elements"] if elements else len(t["elements"])
        if t["not_before"]:
            row["not_before"] = t["not_before"]
        tasks.append(row)
    return {"tasks": tasks, "start": r["start"], "finish": r["finish"], "workdays": r["workdays"], "holidays": r["holidays"]}


@tool("sequence.unscheduled", {})
def sequence_unscheduled(session):
    """The new elements that no task builds. They stand from the first day of the simulation."""
    guids = bridge(S.construction_unscheduled)["guids"]
    return {"count": len(guids), "guids": guids}


@tool("sequence.add", {"required": ["name"], "properties": {"name": {"type": "string"}, **_FIELDS}}, writes=True)
def sequence_add(session, name, **fields):
    """Add a task to the construction schedule. Without a start or predecessors it begins with the schedule."""
    if "parent" in fields:
        fields["parent"] = _id(fields["parent"])
    r = bridge(S.save_construction_task, json.dumps({"name": name, **fields}))
    return {"id": r["id"], "code": r["code"]}


@tool("sequence.update", {"required": ["task"], "properties": {
    "task": _TASK, "name": {"type": "string"}, "code": {"type": "string", "description": "A new number."}, **_FIELDS}},
    writes=True)
def sequence_update(session, task, **fields):
    """Change a task of the construction schedule; the tasks that wait for it follow."""
    if "parent" in fields:
        fields["parent"] = _id(fields["parent"])
    r = bridge(S.save_construction_task, json.dumps({"id": _id(task), **fields}))
    row = next(t for t in bridge(S.construction_schedule)["tasks"] if t["id"] == r["id"])
    return {k: row[k] for k in ("id", "code", "start", "finish", "days", "links")}


@tool("sequence.delete", {"required": ["tasks"], "properties": {"tasks": {"type": "array", "items": _TASK, "minItems": 1}}},
      writes=True)
def sequence_delete(session, tasks):
    """Delete tasks and the tasks inside them. Their elements stay in the model."""
    return {"deleted": bridge(S.delete_construction_tasks, json.dumps([_id(t) for t in tasks]))["deleted"]}


@tool("sequence.assign", {"required": ["elements", "task"], "properties": {"elements": SELECTOR, "task": _TASK}}, writes=True)
def sequence_assign(session, elements, task):
    """Give elements to a task. An element is built by one task and demolished by one: it leaves the one it had."""
    return {"assigned": bridge(S.assign_construction_task, json.dumps(session.resolve(elements)), _id(task))["assigned"]}


@tool("sequence.unassign", {"required": ["elements"], "properties": {"elements": SELECTOR, "task": {
    **_TASK, "description": "Only out of this task (number or id); default every task."}}}, writes=True)
def sequence_unassign(session, elements, task=""):
    """Take elements out of a task, or out of every task."""
    return {"unassigned": bridge(S.unassign_construction_task, json.dumps(session.resolve(elements)), _id(task))["unassigned"]}


@tool("sequence.calendar", {"required": ["workdays"], "properties": {
    "workdays": {"type": "array", "items": {"type": "integer", "minimum": 1, "maximum": 7}, "minItems": 1,
                 "description": "ISO weekdays: 1 Monday ... 7 Sunday."},
    "holidays": {"type": "array", "items": _DATE, "description": "The days off (default none)."}}}, writes=True)
def sequence_calendar(session, workdays, holidays=()):
    """Set the weekdays people work and the holidays. The dates of every task follow."""
    bridge(S.set_construction_calendar, json.dumps(workdays), json.dumps(list(holidays)))
    r = bridge(S.construction_schedule)
    return {k: r[k] for k in ("workdays", "holidays", "start", "finish")}


@tool("sequence.generate", {"required": ["start"], "properties": {
    "start": _DATE, "replace": {"type": "boolean", "description": "Delete the tasks there are first (default false: a model "
                                                                  "with tasks is refused)."}}}, writes=True)
def sequence_generate(session, start, replace=False):
    """Make a schedule from the model: a task for each trade on each level, linked in building order, with its elements. The
    days are a first guess from the number of elements: review them."""
    r = bridge(S.generate_construction_schedule, start, json.dumps({"replace": bool(replace)}))
    return {"tasks": r["tasks"]}


@tool("sequence.import", {"required": ["path"], "properties": {
    "path": {"type": "string", "description": "A Microsoft Project .xml or a Primavera P6 .xer file."}}}, writes=True)
def sequence_import(session, path):
    """Import a schedule from Microsoft Project (XML) or Primavera P6 (XER). Importing the file again updates its tasks and
    keeps the elements they have."""
    r = bridge(S.import_construction_schedule, path)
    return {k: r[k] for k in ("tasks", "added", "removed", "moved", "warnings")}


def _request(session, day: dict, size, camera) -> dict:
    return {"hide": day["hidden"], "colours": day["colours"], "size": list(size), "camera": _camera(session, camera)}


@tool("sequence.snapshot", {"required": ["date"], "properties": {
    "date": _DATE, "out": {"type": "string", "description": "The PNG file; default a new one in the NicBim data folder."},
    "camera": _CAMERA, "size": _SIZE}})
def sequence_snapshot(session, date, out="", camera="iso-se", size=(1024, 768)):
    """A 3D picture of the building as it stands on a date: what is not built yet is hidden, and what is being built,
    demolished, up for a while or worked on has a colour. It changes nothing in the model."""
    if B._model is None:
        raise AgentError("no_model")
    day = bridge(S.construction_day, date)
    out = out or _out_path("", "png")
    _renderer(session).render3d(session, out=out, **_request(session, day, size, camera))
    return {"path": out, "date": day["date"], "tasks": day["tasks"], "hidden": len(day["hidden"]), "colours": S.COLOURS}


@tool("sequence.render", {"properties": {
    "out": {"type": "string", "description": "The video file (.mp4, .mov or .webm); default a new .mp4 in the NicBim data "
                                             "folder."},
    "seconds": {"type": "number", "minimum": 0.1, "maximum": 3600, "description": "Duration (default 15)."},
    "fps": {"type": "integer", "minimum": 1, "maximum": 120, "description": "Frames a second (default 25)."},
    "camera": _CAMERA, "size": _SIZE}})
def sequence_render(session, out="", seconds=15, fps=25, camera="iso-se", size=(1280, 720)):
    """Render the construction schedule into a video, from its first day to the finished building. It changes nothing in the
    model."""
    if B._model is None:
        raise AgentError("no_model")
    out = out or _out_path("", "mp4")
    try:
        W.codec_args(out)
    except ValueError as ex:
        raise AgentError("bad_input", hint=str(ex)) from None
    if error := W.video_error({"size": list(size)}):
        raise AgentError("bad_input", hint=error)
    if W.find_ffmpeg() is None:
        raise AgentError("bridge_error", hint=f"ffmpeg was not found: install it or set {W.ENV_FFMPEG}")
    dates = bridge(S.construction_frames, seconds, fps)["dates"]
    folder = pathlib.Path(tempfile.mkdtemp(prefix="kimbim-4d-"))
    renderer = _renderer(session)
    try:
        drawn, last = None, None
        for index, date in enumerate(dates):
            frame = folder / (W.FRAME_PATTERN % index)
            if date != last:
                day = bridge(S.construction_day, date)
                last = date
                if drawn is None or (day["hidden"], day["colours"]) != drawn[1]:
                    renderer.render3d(session, out=str(frame), **_request(session, day, size, camera))
                    drawn = (frame, (day["hidden"], day["colours"]))
                    continue
            shutil.copyfile(drawn[0], frame)  # nothing changed on the site
        path = bridge(W.encode_walkthrough_video, str(folder), fps, out)["path"]
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return {"path": path, "frames": len(dates), "fps": fps, "start": dates[0], "finish": dates[-1]}
