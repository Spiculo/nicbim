# SPDX-License-Identifier: GPL-3.0-or-later
"""Live agent sessions (D102 phase 2): the app hosts the project, the CLI finds it through the same discovery
file as an offline worker, and calls run on the app's thread with undo steps and selection."""
import json
import shutil
import sys
import threading
import time
from pathlib import Path

import pytest

from kimbim import app_bridge as B
from kimbim import documents as D
from kimbim.agent import client

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import make_house  # noqa: E402


@pytest.fixture(scope="module")
def house_nic(tmp_path_factory) -> Path:
    folder = tmp_path_factory.mktemp("house")
    saved = D._data_dir
    D._data_dir = folder / "data"
    try:
        ifc = folder / "house.ifc"
        make_house.build(str(ifc))
        nic = folder / "house.nic"
        assert json.loads(D.import_ifc(str(ifc), str(nic)))["ok"]
        D.close_document()
    finally:
        D._data_dir = saved
    return nic


@pytest.fixture
def app_house(house_nic, tmp_path, monkeypatch):
    """A .nic opened the way the app opens it: the document is attached, the lock is held by this process."""
    data = tmp_path / "data"
    monkeypatch.setenv("KIMBIM_DATA_DIR", str(data))
    monkeypatch.setattr(D, "_data_dir", None)
    nic = tmp_path / "house.nic"
    shutil.copyfile(house_nic, nic)
    opened = json.loads(D.open_nic(str(nic)))
    assert opened["ok"], opened
    assert json.loads(B.open_model(opened["path"]))["ok"]
    started = json.loads(B.agent_live_start())
    assert started["ok"], started
    yield nic
    B.agent_live_stop()
    D.close_document()


def call_live(nic: Path, tool: str, args: dict, client_id: str = "live-test", task: str = "") -> dict:
    """A CLI/MCP call while the app drains its request queue on this (the test's) thread."""
    out: dict = {}

    def request():
        out["envelope"] = client.request(str(nic), tool, args, client=client_id, task=task)

    thread = threading.Thread(target=request, daemon=True)
    thread.start()
    ui = {}
    end = time.monotonic() + 30
    while thread.is_alive() and time.monotonic() < end:
        pending = json.loads(B.agent_live_pending()).get("request")
        if pending is None:
            time.sleep(0.01)
            continue
        ran = json.loads(B.agent_live_run(pending["id"]))
        if ran.get("busy"):
            time.sleep(0.01)
            continue
        ui = ran.get("ui") or {}
    thread.join(5)
    assert not thread.is_alive(), f"{tool} did not finish"
    return {"envelope": out.get("envelope", {}), "ui": ui}


def test_live_project_info_and_selection(app_house):
    info = call_live(app_house, "project.info", {})["envelope"]
    assert info["ok"] and info["result"]["mode"] == "live"
    walls = call_live(app_house, "elements.find", {"elements": {"kind": "wall"}})["envelope"]
    assert walls["ok"] and walls["result"]["items"]
    guid = walls["result"]["items"][0]["guid"]
    B.agent_live_set_selection(json.dumps([guid]))
    got = call_live(app_house, "selection.get", {})["envelope"]
    assert got["ok"] and got["result"]["elements"][0]["guid"] == guid
    chosen = call_live(app_house, "selection.set", {"elements": [guid]})
    assert chosen["envelope"]["ok"] and chosen["ui"]["select"] == [guid]



def test_live_view_commands(app_house):
    """views.apply and view.* change only the app's view: the reply's ui.view lists what the window applies."""
    walls = call_live(app_house, "elements.find", {"elements": {"kind": "wall"}})["envelope"]["result"]["items"]
    guids = [w["guid"] for w in walls[:2]]
    hidden = call_live(app_house, "view.hide", {"elements": guids})
    assert hidden["envelope"]["ok"] and hidden["ui"]["view"] == [{"action": "hide", "elements": guids}]
    isolated = call_live(app_house, "view.isolate", {"elements": {"kind": "wall"}})
    assert isolated["envelope"]["ok"] and isolated["envelope"]["result"]["shown"] == len(walls)
    assert isolated["ui"]["view"] == [{"action": "isolate", "elements": [w["guid"] for w in walls]}]
    dry = call_live(app_house, "views.save", {"name": "Dry", "capture": True, "dry_run": True})
    assert dry["envelope"]["ok"] and "view" not in dry["ui"]  # a dry run saves nothing in the app
    assert call_live(app_house, "view.show_all", {})["ui"]["view"] == [{"action": "show_all"}]
    assert call_live(app_house, "view.zoom", {})["ui"]["view"] == [{"action": "fit", "elements": []}]
    saved = call_live(app_house, "views.save", {"name": "Here", "capture": True})
    assert saved["ui"]["view"] == [{"action": "save", "name": "Here"}]
    made = call_live(app_house, "views.save", {"name": "Cutaway", "plan": False,
                                               "cut_planes": [{"point": [0, 0, 1.5], "normal": [0, 0, 1]}]})
    assert made["envelope"]["ok"] and "view" not in made["ui"]
    applied = call_live(app_house, "views.apply", {"name": "Cutaway"})
    assert applied["ui"]["view"] == [{"action": "apply", "name": "Cutaway"}]
    missing = call_live(app_house, "views.apply", {"name": "Nowhere"})
    assert missing["envelope"]["error"]["code"] == "not_found" and "view" not in missing["ui"]


def test_live_view_modes_camera_trace_and_section_box(app_house):
    """D250: view.style, view.camera, view.trace and view.section_box become ui.view commands for the window."""
    style = call_live(app_house, "view.style", {"white_model": True, "perspective": False})
    assert style["ui"]["view"] == [{"action": "style", "white_model": True, "perspective": False}]
    camera = call_live(app_house, "view.camera", {"eye": [0, -10, 1.7], "target": [0, 0, 1.5], "fov": 50})
    assert camera["ui"]["view"] == [{"action": "camera", "eye": [0, -10, 1.7], "target": [0, 0, 1.5],
                                     "up": [0.0, 0.0, 1.0], "fov": 50.0}]
    assert call_live(app_house, "view.trace", {"mode": "off"})["ui"]["view"] == [{"action": "trace", "mode": ""}]
    boxed = call_live(app_house, "view.section_box", {"box": {"min": [0, 0, 0], "max": [5, 4, 3]}})
    assert boxed["ui"]["view"] == [{"action": "section_box", "min": [0, 0, 0], "max": [5, 4, 3]}]
    walls = call_live(app_house, "view.section_box", {"elements": {"kind": "wall"}})
    assert walls["ui"]["view"][0]["action"] == "section_box" and walls["ui"]["view"][0]["elements"]
    assert call_live(app_house, "view.section_box", {"off": True})["ui"]["view"] == [{"action": "section_box", "off": True}]

def test_live_task_and_proposal_accept(app_house):
    started = call_live(app_house, "task.start", {"title": "Rename walls"})
    assert started["envelope"]["ok"], started
    task = started["envelope"]["result"]["id"]
    renamed = call_live(app_house, "elements.rename", {"elements": {"kind": "wall"}, "name": "Agent wall"}, task=task)
    assert renamed["envelope"]["ok"] and renamed["ui"].get("edited"), renamed
    finished = call_live(app_house, "task.finish", {"summary": "renamed"}, task=task)
    assert finished["envelope"]["ok"], finished
    listed = json.loads(B.agent_proposals())["proposals"]
    assert [p["id"] for p in listed] == [task]
    accepted = json.loads(B.agent_accept(task))
    assert accepted["ok"], accepted
    assert json.loads(B.agent_proposals())["proposals"] == []
    assert {w.Name for w in B._model.by_type("IfcWall")} == {"Agent wall"}  # combined into the base option


def test_ready_proposals_are_listed_when_the_live_host_is_off(app_house):
    """The proposal bar reads the task files of the open project, so a failed/read-only live host does not
    hide a proposal waiting for review."""
    started = call_live(app_house, "task.start", {"title": "Offline proposal"})
    task = started["envelope"]["result"]["id"]
    call_live(app_house, "elements.rename", {"elements": {"kind": "wall"}, "name": "Offline wall"}, task=task)
    call_live(app_house, "task.finish", {"summary": "offline"}, task=task)
    B.agent_live_stop()
    listed = json.loads(B.agent_proposals())["proposals"]
    assert [p["id"] for p in listed] == [task]


def test_live_task_and_proposal_reject(app_house):
    started = call_live(app_house, "task.start", {"title": "Reject me"})
    task = started["envelope"]["result"]["id"]
    call_live(app_house, "elements.rename", {"elements": {"kind": "wall"}, "name": "Never"}, task=task)
    call_live(app_house, "task.finish", {"summary": "no"}, task=task)
    rejected = json.loads(B.agent_reject(task))
    assert rejected["ok"], rejected
    assert json.loads(B.agent_proposals())["proposals"] == []
    assert all(w.Name != "Never" for w in B._model.by_type("IfcWall"))


def test_app_tools_are_answered_by_the_app(app_house):
    """D390: shortcuts and preferences belong to the app: it answers once, and only a valid request."""
    out: dict = {}

    def ask(args):
        thread = threading.Thread(target=lambda: out.update(e=client.request(str(app_house), "app.set_shortcuts", args)),
                                  daemon=True)
        thread.start()
        while (pending := json.loads(B.agent_live_pending()).get("request")) is None and thread.is_alive():
            time.sleep(0.01)
        return thread, pending

    changes = {"changes": [{"command": "actionWallTool", "keys": "W"}]}
    thread, pending = ask(changes)
    assert pending["app"] and pending["args"] == changes
    assert json.loads(B.agent_live_app_answer("another", "{}"))["ok"] is False
    assert json.loads(B.agent_live_app_answer(pending["id"], json.dumps({"ok": False, "code": "declined"})))["ok"]
    B.agent_live_run(pending["id"])
    thread.join(5)
    assert out["e"]["error"]["code"] == "declined"

    thread, pending = ask(changes)  # the last answer is not used again
    assert pending["app"]
    B.agent_live_run(pending["id"])
    thread.join(5)
    assert out["e"]["error"]["code"] == "needs_app"

    thread, pending = ask({"changes": [{"command": "actionWallTool"}]})
    if pending is not None:
        assert not pending["app"]  # no keys: refused before the user is asked
        B.agent_live_run(pending["id"])
    thread.join(5)
    assert out["e"]["error"]["code"] == "bad_input"
