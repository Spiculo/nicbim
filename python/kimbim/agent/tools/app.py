# SPDX-License-Identifier: GPL-3.0-or-later
"""The user's shortcuts and preferences (D390). They belong to the running app, not to the project: the app
answers these tools itself (app/src/AgentAppSettings.cpp) and asks the user to confirm every change."""
from __future__ import annotations

from ..catalogue import AgentError, tool

_SEARCH = {"type": "string", "description": "Only the rows that contain this text."}


def _answer(session, name: str):
    answer = session._app(name) if session._app is not None else None
    if answer is None:
        raise AgentError("needs_app")
    if not answer.get("ok"):
        raise AgentError(str(answer.get("code") or "bridge_error"), hint=str(answer.get("hint") or ""))
    return answer.get("result")


@tool("app.shortcuts", {"properties": {"search": _SEARCH}})
def shortcuts(session, search=""):
    """List the app's commands with their keyboard shortcuts: the command id, its name, its group, the keys now
    and the built-in keys. Commands without a shortcut are listed too. Needs the app."""
    return _answer(session, "app.shortcuts")


@tool("app.set_shortcuts", {"required": ["changes"], "properties": {"changes": {
    "type": "array", "items": {"type": "object", "required": ["command", "keys"], "additionalProperties": False,
                               "properties": {
        "command": {"type": "string", "description": "The command id from app.shortcuts, or its exact name."},
        "keys": {"type": "string", "description": "For example \"W\", \"Shift+D\" or \"Ctrl+Alt+P\" (Ctrl is Command on a "
                                                  "Mac). \"\" removes the shortcut, \"default\" restores the built-in one."}}}}}})
def set_shortcuts(session, changes):
    """Change keyboard shortcuts, only when the user asks for it. Keys another command uses move to this one. The app
    shows the user the changes and applies them after they confirm; refused with `declined` otherwise. Needs the app."""
    return _answer(session, "app.set_shortcuts")


@tool("app.preferences", {"properties": {"search": _SEARCH}})
def preferences(session, search=""):
    """List the user's preferences: the key, the value, the default, and the choices or range. Values of private
    preferences (name, e-mail, proxy) are not shown, and API keys are never listed. Needs the app."""
    return _answer(session, "app.preferences")


@tool("app.set_preferences", {"required": ["changes"], "properties": {"changes": {
    "type": "object", "additionalProperties": True,
    "description": "Preference key -> new value, as app.preferences lists them."}}})
def set_preferences(session, changes):
    """Change the user's preferences, only when the user asks for it. The app shows the user the old and new values and
    applies them after they confirm; refused with `declined` otherwise. Needs the app."""
    return _answer(session, "app.set_preferences")
