# SPDX-License-Identifier: GPL-3.0-or-later
"""Organization policy (D399): read NicGit's rules, warn, and leave every other project alone."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from kimbim import app_bridge as B
from kimbim import documents, nicgit, policy
from kimbim import settings as S
from kimbim import versioning as V
from kimbim.cli import main

POLICY = "/api/projects/ana/casa/policy"
AREAS = {"levels": "all", "graphics": "changes", "types": "changes", "rules": "all"}


def answer(role="member", options=None, leads=False):
    return 200, {"role": role, "applies_to_leads": leads, "default_option": "main", "options": {"main": {"areas": AREAS}} if options is None else options}


class Server:
    """A NicGit that answers from `routes`: path -> (status, JSON value, or bytes for a web page)."""

    def __init__(self):
        self.requests = []
        self.routes = {POLICY: answer()}
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                outer.requests.append((self.path, self.headers.get("authorization", "")))
                status, body = outer.routes.get(self.path, (404, {"message": "not found"}))
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(status)
                if status == 302:
                    self.send_header("location", data.decode())
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.host = f"http://127.0.0.1:{self.http.server_address[1]}"
        self.url = f"{self.host}/ana/casa.git"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def close(self):
        self.http.shutdown()
        self.http.server_close()


@pytest.fixture
def server():
    s = Server()
    yield s
    s.close()


@pytest.fixture(autouse=True)
def clean(tmp_path, monkeypatch):
    monkeypatch.setattr(documents, "_data_dir", tmp_path / "data")
    monkeypatch.setattr(policy, "_records", {})
    monkeypatch.setattr(policy, "_remote", {"key": None, "value": None})
    for name in ("_base", "_before", "_after"):
        monkeypatch.setattr(policy, name, {"key": None, "value": None})
    monkeypatch.setattr(policy.G, "token_for", lambda url, token="": "test-token")
    yield
    V.forget()


@pytest.fixture
def project(tmp_path):
    """A versioned project, open in the app."""
    assert json.loads(B.new_project("Casa"))["ok"]
    assert json.loads(V.enable_versioning(str(tmp_path / "casa")))["ok"]
    return V._project


def state(suggest=""):
    out = json.loads(policy.policy_state(suggest))
    assert out["ok"], out
    return out


def change(**settings):
    assert json.loads(S.set_project_settings(json.dumps(settings)))["ok"]


def ids(out):
    return [a["id"] for a in out["areas"]]


PRECOMMIT = [{"check": "model", "mode": "warn"}]


def test_addresses():
    assert policy.address("https://Host.example/ana/casa.git") == ("https://Host.example", "ana", "casa")
    assert policy.address("https://ana:secret@host.example:8443/ana/casa") == ("https://host.example:8443", "ana", "casa")
    for other in ("", "/srv/casa.git", "file:///srv/ana/casa.git", "git@host.example:ana/casa.git",
                  "https://host.example/casa.git", "https://host.example/group/ana/casa.git"):
        assert policy.address(other) is None


def test_no_remote_no_policy_and_no_request(project, monkeypatch):
    monkeypatch.setattr(policy, "read", lambda *a: pytest.fail("a request without a NicGit remote"))
    assert json.loads(policy.policy_refresh()) == {"ok": True, "started": False}
    change(drawing_scale=50)
    assert state("1") == {"ok": True, "reading": False, "active": False, "push_refused": False, "areas": [], "locked": []}
    saved = json.loads(V.save_version("Scale"))
    assert saved["ok"] and "needs_approval" not in saved and "push_refused" not in saved


def test_without_a_token_nothing_is_requested(project, server, monkeypatch):
    monkeypatch.setattr(policy.G, "token_for", lambda url, token="": "")
    project.add_remote("origin", server.url)
    assert policy.update(policy.remote_of(project)[1]) is None
    assert server.requests == [] and not state()["active"]


def test_a_member_is_warned_and_offered_an_option(project, server):
    project.add_remote("origin", server.url)
    assert json.loads(policy.policy_refresh())["started"]
    until = time.time() + 10
    while not state()["active"] and time.time() < until:
        time.sleep(0.02)
    assert {auth for _, auth in server.requests} == {"Bearer test-token"}

    first = state("1")
    assert first["areas"] == [] and first["push_refused"] and first["suggested"] == "main 2"
    change(drawing_scale=50, precommit_checks=PRECOMMIT, level_reference="sea")
    assert ids(state()) == ["rules"]  # the drawing scale is in no area

    # The offered option takes the work; the changes still need approval there, after the save too.
    assert json.loads(V.create_option("main 2"))["ok"]
    saved = json.loads(V.save_version("Rules"))
    assert saved["ok"] and saved["needs_approval"] == ["Rules"] and "push_refused" not in saved
    assert not state()["push_refused"] and ids(state()) == ["rules"]
    change(drawing_scale=100, precommit_checks=[])
    assert state()["areas"] == []  # back to the common version


def test_model_data_is_compared_while_editing(project, server):
    project.add_remote("origin", server.url)
    policy.update(policy.remote_of(project)[1])
    level = json.loads(B.storeys())["storeys"][0]["guid"]
    assert state("1")["areas"] == []
    assert json.loads(B.rename_storey(level, "Ground"))["ok"]
    area, = state()["areas"]
    assert (area["id"], area["items"][0]["field"], area["items"][0]["new"]) == ("levels", "name", "Ground")
    assert json.loads(B.undo())["ok"]
    assert state()["areas"] == []

    wall = json.loads(B.wall_types())["types"][0]["guid"]
    assert json.loads(B.create_wall(level, wall, 0, 0, 5, 0, 3.0))["ok"]
    assert json.loads(V.create_option("main 2"))["ok"]
    assert "needs_approval" not in json.loads(V.save_version("Wall"))

    # Materials: with *Save version*, which has the records of the whole model.
    brick = next(m for m in json.loads(B.materials_state())["materials"] if m["name"] == "Brick")
    assert json.loads(B.apply_materials(json.dumps({"materials": [{**brick, "name": "Clay brick"}]})))["ok"]
    assert json.loads(B.rename_storey(level, "Ground"))["ok"]
    assert ids(state()) == ["levels"]
    assert json.loads(V.save_version("Material"))["needs_approval"] == ["Levels and grids", "Types and materials"]


def test_the_common_version_is_read_on_its_own_thread(project, server, monkeypatch):
    """An edit never waits for a large project's records."""
    project.add_remote("origin", server.url)
    policy.update(policy.remote_of(project)[1])
    change(precommit_checks=PRECOMMIT)
    seen = []
    load = policy._load_before
    monkeypatch.setattr(policy, "_load_before", lambda *a: seen.append(threading.current_thread()) or load(*a))
    assert state()["areas"] == []
    until = time.time() + 10
    while not ids(state()) and time.time() < until:
        time.sleep(0.02)
    assert ids(state()) == ["rules"] and seen[0] is not threading.main_thread()


def test_the_common_version_is_the_servers_option(project, server):
    """A local save on the protected option does not hide the change: the server's version has not moved."""
    project.add_remote("origin", server.url)
    policy.update(policy.remote_of(project)[1])
    project._git("update-ref", "refs/remotes/origin/main", "refs/heads/main")
    change(precommit_checks=PRECOMMIT)
    assert json.loads(V.save_version("Checks"))["needs_approval"] == ["Rules"]
    project._git("update-ref", "refs/remotes/origin/main", "refs/heads/main")  # accepted and fetched
    policy.forget_base()
    assert state("1")["areas"] == []


@pytest.mark.parametrize("role, refused", [("member", True), ("lead", False), ("admin", False), ("viewer", False)])
def test_roles(project, server, role, refused):
    server.routes[POLICY] = answer(role)
    project.add_remote("origin", server.url)
    policy.update(policy.remote_of(project)[1])
    change(precommit_checks=PRECOMMIT)
    out = state("1")
    assert out["active"] and out["push_refused"] is refused and bool(out["areas"]) is refused


@pytest.mark.parametrize("role", ["lead", "admin"])
def test_a_policy_that_binds_leads(project, server, role):
    server.routes[POLICY] = answer(role, leads=True)
    project.add_remote("origin", server.url)
    policy.update(policy.remote_of(project)[1])
    change(precommit_checks=PRECOMMIT)
    out = state("1")
    assert ids(out) == ["rules"] and set(out["locked"]) == set(AREAS)
    assert not out["push_refused"], "nobody can review the first version"
    policy.G.run(["update-ref", "refs/remotes/origin/main", project.head_commit()], git_dir=project.path / ".git")
    assert state("1")["push_refused"]


def test_offline_keeps_the_stored_policy(project, server):
    project.add_remote("origin", server.url.replace("http://", "http://ana:secret@"))
    url = policy.remote_of(project)[1]
    assert policy.update(url)["role"] == "member"
    (stored,) = (documents.data_dir() / "policies").iterdir()
    assert "secret" not in stored.read_text() and "test-token" not in stored.read_text()

    policy._records.clear()  # the next session
    for answer in ((404, {}), (403, {}), (500, {}), (200, b"<html>"), (200, ["x"])):
        server.routes[POLICY] = answer
        assert policy.update(url)["role"] == "member"
    server.close()
    policy._records.clear()
    assert policy.update(url)["role"] == "member" and state()["push_refused"]


def test_other_servers_have_no_policy(project, server):
    server.routes = {}
    project.add_remote("origin", server.url)
    assert policy.update(policy.remote_of(project)[1]) is None and not state()["active"]


def test_a_project_without_rules_has_no_policy(project, server):
    server.routes[POLICY] = answer(options={})
    project.add_remote("origin", server.url)
    policy.update(policy.remote_of(project)[1])
    assert not state()["active"]


def test_a_broken_policy_never_stops_a_save(project, monkeypatch):
    monkeypatch.setattr(policy, "state", lambda *a: 1 / 0)
    change(drawing_scale=50)
    assert json.loads(V.save_version("Scale"))["ok"]


def test_the_token_does_not_follow_a_redirect(server):
    other = Server()
    try:
        server.routes["/here"] = (302, f"{server.host}{POLICY}".encode())
        server.routes["/away"] = (302, f"{other.host}{POLICY}".encode())
        assert nicgit.request(server.host, "GET", "/here", "test-token")[0] == 200
        assert nicgit.request(server.host, "GET", "/away", "test-token")[0] == 200
        assert server.requests[1][1] == "Bearer test-token"
        assert other.requests == [(POLICY, "")]
    finally:
        other.close()


def test_the_command(project, server, capsys):
    folder = str(project.path)
    assert main(["--project", folder, "nicgit", "policy"]) == 0
    assert "no policy" in capsys.readouterr().out
    project.add_remote("origin", server.url)
    assert main(["--project", folder, "nicgit", "policy"]) == 0
    out = capsys.readouterr().out
    assert "your role: member" in out and "main: protected" in out and "Graphic standards" in out
    assert main(["--project", folder, "nicgit", "policy", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["options"]["main"] == AREAS


def test_an_area_this_version_does_not_know_is_ignored(project, server):
    server.routes[POLICY] = answer(options={"main": {"areas": {"clouds": "all", "rules": "all", "types": "sometimes"}}})
    project.add_remote("origin", server.url)
    assert policy.update(policy.remote_of(project)[1])["options"] == {"main": {"rules": "all"}}


def test_policy_check(project, server, capsys):
    folder = ["--project", str(project.path), "policy", "check"]
    level = json.loads(B.storeys())["storeys"][0]["guid"]
    assert main(folder) == 0 and "no protected changes" in capsys.readouterr().out

    # Without a policy: every area, with its usual mode.
    assert json.loads(V.create_option("Scheme B"))["ok"]
    assert json.loads(B.set_storey_elevation(level, 0.5))["ok"]
    assert json.loads(V.save_version("Raised"))["ok"]
    assert main(folder) == 1
    assert "Levels and grids: 0 added, 1 modified, 0 removed" in capsys.readouterr().out
    assert main([*folder, "--json"]) == 1
    out = json.loads(capsys.readouterr().out)
    assert [a["id"] for a in out["areas"]] == ["levels"] and out["areas"][0]["items"][0]["new"] == "0.50"
    assert main([*folder, "--from", "Scheme B"]) == 0
    assert main([*folder, "--from", "main", "--to", "Scheme B"]) == 1

    # The project's own policy, when it has one.
    server.routes[POLICY] = answer(options={"main": {"areas": {"graphics": "all"}}})
    project.add_remote("origin", server.url)
    assert main(folder) == 0
    capsys.readouterr()
    assert main([*folder, "--to", "nothing"]) == 2 and "unknown version" in capsys.readouterr().err
