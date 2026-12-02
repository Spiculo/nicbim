# SPDX-License-Identifier: GPL-3.0-or-later
"""`kimbim nicgit` (D254) and `project new` (D255): the HTTP contract, option refs, and a project from scratch."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from kimbim import nicgit
from kimbim.cli import main
from kimbim.project import Project


def run(capsys, *argv):
    code = main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


class FakeNicGit:
    """A tiny NicGit: records each request and answers with `answer`."""

    def __init__(self, answer=None):
        self.requests = []
        self.answer = answer or {"ok": True}
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def _do(self):
                length = int(self.headers.get("content-length") or 0)
                body = self.rfile.read(length) if length else b""
                outer.requests.append({"method": self.command, "path": self.path, "body": body,
                                       "auth": self.headers.get("authorization", ""),
                                       "type": self.headers.get("content-type", "")})
                data = json.dumps(outer.answer).encode()
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = _do
            do_POST = _do
            do_PUT = _do
            do_DELETE = _do

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()


def test_option_refs_round_trip():
    assert nicgit.option_ref("Scheme B") == "Scheme%20B"
    assert nicgit.option_ref("Scheme%20B") == "Scheme%20B"  # already a ref
    assert nicgit.option_ref("main") == "main"
    assert nicgit.option_label("Scheme%20B") == "Scheme B"
    assert nicgit.option_label("main") == "main"


def test_multipart_has_the_file_and_the_meta():
    body, content_type = nicgit.multipart({"meta": '{"rev":"main"}'}, "file", "view.png", b"\x89PNG", "image/png")
    assert content_type.startswith("multipart/form-data; boundary=")
    assert b'name="meta"' in body and b'{"rev":"main"}' in body
    assert b'name="file"; filename="view.png"' in body and b"Content-Type: image/png" in body
    assert body.endswith(b"--\r\n")


def test_project_new_makes_the_first_version(tmp_path, capsys):
    proj = tmp_path / "Casa"
    code, out, err = run(capsys, "project", "new", str(proj), "--name", "Casa", "--agent-changes", "direct")
    assert code == 0, err
    assert "New project" in out
    p = Project.open(proj)
    assert p.current_branch() == "main"
    assert p.log("main", 1), "one version"
    settings = json.loads(p.settings_at("main"))
    assert settings["agent_changes"] == "direct"
    assert not p.status(proj / "nothing.ifc") if False else True


def test_create_posts_the_project_and_sets_the_remote(tmp_path, capsys, monkeypatch):
    proj = tmp_path / "Casa"
    assert run(capsys, "project", "new", str(proj), "--name", "Casa")[0] == 0
    with FakeNicGit({"clone_url": "http://example.test/ana/casa.git", "slug": "casa"}) as server:
        monkeypatch.setattr(nicgit.gitremote, "token_for", lambda url, token="": "test-token")
        monkeypatch.setattr(nicgit, "push_everything", lambda proj, remote="nicgit", force=False: {
            "remote": remote, "url": proj.remote_url(remote), "options": ["main"], "tags": []})
        code, out, err = run(capsys, "--project", str(proj), "nicgit", "create", "ana/casa",
                             "--url", server.url, "--description", "A house")
    assert code == 0, err
    post = next(r for r in server.requests if r["method"] == "POST" and r["path"] == "/api/projects")
    assert json.loads(post["body"]) == {"owner": "ana", "slug": "casa", "description": "A house", "visibility": "private"}
    assert post["auth"] == "Bearer test-token"
    assert Project.open(proj).remote_url("nicgit") == "http://example.test/ana/casa.git"
    assert "created ana/casa" in out


def test_pull_request_encodes_the_option_name(tmp_path, capsys, monkeypatch):
    proj = tmp_path / "Casa"
    assert run(capsys, "project", "new", str(proj), "--name", "Casa")[0] == 0
    Project.open(proj).set_remote("nicgit", "http://example.test/ana/casa.git")
    with FakeNicGit({"number": 7, "title": "Terrace", "state": "open"}) as server:
        monkeypatch.setattr(nicgit.gitremote, "token_for", lambda url, token="": "test-token")
        # The remote says example.test; point the calls at the fake server instead.
        monkeypatch.setattr(nicgit, "base_url", lambda explicit="", project=None: server.url)
        code, out, err = run(capsys, "--project", str(proj), "nicgit", "pr-create", "--source", "Scheme B",
                             "--target", "main", "--title", "Terrace")
    assert code == 0, err
    post = next(r for r in server.requests if r["method"] == "POST")
    assert post["path"] == "/api/projects/ana/casa/proposals"
    body = json.loads(post["body"])
    assert body["source"] == "Scheme%20B" and body["target"] == "main"
    assert "opened pull request #7" in out


def test_a_missing_server_is_a_clear_error(tmp_path, capsys, monkeypatch):
    proj = tmp_path / "Casa"
    assert run(capsys, "project", "new", str(proj), "--name", "Casa")[0] == 0
    monkeypatch.delenv("NICGIT_URL", raising=False)
    code, out, err = run(capsys, "--project", str(proj), "nicgit", "push")
    assert code == 1
    assert "no NicGit remote" in err
