# SPDX-License-Identifier: GPL-3.0-or-later
"""The construction schedule's arithmetic (D411): the work calendar and the critical path. No IFC here.

Time is counted in **working days**: day `i` is the i-th working day after a fixed epoch, so a duration or a lag
is a plain sum. A task takes the days [start, start + days). A milestone has 0 days.

The four links, each with a lag in working days (it can be negative):

    FS  the task starts after the other one finishes
    SS  the task starts after the other one starts
    FF  the task finishes after the other one finishes
    SF  the task finishes after the other one starts

A task starts as early as its links and its own "not before" date allow.
"""
from __future__ import annotations

import bisect
import dataclasses
import datetime as dt

LINKS = ("FS", "SS", "FF", "SF")
EPOCH = dt.date(1970, 1, 5)  # a Monday
FIRST, LAST = dt.date(1970, 1, 5), dt.date(2200, 1, 1)
MAX_DAYS = 20000
WEEKDAYS = (1, 2, 3, 4, 5)


class Calendar:
    """The days people work: ISO weekdays (1 Monday ... 7 Sunday) less the holidays."""

    def __init__(self, workdays=WEEKDAYS, holidays=()):
        self.workdays = tuple(sorted({int(d) for d in workdays}))
        if not self.workdays or not all(1 <= d <= 7 for d in self.workdays):
            raise ValueError("a work calendar needs at least one weekday, 1 (Monday) to 7 (Sunday)")
        self.holidays = tuple(sorted(set(holidays)))
        # only the holidays that fall on a weekday people work change the count
        self._off = [h for h in self.holidays if h.isoweekday() in self.workdays and h >= EPOCH]

    def is_work(self, day: dt.date) -> bool:
        return day.isoweekday() in self.workdays and day not in self.holidays

    def index(self, day: dt.date) -> int:
        """How many working days there are before `day`: a day off has the index of the next working day."""
        if not FIRST <= day <= LAST:
            raise ValueError(f"the date {day.isoformat()} is out of range")
        weeks, rest = divmod((day - EPOCH).days, 7)
        return weeks * len(self.workdays) + sum(d <= rest for d in self.workdays) - bisect.bisect_left(self._off, day)

    def date(self, index: int) -> dt.date:
        """The working day with this index."""
        low, high = 0, (LAST - EPOCH).days
        if not 0 <= index < self.index(LAST):
            raise ValueError("the schedule goes out of the range of dates")
        while low < high:  # the first day with more than `index` working days up to its end
            mid = (low + high) // 2
            if self.index(EPOCH + dt.timedelta(days=mid + 1)) > index:
                high = mid
            else:
                low = mid + 1
        return EPOCH + dt.timedelta(days=low)

    def count(self, start: dt.date, finish: dt.date) -> int:
        """Working days from `start` to `finish`, both included."""
        return max(0, self.index(finish + dt.timedelta(days=1)) - self.index(start))


@dataclasses.dataclass
class Task:
    id: str
    days: int
    not_before: dt.date | None = None
    links: list = dataclasses.field(default_factory=list)  # (id of the task before, link, lag)
    name: str = ""


@dataclasses.dataclass
class Dates:
    start: dt.date
    finish: dt.date  # the last working day (a milestone's own day)
    slack: int  # working days the task can slip and not move the end
    critical: bool
    begin: int = 0  # the start in working days (Calendar.index)


def earliest_by_links(task: Task, begin: dict[str, int], tasks: dict[str, Task]) -> int | None:
    """The first working day a task's links let it start; None without links."""
    return max((begin[b] + (tasks[b].days if link in ("FS", "FF") else 0) + lag - (task.days if link in ("FF", "SF") else 0)
                for b, link, lag in task.links), default=None)


def order(tasks: dict[str, Task]) -> list[str]:
    """The ids, every task after the ones it waits for. Raises ValueError on a loop."""
    waiting = {i: len(t.links) for i, t in tasks.items()}
    after: dict[str, list[str]] = {i: [] for i in tasks}
    for i, t in tasks.items():
        for before, _link, _lag in t.links:
            after[before].append(i)
    ready = [i for i, n in waiting.items() if n == 0]
    out = []
    while ready:
        i = ready.pop()
        out.append(i)
        for j in after[i]:
            waiting[j] -= 1
            if waiting[j] == 0:
                ready.append(j)
    if len(out) < len(tasks):
        done = set(out)
        # walk back through tasks that are not done: it must come round to one of the loop
        i = next(i for i in tasks if i not in done)
        seen = []
        while i not in seen:
            seen.append(i)
            i = next(b for b, _link, _lag in tasks[i].links if b not in done)
        loop = seen[seen.index(i):]
        raise ValueError("these tasks wait for each other: " + ", ".join(tasks[k].name or k for k in reversed(loop)))
    return out


def solve(tasks: dict[str, Task], calendar: Calendar, default_start: dt.date) -> dict[str, Dates]:
    """Each task's dates, slack and whether it is on the critical path."""
    if not tasks:
        return {}
    sequence = order(tasks)
    start: dict[str, int] = {}
    after_finish: dict[str, bool] = {}  # a milestone that marks the end of another task shows that task's last day
    for i in sequence:
        t = tasks[i]
        begin, driven = None, False
        if t.not_before is not None:
            begin = calendar.index(t.not_before)
        elif not t.links:
            begin = calendar.index(default_start)
        for before, link, lag in t.links:
            other = start[before] + (tasks[before].days if link in ("FS", "FF") else 0) + lag
            earliest = other - (t.days if link in ("FF", "SF") else 0)
            if begin is None or earliest > begin or (earliest == begin and link in ("FS", "FF")):
                begin, driven = earliest, link in ("FS", "FF") and tasks[before].days + lag > 0
        start[i], after_finish[i] = begin, driven
    if min(start.values()) < 0:
        raise ValueError("the schedule goes out of the range of dates")
    end = max(start[i] + tasks[i].days for i in tasks)
    late = {i: end - tasks[i].days for i in tasks}  # the latest start
    for i in reversed(sequence):
        t = tasks[i]
        for before, link, lag in t.links:
            b = tasks[before]
            limit = late[i] + (t.days if link in ("FF", "SF") else 0) - lag - (b.days if link in ("FS", "FF") else 0)
            late[before] = min(late[before], limit)
    out = {}
    for i, t in tasks.items():
        if t.days:
            first, last = calendar.date(start[i]), calendar.date(start[i] + t.days - 1)
        else:
            first = last = calendar.date(start[i] - (1 if after_finish[i] and start[i] > 0 else 0))
        slack = late[i] - start[i]
        out[i] = Dates(first, last, slack, slack <= 0, start[i])
    return out
