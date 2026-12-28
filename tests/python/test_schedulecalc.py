# SPDX-License-Identifier: GPL-3.0-or-later
"""D411: the construction schedule's calendar and critical path."""
import datetime as dt

import pytest

from kimbim.schedulecalc import Calendar, Task, solve

D = dt.date.fromisoformat
MONDAY = D("2026-01-05")


def dates(tasks, calendar=None, start=MONDAY):
    out = solve({t.id: t for t in tasks}, calendar or Calendar(), start)
    return {i: (d.start.isoformat(), d.finish.isoformat()) for i, d in out.items()}


def test_calendar_counts_like_a_day_by_day_walk():
    for calendar in (Calendar(), Calendar(range(1, 8)), Calendar((1, 3, 6), [D("2026-01-07"), D("2026-01-08")]),
                     Calendar(holidays=[D("2026-01-01"), D("2026-05-01"), D("2026-05-02")])):
        first = calendar.index(D("2025-12-29"))
        n = first
        for k in range(400):
            day = D("2025-12-29") + dt.timedelta(days=k)
            assert calendar.index(day) == n
            if calendar.is_work(day):
                assert calendar.date(n) == day
                n += 1
        assert calendar.count(D("2025-12-29"), D("2025-12-29") + dt.timedelta(days=399)) == n - first


def test_a_calendar_needs_a_working_day():
    for bad in ((), (0,), (8,)):
        with pytest.raises(ValueError):
            Calendar(bad)


def test_durations_skip_weekends_and_holidays():
    assert dates([Task("a", 5)]) == {"a": ("2026-01-05", "2026-01-09")}
    assert dates([Task("a", 6)]) == {"a": ("2026-01-05", "2026-01-12")}
    assert dates([Task("a", 6)], Calendar(holidays=[D("2026-01-06")])) == {"a": ("2026-01-05", "2026-01-13")}
    # a start on a day off moves to the next working day
    assert dates([Task("a", 1, D("2026-01-10"))]) == {"a": ("2026-01-12", "2026-01-12")}


@pytest.mark.parametrize("link, lag, expected", [
    ("FS", 0, ("2026-01-12", "2026-01-13")),
    ("FS", 2, ("2026-01-14", "2026-01-15")),
    ("FS", -2, ("2026-01-08", "2026-01-09")),
    ("SS", 0, ("2026-01-05", "2026-01-06")),
    ("SS", 3, ("2026-01-08", "2026-01-09")),
    ("FF", 0, ("2026-01-08", "2026-01-09")),
    ("SF", 4, ("2026-01-07", "2026-01-08")),
])
def test_links(link, lag, expected):
    assert dates([Task("a", 5), Task("b", 2, links=[("a", link, lag)])])["b"] == expected


def test_not_before_holds_a_task_that_its_links_would_let_start():
    b = Task("b", 1, D("2026-02-02"), [("a", "FS", 0)])
    assert dates([Task("a", 5), b])["b"] == ("2026-02-02", "2026-02-02")
    b.not_before = D("2026-01-01")  # the link is later
    assert dates([Task("a", 5), b])["b"] == ("2026-01-12", "2026-01-12")


def test_a_milestone_shows_the_day_the_work_ends():
    out = dates([Task("a", 5), Task("end", 0, links=[("a", "FS", 0)]), Task("begin", 0)])
    assert out["end"] == ("2026-01-09", "2026-01-09")
    assert out["begin"] == ("2026-01-05", "2026-01-05")


def test_critical_path_and_slack():
    tasks = [Task("a", 5), Task("long", 10, links=[("a", "FS", 0)]), Task("short", 3, links=[("a", "FS", 0)]),
             Task("z", 1, links=[("long", "FS", 0), ("short", "FS", 0)])]
    out = solve({t.id: t for t in tasks}, Calendar(), MONDAY)
    assert {i for i, d in out.items() if d.critical} == {"a", "long", "z"}
    assert out["short"].slack == 7 and out["z"].slack == 0


def test_a_loop_is_named():
    tasks = {"a": Task("a", 1, links=[("c", "FS", 0)], name="Walls"), "b": Task("b", 1, links=[("a", "FS", 0)], name="Roof"),
             "c": Task("c", 1, links=[("b", "FS", 0)], name="Paint"), "d": Task("d", 1, name="Alone"),
             "e": Task("e", 1, links=[("a", "FS", 0)], name="After the loop")}
    with pytest.raises(ValueError, match="wait for each other") as error:
        solve(tasks, Calendar(), MONDAY)
    assert all(n in str(error.value) for n in ("Walls", "Roof", "Paint"))
    assert "Alone" not in str(error.value) and "After" not in str(error.value)


def test_dates_out_of_range_are_refused():
    with pytest.raises(ValueError):
        solve({"a": Task("a", 1, D("1950-01-01"))}, Calendar(), MONDAY)
    with pytest.raises(ValueError):
        solve({"a": Task("a", 20000), "b": Task("b", 20000, links=[("a", "FS", 20000)]),
               "c": Task("c", 20000, links=[("b", "FS", 0)])}, Calendar(), MONDAY)
