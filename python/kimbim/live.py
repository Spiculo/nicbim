# SPDX-License-Identifier: GPL-3.0-or-later
"""Record deltas for live protocol v0 (docs/23-live-collab.md).

The relay orders opaque envelopes. This module defines the payload of one envelope: the canonical
records that changed, with the base value each change was computed from and the resulting value.
Applying a delta is deterministic and idempotent. v0 uses record-level last-writer-wins for live
edits; the durable Combine path still uses the attribute-level merge in `kimbim.merge`.

A delta is a JSON object:

    {"format": "kimbim-live-delta/1", "changes": [
        {"key": "o/<guid>", "base": {...}, "next": {...}},
        {"key": "n/<id>", "base": null, "next": {...}},
        {"key": "o/<guid>", "base": {...}, "next": null}
    ]}

`base` is the record as the sender saw it. `next` is the resulting record, or null when removed.
"""
from __future__ import annotations

import json

from .records import canon

FORMAT = "kimbim-live-delta/1"
LIVE_KINDS = ("o/", "n/", "l/")
MAX_DEPTH = 32


class DeltaError(ValueError):
    pass


def _value(data: bytes | None):
    if data is None:
        return None
    try:
        value = json.loads(data)
    except (TypeError, ValueError) as exc:
        raise DeltaError(f"record is not canonical JSON: {exc}") from None
    if not isinstance(value, dict):
        raise DeltaError("a record must be a JSON object")
    return value


def _bytes(value) -> bytes | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise DeltaError("a record must be a JSON object or null")
    try:
        return canon(value)
    except (TypeError, ValueError) as exc:
        raise DeltaError(f"record cannot be canonicalized: {exc}") from None


def build_delta(before: dict[str, bytes], after: dict[str, bytes]) -> dict:
    """The changes from `before` to `after`, sorted by record key. `meta` is never a delta."""
    changes = []
    for key in sorted(set(before) | set(after)):
        if not key.startswith(LIVE_KINDS):
            continue
        old, new = before.get(key), after.get(key)
        if old == new:
            continue
        changes.append({"key": key, "base": _value(old), "next": _value(new)})
    return {"format": FORMAT, "changes": changes}


def apply_delta(records: dict[str, bytes], delta: dict) -> tuple[dict[str, bytes], list[dict]]:
    """Apply one delta and return `(records, conflicts)`.

    Clean changes replace the base value. A change whose `next` already equals the local value is a
    no-op (idempotent replay). A local value that differs from `base` is a live conflict: a deletion
    wins; otherwise the incoming value wins (`kind` = `delete_wins` or `overwrite`).
    """
    if not isinstance(delta, dict) or delta.get("format") != FORMAT:
        raise DeltaError("not a kimbim-live-delta/1 payload")
    changes = delta.get("changes")
    if not isinstance(changes, list):
        raise DeltaError("changes must be a list")

    out = dict(records)
    conflicts = []
    seen = set()
    for change in changes:
        if not isinstance(change, dict):
            raise DeltaError("every change must be an object")
        key = change.get("key")
        if not isinstance(key, str) or not key.startswith(LIVE_KINDS):
            raise DeltaError(f"not a live record key: {key!r}")
        if key in seen:
            raise DeltaError(f"duplicate record key in one delta: {key}")
        seen.add(key)

        base = _bytes(change.get("base"))
        next_value = _bytes(change.get("next"))
        current = out.get(key)

        if current == base:
            _set(out, key, next_value)
        elif current == next_value:
            continue
        elif next_value is None:
            _set(out, key, None)
            conflicts.append({"key": key, "kind": "delete_wins"})
        else:
            _set(out, key, next_value)
            conflicts.append({"key": key, "kind": "overwrite"})
    return out, conflicts


def operation(op_id: str, base_hash: str, before: dict[str, bytes], after: dict[str, bytes]) -> dict:
    """One live operation envelope (the value under `op` in the protocol)."""
    if not op_id:
        raise DeltaError("an operation needs an op_id")
    return {
        "op_id": op_id,
        "base": base_hash,
        "kind": "record.delta",
        "payload": build_delta(before, after),
    }


def apply_operation(records: dict[str, bytes], op: dict) -> tuple[dict[str, bytes], list[dict]]:
    """Apply one operation envelope. `base` is informational for v0; the delta carries the rest."""
    if not isinstance(op, dict) or op.get("kind") != "record.delta":
        raise DeltaError("not a record.delta operation")
    payload = op.get("payload")
    if not isinstance(payload, dict):
        raise DeltaError("operation payload is missing")
    return apply_delta(records, payload)


def _set(records: dict[str, bytes], key: str, value: bytes | None) -> None:
    if value is None:
        records.pop(key, None)
    else:
        records[key] = value
