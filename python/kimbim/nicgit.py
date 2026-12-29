# SPDX-License-Identifier: GPL-3.0-or-later
"""`kimbim nicgit`: the NicGit side of a project, for people and for the agents they run (D252).

Pushing and pulling already work through `versions push/pull`; this group adds what a forge is for: create a
project on the server and push it, open and review pull requests, run the required checks, cut a release, and
render a picture on this machine's GPU and upload it to the version.

The token is the same personal access token the Git dialog stores, in the operating system credential store
per host (`agent/credentials.py`). Nothing here writes a token to a file or prints it.
"""
from __future__ import annotations

import datetime
import json
import mimetypes
import os
import pathlib
import platform
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid

from . import _core, gitremote
from .project import KimbimError, Project, UnknownRevision

TIMEOUT = 60
DEFAULT_REMOTE = "nicgit"


class NicGitError(Exception):
    """A failure the user should see, with a hint where one helps."""


# ---------------------------------------------------------------- HTTP

def base_url(explicit: str = "", project: Project | None = None) -> str:
    """The server: --url, NICGIT_URL, the `nicgit` remote, then `origin`."""
    if explicit:
        return explicit.rstrip("/")
    env = os.environ.get("NICGIT_URL", "").strip()
    if env:
        return env.rstrip("/")
    if project is not None:
        for name in (DEFAULT_REMOTE, "origin"):
            url = remote_of(project, name)
            if url:
                return server_of(url)
    raise NicGitError("no NicGit server: pass --url, set NICGIT_URL, or add a remote with `kimbim versions remotes --add nicgit=URL`")


def remote_of(project: Project, name: str) -> str:
    """A remote's URL, or "" when the project has no such remote (git raises for a missing one)."""
    return next((r["url"] for r in project.remotes() if r["name"] == name), "")


def server_of(url: str) -> str:
    """`https://host/owner/project.git` -> `https://host`."""
    url = (url or "").strip().rstrip("/")
    if url.endswith(".git"):
        url = url[:-4]
    parts = urllib.parse.urlsplit(url)
    if not parts.scheme or not parts.netloc:
        raise NicGitError(f"not a NicGit address: {url}")
    return f"{parts.scheme}://{parts.netloc}"


def token_for(base: str) -> str:
    token = os.environ.get("NICGIT_TOKEN", "").strip() or gitremote.token_for(base)
    if not token:
        raise NicGitError(f"no token for {gitremote.host_of(base)}: run `kimbim nicgit login --url {base}` or add one in NicGit under Settings > Access")
    return token


class _TokenStaysHome(urllib.request.HTTPRedirectHandler):
    """urllib repeats every header after a redirect: the token must not follow one to another server."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None:
            old, to = urllib.parse.urlsplit(req.full_url), urllib.parse.urlsplit(newurl)
            if gitremote.host_of(newurl) != gitremote.host_of(req.full_url) or (old.scheme, to.scheme) == ("https", "http"):
                new.remove_header("Authorization")
        return new


def request(base: str, method: str, path: str, token: str = "", body: dict | None = None, raw: bytes | None = None,
            content_type: str = "", timeout: float = TIMEOUT) -> tuple[int, bytes, dict]:
    url = base + path
    data = raw
    headers = {"Accept": "application/json", "User-Agent": "nicbim-cli"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if content_type:
        headers["Content-Type"] = content_type
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.build_opener(_TokenStaysHome).open(req, timeout=timeout) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers or {})
    except urllib.error.URLError as e:
        raise NicGitError(f"cannot reach {base}: {e.reason}") from None


def call(base: str, method: str, path: str, token: str = "", body: dict | None = None) -> dict:
    status, data, _ = request(base, method, path, token, body)
    if status == 401:
        raise NicGitError("NicGit refused the token (401): sign in again with `kimbim nicgit login`")
    if status == 404:
        raise NicGitError(f"not found on NicGit: {path} (no access, or no such project)")
    if status >= 400:
        try:
            message = json.loads(data or b"{}").get("message") or data.decode("utf-8", "replace")
        except ValueError:
            message = data.decode("utf-8", "replace")
        raise NicGitError(f"NicGit answered {status}: {message}")
    try:
        return json.loads(data or b"{}")
    except ValueError:
        return {}


def multipart(fields: dict[str, str], file_field: str, file_name: str, content: bytes, content_type: str) -> tuple[bytes, str]:
    boundary = "----nicbim" + uuid.uuid4().hex
    out = bytearray()
    for name, value in fields.items():
        out += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode()
    out += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{file_field}\"; filename=\"{file_name}\"\r\n".encode()
    out += f"Content-Type: {content_type}\r\n\r\n".encode()
    out += content + b"\r\n"
    out += f"--{boundary}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={boundary}"


# ---------------------------------------------------------------- project helpers

def open_project(ns) -> Project:
    from .agent.cli import discover  # the same project discovery as every other command

    return Project.open(discover(getattr(ns, "g_project", None)))


def owner_name(proj: Project) -> str:
    return proj.path.name


def push_everything(proj: Project, remote: str = DEFAULT_REMOTE, force: bool = False) -> dict:
    """Every design option and every milestone tag, with the token from the credential store."""
    url = remote_of(proj, remote)
    if not url:
        raise NicGitError(f"the project has no `{remote}` remote: add one with `kimbim versions remotes --add {remote}=URL`")
    token = gitremote.token_for(url)
    pushed = []
    for branch in proj.branches():
        gitremote.push(proj.path / ".git", remote, branch, force=force, username="token", token=token)
        pushed.append(branch)
    tags = [t.name for t in proj.tags()]
    if tags:
        gitremote.push_tags(proj.path / ".git", remote, username="token", token=token)
    return {"remote": remote, "url": url, "options": pushed, "tags": tags}


def git_author() -> tuple[str, str]:
    from .project import _author

    return _author()


# ---------------------------------------------------------------- commands

def cmd_login(ns) -> int:
    base = (ns.url or os.environ.get("NICGIT_URL", "")).rstrip("/")
    if not base:
        raise NicGitError("login needs --url https://your-nicgit")
    token = ns.token or (sys.stdin.readline().strip() if ns.token_stdin else "")
    if not token:
        raise NicGitError("login needs --token or --token-stdin")
    me = call(base, "GET", "/api/me", token)
    gitremote._credentials().set_git_token(gitremote.host_of(base), token)
    print(f"signed in to {base} as {me.get('slug')} ({me.get('display_name', '')})" if not ns.g_json else json.dumps(me, indent=1))
    return 0


def cmd_whoami(ns) -> int:
    base = base_url(ns.url, None)
    me = call(base, "GET", "/api/me", token_for(base))
    if ns.g_json:
        print(json.dumps(me, ensure_ascii=False, indent=1))
    else:
        print(f"{me.get('slug')} ({me.get('display_name', '')}) on {base}")
    return 0


def cmd_logout(ns) -> int:
    base = base_url(ns.url, None)
    gitremote._credentials().clear_git_token(gitremote.host_of(base))
    print(f"forgot the token for {base}")
    return 0


def cmd_create(ns) -> int:
    owner, _, name = ns.name.partition("/")
    if not name:
        raise NicGitError("create takes OWNER/NAME")
    proj = open_project(ns)
    base = base_url(ns.url, proj)
    token = token_for(base)
    body = {"owner": owner, "slug": name, "description": ns.description, "visibility": "public" if ns.public else "private"}
    created = call(base, "POST", "/api/projects", token, body)
    url = created.get("clone_url") or f"{base}/{owner}/{name}.git"
    proj.set_remote(DEFAULT_REMOTE, url)
    pushed = push_everything(proj)
    out = {"project": f"{owner}/{name}", "url": url, "web": f"{base}/{owner}/{name}", "pushed": pushed}
    if ns.g_json:
        print(json.dumps(out, indent=1))
    else:
        print(f"created {owner}/{name} on {base}")
        print(f"  pushed {len(pushed['options'])} design option(s) and {len(pushed['tags'])} milestone(s)")
        print(f"  open {out['web']}")
    return 0


def cmd_push(ns) -> int:
    proj = open_project(ns)
    remote = ns.remote or (DEFAULT_REMOTE if remote_of(proj, DEFAULT_REMOTE) else "origin")
    if not remote_of(proj, remote):
        raise NicGitError(f"this project has no NicGit remote: run `kimbim nicgit create OWNER/NAME`, or add one with "
                          f"`kimbim versions remotes --add nicgit=URL`")
    result = push_everything(proj, remote, force=ns.force)
    if ns.g_json:
        print(json.dumps(result, indent=1))
    else:
        print(f"pushed {len(result['options'])} design option(s) and {len(result['tags'])} milestone(s) to {result['url']}")
        print(f"  {server_of(result['url'])}")
    return 0


def option_label(name: str) -> str:
    """The display name of an option ref: "Scheme%20B" -> "Scheme B"."""
    try:
        return urllib.parse.unquote(name or "")
    except ValueError:
        return name or ""


def option_ref(name: str) -> str:
    """An option name as NicBim stores it in a Git ref ("Scheme B" -> "Scheme%20B"); a ref or commit passes through."""
    name = (name or "").strip()
    if not name or "%" in name:
        return name
    return urllib.parse.quote(name, safe="")


def _project_path(proj: Project, owner: str, name: str) -> str:
    return f"/api/projects/{urllib.parse.quote(owner)}/{urllib.parse.quote(name)}"


def _pr_body(ns, proj: Project) -> dict:
    body = {"title": ns.title, "body": ns.body or "", "source": ns.source}
    if ns.target:
        body["target"] = ns.target
    return body


def cmd_pr_create(ns) -> int:
    proj = open_project(ns)
    base = base_url(ns.url, proj)
    owner, name = _split_project(ns.repo, proj)
    body = {"title": ns.title, "body": ns.body or "", "source": option_ref(ns.source), "target": option_ref(ns.target) or proj.current_branch()}
    pr = call(base, "POST", _project_path(proj, owner, name) + "/proposals", token_for(base), body)
    if ns.g_json:
        print(json.dumps(pr, indent=1))
    else:
        print(f"opened pull request #{pr.get('number')}: {pr.get('title')}")
        print(f"  {base}/{owner}/{name}/proposals/{pr.get('number')}")
    return 0


def _split_project(given: str, proj: Project) -> tuple[str, str]:
    if given:
        owner, _, name = given.partition("/")
        if name:
            return owner, name
    url = remote_of(proj, DEFAULT_REMOTE) or remote_of(proj, "origin")
    if url:
        path = urllib.parse.urlsplit(url).path.strip("/")
        if path.endswith(".git"):
            path = path[:-4]
        parts = path.split("/")
        if len(parts) >= 2:
            return parts[-2], parts[-1]
    raise NicGitError("cannot tell the project on NicGit: pass --project OWNER/NAME")


def cmd_pr_list(ns) -> int:
    proj = open_project(ns)
    base = base_url(ns.url, proj)
    owner, name = _split_project(ns.repo, proj)
    q = "" if ns.state in ("", "all") else f"?state={urllib.parse.quote(ns.state)}"
    out = call(base, "GET", _project_path(proj, owner, name) + "/proposals" + q, token_for(base))
    rows = out if isinstance(out, list) else out.get("proposals", [])
    if ns.g_json:
        print(json.dumps(rows, indent=1))
        return 0
    if not rows:
        print("no pull requests")
    for p in rows:
        print(f"#{p.get('number')}  {p.get('state', ''):8} {p.get('source')} -> {p.get('target')}  {p.get('title')}")
    return 0


def cmd_pr_show(ns) -> int:
    proj = open_project(ns)
    base = base_url(ns.url, proj)
    owner, name = _split_project(ns.repo, proj)
    path = _project_path(proj, owner, name) + f"/proposals/{ns.number}"
    out = call(base, "GET", path, token_for(base))
    if ns.g_json:
        print(json.dumps(out, indent=1))
        return 0
    pr = out.get("proposal") or out
    print(f"#{pr.get('number')} {pr.get('title')}  [{pr.get('state')}]  {option_label(pr.get('source'))} -> {option_label(pr.get('target'))}")
    print(pr.get("body") or "")
    approvals = out.get("approvals") or {}
    if approvals.get("required"):
        print(f"  approvals {approvals.get('approvals', 0)}/{approvals.get('required')} {'ok' if approvals.get('ok') else 'pending'}")
    for r in out.get("reviews", []):
        print(f"  review {r.get('verdict')} by {r.get('reviewer') or r.get('author') or r.get('user') or r.get('created_by')}: {r.get('body') or ''}")
    checks = out.get("checks") or {}
    if checks.get("state") and checks["state"] != "none":
        print(f"  checks: {checks.get('state')}")
    return 0


def cmd_pr_review(ns) -> int:
    proj = open_project(ns)
    base = base_url(ns.url, proj)
    owner, name = _split_project(ns.repo, proj)
    verdict = "approve" if ns.approve else "changes" if ns.request_changes else "comment"
    body = {"verdict": verdict, "body": ns.message or ""}
    out = call(base, "POST", _project_path(proj, owner, name) + f"/proposals/{ns.number}/reviews", token_for(base), body)
    print(f"reviewed #{ns.number}: {verdict}" if not ns.g_json else json.dumps(out, indent=1))
    return 0


def cmd_pr_combine(ns) -> int:
    proj = open_project(ns)
    base = base_url(ns.url, proj)
    owner, name = _split_project(ns.repo, proj)
    body = {"mode": ns.mode}
    if ns.message:
        body["message"] = ns.message
    out = call(base, "POST", _project_path(proj, owner, name) + f"/proposals/{ns.number}/combine", token_for(base), body)
    if ns.g_json:
        print(json.dumps(out, indent=1))
    else:
        print(f"combined #{ns.number}: {out.get('status', 'ok')} {out.get('commit', '')[:10]}")
    return 0


def cmd_checks(ns) -> int:
    proj = open_project(ns)
    base = base_url(ns.url, proj)
    owner, name = _split_project(ns.repo, proj)
    names = ns.names
    path = _project_path(proj, owner, name) + f"/versions/{urllib.parse.quote(option_ref(ns.rev))}/checks?names={urllib.parse.quote(names)}"
    token = token_for(base)
    status, data, _ = request(base, "GET", path, token)
    job = None
    if status == 202:
        job = json.loads(data).get("job")
        print(f"checks queued for {ns.rev}; waiting...", file=sys.stderr)
    elif status == 200:
        result = json.loads(data)
        return _print_checks(result, ns.g_json)
    elif status == 401:
        raise NicGitError("NicGit refused the token (401): sign in again with `kimbim nicgit login`")
    else:
        raise NicGitError(f"NicGit answered {status}: {data.decode('utf-8', 'replace')[:300]}")
    if not ns.wait:
        print(job or "")
        return 0
    import time

    for _ in range(600):
        out = call(base, "GET", f"/api/jobs/{job}", token)
        if out.get("status") == "done":
            return _print_checks(out.get("result") or {}, ns.g_json)
        if out.get("status") == "failed":
            raise NicGitError(f"the checks failed to run: {out.get('error')}")
        time.sleep(1)
    raise NicGitError("the checks did not finish in ten minutes")


def _print_checks(result: dict, as_json: bool) -> int:
    if as_json:
        print(json.dumps(result, indent=1))
        return 0 if result.get("passed") else 1
    for c in result.get("checks", []):
        counts = c.get("counts") or {}
        state = "ok" if not c.get("failed") else "FAILED"
        print(f"{c.get('check'):8} {state:6} {c.get('total', 0)} issue(s): "
              f"{counts.get('error', 0)} error, {counts.get('warning', 0)} warning, {c.get('seconds', 0)} s")
        for issue in (c.get("issues") or [])[:5]:
            print(f"    {issue.get('severity', '')}: {issue.get('message', '')}")
        if c.get("error"):
            print(f"    {c['error']}")
    print("passed" if result.get("passed") else "failed")
    return 0 if result.get("passed") else 1


def cmd_release_create(ns) -> int:
    proj = open_project(ns)
    base = base_url(ns.url, proj)
    owner, name = _split_project(ns.repo, proj)
    body = {"tag": ns.tag, "title": ns.title or ns.tag, "phase": ns.phase, "notes": ns.notes or "", "rev": option_ref(ns.rev)}
    out = call(base, "POST", _project_path(proj, owner, name) + "/milestones", token_for(base), body)
    if ns.g_json:
        print(json.dumps(out, indent=1))
    else:
        print(f"released {ns.tag}: {str(out.get('commit', ''))[:10]} {out.get('title', '')}")
    return 0


def cmd_release_list(ns) -> int:
    proj = open_project(ns)
    base = base_url(ns.url, proj)
    owner, name = _split_project(ns.repo, proj)
    out = call(base, "GET", _project_path(proj, owner, name) + "/milestones", token_for(base))
    rows = out if isinstance(out, list) else out.get("milestones", [])
    if ns.g_json:
        print(json.dumps(rows, indent=1))
        return 0
    for m in rows:
        notes = (m.get("notes") or "").splitlines()
        print(f"{m.get('tag', ''):24} {m.get('phase', ''):10} {str(m.get('commit', ''))[:10]}  {notes[0] if notes else ''}")
    return 0


def cmd_render(ns) -> int:
    """Render on this machine's GPU with the app's own renderer, then upload it to the version (N65/N68)."""
    proj = open_project(ns)
    rev = ns.rev
    size = ns.size.lower().replace("x", ",")
    out_dir = pathlib.Path(ns.out).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    cameras = ns.camera or ["iso-se"]
    made = []
    import time

    for camera in cameras:
        name = f"render-{rev.replace('/', '-')}-{camera}-{ns.style}.png".replace(" ", "-")
        target = out_dir / name
        # Not --no-worker: the render goes through the project's worker, which is the live app when it
        # is open (a direct open would hit the app's lock).
        args = [sys.executable, "-m", "kimbim", "--project", str(proj.path), "--json",
                "snapshot", "take", "--style", ns.style, "--size", f"[{size}]", "--out", str(target)]
        if camera.startswith("{"):
            args += ["--camera", camera]
        elif camera:
            args += ["--camera", camera]
        if ns.view:
            args += ["--view", ns.view]
        started = time.perf_counter()
        done = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=ns.timeout)
        seconds = time.perf_counter() - started
        if done.returncode != 0 or not target.is_file():
            detail = (done.stderr or done.stdout).strip()
            try:
                error = json.loads(done.stdout or "{}").get("error") or {}
                detail = error.get("hint") or error.get("message") or detail
            except ValueError:
                pass
            raise NicGitError(f"the render failed: {detail[-500:]}")
        made.append({"path": target, "seconds": round(seconds, 2), "camera": camera})
        print(f"rendered {target} in {seconds:.1f} s", file=sys.stderr)
    result = {"renders": [], "uploaded": 0}
    if ns.no_upload:
        for m in made:
            print(m["path"] if not ns.g_json else json.dumps({"path": str(m["path"]), "seconds": m["seconds"]}))
        return 0
    base = base_url(ns.url, proj)
    token = token_for(base)
    owner, name = _split_project(ns.repo, proj)
    for m in made:
        content = m["path"].read_bytes()
        title = ns.title or m["path"].stem
        if len(made) > 1 and ns.title:
            title = f"{title} ({m['camera']})"
        meta = {"rev": option_ref(rev), "option": ns.option or proj.current_branch(), "title": title,
                "style": ns.style, "width": int(size.split(",")[0]), "height": int(size.split(",")[1]),
                "seconds": m["seconds"], "device": gpu_name(), "renderer": "nicbim-occt", "machine": platform.node(),
                "recipe": {"camera": m["camera"], "style": ns.style, "size": size}, "source": "nicbim-cli"}
        body, ctype = multipart({"meta": json.dumps(meta)}, "file", m["path"].name, content, "image/png")
        status, data, _ = request(base, "POST", _project_path(proj, owner, name) + "/renders", token, raw=body, content_type=ctype)
        if status >= 400:
            raise NicGitError(f"the upload failed ({status}): {data.decode('utf-8', 'replace')[:300]}")
        result["renders"].append(json.loads(data))
        result["uploaded"] += 1
    if ns.g_json:
        print(json.dumps(result, indent=1))
    else:
        print(f"uploaded {result['uploaded']} render(s) to {base}/{owner}/{name}/renders")
    return 0


def gpu_name() -> str:
    if sys.platform == "darwin":
        try:
            done = subprocess.run(["system_profiler", "SPDisplaysDataType", "-json"], capture_output=True,
                                  text=True, encoding="utf-8", timeout=20)
            data = json.loads(done.stdout or "{}")
            for item in data.get("SPDisplaysDataType", []):
                if item.get("sppci_model"):
                    return f"{item['sppci_model']} ({item.get('sppci_metal', 'Metal')})"
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
    return os.environ.get("NICBIM_GPU", "")


def cmd_renders_upload(ns) -> int:
    proj = open_project(ns)
    base = base_url(ns.url, proj)
    token = token_for(base)
    owner, name = _split_project(ns.repo, proj)
    path = pathlib.Path(ns.file)
    if not path.is_file():
        raise NicGitError(f"no such file: {path}")
    ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    meta = {"rev": option_ref(ns.rev), "title": ns.title or path.stem, "style": ns.style, "source": "nicbim-cli"}
    body, form = multipart({"meta": json.dumps(meta)}, "file", path.name, path.read_bytes(), ctype)
    status, data, _ = request(base, "POST", _project_path(proj, owner, name) + "/renders", token, raw=body, content_type=form)
    if status >= 400:
        raise NicGitError(f"the upload failed ({status}): {data.decode('utf-8', 'replace')[:300]}")
    print(json.dumps(json.loads(data), indent=1) if ns.g_json else f"uploaded {path.name}")
    return 0


def cmd_renders_list(ns) -> int:
    proj = open_project(ns)
    base = base_url(ns.url, proj)
    owner, name = _split_project(ns.repo, proj)
    q = f"?rev={urllib.parse.quote(option_ref(ns.rev))}" if ns.rev else ""
    out = call(base, "GET", _project_path(proj, owner, name) + "/renders" + q, token_for(base))
    rows = out.get("renders", [])
    if ns.g_json:
        print(json.dumps(rows, indent=1))
        return 0
    for r in rows:
        print(f"{r.get('title', ''):30} {r.get('style') or '':10} {str(r.get('commit', ''))[:8]}  {r.get('file_url')}")
    return 0


def cmd_open(ns) -> int:
    proj = open_project(ns)
    url = remote_of(proj, DEFAULT_REMOTE) or remote_of(proj, "origin")
    if not url:
        raise NicGitError("this project has no NicGit remote")
    base = server_of(url)
    path = urllib.parse.urlsplit(url).path.strip("/")
    if path.endswith(".git"):
        path = path[:-4]
    page = {"proposals": "proposals", "renders": "renders", "sheets": "sheets", "ci": "ci", "releases": "milestones"}.get(ns.page, "")
    full = f"{base}/{path}" + (f"/{page}" if page else "")
    if ns.browser:
        import webbrowser

        webbrowser.open(full)
    print(full)
    return 0


def cmd_policy(ns) -> int:
    """The project's protected options and what this user may do (D399)."""
    from . import policy, policyareas

    proj = open_project(ns)
    where = policy.remote_of(proj)
    record = policy.update(where[1]) if where else None
    if ns.g_json:
        print(json.dumps(record or {"options": {}}, indent=1))
        return 0
    if not record or not record["options"]:
        print("no policy: every design option is open")
        return 0
    when = datetime.datetime.fromtimestamp(record["time"]).strftime("%Y-%m-%d %H:%M")
    print(f"your role: {record['role']} (read {when})")
    for option, areas in sorted(record["options"].items()):
        print(f"{option_label(option)}: protected, {'nobody can push' if record.get('leads') else 'only a lead can push'}")
        for area, mode in areas.items():
            print(f"  {policyareas.LABELS[area]}: {'every change' if mode == 'all' else 'a change or a deletion'} "
                  "needs approval from a lead")
    return 0


def _version(proj: Project, name: str) -> str:
    """The commit of a version, milestone or option as a person writes it ("Scheme B" is stored as "Scheme%20B")."""
    try:
        return proj._rev(name)
    except UnknownRevision:
        return proj._rev(option_ref(name))


def cmd_policy_check(ns) -> int:
    """The protected changes between two versions: exit code 0 for none, 1 for some, 2 for an error."""
    from . import policy, policyareas

    try:
        proj = open_project(ns)
        head = _version(proj, ns.to_rev)
        where = policy.remote_of(proj)
        record = (policy.update(where[1]) if where else None) or {"options": {}}
        target = ns.option and option_ref(ns.option) or record.get("default_option") or "main"
        if ns.from_rev:
            base = _version(proj, ns.from_rev)
        else:
            tips = [t for ref in ([f"refs/remotes/{where[0]}/{target}"] if where else []) + [f"refs/heads/{target}"]
                    if (t := gitremote.rev_parse(proj.path / ".git", ref))]
            if not tips:
                raise KimbimError(f"there is no design option {option_label(target)!r}: give --from or --option")
            base = proj.repo.merge_base(tips[0], head)
        # Without a policy (another Git host, CI) every area counts, with its usual mode.
        rule = record["options"].get(target, {}) if record["options"] else policyareas.DEFAULT_MODES
        areas = policyareas.needs_approval(policyareas.compare_revs(proj, base, head), rule)
    except (KimbimError, NicGitError, ValueError, OSError, _core.RepoError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if ns.g_json:
        print(json.dumps({"from": base, "to": head, "option": option_label(target), "areas": areas}, indent=1, ensure_ascii=False))
        return 1 if areas else 0
    for area in areas:
        print(f"{area['label']}: {area['added']} added, {area['modified']} modified, {area['removed']} removed")
        for item in area["items"][:20]:
            change = f": {item['field']} {item['old']} -> {item['new']}" if item.get("old") or item.get("new") else \
                f": {item['field']}" if item.get("field") else ""
            print(f"  {item['kind']} {item['name']}{change}")
        if len(area["items"]) > 20:
            print(f"  and {area['added'] + area['modified'] + area['removed'] - 20} more")
    if not areas:
        print("no protected changes")
    return 1 if areas else 0


# ---------------------------------------------------------------- parser

def add_commands(top, add_globals) -> None:
    """Register `kimbim nicgit` on the main parser. `add_globals` is the CLI's global-flag helper."""
    group = top.add_parser("nicgit", help="the project on NicGit: create, push, pull requests, checks, releases, renders",
                           description="The project on NicGit: create it, push every option, open and review pull requests, "
                                       "run the checks, cut a release, render on this machine and upload the picture.")
    sub = group.add_subparsers(dest="nicgit_cmd", required=True)

    def leaf(name, handler, **kw):
        p = sub.add_parser(name, **kw)
        add_globals(p, False)
        p.add_argument("--url", default="", help="the NicGit server (default: NICGIT_URL, then the nicgit remote)")
        p.set_defaults(handler=handler)
        return p

    p = leaf("login", cmd_login, help="store a personal access token for a server")
    p.add_argument("--token", default="", help="the token (or use --token-stdin)")
    p.add_argument("--token-stdin", action="store_true", help="read the token from the first line of stdin")
    p = leaf("whoami", cmd_whoami, help="who the stored token is")
    leaf("logout", cmd_logout, help="forget the token for a server")
    p = leaf("create", cmd_create, help="create OWNER/NAME on the server, add the remote and push")
    p.add_argument("name", metavar="OWNER/NAME")
    p.add_argument("--description", default="")
    p.add_argument("--public", action="store_true", help="public instead of private")
    p = leaf("push", cmd_push, help="push every design option and milestone tag")
    p.add_argument("--remote", default="", help="default: nicgit")
    p.add_argument("--force", action="store_true", help="force-with-lease")
    p = leaf("pr-create", cmd_pr_create, help="open a pull request from a design option")
    p.add_argument("--source", required=True, help="the design option the change is on")
    p.add_argument("--target", default="", help="the option it should go into (default: the project's)")
    p.add_argument("--title", required=True)
    p.add_argument("--body", default="")
    p.add_argument("--repo", default="", help="OWNER/NAME (default: the nicgit remote)")
    p = leaf("pr-list", cmd_pr_list, help="list pull requests")
    p.add_argument("--state", default="all", help="open, closed or all")
    p.add_argument("--repo", default="")
    p = leaf("pr-show", cmd_pr_show, help="one pull request with its reviews and checks")
    p.add_argument("number", type=int)
    p.add_argument("--repo", default="")
    p = leaf("pr-review", cmd_pr_review, help="approve, request changes or comment")
    p.add_argument("number", type=int)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--approve", action="store_true")
    g.add_argument("--request-changes", action="store_true")
    g.add_argument("--comment", action="store_true")
    p.add_argument("-m", "--message", default="")
    p.add_argument("--repo", default="")
    p = leaf("pr-combine", cmd_pr_combine, help="combine a pull request's option into its target")
    p.add_argument("number", type=int)
    p.add_argument("--mode", default="auto", choices=("auto", "whole:ours", "whole:theirs", "granular"),
                   help="how conflicts are settled (default auto: refuse a conflicted combine)")
    p.add_argument("-m", "--message", default="")
    p.add_argument("--repo", default="")
    p = leaf("checks", cmd_checks, help="run the project's checks on a version and print the issues")
    p.add_argument("--rev", default="HEAD", help="an option, milestone or commit")
    p.add_argument("--names", default="schema,ids,clash,model")
    p.add_argument("--wait", action="store_true", help="follow the job until it finishes")
    p.add_argument("--repo", default="")
    leaf("policy", cmd_policy, help="show the protected options and areas, and your role")
    checks = top.add_parser("policy", help="the changes in protected areas")
    p = checks.add_subparsers(dest="policy_cmd", required=True).add_parser(
        "check", help="the protected changes between two versions; exit code 0 for none, 1 for some, 2 for an error")
    add_globals(p, False)
    p.add_argument("--from", dest="from_rev", default="", metavar="REV",
                   help="a version, milestone or option (default: the common version with the protected option)")
    p.add_argument("--to", dest="to_rev", default="HEAD", metavar="REV", help="default: the latest version")
    p.add_argument("--option", default="", help="the design option the change goes into (default: the project's)")
    p.set_defaults(handler=cmd_policy_check)
    p = leaf("release-create", cmd_release_create, help="tag a version and create a release")
    p.add_argument("tag")
    p.add_argument("--title", default="")
    p.add_argument("--phase", default="concept", help="concept, schematic, design, tender, construction or as-built")
    p.add_argument("--rev", default="HEAD")
    p.add_argument("--notes", default="")
    p.add_argument("--repo", default="")
    p = leaf("release-list", cmd_release_list, help="list releases and tags")
    p.add_argument("--repo", default="")
    p = leaf("render", cmd_render, help="render on this machine's GPU and upload it to the version")
    p.add_argument("--rev", default="HEAD")
    p.add_argument("--style", default="render", choices=("render", "shaded", "pathtrace", "white", "lines", "textured"))
    p.add_argument("--size", default="1920x1080", help="WIDTHxHEIGHT (default 1920x1080)")
    p.add_argument("--camera", action="append", default=[], help="a preset (iso-se, iso-sw, top...), JSON, or repeatable")
    p.add_argument("--view", default="", help="a saved view to render")
    p.add_argument("--title", default="")
    p.add_argument("--option", default="", help="the option to attach it to (default: the current one)")
    p.add_argument("--out", default="renders", help="where the pictures are written (default ./renders)")
    p.add_argument("--no-upload", action="store_true")
    p.add_argument("--timeout", type=float, default=900)
    p.add_argument("--repo", default="")
    p = leaf("renders-upload", cmd_renders_upload, help="upload an existing picture to a version")
    p.add_argument("file")
    p.add_argument("--rev", default="HEAD")
    p.add_argument("--title", default="")
    p.add_argument("--style", default="")
    p.add_argument("--repo", default="")
    p = leaf("renders-list", cmd_renders_list, help="list a project's renders")
    p.add_argument("--rev", default="")
    p.add_argument("--repo", default="")
    p = leaf("open", cmd_open, help="print (and open) the project's page on NicGit")
    p.add_argument("--page", default="", choices=("", "proposals", "renders", "sheets", "ci", "releases"))
    p.add_argument("--browser", action="store_true")


def run(ns) -> int:
    try:
        return ns.handler(ns)
    except (NicGitError, KimbimError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
