# SPDX-License-Identifier: GPL-3.0-or-later
"""Construction schedules from planning programs (D411): Microsoft Project XML and Primavera P6 XER, read as plain data.

`read(path)` gives {name, workdays, holidays, tasks, warnings}. Tasks come parents first; each has {source, code, name,
parent, days, start, links: [(source, FS|SS|FF|SF, lag)]}. Times of day are dropped: a schedule here counts whole
working days in one calendar, the project's own. Nothing in the file is run and no address in it is opened.
"""
from __future__ import annotations

import datetime as dt
import pathlib
import re
import xml.etree.ElementTree as ET

from .schedulecalc import MAX_DAYS, Calendar

MAX_BYTES = 200 * 1024 * 1024
MSP = "{http://schemas.microsoft.com/project}"
MSP_LINKS = {"0": "FF", "1": "FS", "2": "SF", "3": "SS"}
MSP_PERCENT = {"19", "20", "51", "52"}  # LagFormat: a share of the other task
MSP_ELAPSED = {"4", "6", "8", "10", "12", "36", "38", "40", "42", "44"}  # LagFormat: counted day and night


def read(path: str) -> dict:
    file = pathlib.Path(path)
    if file.stat().st_size > MAX_BYTES:
        raise ValueError("the file is too big")
    data = file.read_bytes()
    if data.startswith(b"ERMHDR"):
        plan = _xer(data)
    elif file.suffix.lower() == ".mpp" or data.startswith(b"\xd0\xcf\x11\xe0"):
        raise ValueError("save the project as XML in Microsoft Project, then import that file")
    else:
        plan = _msp(data)
    if not plan["tasks"]:
        raise ValueError("the file has no tasks")
    return plan


# ------------------------------------------------------------------ shared

def _moment(text) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(text).strip()[:19].replace(" ", "T")) if text else None
    except ValueError:
        return None


def _last_day(moment: dt.datetime) -> dt.date:
    """The day a task ends: midnight belongs to the day before."""
    return moment.date() - dt.timedelta(days=1 if moment.time() == dt.time() else 0)


def _finished(tasks: list[dict], calendar: Calendar, warnings: list[str]) -> list[dict]:
    """Days from the dates, links between tasks that exist, and parents first."""
    by_source = {t["source"]: t for t in tasks}
    parents = {t["parent"] for t in tasks if t["parent"]}
    dropped = 0
    for t in tasks:
        start, finish, milestone = t["start"], t.pop("finish"), t.pop("milestone")
        t["days"] = 0 if milestone else min(MAX_DAYS, max(1, calendar.count(start, finish)))
        t["name"] = t["name"].strip() or t["code"]
        links = {}
        for before, link, lag in t["links"]:
            if before not in by_source or before == t["source"] or before in parents or t["source"] in parents:
                dropped += 1
            else:
                links.setdefault(before, (before, link, lag))
        t["links"] = list(links.values())
    if dropped:
        warnings.append(f"{dropped} links to groups of tasks or to tasks outside the file were left out")
    out, done = [], {""}
    waiting = tasks
    while waiting:
        ready = [t for t in waiting if t["parent"] in done]
        if not ready:
            raise ValueError("the file has groups of tasks inside themselves")
        out += ready
        done |= {t["source"] for t in ready}
        waiting = [t for t in waiting if t["source"] not in done]
    return out


# ------------------------------------------------------------------ Microsoft Project XML

def _msp(data: bytes) -> dict:
    if b"<!DOCTYPE" in data or "<!DOCTYPE".encode("utf-16-le") in data or "<!DOCTYPE".encode("utf-16-be") in data:
        raise ValueError("not a Microsoft Project XML file")
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        raise ValueError("not a Microsoft Project XML or Primavera XER file") from None
    if root.tag != MSP + "Project":
        raise ValueError("not a Microsoft Project XML file")

    def text(node, name: str, default: str = "") -> str:
        found = node.find(MSP + name)
        return (found.text or "").strip() if found is not None and found.text else default

    calendar = _msp_calendar(root, text)
    day_minutes = float(text(root, "MinutesPerDay", "480") or 480) or 480.0
    warnings: list[str] = []
    tasks, levels, inactive, undated = [], {}, 0, 0
    lengths: dict[str, int] = {}
    for node in root.iterfind(f"{MSP}Tasks/{MSP}Task"):
        uid = text(node, "UID")
        level = int(text(node, "OutlineLevel", "1") or 1)
        if uid == "0" or level == 0 or text(node, "IsNull") == "1":
            continue
        if text(node, "Active", "1") == "0":
            inactive += 1
            continue
        start, finish = _moment(text(node, "Start")), _moment(text(node, "Finish"))
        if start is None:
            undated += 1
            continue
        finish = finish or start
        parent = next((levels[k] for k in range(level - 1, 0, -1) if k in levels), "")
        levels = {k: v for k, v in levels.items() if k < level} | {level: uid}
        milestone = text(node, "Milestone") == "1" and finish == start
        lengths[uid] = calendar.count(start.date(), _last_day(finish))
        links = []
        for link in node.iterfind(MSP + "PredecessorLink"):
            amount, unit = float(text(link, "LinkLag", "0") or 0), text(link, "LagFormat")
            before = text(link, "PredecessorUID")
            if unit in MSP_PERCENT:
                lag = ("percent", amount / 100)
            elif unit in MSP_ELAPSED:
                lag = amount / 10 / 1440 * len(calendar.workdays) / 7
            else:
                lag = amount / 10 / day_minutes
            links.append((before, MSP_LINKS.get(text(link, "Type", "1"), "FS"), lag))
        tasks.append({"source": uid, "code": text(node, "ID", uid), "name": text(node, "Name"), "parent": parent,
                      "start": start.date(), "finish": _last_day(finish) if finish > start else start.date(),
                      "milestone": milestone, "links": links})
    for t in tasks:
        t["links"] = [(b, link, round(lag[1] * lengths.get(b, 0)) if isinstance(lag, tuple) else round(lag))
                      for b, link, lag in t["links"]]
    if inactive:
        warnings.append(f"{inactive} inactive tasks were left out")
    if undated:
        warnings.append(f"{undated} tasks without dates were left out")
    return {"name": text(root, "Title") or text(root, "Name"), "workdays": calendar.workdays, "holidays": calendar.holidays,
            "tasks": _finished(tasks, calendar, warnings), "warnings": warnings}


def _msp_calendar(root, text) -> Calendar:
    """The project's calendar; one that is based on another takes the days it doesn't say from it."""
    calendars = {text(c, "UID"): c for c in root.iterfind(f"{MSP}Calendars/{MSP}Calendar")}
    chain, uid = [], text(root, "CalendarUID", "1")
    while uid in calendars and calendars[uid] not in chain:
        chain.append(calendars[uid])
        uid = text(calendars[uid], "BaseCalendarUID")
    works = {1: False, 2: True, 3: True, 4: True, 5: True, 6: True, 7: False}  # 1 is Sunday
    holidays: set[dt.date] = set()
    for calendar in reversed(chain):
        for day in calendar.iterfind(f"{MSP}WeekDays/{MSP}WeekDay"):
            kind, working = int(text(day, "DayType", "0") or 0), text(day, "DayWorking") == "1"
            if kind in works:
                works[kind] = working
            elif not working:
                _add_period(holidays, day.find(MSP + "TimePeriod"), text)
        for exception in calendar.iterfind(f"{MSP}Exceptions/{MSP}Exception"):
            # Type 1 is a run of days; a yearly or weekly pattern would need every one of its dates
            if text(exception, "DayWorking") != "1" and (text(exception, "Type", "1") == "1"
                                                         or text(exception, "Occurrences", "1") == "1"):
                _add_period(holidays, exception.find(MSP + "TimePeriod"), text)
    return Calendar([7 if d == 1 else d - 1 for d, on in works.items() if on] or range(1, 8), holidays)


def _add_period(holidays: set, period, text) -> None:
    if period is None:
        return
    first, last = _moment(text(period, "FromDate")), _moment(text(period, "ToDate"))
    if first is None or last is None or (last - first).days > 400:
        return
    day = first.date()
    while day <= max(first.date(), _last_day(last)):
        holidays.add(day)
        day += dt.timedelta(days=1)


# ------------------------------------------------------------------ Primavera P6 XER

def _tables(data: bytes) -> dict[str, list[dict]]:
    try:
        content = data.decode("utf-8")
    except UnicodeDecodeError:
        content = data.decode("cp1252", errors="replace")
    tables: dict[str, list[dict]] = {}
    fields, rows = [], []
    for line in content.splitlines() if "\r" in content or "\n" in content else ():
        mark, _tab, rest = line.partition("\t")
        if mark == "%T":
            rows = tables.setdefault(rest.strip(), [])
        elif mark == "%F":
            fields = rest.split("\t")
        elif mark == "%R":
            rows.append(dict(zip(fields, rest.split("\t"))))
    return tables


def _xer(data: bytes) -> dict:
    tables = _tables(data)
    projects = tables.get("PROJECT", [])
    exported = [p for p in projects if p.get("export_flag") != "N"] or projects
    ids = {p.get("proj_id") for p in exported}
    calendars = {c.get("clndr_id"): c for c in tables.get("CALENDAR", [])}
    chosen = calendars.get(exported[0].get("clndr_id") if exported else None) \
        or next((c for c in calendars.values() if c.get("default_flag") == "Y"), None) or {}
    calendar = _xer_calendar(chosen.get("clndr_data", ""))
    day_hours = _number(chosen.get("day_hr_cnt")) or 8.0
    warnings: list[str] = []
    tasks, skipped, undated = [], 0, 0
    for row in tables.get("TASK", []):
        if row.get("proj_id") not in ids:
            continue
        kind = row.get("task_type", "")
        if kind in ("TT_LOE", "TT_WBS"):  # their dates come from other tasks
            skipped += 1
            continue
        start = next((m for k in ("act_start_date", "early_start_date", "target_start_date") if (m := _moment(row.get(k)))), None)
        finish = next((m for k in ("act_end_date", "early_end_date", "target_end_date") if (m := _moment(row.get(k)))), None)
        start, finish = start or finish, finish or start
        if start is None:
            undated += 1
            continue
        if kind == "TT_FinMile":
            start = finish
        milestone = kind in ("TT_Mile", "TT_FinMile")
        tasks.append({"source": f"T{row.get('task_id')}", "code": row.get("task_code") or row.get("task_id", ""),
                      "name": row.get("task_name", ""), "parent": f"W{row.get('wbs_id')}", "start": start.date(),
                      "finish": max(start.date(), _last_day(finish)), "milestone": milestone, "links": []})
    by_source = {t["source"]: t for t in tasks}
    for row in tables.get("TASKPRED", []):
        task = by_source.get(f"T{row.get('task_id')}")
        if task is not None:
            link = row.get("pred_type", "PR_FS").removeprefix("PR_")
            task["links"].append((f"T{row.get('pred_task_id')}", link if link in ("FS", "SS", "FF", "SF") else "FS",
                                  round((_number(row.get("lag_hr_cnt")) or 0.0) / day_hours)))
    # the groups that have tasks under them; the project itself is not a group
    groups = {f"W{g.get('wbs_id')}": g for g in tables.get("PROJWBS", [])
              if g.get("proj_id") in ids and g.get("proj_node_flag") != "Y"}
    used: dict[str, dict] = {}
    for t in tasks:
        if t["parent"] not in groups:
            t["parent"] = ""
        source, below = t["parent"], t
        while source:
            group = groups[source]
            above = f"W{group.get('parent_wbs_id')}"
            above = above if above in groups else ""
            entry = used.get(source)
            if entry is None:
                entry = used[source] = {"source": source, "code": group.get("wbs_short_name") or source,
                                        "name": group.get("wbs_name", ""), "parent": above, "start": below["start"],
                                        "finish": below["finish"], "milestone": False, "links": []}
            entry["start"], entry["finish"] = min(entry["start"], t["start"]), max(entry["finish"], t["finish"])
            source = above
            if source in used and used[source]["start"] <= t["start"] and used[source]["finish"] >= t["finish"]:
                break
    if skipped:
        warnings.append(f"{skipped} level of effort and summary activities were left out")
    if undated:
        warnings.append(f"{undated} tasks without dates were left out")
    return {"name": exported[0].get("proj_short_name", "") if exported else "", "workdays": calendar.workdays,
            "holidays": calendar.holidays, "tasks": _finished([*used.values(), *tasks], calendar, warnings),
            "warnings": warnings}


def _number(text) -> float | None:
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _xer_calendar(text: str) -> Calendar:
    """P6 keeps a calendar as nested brackets: (0||name(values)(children)). Under DaysOfWeek, 1 is Sunday and a day with
    children (its hours) is worked; under Exceptions, d is an Excel day number and no children is a day off."""
    tokens = re.findall(r"\(|\)|[^()]+", re.sub(r"[\x00-\x1f\x7f]", "", text))
    at = 0

    def group(depth: int = 0) -> list:
        """What is between brackets: strings and lists."""
        nonlocal at
        out: list = []
        while at < len(tokens):
            token = tokens[at]
            at += 1
            if token == "(":
                if depth > 60:
                    raise ValueError("the file's work calendar can't be read")
                out.append(group(depth + 1))
            elif token == ")":
                return out
            elif token.strip():
                out.append(token.strip())
        return out

    def nodes(items):
        """(name, values, children) of each node, at any depth."""
        for item in items:
            if isinstance(item, list):
                if item and isinstance(item[0], str) and "||" in item[0]:
                    values = item[1] if len(item) > 1 else []
                    yield item[0].split("||", 1)[1], " ".join(v for v in values if isinstance(v, str)), \
                        item[2] if len(item) > 2 else []
                else:
                    yield from nodes(item)

    def find(items, name: str) -> list:
        for key, _values, children in nodes(items):
            if key == name:
                return children
            if found := find(children, name):
                return found
        return []

    tree = group()
    workdays = [7 if int(key) == 1 else int(key) - 1 for key, _values, children in nodes(find(tree, "DaysOfWeek"))
                if key.isdigit() and 1 <= int(key) <= 7 and any(True for _ in nodes(children))]
    holidays = []
    for _key, values, children in nodes(find(tree, "Exceptions")):
        m = re.search(r"d\|(\d+)", values)
        if m and not any(True for _ in nodes(children)) and int(m.group(1)) < 110000:
            holidays.append(dt.date(1899, 12, 30) + dt.timedelta(days=int(m.group(1))))
    return Calendar(workdays or (1, 2, 3, 4, 5), holidays)
