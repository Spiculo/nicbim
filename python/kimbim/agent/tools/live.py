# SPDX-License-Identifier: GPL-3.0-or-later
"""Live collaboration tools (docs/23): create or join an ordered session, inspect it, stop it, checkpoint."""
from __future__ import annotations

from ..catalogue import bridge, tool

_SERVER = {"type": "string", "description": "Relay base URL, e.g. http://127.0.0.1:8095 or https://live-collab.nicbim.com."}
_TOKEN = {"type": "string",
          "description": "Relay token. Empty reads LIVE_TOKEN_FILE or LIVE_TOKEN, keeping it out of the command line."}
_OPTION = {"type": "string", "description": "Design option; default is the current one."}
_PEER = {"type": "string", "description": "Peer id; default is generated."}
_MODE = {"type": "string", "enum": ["auto", "manual"],
         "description": "auto: push and apply edits as they happen. manual: hold both directions, lock edited "
                        "objects, and use live.push / live.pull."}


@tool("live.start", {"required": ["server"], "properties": {
    "server": _SERVER, "token": _TOKEN, "option": _OPTION, "peer": _PEER, "mode": _MODE}})
def start(session, server, token="", option="", peer="", mode="auto"):
    """Create a live session from the current version and join it. Returns the session id and join token."""
    return bridge("live_collab_start", server, token, option, peer, mode)


@tool("live.join", {"required": ["server", "session_id", "token"], "properties": {
    "server": _SERVER, "session_id": {"type": "string", "description": "Session id from live.start."},
    "token": {"type": "string", "description": "Join token from live.start."},
    "option": _OPTION, "peer": _PEER}})
def join(session, server, session_id, token, option="", peer=""):
    """Join an existing live session at the same base version."""
    return bridge("live_collab_join", server, session_id, token, option, peer)


@tool("live.status", {})
def status(session):
    """The active live session: mode, peers, pending edits, locks, sequence, checkpoint and conflicts."""
    return bridge("live_collab_status")


@tool("live.push", {})
def push(session):
    """Manual mode: send the held local edits and release their object locks."""
    return bridge("live_collab_push")


@tool("live.pull", {})
def pull(session):
    """Manual mode: apply the held remote edits after your own edits are pushed."""
    return bridge("live_collab_pull")


@tool("live.stop", {})
def stop(session):
    """Stop the active live session. The session worktree and its branch stay."""
    return bridge("live_collab_stop")


@tool("live.checkpoint", {"required": ["branch", "message"], "properties": {
    "branch": {"type": "string", "description": "Session branch, e.g. live/session-1."},
    "message": {"type": "string", "description": "What this checkpoint contains."}}})
def checkpoint(session, branch, message):
    """Commit the current live records on a session branch and announce the checkpoint to peers."""
    return bridge("live_collab_checkpoint", branch, message)
