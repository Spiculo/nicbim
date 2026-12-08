# SPDX-License-Identifier: GPL-3.0-or-later
"""Transport-neutral client state for live protocol v0 (docs/23-live-collab.md).

`LiveSession` keeps the record mirror, the last applied sequence, peers, presence and checkpoint
metadata. It does not open sockets and does not touch the Qt model. A transport feeds it decoded
server messages; the app applies the returned operation deltas on the model thread.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from . import live
from .records import state_hash


class LiveSessionError(Exception):
    """A message that cannot be applied without resync, or a local mistake."""


@dataclass
class Event:
    kind: str
    seq: int = 0
    author: str = ""
    op: dict = field(default_factory=dict)
    conflicts: list = field(default_factory=list)
    data: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"kind": self.kind, "seq": self.seq, "author": self.author,
                "op": self.op, "conflicts": self.conflicts, "data": self.data}


class LiveSession:
    def __init__(self, session: str, peer: str, info: dict, records: dict[str, bytes]):
        self.session = session
        self.peer = peer
        self.info = dict(info or {})
        self.records = dict(records)
        self.last_seq = 0
        self.peers: list[str] = [peer]
        self.checkpoint: dict | None = None
        self.resync_required = False
        self.conflicts: list[dict] = []

    # ------------------------------------------------------------ messages

    def hello(self, token: str, last_seq: int | None = None) -> dict:
        return {
            "v": 0,
            "type": "hello",
            "session": self.session,
            "token": token,
            "peer": self.peer,
            "last_seq": self.last_seq if last_seq is None else last_seq,
        }

    def join(self, welcome: dict) -> list[Event]:
        """Apply a `welcome` message. Raises when the client must resync from a checkpoint."""
        if welcome.get("session") != self.session:
            raise LiveSessionError("welcome is for another session")
        info = welcome.get("info") or {}
        if info and self.info:
            for key in ("project", "option", "base_commit"):
                if str(info.get(key, "")) != str(self.info.get(key, "")):
                    raise LiveSessionError("welcome describes another option or base commit")
        self.info = info or self.info
        self.peers = list(welcome.get("peers") or [self.peer])
        self.checkpoint = welcome.get("checkpoint")
        self.resync_required = bool(welcome.get("resync_required"))

        replay = list(welcome.get("replay") or [])
        if self.resync_required:
            raise LiveSessionError("resync required: fetch the checkpoint commit and rebuild records")
        if replay:
            expected = replay[0].get("seq")
            self.last_seq = int(expected) - 1
        else:
            self.last_seq = int(welcome.get("seq") or self.last_seq)

        events = []
        for message in replay:
            events.extend(self.apply({"type": "op", **message}))
        return events

    def apply(self, message: dict) -> list[Event]:
        """Apply one server message and return events for the app or UI."""
        kind = message.get("type")
        if kind == "welcome":
            return self.join(message)
        if kind == "op":
            return [self._apply_op(message)]
        if kind == "presence":
            return [Event("presence", author=str(message.get("peer") or ""),
                          data=dict(message.get("presence") or {}))]
        if kind == "lock":
            return [Event("lock", author=str(message.get("peer") or ""),
                          data={"guids": list(message.get("guids") or []),
                                "locked": bool(message.get("locked", True))})]
        if kind == "peer_joined":
            peer = str(message.get("peer") or "")
            if peer and peer not in self.peers:
                self.peers.append(peer)
            return [Event("peer_joined", author=peer)]
        if kind == "peer_left":
            peer = str(message.get("peer") or "")
            self.peers = [p for p in self.peers if p != peer]
            return [Event("peer_left", author=peer)]
        if kind == "checkpoint":
            self.checkpoint = {"commit": message.get("commit", ""), "seq": int(message.get("seq") or 0)}
            return [Event("checkpoint", seq=self.checkpoint["seq"], data=dict(self.checkpoint))]
        if kind == "pong":
            return []
        if kind == "error":
            raise LiveSessionError(str(message.get("message") or message.get("code") or "live error"))
        raise LiveSessionError(f"unknown server message type: {kind!r}")

    def _apply_op(self, message: dict) -> Event:
        try:
            seq = int(message.get("seq") or 0)
        except (TypeError, ValueError):
            raise LiveSessionError("operation has no valid seq") from None
        if seq <= self.last_seq:
            return Event("duplicate", seq=seq, author=str(message.get("author") or ""))
        if seq != self.last_seq + 1:
            raise LiveSessionError(f"operation gap: expected {self.last_seq + 1}, got {seq}")
        op = message.get("op")
        if not isinstance(op, dict):
            raise LiveSessionError("operation is missing")
        self.records, applied = live.apply_operation(self.records, op)
        self.conflicts.extend(applied)
        self.last_seq = seq
        return Event("op", seq=seq, author=str(message.get("author") or ""), op=op, conflicts=applied)

    # ------------------------------------------------------------ local actions

    def local_operation(self, op_id: str, before: dict[str, bytes], after: dict[str, bytes]) -> dict:
        """Build an operation, apply it to the local mirror, and return it for the transport."""
        op = live.operation(op_id, state_hash(before), before, after)
        self.records, conflicts = live.apply_operation(self.records, op)
        self.conflicts.extend(conflicts)
        return op

    def lock_message(self, guids, locked: bool = True) -> dict:
        return {"v": 0, "type": "lock", "guids": list(guids or ()), "locked": bool(locked)}

    def presence(self, selection=(), cursor=None, camera=None) -> dict:
        return {
            "v": 0,
            "type": "presence",
            "presence": {
                "selection": list(selection or ()),
                "cursor": cursor,
                "camera": camera,
            },
        }

    def checkpoint_message(self, commit: str, seq: int | None = None) -> dict:
        if not commit:
            raise LiveSessionError("a checkpoint needs a commit id")
        return {
            "v": 0,
            "type": "checkpoint",
            "commit": commit,
            "seq": self.last_seq if seq is None else int(seq),
        }

    def ack(self, seq: int | None = None) -> dict:
        return {"v": 0, "type": "ack", "seq": self.last_seq if seq is None else int(seq)}

    def state_hash(self) -> str:
        return state_hash(self.records)

    def changed_records(self, op: dict) -> list[str]:
        """The record keys an operation touched, for applying the delta to the app model."""
        payload = (op or {}).get("payload") or {}
        return [str(change.get("key")) for change in payload.get("changes") or () if change.get("key")]

    def dump(self) -> str:
        return json.dumps({
            "session": self.session,
            "peer": self.peer,
            "info": self.info,
            "last_seq": self.last_seq,
            "peers": self.peers,
            "checkpoint": self.checkpoint,
            "resync_required": self.resync_required,
            "conflicts": self.conflicts,
        }, ensure_ascii=False)
