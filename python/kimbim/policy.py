# SPDX-License-Identifier: GPL-3.0-or-later
"""Organization policy in the app (D399, docs/33-organization-policy.md): read and warn.

NicGit holds the rules of a project's protected design options and enforces them. This module reads the
rules and the user's role, keeps the last answer for offline work, and says which protected areas the open
model changes (`policyareas` compares). It never blocks an edit or a save: the server decides what enters an
option.

A project without a NicGit remote, without a token for its server or without rules has no policy: every
function here then answers "not active" and nothing is requested.

The answer is kept per project address in the app data folder, not in the project: a `.nic` opens in a
temporary folder and is sent by email. It holds no token. The request runs on its own thread, so opening a
project never waits for the network. That thread also reads the common version of a large project.

Same protocol as app_bridge for the bridge functions (strings in, JSON out, never raise).
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import threading
import time
import urllib.parse

from . import app_bridge as B
from . import gitremote as G
from . import policyareas as P
from . import settings as S

TIMEOUT = 10
ROLES = ("viewer", "reviewer", "member", "lead", "admin")

_records: dict[str, dict | None] = {}  # project address -> the policy (None: looked for, none stored)
_remote: dict = {"key": None, "value": None}  # the open project's NicGit remote
_base: dict = {"key": None, "value": None}  # the common version the open model is compared with
_before: dict = {"key": None, "value": None}  # that version's (model data, settings)
_after: dict = {"key": None, "value": None}  # the open model's data
_running: set[str] = set()  # what the policy threads do now


# ---------------------------------------------------------------- the server

def address(url: str) -> tuple[str, str, str] | None:
    """`https://host/owner/project.git` -> (`https://host`, owner, project); None for any other remote."""
    if not G.is_https(url):
        return None
    parts = urllib.parse.urlsplit(url.strip().rstrip("/"))
    path = parts.path.strip("/").removesuffix(".git").split("/")
    if not parts.hostname or len(path) != 2 or not all(path):
        return None
    host = parts.netloc.rsplit("@", 1)[-1]  # a user name in the address is not part of the server
    return f"{parts.scheme}://{host}", path[0], path[1]


def read(url: str, token: str) -> dict | None:
    """The policy from the server, or None when it gives none (not NicGit, no access, no answer)."""
    from .nicgit import NicGitError, request

    where = address(url)
    if where is None or not token:
        return None
    base, owner, name = where

    def get(path: str) -> dict | None:
        status, data, _ = request(base, "GET", path, token, timeout=TIMEOUT)
        try:
            out = json.loads(data) if status == 200 else None
        except ValueError:
            return None  # a web page: another kind of server
        return out if isinstance(out, dict) else None

    try:
        found = get(f"/api/projects/{owner}/{name}/policy")
    except (NicGitError, OSError, ValueError):
        return None
    options = found.get("options") if found else None
    if not isinstance(options, dict) or not found.get("default_option"):
        return None
    role = found.get("role")
    return {"url": url, "time": int(time.time()), "role": role if role in ROLES else "viewer",
            "leads": found.get("applies_to_leads") is True, "default_option": str(found["default_option"]),
            "options": {str(o): known_areas(rule.get("areas")) for o, rule in options.items() if isinstance(rule, dict)}}


def known_areas(areas) -> dict[str, str]:
    """{area: mode} without what this version does not know: the server still checks those."""
    return {a: areas[a] for a in P.AREAS if areas.get(a) in P.MODES} if isinstance(areas, dict) else {}


def bound(record: dict) -> bool:
    """This person's changes to a protected area need approval: a member's, and a lead's when the organization's
    policy says so. A viewer or reviewer cannot push to any option."""
    return record["role"] == "member" or (record["role"] in ("lead", "admin") and record.get("leads") is True)


def _file(url: str) -> pathlib.Path:
    from . import documents

    return documents.data_dir() / "policies" / (hashlib.sha256(url.encode()).hexdigest()[:32] + ".json")


def _store(record: dict) -> None:
    path = _file(record["url"])
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(f".{os.getpid()}.tmp")
    part.write_text(json.dumps(record, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(part, path)


def _stored(url: str) -> dict | None:
    if url not in _records:
        try:
            record = json.loads(_file(url).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            record = None
        good = isinstance(record, dict) and record.get("url") == url and isinstance(record.get("options"), dict) \
            and all(isinstance(areas, dict) for areas in record["options"].values())
        _records[url] = record if good else None
    return _records[url]


def update(url: str, token: str = "") -> dict | None:
    """Read the policy now and keep it. Without an answer the stored one stays, and is returned."""
    record = read(url, G.token_for(url, token))
    if record is None:
        return _stored(url)
    _records[url] = record
    forget_base()
    try:
        _store(record)
    except OSError:
        pass  # a read-only or full disk: the policy is still known in this session
    return record


# ---------------------------------------------------------------- the open project

def remote_of(project) -> tuple[str, str] | None:
    """(name, address) of the remote that can have a policy: `nicgit`, then `origin`, then the first."""
    config = project.path / ".git" / "config"
    try:
        key = (str(project.path), config.stat().st_mtime_ns)
    except OSError:
        return None
    if _remote["key"] != key:
        # "/".join: the address without a user name or password someone put in it, as it is stored
        urls = {r["name"]: "/".join(where) for r in project.remotes() if (where := address(r["url"]))}
        name = next((n for n in ("nicgit", "origin", *urls) if n in urls), None)
        _remote["value"] = (name, urls[name]) if name else None
        _remote["key"] = key
    return _remote["value"]


def forget_base() -> None:
    """A fetch, push or pull moved the options: find the common version again."""
    _base["key"] = None


def common_version(project, remote: str, target: str) -> str | None:
    """The version the current option has in common with the protected one; else the latest one."""
    key = (str(project.work), project.head_commit(), project.current_branch(), remote, target)
    if _base["key"] != key:
        git = project.path / ".git"
        tip = G.rev_parse(git, f"refs/remotes/{remote}/{target}") or G.rev_parse(git, f"refs/heads/{target}")
        common = project.repo.merge_base(key[1], tip) if key[1] and tip else None
        _base.update(key=key, value=common or key[1])
    return _base["value"]


def _load_before(project, rev: str) -> tuple[dict, dict]:
    """The model data and settings of a version. The records of a large project take seconds to read."""
    key = (str(project.path), rev)
    if _before["key"] != key:
        value = P.model_data(project._records(rev)), S.from_bytes(project.settings_at(rev))
        _before.update(key=None)  # the thread of `policy_refresh` writes here too: never a key with an older value
        _before.update(value=value)
        _before.update(key=key)
        return value
    return _before["value"]


def _open_model() -> dict:
    """The open model's data: every area when its records are there already (*Save version* made them),
    else the areas that are quick to read."""
    from . import versioning as V

    if B._model is None:
        return {}
    full = V.working_is_current()
    key = (id(B._model), B._current_id(), full)
    if _after["key"] != key:
        value = P.model_data(V._working_records()) if full else P.model_data(P.open_records(B._model), P.LIVE)
        _after.update(key=key, value=value)
    return _after["value"]


def _free_name(project, remote: str, option: str) -> str:
    """The first of "main 2", "main 3"... that no option has, here or on the server."""
    from .versioning import _decode

    taken = {_decode(b) for b in project.branches()}
    taken |= {_decode(b["name"]) for b in project.remote_branches(remote)}
    n = 2
    while f"{_decode(option)} {n}" in taken:
        n += 1
    return f"{_decode(option)} {n}"


def state(project, current: dict | None = None, wait: bool = True) -> dict:
    """What the policy means for the open project and its settings (`current`: the open model's).

    `target` is the protected option the work goes to: the current one, else the project's default.
    `push_refused`: the server refuses this person's push to the current option.
    `locked`: the protected areas, when this person's changes to them need approval.
    `areas`: the protected areas that changed since the common version and need a lead's approval, with what
    changed in each. With `wait` False, a common version that is not in memory is read on its own thread, and
    this answer holds no areas.
    """
    none = {"active": False, "push_refused": False, "areas": [], "locked": []}
    where = remote_of(project) if project is not None else None
    record = _stored(where[1]) if where else None
    if not record or not record["options"]:
        return none
    option, options = project.current_branch(), record["options"]
    target = option if option in options else record["default_option"]
    out = {**none, "active": True, "role": record["role"], "time": record["time"], "target": target}
    if not bound(record):
        return out
    # A lead makes the first version of a protected option: nobody can review it.
    out["push_refused"] = option in options and (
        record["role"] == "member" or bool(G.rev_parse(project.path / ".git", f"refs/remotes/{where[0]}/{option}")))
    rule = options.get(target) or {}
    out["locked"] = list(rule)
    if rule and project.head_commit():
        rev = common_version(project, where[0], target)
        if not wait and _before["key"] != (str(project.path), rev):
            _start("common " + rev, lambda: _load_before(type(project).open(project.path), rev))
            return out
        before, settings = _load_before(project, rev)
        now = S.current() if current is None else current
        out["areas"] = P.needs_approval(P.difference(before, settings, _open_model(), now), rule)
    return out


def _start(name: str, work) -> bool:
    """Do `work` on its own thread, once at a time for each name."""
    if name in _running:
        return False

    def run():
        try:
            work()
        except Exception:  # noqa: BLE001 (offline, or no credential store: the stored policy stays)
            pass
        finally:
            _running.discard(name)

    _running.add(name)
    threading.Thread(target=run, name="kimbim-policy", daemon=True).start()
    return True


# ---------------------------------------------------------------- bridge

def _open():
    from . import versioning

    return versioning._project


def policy_state(suggest: str = "") -> str:
    """The policy for the open project. With `suggest` (*Save version*), also a free option name when a push is
    refused, and the answer waits for the common version. `reading`: a thread still works, ask again."""
    project = _open()
    try:
        out = state(project, wait=bool(suggest))
        if suggest and out["push_refused"]:
            out["suggested"] = _free_name(project, remote_of(project)[0], project.current_branch())
    except Exception as ex:  # noqa: BLE001 (a warning must never stop an edit or a save)
        return B._dump({"ok": False, "active": False, "push_refused": False, "areas": [], "locked": [],
                        "error": f"{type(ex).__name__}: {ex}"})
    return B._dump({"ok": True, "reading": bool(_running), **out})


def policy_refresh() -> str:
    """Start to read the open project's policy; the answer is there for the next `policy_state`."""
    project = _open()
    try:
        where = remote_of(project) if project is not None else None
    except Exception as ex:  # noqa: BLE001
        return B._dump({"ok": False, "started": False, "error": f"{type(ex).__name__}: {ex}"})
    forget_base()
    if where is None:
        return B._dump({"ok": True, "started": False})

    def work():
        record = update(where[1])
        if record and bound(record) and project.head_commit():
            own = type(project).open(project.path)  # this thread's own handle on the repository
            option = project.current_branch()
            target = option if option in record["options"] else record["default_option"]
            if record["options"].get(target):
                _load_before(own, common_version(project, where[0], target))

    return B._dump({"ok": True, "started": _start(where[1], work)})
