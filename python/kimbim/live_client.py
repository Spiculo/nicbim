# SPDX-License-Identifier: GPL-3.0-or-later
"""WebSocket transport for live protocol v0 (docs/23-live-collab.md).

This module owns the socket. `LiveSession` owns ordering and records. The desktop app should keep
this off the UI thread and apply returned operations on the model thread.
"""
from __future__ import annotations

import json
import os
import queue
import socket
import ssl
import threading
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from websockets.sync.client import connect

from .live_session import Event, LiveSession


class LiveClientError(Exception):
    """Connection, authentication or protocol failure."""


def ssl_context():
    """The TLS context for a self-hosted relay.

    Default: the system trust store. `LIVE_CA_FILE` points at a studio CA or a self-signed
    certificate; `LIVE_INSECURE=1` skips verification and is for a local test only.
    """
    if os.environ.get("LIVE_INSECURE") == "1":
        return ssl._create_unverified_context()
    ca_file = os.environ.get("LIVE_CA_FILE", "").strip()
    if ca_file:
        return ssl.create_default_context(cafile=ca_file)
    return None


def _fatal(exc: Exception) -> bool:
    """A reconnect cannot fix these: the session or token is gone, or replay was lost."""
    text = str(exc).lower()
    return any(marker in text for marker in (
        "does not exist",
        "not valid for this session",
        "welcome is for another session",
        "resync required",
    ))


def ws_url(base_url: str) -> str:
    """`https://host` -> `wss://host/ws`; `http://host/` -> `ws://host/ws`."""
    parts = urlsplit((base_url or "").strip())
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise LiveClientError(f"not an http(s) NicBim live address: {base_url!r}")
    scheme = "wss" if parts.scheme == "https" else "ws"
    return f"{scheme}://{parts.netloc}/ws"


def resolve_token(token: str) -> str:
    """The relay bearer token: the argument, or `LIVE_TOKEN_FILE` / `LIVE_TOKEN` / `LIVE_DEV_TOKEN`.

    Reading it from the environment or a file keeps the secret out of a process command line.
    """
    value = (token or "").strip()
    if value:
        return value
    path = os.environ.get("LIVE_TOKEN_FILE", "").strip()
    if path:
        try:
            return Path(path).read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise LiveClientError(f"cannot read LIVE_TOKEN_FILE: {exc}") from None
    return (os.environ.get("LIVE_TOKEN", "").strip()
            or os.environ.get("LIVE_DEV_TOKEN", "").strip())


def create_session(base_url: str, token: str, project: str, option: str, base_commit: str,
                   mode: str = "auto", timeout: float = 10.0) -> dict:
    """Create a session on the relay and return session id, join token and WebSocket URL.

    `mode` is `auto` (send and apply edits as they happen) or `manual` (hold both directions and lock
    edited objects until Push/Pull). An empty `token` is read from `LIVE_TOKEN_FILE` or `LIVE_TOKEN`.
    """
    base = (base_url or "").strip().rstrip("/")
    if not base:
        raise LiveClientError("the live server address is empty")
    token = resolve_token(token)
    if not token:
        raise LiveClientError("the live token is empty; set LIVE_TOKEN or LIVE_TOKEN_FILE")
    body = json.dumps({"project": project, "option": option, "base_commit": base_commit,
                       "mode": mode}).encode("utf-8")
    request = urllib.request.Request(
        f"{base}/sessions",
        data=body,
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=ssl_context()) as response:
            payload = response.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace").strip()
        raise LiveClientError(f"the live server refused the session ({exc.code}): {detail}") from None
    except urllib.error.URLError as exc:
        raise LiveClientError(f"cannot reach the live server: {exc.reason}") from None
    try:
        data = json.loads(payload)
    except ValueError as exc:
        raise LiveClientError(f"the live server returned invalid JSON: {exc}") from None
    if not isinstance(data, dict) or not data.get("session") or not data.get("join_token"):
        raise LiveClientError("the live server did not return a session and join token")
    return {"session": data["session"], "join_token": data["join_token"], "ws": ws_url(base)}


class LiveConnection:
    """One WebSocket peer. The socket thread owns send and receive; callers use queues."""

    def __init__(self, url: str, token: str, session: str, peer: str, info: dict,
                 records: dict[str, bytes], on_event=None):
        self.url = url
        self.token = token
        self.session = LiveSession(session, peer, info, records)
        self._on_event = on_event
        self._out: queue.Queue = queue.Queue()
        self._events: queue.Queue = queue.Queue()
        self._started = threading.Event()
        self._stop = threading.Event()
        self._error: Exception | None = None
        self._ws = None
        self._ever_connected = False
        self._thread = threading.Thread(target=self._run, name="kimbim-live-client", daemon=True)

    # ------------------------------------------------------------ lifecycle

    def start(self, timeout: float = 10.0) -> "LiveConnection":
        self._thread.start()
        if not self._started.wait(timeout):
            self.close()
            raise LiveClientError("the live server did not answer the hello in time")
        if self._error is not None:
            raise LiveClientError(str(self._error)) from None
        return self

    def close(self, timeout: float = 3.0) -> None:
        """Stop the socket thread and close the TCP connection.

        The thread's recv timeout is not always honoured by the sync client (seen on macOS): joining
        alone can leave an ESTABLISHED socket, so the relay keeps a ghost peer and the other side's
        Stop never reaches it. Shutting the socket down from this thread unblocks recv and sends the
        FIN the relay needs, whatever the thread is doing.
        """
        self._stop.set()
        ws = self._ws
        if ws is not None:
            sock = getattr(ws, "socket", None)
            if sock is not None:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:  # already closed
                    pass
        if self._thread.is_alive():
            self._thread.join(timeout)

    @property
    def connected(self) -> bool:
        return self._started.is_set() and self._error is None and not self._stop.is_set()

    @property
    def error(self) -> Exception | None:
        return self._error

    # ------------------------------------------------------------ socket thread

    def _run(self) -> None:
        delay = 0.5
        while not self._stop.is_set():
            try:
                with connect(self.url, open_timeout=10, close_timeout=2, max_size=1 << 20,
                             ssl=ssl_context()) as ws:
                    self._ws = ws
                    ws.send(json.dumps(self.session.hello(self.token)))
                    welcome = self._recv(ws, 10)
                    self._emit(self.session.join(welcome))
                    self._started.set()
                    self._ever_connected = True
                    self._error = None
                    delay = 0.5
                    while not self._stop.is_set():
                        while True:
                            try:
                                message = self._out.get_nowait()
                            except queue.Empty:
                                break
                            ws.send(json.dumps(message))
                        try:
                            message = self._recv(ws, 0.1)
                        except TimeoutError:
                            continue
                        self._emit(self.session.apply(message))
            except Exception as exc:  # noqa: BLE001  (report the failure, then retry)
                self._error = exc
                self._started.set()
                if self._stop.is_set() or not self._ever_connected or _fatal(exc):
                    return
                self._stop.wait(delay)
                delay = min(delay * 2, 30.0)
            finally:
                self._ws = None
                self._started.set()

    @staticmethod
    def _recv(ws, timeout: float) -> dict:
        text = ws.recv(timeout=timeout)
        try:
            message = json.loads(text)
        except ValueError as exc:
            raise LiveClientError(f"the live server sent invalid JSON: {exc}") from None
        if not isinstance(message, dict):
            raise LiveClientError("the live server sent a non-object message")
        return message

    def _emit(self, events: list[Event]) -> None:
        for event in events:
            self._events.put(event)
            if self._on_event is not None:
                try:
                    self._on_event(event)
                except Exception:  # noqa: BLE001  (a UI callback must not kill the socket)
                    pass

    # ------------------------------------------------------------ actions

    def send_op(self, before: dict[str, bytes], after: dict[str, bytes], op_id: str = "") -> dict:
        op = self.session.local_operation(op_id or uuid.uuid4().hex, before, after)
        self._out.put({"v": 0, "type": "op", "op": op})
        return op

    def send_presence(self, selection=(), cursor=None, camera=None) -> None:
        self._out.put(self.session.presence(selection, cursor, camera))

    def send_lock(self, guids, locked: bool = True) -> None:
        """Announce or release an ephemeral soft lock on object GlobalIds."""
        self._out.put(self.session.lock_message(guids, locked))

    def send_checkpoint(self, commit: str, seq: int | None = None) -> None:
        self._out.put(self.session.checkpoint_message(commit, seq))

    def ack(self, seq: int | None = None) -> None:
        self._out.put(self.session.ack(seq))

    def poll_events(self, timeout: float = 0.0, limit: int = 100) -> list[Event]:
        events = []
        if timeout > 0:
            try:
                events.append(self._events.get(timeout=timeout))
            except queue.Empty:
                return []
        while len(events) < limit:
            try:
                events.append(self._events.get_nowait())
            except queue.Empty:
                break
        return events
