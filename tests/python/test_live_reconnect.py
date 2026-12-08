# SPDX-License-Identifier: GPL-3.0-or-later
"""A transient socket drop reconnects with the last sequence and replays the gap."""

from __future__ import annotations

import socket
import threading
import time
from urllib.parse import urlsplit

from kimbim import live_client
from kimbim.live_client import LiveConnection
from kimbim.records import canon


class Proxy:
    """A TCP proxy whose stop() closes the live sockets; start() can bind the same port again."""

    def __init__(self, target_host: str, target_port: int):
        self.target = (target_host, target_port)
        self.listener: socket.socket | None = None
        self.sockets: list[socket.socket] = []
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.port = 0

    def start(self, port: int = 0) -> int:
        self.stop_event.clear()
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind(("127.0.0.1", port))
        self.listener.listen(8)
        self.port = self.listener.getsockname()[1]
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()
        return self.port

    def _serve(self):
        while not self.stop_event.is_set():
            try:
                client, _ = self.listener.accept()
            except OSError:
                return
            try:
                upstream = socket.create_connection(self.target, timeout=5)
            except OSError:
                client.close()
                continue
            self.sockets.extend([client, upstream])
            threading.Thread(target=self._pipe, args=(client, upstream), daemon=True).start()
            threading.Thread(target=self._pipe, args=(upstream, client), daemon=True).start()

    def _pipe(self, src, dst):
        try:
            while not self.stop_event.is_set():
                data = src.recv(65536)
                if not data:
                    break
                dst.sendall(data)
        except OSError:
            pass
        finally:
            try:
                dst.shutdown(socket.SHUT_WR)
            except OSError:
                pass

    def stop(self):
        self.stop_event.set()
        if self.listener is not None:
            try:
                self.listener.close()
            except OSError:
                pass
        for sock in self.sockets:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass
        self.sockets.clear()
        if self.thread is not None:
            self.thread.join(2.0)


def wait_for(predicate, timeout=10.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


def test_a_transient_drop_reconnects_and_replays(live_server):
    parts = urlsplit(live_server)
    target = (parts.hostname or "127.0.0.1", parts.port or 80)
    info = {"project": "reconnect", "option": "main", "base_commit": "base"}
    created = live_client.create_session(live_server, "test", "reconnect", "main", "base")
    a = LiveConnection(live_client.ws_url(live_server), created["join_token"], created["session"],
                       "p_a", info, {}).start()
    proxy = Proxy(*target)
    port = proxy.start()
    b = None
    try:
        b = LiveConnection(f"ws://127.0.0.1:{port}/ws", created["join_token"], created["session"],
                           "p_b", info, {}).start()
        assert wait_for(lambda: sorted(a.session.peers) == ["p_a", "p_b"])
        proxy.stop()
        assert wait_for(lambda: not b.connected, 5)
        proxy = Proxy(*target)
        proxy.start(port)
        assert wait_for(lambda: b.connected, 15), b.error
        assert sorted(a.session.peers) == ["p_a", "p_b"]

        after = {"o/x": canon({"t": "IfcWall", "a": {"Name": "After reconnect"}})}
        a.send_op({}, after)
        got = []
        assert wait_for(lambda: got.extend(
            event for event in b.poll_events() if event.kind == "op") or got, 5), "no op after reconnect"
        assert b.session.records["o/x"] == after["o/x"]
    finally:
        proxy.stop()
        if b is not None:
            b.close()
        a.close()
