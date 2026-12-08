# SPDX-License-Identifier: GPL-3.0-or-later
"""App-side live session: the open model, the records mirror, the WebSocket and checkpoints.

The window calls `pending()` on its timer. It sends settled local undo steps, applies remote
operations to the session worktree, writes the composed IFC to the app's working copy and returns a
`reload` action. The window reloads the model and calls `reloaded()`; incremental apply is later.
"""
from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field

from . import app_bridge as B
from . import documents as D
from . import live
from . import live_client
from . import versioning as V
from .live_client import LiveClientError, LiveConnection
from .live_project import LiveProject

DEBOUNCE = 0.35


class LiveRuntimeError(Exception):
    pass


@dataclass
class Runtime:
    connection: LiveConnection
    project: LiveProject
    records: dict[str, bytes]
    peer: str
    session: str
    join_token: str
    info: dict
    option: str
    base: str
    last_seen_state: int
    last_sent_state: int
    stable_since: float
    mode: str = "auto"
    pending_in: list[dict] = field(default_factory=list)
    local_locks: set[str] = field(default_factory=set)
    locks: dict[str, set[str]] = field(default_factory=dict)
    pending_out: bool = False
    pending_reload: str = ""
    pending_edit: dict | None = None
    last_live_ui: str = ""
    last_apply: str = ""
    last_apply_error: str = ""
    presence_selection: tuple = ()
    last_presence: tuple = ()
    presence: dict[str, dict] = field(default_factory=dict)
    checkpoint: dict | None = None
    conflicts: list[dict] = field(default_factory=list)
    active: bool = True


def locked_for_app(guids) -> list[str]:
    """GlobalIds a remote peer has locked (manual mode); the bridge refuses edits to them."""
    if _runtime is None or _runtime.mode != "manual":
        return []
    remote = set()
    for held in _runtime.locks.values():
        remote.update(held)
    return [str(g) for g in guids if str(g) in remote]


B._live_locked = locked_for_app


_runtime: Runtime | None = None


def _fail(message: str) -> dict:
    return {"ok": False, "error": message}


def _require_project() -> None:
    if B._model is None:
        raise LiveRuntimeError("no model is open")
    if V._project is None:
        raise LiveRuntimeError("the project is not versioned; enable versioning first")


def _server(value: str) -> str:
    value = (value or "").strip().rstrip("/")
    if not value:
        raise LiveRuntimeError("the live server address is empty")
    if "://" not in value:
        value = "https://" + value
    return value


def _project_id() -> str:
    project = V._project
    try:
        for remote in project.remotes():
            if remote.get("name") == "origin" and remote.get("url"):
                return str(remote["url"])
    except Exception:  # noqa: BLE001  (a project may have no remotes or a broken config)
        pass
    return project.path.name


def _save_before_live() -> None:
    if not V._unversioned():
        return
    result = json.loads(V.save_version("Before live session"))
    # The app can be dirty with content identical to the last version (an edit undone, or a name
    # restored): saving says "nothing changed", which must not stop a session. `save_version`
    # clears the saved marker before returning that error, so the working copy is clean after it.
    if not result.get("ok") and result.get("error") != "nothing changed since the last version":
        raise LiveRuntimeError(str(result.get("error") or "the current work could not be saved"))


def _base() -> tuple[str, str, str]:
    """Return `(option, base_commit, project_id)` for a new session."""
    _require_project()
    _save_before_live()
    project = V._project
    base = project.repo.head() or ""
    if not base:
        raise LiveRuntimeError("the project has no version to start from")
    option = V._decode(project.current_branch())
    return option, base, _project_id()


def start(server: str, token: str, option: str = "", peer: str = "", mode: str = "auto") -> dict:
    global _runtime
    if _runtime is not None and _runtime.active:
        return _fail("a live session is already active")
    mode = (mode or "auto").strip().lower()
    if mode not in ("auto", "manual"):
        return _fail("mode must be auto or manual")
    try:
        current_option, base, project_id = _base()
        if option and option != current_option:
            raise LiveRuntimeError(f"switch to {option} before starting the live session")
        option = current_option
        work = D.data_dir() / "live" / f"work-{uuid.uuid4().hex}"
        project = LiveProject(V._project.path, option, base, work)
        created = live_client.create_session(_server(server), token, project_id, option, base, mode)
        peer = (peer or "").strip() or f"p_{uuid.uuid4().hex[:10]}"
        info = {"project": project_id, "option": option, "base_commit": base, "mode": mode}
        connection = LiveConnection(created["ws"], created["join_token"], created["session"], peer,
                                    info, project.records).start()
        now = time.monotonic()
        state = B._current_id()
        _runtime = Runtime(connection, project, project.records, peer, created["session"],
                           created["join_token"], info, option, base, state, state, now, mode=mode)
        return _status()
    except (LiveRuntimeError, LiveClientError, OSError) as exc:
        return _fail(str(exc))
    except Exception as exc:  # noqa: BLE001  (a failed start must not leave a half session)
        if _runtime is not None:
            _runtime.connection.close()
            _runtime = None
        return _fail(f"{type(exc).__name__}: {exc}")


def join(server: str, session: str, token: str, option: str = "", peer: str = "") -> dict:
    global _runtime
    if _runtime is not None and _runtime.active:
        return _fail("a live session is already active")
    if not session.strip() or not token.strip():
        return _fail("a session id and join token are required")
    try:
        current_option, base, project_id = _base()
        if option and option != current_option:
            raise LiveRuntimeError(f"switch to {option} before joining the live session")
        option = current_option
        work = D.data_dir() / "live" / f"work-{uuid.uuid4().hex}"
        project = LiveProject(V._project.path, option, base, work)
        peer = (peer or "").strip() or f"p_{uuid.uuid4().hex[:10]}"
        info = {"project": project_id, "option": option, "base_commit": base}
        connection = LiveConnection(live_client.ws_url(_server(server)), token, session, peer,
                                    info, project.records).start()
        mode = str(connection.session.info.get("mode", "auto") or "auto").lower()
        info = dict(connection.session.info)
        now = time.monotonic()
        state = B._current_id()
        _runtime = Runtime(connection, project, project.records, peer, session, token, info,
                           option, base, state, state, now, mode=mode)
        return _status()
    except (LiveRuntimeError, LiveClientError, OSError) as exc:
        return _fail(str(exc))
    except Exception as exc:  # noqa: BLE001
        if _runtime is not None:
            _runtime.connection.close()
            _runtime = None
        return _fail(f"{type(exc).__name__}: {exc}")


def stop() -> dict:
    global _runtime
    if _runtime is None:
        return {"ok": True, "active": False}
    if _runtime.mode == "manual" and _runtime.local_locks:
        try:
            _runtime.connection.send_lock(_runtime.local_locks, False)
        except Exception:  # noqa: BLE001
            pass
    _runtime.connection.close()
    _runtime.active = False
    _runtime = None
    return {"ok": True, "active": False}


def presence(selection_json: str) -> dict:
    """The window's selection, sent to the peers when it changes."""
    if _runtime is None or not _runtime.active:
        return {"ok": True, "active": False}
    try:
        selection = tuple(json.loads(selection_json or "[]"))
    except ValueError:
        selection = ()
    _runtime.presence_selection = selection
    return {"ok": True, "active": True}


def status() -> dict:
    return _status()


def _status() -> dict:
    if _runtime is None:
        return {"ok": True, "active": False}
    r = _runtime
    # The ordered session is the conflict authority: an operation can be overwritten there even when
    # the app-side mirror list did not see it (for example after a reload). Never hide that.
    conflicts = list(r.conflicts)
    try:
        for conflict in r.connection.session.conflicts:
            if conflict not in conflicts:
                conflicts.append(conflict)
    except Exception:  # noqa: BLE001  (a closing connection must not break status)
        pass
    return {
        "ok": True,
        "active": bool(r.active),
        "session": r.session,
        "join_token": r.join_token,
        "project": r.info.get("project", ""),
        "peer": r.peer,
        "peers": list(r.connection.session.peers),
        "option": r.option,
        "base_commit": r.base,
        "mode": r.mode,
        "pending_out": bool(r.pending_out),
        "pending_in": len(r.pending_in),
        "local_locks": sorted(r.local_locks),
        "locks": {peer: sorted(held) for peer, held in r.locks.items() if peer != r.peer and held},
        "last_seq": r.connection.session.last_seq,
        "last_apply": r.last_apply,
        "last_apply_error": r.last_apply_error,
        "checkpoint": r.checkpoint,
        "conflicts": conflicts,
        "presence": {peer: data for peer, data in r.presence.items() if peer != r.peer},
        "error": str(r.connection.error) if r.connection.error else "",
    }


def _visible(records: dict) -> dict:
    """The records a live edit can show: rooted objects and shared nodes (loose styles are not drawn)."""
    return {key: value for key, value in records.items()
            if key.startswith("o/") or key.startswith("n/")}


def _same_records(a: dict, b: dict) -> bool:
    return _visible(a) == _visible(b)


def _working_matches(r: Runtime) -> bool:
    """The open model decomposes to the ordered session's visible records after an in-place apply."""
    try:
        return _same_records(V._working_records(), r.connection.session.records)
    except Exception:  # noqa: BLE001  (a failed decomposition asks for the safe reload path)
        return False


def _live_ui(r: Runtime) -> dict:
    """The peer, selection and lock state the window draws."""
    peers = [peer for peer in r.connection.session.peers if peer != r.peer]
    selection = {peer: list((r.presence.get(peer) or {}).get("selection") or []) for peer in peers}
    locks = {peer: sorted(held) for peer, held in r.locks.items() if peer != r.peer and held}
    return {"peers": peers, "selection": selection, "locks": locks}


def _with_live(r: Runtime, result: dict) -> dict:
    """Attach `ui.live_peers` when the peer/lock state changed (not on every 150 ms poll)."""
    live = _live_ui(r)
    encoded = json.dumps(live, sort_keys=True)
    if encoded != r.last_live_ui:
        r.last_live_ui = encoded
        result.setdefault("ui", {})["live_peers"] = live
    return result


def pending() -> dict:
    """Called on the app thread. Returns a status and, when the ordered state changed, `ui.reload`."""
    if _runtime is None or not _runtime.active:
        return {"ok": True, "active": False}
    r = _runtime
    if not r.connection.connected and r.connection.error is not None:
        return {"ok": False, "active": True, "error": str(r.connection.error)}

    remote_seen = False
    for event in r.connection.poll_events():
        if event.kind == "op":
            if event.author != r.peer:
                if r.mode == "manual":
                    r.pending_in.append(event.op)
                else:
                    r.conflicts.extend(event.conflicts)
                    remote_seen = True
        elif event.kind == "lock":
            if event.author != r.peer:
                guids = set(event.data.get("guids") or [])
                if event.data.get("locked", True):
                    r.locks.setdefault(event.author, set()).update(guids)
                else:
                    held = r.locks.get(event.author)
                    if held is not None:
                        held.difference_update(guids)
                        if not held:
                            r.locks.pop(event.author, None)
        elif event.kind == "peer_left":
            r.locks.pop(event.author, None)
        elif event.kind == "presence":
            r.presence[event.author] = event.data
        elif event.kind == "checkpoint":
            r.checkpoint = event.data
        elif event.kind == "duplicate":
            continue

    selection = tuple(r.presence_selection)
    if selection != r.last_presence:
        try:
            r.connection.send_presence(selection=selection)
        except Exception:  # noqa: BLE001  (a closing socket must not stop the session)
            pass
        r.last_presence = selection

    if r.pending_edit:
        edit, r.pending_edit = r.pending_edit, None
        return _with_live(r, {**_status(), "ui": {"live_edit": edit}})

    if r.pending_reload:
        path, r.pending_reload = r.pending_reload, ""
        return _with_live(r, {**_status(), "ui": {"reload": path, "live": True}})

    now = time.monotonic()
    state = B._current_id() if B._model is not None else r.last_seen_state
    if state != r.last_seen_state:
        r.last_seen_state = state
        r.stable_since = now

    if r.mode == "manual":
        if B._model is not None and V._project is not None:
            try:
                current = V._working_records()
            except Exception as exc:  # noqa: BLE001  (the app keeps its model; retry next tick)
                return {**_status(), "error": f"cannot read the local changes: {exc}"}
            if not _same_records(current, r.records):
                changes = live.build_delta(r.records, current).get("changes") or []
                fresh = {str(change.get("key"))[2:] for change in changes
                         if str(change.get("key", "")).startswith("o/")}
                new_locks = fresh - r.local_locks
                if new_locks:
                    try:
                        r.connection.send_lock(new_locks, True)
                    except Exception as exc:  # noqa: BLE001
                        return {**_status(), "error": f"cannot announce a lock: {exc}"}
                    r.local_locks |= new_locks
                r.pending_out = True
            elif r.pending_out:
                r.pending_out = False
                if r.local_locks:
                    try:
                        r.connection.send_lock(r.local_locks, False)
                    except Exception:  # noqa: BLE001  (a closing socket releases them with the peer)
                        pass
                    r.local_locks.clear()
        return _with_live(r, _status())

    # A remote operation must never be applied before an unsent local edit reaches the ordered state.
    # Waiting for the full debounce here can let a remote op (and its reload) overtake a fresh local
    # add/delete; when anything arrived, send the local delta at once.
    ready = now - r.stable_since >= DEBOUNCE or remote_seen
    if B._model is not None and V._project is not None and state != r.last_sent_state and ready:
        try:
            current = V._working_records()
        except Exception as exc:  # noqa: BLE001  (the app keeps its model; retry next tick)
            return {**_status(), "error": f"cannot read the local changes: {exc}"}
        if not _same_records(current, r.records):
            before = len(r.connection.session.conflicts)
            try:
                r.connection.send_op(r.records, current)
            except Exception as exc:  # noqa: BLE001
                return {**_status(), "error": f"cannot send the local changes: {exc}"}
            # Applying the local operation to the ordered state can overwrite a remote one.
            r.conflicts.extend(r.connection.session.conflicts[before:])
            r.records = current
            r.project.records = current
        r.last_sent_state = state

    # The session mirror is the ordered truth. Apply the rooted-record changes to the open model in
    # place (no reload); fall back to the IFC reload for shared nodes or unsupported structures.
    if state == r.last_sent_state and r.connection.session.records != r.project.records:
        try:
            agent = json.loads(B.agent_live_status())
            if isinstance(agent, dict) and agent.get("pending"):
                return _status()  # an agent write is queued; let it land before applying
        except Exception:  # noqa: BLE001  (the agent host may not exist)
            pass
        previous = r.project.records
        changes = live.build_delta(previous, r.connection.session.records).get("changes") or []
        if changes:
            applied = json.loads(B.live_apply(json.dumps(changes)))
            if applied.get("ok"):
                V._forget_working()
                if _working_matches(r):
                    r.project.records = dict(r.connection.session.records)
                    r.records = r.project.records
                    r.last_apply, r.last_apply_error = "in_place", ""
                    r.last_seen_state = r.last_sent_state = B._current_id()
                    return _with_live(r, {**_status(), "ui": {"live_edit": applied}})
                r.last_apply, r.last_apply_error = "reload", "in-place result differs from the session"
            elif applied.get("needs_reload"):
                r.last_apply, r.last_apply_error = "reload", str(applied.get("error") or "")
            else:
                return {**_status(), "error": str(applied.get("error") or "cannot apply the remote changes")}
        try:
            r.project.records = dict(r.connection.session.records)
            path = V._working()
            r.project.write_ifc(path)
        except Exception as exc:  # noqa: BLE001  (keep the difference so the next tick retries)
            r.project.records = previous
            return {**_status(), "error": f"cannot apply the remote changes: {exc}"}
        r.records = r.project.records
        V._forget_working()
        r.last_apply = "reload"
        return _with_live(r, {**_status(), "ui": {"reload": str(path), "live": True}})

    return _with_live(r, _status())


def push() -> dict:
    """Manual mode: send the local edits and release their locks."""
    if _runtime is None or not _runtime.active:
        return _fail("no live session is active")
    r = _runtime
    if r.mode != "manual":
        return _fail("this session pushes automatically")
    if B._model is None or V._project is None:
        return _fail("no model is open")
    try:
        current = V._working_records()
    except Exception as exc:  # noqa: BLE001
        return _fail(f"cannot read the local changes: {exc}")
    if _same_records(current, r.records):
        r.pending_out = False
        if r.local_locks:
            try:
                r.connection.send_lock(r.local_locks, False)
            except Exception:  # noqa: BLE001
                pass
            r.local_locks.clear()
        return _status()
    before = len(r.connection.session.conflicts)
    try:
        r.connection.send_op(r.records, current)
    except Exception as exc:  # noqa: BLE001
        return _fail(f"cannot send the local changes: {exc}")
    r.conflicts.extend(r.connection.session.conflicts[before:])
    r.records = current
    r.project.records = current
    r.last_sent_state = B._current_id()
    r.pending_out = False
    if r.local_locks:
        try:
            r.connection.send_lock(r.local_locks, False)
        except Exception:  # noqa: BLE001
            pass
        r.local_locks.clear()
    return _status()


def pull() -> dict:
    """Manual mode: apply the queued remote operations and ask the window to reload."""
    if _runtime is None or not _runtime.active:
        return _fail("no live session is active")
    r = _runtime
    if r.mode != "manual":
        return _fail("this session pulls automatically")
    if B._model is None or V._project is None:
        return _fail("no model is open")
    try:
        if r.pending_out or not _same_records(V._working_records(), r.records):
            return _fail("push or discard your changes before pulling")
    except Exception as exc:  # noqa: BLE001
        return _fail(f"cannot read the local changes: {exc}")
    if not r.pending_in:
        return _status()
    remote = r.pending_in
    r.pending_in = []
    previous = r.project.records
    for index, op in enumerate(remote):
        try:
            r.conflicts.extend(r.project.apply(op))
        except Exception as exc:  # noqa: BLE001
            r.project.records = previous
            r.pending_in = remote[index:]
            return _fail(f"cannot apply the remote changes: {exc}")
    changes = live.build_delta(previous, r.project.records).get("changes") or []
    if changes:
        applied = json.loads(B.live_apply(json.dumps(changes)))
        if applied.get("ok"):
            V._forget_working()
            if _working_matches(r):
                r.records = r.project.records
                r.pending_edit = applied
                r.last_apply, r.last_apply_error = "in_place", ""
                r.last_seen_state = r.last_sent_state = B._current_id()
                return _status()
            r.last_apply, r.last_apply_error = "reload", "in-place result differs from the session"
        elif not applied.get("needs_reload"):
            r.project.records = previous
            r.pending_in = remote + r.pending_in
            return _fail(str(applied.get("error") or "cannot apply the remote changes"))
        else:
            r.last_apply, r.last_apply_error = "reload", str(applied.get("error") or "")
    try:
        path = V._working()
        r.project.write_ifc(path)
        V._forget_working()
    except Exception as exc:  # noqa: BLE001
        r.project.records = previous
        r.pending_in = remote + r.pending_in
        return _fail(f"cannot write the pulled changes: {exc}")
    r.records = r.project.records
    r.pending_reload = str(path)
    r.last_apply = "reload"
    r.last_sent_state = B._current_id()
    return _status()


def reloaded() -> dict:
    """The window finished loading the IFC written from a remote operation."""
    if _runtime is None:
        return {"ok": True, "active": False}
    V._forget_working()
    V.mark_versioned(unversioned=True)
    B._saved_id = -1
    _runtime.last_seen_state = B._current_id()
    _runtime.last_sent_state = _runtime.last_seen_state
    _runtime.stable_since = time.monotonic()
    _runtime.records = _runtime.project.records
    _runtime.last_apply = "reload"
    return _status()


def checkpoint(branch: str, message: str) -> dict:
    if _runtime is None:
        return _fail("no live session is active")
    if _runtime.mode == "manual" and (_runtime.pending_out or _runtime.pending_in):
        return _fail("push and pull before checkpointing a manual session")
    if not branch.strip() or not message.strip():
        return _fail("a checkpoint needs a branch and a message")
    try:
        commit = _runtime.project.checkpoint(branch.strip(), message.strip(),
                                             author=("NicBim live", "live@localhost"))
    except Exception as exc:  # noqa: BLE001
        return _fail(f"{type(exc).__name__}: {exc}")
    _runtime.connection.send_checkpoint(commit)
    _runtime.checkpoint = {"commit": commit, "seq": _runtime.connection.session.last_seq}
    return {"ok": True, "mode": _runtime.mode, **(_runtime.checkpoint or {})}

