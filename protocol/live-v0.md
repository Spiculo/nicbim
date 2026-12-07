# Live protocol v0

Status: development. This is the wire contract for the first ordered live session. See [docs/23](../docs/23-live-collab.md).

## Transport

- v0: WebSocket over TLS.
- v1: the same messages over iroh/QUIC, with WebSocket or the relay as fallback.
- Encoding: UTF-8 JSON, one message per WebSocket text frame.
- Version: `v` is `0` in every envelope until the protocol changes.

The transport must not change message semantics. A peer must not care whether an operation arrived directly or through the relay.

## HTTP endpoints

### `GET /health`

```json
{ "ok": true, "service": "kimbim-live", "version": "0.1.0" }
```

### `POST /sessions`

Development auth: `Authorization: Bearer $LIVE_DEV_TOKEN`.

```json
{
  "project": "studio/house",
  "option": "main",
  "base_commit": "7d3e1a..."
}
```

Response:

```json
{
  "session": "s_01j...",
  "join_token": "j_..."
}
```

`join_token` is scoped to this session and is sent in the WebSocket `hello`, not in the URL.

Production replaces the development token with a NicGit token. The service validates the token against NicGit and checks project membership before creating or joining a session.

### `GET /ws`

WebSocket upgrade. The client sends `hello` first. The server closes the socket if no valid `hello` arrives within 10 seconds.

## Envelopes

Every message is an object with `v` and `type`.

### Client → server

#### `hello`

```json
{
  "v": 0,
  "type": "hello",
  "session": "s_01j...",
  "token": "j_...",
  "peer": "p_9f2c",
  "last_seq": 42
}
```

`last_seq` is optional. Omit it for a new client. The server replies with `welcome`.

#### `op`

```json
{
  "v": 0,
  "type": "op",
  "op": {
    "op_id": "01j9...",
    "base": "b3:...",
    "kind": "record.delta",
    "payload": {
      "format": "kimbim-live-delta/1",
      "changes": [
        {
          "key": "o/2O2...",
          "base": { "t": "IfcWall", "a": { "Name": "Wall A" } },
          "next": { "t": "IfcWall", "a": { "Name": "Wall A", "FireRating": "60" } }
        }
      ]
    },
    "sent_at": 1764970000
  }
}
```

`base` is the state hash the client computed the operation from. The server does not interpret it. Clients use it to detect a stale base.

`payload` is a `kimbim-live-delta/1` object. It contains resulting record values, not commands. The relay treats it as opaque JSON.

Each change carries `base` (the sender's record before its edit) and `next` (the result, or `null` for a deletion). A receiving client applies a change cleanly when its local value equals `base`. If the local value already equals `next`, the change is a no-op. Otherwise it is a live conflict: a deletion wins; an edit wins over the local value and the client reports the overwrite. The durable Combine path still uses the attribute-level merge in `kimbim.merge`; live v0 is record-level last-writer-wins with soft locks to prevent most same-record conflicts.

#### `presence`

```json
{
  "v": 0,
  "type": "presence",
  "presence": {
    "selection": ["2O2...", "1a3..."],
    "cursor": { "x": 12.4, "y": 3.8, "z": 0.0 },
    "camera": {
      "eye": [12.0, 8.0, 1.6],
      "target": [12.0, 3.0, 1.2],
      "fov": 45.0
    }
  }
}
```

Presence is ephemeral. It is never written to Git.

#### `ack`

```json
{ "v": 0, "type": "ack", "seq": 42 }
```

Reserved for flow control and diagnostics. v0 may ignore it.

#### `checkpoint`

```json
{ "v": 0, "type": "checkpoint", "commit": "a1b2c3...", "seq": 128 }
```

Announces that a client wrote a checkpoint commit on the session branch. The service records the latest checkpoint in memory and broadcasts it.

#### `ping`

```json
{ "v": 0, "type": "ping" }
```

The server replies with `pong`.

### Server → client

#### `welcome`

```json
{
  "v": 0,
  "type": "welcome",
  "session": "s_01j...",
  "info": {
    "project": "studio/house",
    "option": "main",
    "base_commit": "7d3e1a..."
  },
  "peer": "p_9f2c",
  "seq": 43,
  "peers": ["p_9f2c", "p_1a7d"],
  "checkpoint": { "commit": "a1b2c3...", "seq": 40 },
  "replay": [],
  "resync_required": false
}
```

- `seq`: the latest sequence number in the session.
- `peers`: peers currently connected, including this one.
- `checkpoint`: the latest known checkpoint, or `null`.
- `replay`: ordered operations after the client's `last_seq`.
- `resync_required`: the requested `last_seq` is older than the replay buffer. Fetch the checkpoint commit from Git, then apply `replay` after `checkpoint.seq`.

#### `op`

```json
{
  "v": 0,
  "type": "op",
  "seq": 44,
  "author": "p_1a7d",
  "op": {
    "op_id": "01j9...",
    "base": "b3:...",
    "kind": "record.delta",
    "payload": { "...": "..." },
    "sent_at": 1764970000
  }
}
```

Apply in `seq` order. Ignore an operation whose `author` is your own peer id.

#### `presence`

```json
{
  "v": 0,
  "type": "presence",
  "peer": "p_1a7d",
  "presence": {
    "selection": ["2O2..."],
    "cursor": { "x": 12.4, "y": 3.8, "z": 0.0 },
    "camera": {
      "eye": [12.0, 8.0, 1.6],
      "target": [12.0, 3.0, 1.2],
      "fov": 45.0
    }
  }
}
```

#### `peer_joined` / `peer_left`

```json
{ "v": 0, "type": "peer_joined", "peer": "p_1a7d" }
{ "v": 0, "type": "peer_left", "peer": "p_1a7d" }
```

#### `checkpoint`

```json
{ "v": 0, "type": "checkpoint", "commit": "d4e5f6...", "seq": 128 }
```

#### `pong`

```json
{ "v": 0, "type": "pong" }
```

#### `error`

```json
{ "v": 0, "type": "error", "code": "bad_token", "message": "the join token is not valid for this session" }
```

Error codes:

| Code | Meaning |
|---|---|
| `hello_required` | No valid `hello` before the timeout |
| `bad_envelope` | Malformed JSON or missing fields |
| `bad_token` | Join token does not match the session |
| `unknown_session` | Session id does not exist |
| `forbidden` | Peer is not a member of the session |
| `session_full` | Peer limit reached |
| `bad_seq` | `last_seq` or a checkpoint sequence is ahead of the session |
| `duplicate_op` | `op_id` was already accepted |
| `op_too_large` | Operation exceeds the configured size limit |
| `lagged` | The client fell behind the broadcast channel; reconnect and replay |
| `internal` | Unexpected server error |

## Ordering rules

1. The server assigns `seq` in the order it receives valid operations.
2. `seq` starts at 1 and has no gaps.
3. The server broadcasts an operation only after it is in the replay buffer.
4. A duplicate `op_id` is rejected and does not consume a sequence number.
5. Presence, checkpoint, peer join and peer leave do not consume sequence numbers.
6. An operation from a peer that has not completed `hello` is rejected.

## Replay rules

- The replay buffer keeps the last `LIVE_MAX_REPLAY` operations (default 4096).
- `welcome.replay` contains operations with `seq > last_seq`, in ascending order.
- If `last_seq` is older than the oldest buffered sequence minus one, `resync_required` is `true`.
- A client with `resync_required` must fetch the latest checkpoint commit from Git and apply the replay after `checkpoint.seq`.
- If no checkpoint exists and the replay is incomplete, the client cannot join safely. It must create a new session from its local state and let the others reconcile through Git.

## Limits

| Limit | Default |
|---|---|
| WebSocket message | 1 MiB |
| Operation payload | 256 KiB |
| Peers per session | 32 |
| Replay buffer | 4096 operations |
| `hello` timeout | 10 s |
| Session idle timeout | future |

The limits are configuration, not protocol constants.

## Client rules

- Apply remote operations on the model thread, between local transactions.
- Never apply an operation twice.
- Do not put remote operations in the local undo stack.
- Do not write presence to Git.
- Write a checkpoint commit after a batch of operations or a short idle period.
- On reconnect, send the last applied `seq` in `hello`.
- On `resync_required`, fetch the checkpoint from Git before applying replay.
- If two operations share the same base and touch the same attribute, the later `seq` wins. Notify the user when their local value was overwritten.

## Versioning

`v` is part of every envelope. A server must reject an unknown major version with `bad_envelope`. Additive fields are allowed without a version bump; removing or changing a field requires a new version.

## Production auth

v0 development auth uses a single `LIVE_DEV_TOKEN`. Production flow:

1. Client sends a NicGit token to `POST /sessions`.
2. `live-collab` calls NicGit `/api/me` and the project membership endpoint.
3. On success, the service issues a short-lived `join_token` scoped to the session.
4. The client sends `join_token` in `hello`.
5. The service never stores the NicGit token.

Self-hosted studios configure `NICGIT_URL`; the hosted service uses its own NicGit instance.
