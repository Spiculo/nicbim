# kimbim-live

Development relay for live protocol v0. The design is in [docs/23](../../docs/23-live-collab.md); the wire contract is [protocol/live-v0.md](../../protocol/live-v0.md).

This is a **development** service. It uses one shared token (`LIVE_DEV_TOKEN`) and has no NicGit auth yet.

## Run

```bash
LIVE_DEV_TOKEN=dev cargo run -p kimbim-live --bin kimbim-live
```

Defaults to `127.0.0.1:8095`. Override with `LIVE_ADDR`.

```bash
LIVE_DEV_TOKEN=dev LIVE_ADDR=127.0.0.1:9001 cargo run -p kimbim-live --bin kimbim-live
```

Health:

```bash
curl http://127.0.0.1:8095/health
```

Create a session:

```bash
curl -X POST http://127.0.0.1:8095/sessions \
  -H 'Authorization: Bearer dev' \
  -H 'Content-Type: application/json' \
  -d '{"project":"studio/house","option":"main","base_commit":"abc123"}'
```

The response has `session` and `join_token`. A client connects to `/ws`, sends `hello` with those values, then exchanges `op`, `presence` and `checkpoint` messages.

The Python client is `python/kimbim/live_client.py`; the transport-neutral state is `python/kimbim/live_session.py`; record deltas are `python/kimbim/live.py`.

## Limits

| Variable | Default |
|---|---|
| `LIVE_MAX_REPLAY` | 4096 |
| `LIVE_MAX_OP_BYTES` | 262144 |
| `LIVE_MAX_PEERS` | 32 |

## Test

```bash
cargo test -p kimbim-live
pixi run live-test
```

The Rust integration test starts the real binary, creates a session over HTTP, connects two WebSocket peers, sends an ordered operation, and checks that a late peer receives it in replay. The Python test runs the same relay and drives it through `kimbim.live_client`.
