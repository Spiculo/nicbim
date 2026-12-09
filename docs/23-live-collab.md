# 23 — Live collaboration

**Status: v0 working in development** (2026-12-06). The relay, Python client, project apply, checkpoints and the app-side reload path work and are tested. This document is the implementation plan for the first live-editing slice. [08](08-future.md) keeps the long-range design: CRDT/HLC, full P2P and federation.

## Built in this slice

- `crates/kimbim-live`: protocol envelopes, ordered session state, replay buffer, checkpoint metadata, in-memory hub.
- `kimbim-live` development binary: `GET /health`, `POST /sessions`, `GET /ws`.
- `protocol/live-v0.md`: the wire contract.
- `python/kimbim/live.py`: `kimbim-live-delta/1` record deltas and idempotent apply.
- `python/kimbim/live_session.py`: transport-neutral client state, replay, gap detection and local operations.
- `python/kimbim/live_client.py`: WebSocket client, session creation (with mode), presence, lock and checkpoint messages.
- `python/kimbim/live_project.py`: applies live operations to a real versioned project, writes the IFC and commits checkpoints on a session branch.
- `python/kimbim/live_runtime.py`: the app-side runtime; sends settled local undo steps in auto mode, holds both
directions in manual mode, applies the ordered session on the model thread (D261) and falls back to writing and
reopening the IFC when a change cannot be applied in place.
- `python/kimbim/live_apply.py`: applies rooted record changes (`o/`) and their shared nodes (`n/`) to the open
model as one undo step, reusing inline entities so a rename, property or placement keeps the camera, selection and
undo stack. Added and removed objects apply the same way when the resulting model verifies against the session;
a mismatch falls back to the reload path.
- `app/src/MainWindow.cpp`, `app/src/LiveSessionTools.cpp`: `pollLiveCollab` applies an in-place edit (or reloads
when the runtime asks), draws each peer's selection in a peer colour and locked objects in amber, and calls
`live_collab_reloaded` after a reload; **View > Live session** starts or joins a session (choosing auto or manual),
pushes, pulls, shows status, checkpoints and stops.
- `live.*` agent tools: start (with mode), join, status, push, pull, stop and checkpoint, available to the Assistant
and the CLI/MCP. Manual objects locked by a peer are refused by the agent host before the tool runs.
- Tests: session ordering, replay, duplicate operations, size limits, checkpoints, a real two-peer WebSocket relay
test, a Python client e2e test, project apply/checkpoint tests, an end-to-end test where a real wall rename travels
through the relay, an app-runtime test with local send, in-place remote apply and checkpoint, in-place rename,
move and property tests with undo, the add/delete reload fallback, a concurrent same-record test that converges on
the server order, and a manual-mode test for held edits, lock announcement, push, queued remote operations,
in-place pull and hard lock refusal.

Not built yet: NicGit auth and direct iroh P2P. Rooted edits, added/removed objects and shared-node changes apply
in place; if the resulting model does not verify against the session, the runtime reloads the IFC. The manual mode was tested with one app process
and one headless peer, then exercised across a Mac and a Windows desktop through the LAN relay.

**Demo plan:** [2026-12-07-live-collab-demo](superpowers/plans/2026-12-07-live-collab-demo.md).

## Scope

v0 proves one thing: **two or more desktop clients can edit the same design option at the same time, see each other's changes, and leave durable checkpoint commits in Git.**

It is deliberately not:

- full peer-to-peer;
- offline concurrent editing with automatic merge;
- CRDT;
- browser editing;
- fine-grained permissions;
- end-to-end encryption.

Those come after the ordered session works.

## Topology

```text
Desktop A ◄──── direct QUIC/iroh (v1) ────► Desktop B
     │                                        │
     └──── live-collab.nicbim.com ────────────┘
            auth · discovery · relay
            ordering · bounded replay
                      │
                   NicGit
             Git · checkpoints · review
```

`live-collab.nicbim.com` is the **control plane** and, in v0, the **relay**. It is not the source of truth. If it disappears, clients keep editing locally and synchronize through Git later.

The same service must be self-hostable. A studio with its own NicGit points the service at that NicGit instance; the hosted service at `live-collab.nicbim.com` is one deployment, not a special build.

## Roles

| Component | Responsibility |
|---|---|
| Desktop client | Applies local edits, sends record deltas, applies remote deltas on the model thread, writes checkpoints |
| `live-collab` | Session directory, auth, ordering, fan-out, bounded replay buffer, presence relay |
| NicGit | Identity, project membership, durable Git hosting, proposals, checks |
| Git session branch | Checkpoint commits; the durable record of the session |

The service does not parse IFC and does not run the NicBim engine. It orders opaque operation envelopes. This keeps it small, language-neutral and cheap to host.

## Session model

A session is bound to:

- a project repository;
- an option (the base branch);
- a base commit;
- a mode (`auto` or `manual`);
- a set of peers.

One session is one live editing room. A session ends when the last peer leaves, or when a checkpoint is accepted and the session branch is merged.

```text
create session
  project + option + base commit
        │
        ▼
join token + session id
        │
        ▼
peers exchange ops in sequence
        │
        ├── presence, cursors, cameras (ephemeral)
        ├── record deltas (ordered)
        └── checkpoint commits (durable)
```

The base commit is the common ancestor. A client that joins late can replay operations from the last sequence it saw, or fetch the latest checkpoint commit from Git and apply the replay after it.

## Auto and manual sessions

The session mode is chosen when the session is created and shared through `welcome.info`. A joining client compares only project, option and base commit, then adopts the mode the relay reports.

**Automatic** is the v0 behaviour: settled local undo steps are sent as they happen, and remote operations are applied to the open model in place (a rename, property or move) or with a reload when they add or remove objects.

**Manual** holds both directions:

- a local edit is held on the client and announced as an ephemeral lock on the edited object GlobalIds;
- remote operations are queued on the client and do not touch the model, so nothing reloads and the screen does not flash;
- **Push** sends the held edits and releases their locks;
- **Pull** applies the queued edits in place, keeping the camera and undo stack; an add or delete that cannot be verified reloads instead. Pull is refused while local edits are still unpushed, so the two directions cannot interleave;
- a checkpoint is refused while either direction is pending.

Locks are not a security boundary. They are an ephemeral relay broadcast, never sequenced and never written to Git; a peer leaving releases its locks. The check is hard on the receiving client: the Properties panel, tools, `app_bridge` writes and the CLI/agent refuse to edit an object locked by a peer. Any race that still reaches the ordered log is resolved by the normal conflict path.

The same mode is available from the **View > Live session** menu, `live.start --mode auto|manual` and the `live.start` agent tool; the menu also exposes Push, Pull, Status, Checkpoint and Stop. `live.push` and `live.pull` are agent tools and bridge functions.

## Operations

Every operation carries the **resulting record values**, never a command to re-execute. This is the rule from [02](02-data-model-and-format.md#2-replicate-results-never-re-execute-operations).

An operation envelope has:

- `op_id`: client-generated id, used for duplicate detection;
- `base`: the state hash the client computed the operation from;
- `kind`: for v0, `record.delta`;
- `payload`: a `kimbim-live-delta/1` object with `{key, base, next}` per changed record;
- `sent_at`: optional client timestamp.

The sender includes the `base` value of each changed record, not only the result. That lets a receiver detect a concurrent change to the same record. A clean change has local value == `base`; an idempotent replay has local value == `next`; anything else is a live conflict. For v0, a deletion wins and an edit wins over the local value, with a notification. `kimbim.live.build_delta` and `apply_delta` implement this format.

The server assigns a monotonically increasing `seq` per session and broadcasts the operation in order. Clients apply operations in `seq` order on the model thread. They never apply an operation twice.

The payload is not the place for `Rotate(30°)`. The client computes the resulting placement, property or relationship records and sends those bytes.

## Ordering and conflicts

v0 uses a **server-ordered operation log**. There is one order, so every client reaches the same state.

Conflict policy:

- Last writer wins per record in v0; the durable Combine path merges per attribute or property.
- Deletes win over edits on the same object, with a notification.
- Manual mode locks edited objects for the peer until push; auto mode is still last-writer-wins. Two people should not drag the same wall at the same time.
- v0 applies records in place when the resulting model verifies and reports conflicts; a mismatch reloads. Showing who made a change in the viewport is the presence overlay (peer selection colours and amber locks).
- A concurrent edit to the same record converges on the later server sequence; the overwrite is reported, never hidden.

A host-ordered log (one peer assigns sequence numbers) can replace the server later. The wire format stays the same.

## Replay and reconnect

The service keeps a bounded replay buffer, default 4096 operations. It is not a database and not durable history.

- A client that reconnects with `last_seq` receives every operation after it.
- If the requested sequence is older than the buffer, the service sets `resync_required`.
- The client then fetches the latest checkpoint commit from Git and applies the replay after that checkpoint.
- Presence is not replayed. A joining client gets the current peer list, not old cursors.

The replay buffer can be lost. The checkpoint commit is the recovery point.

## Git interaction

Live operations are ephemeral. Git gets checkpoint commits.

- In v0 the host writes a checkpoint when `live.checkpoint` is called; a periodic checkpoint timer is later.
- The commit message names the session and lists participants as co-authors.
- The service records the checkpoint commit id and sequence in memory.
- Accept merges, rebases or squashes the session branch into the base option.
- If the user squashes, keep the session tip under a ref so object history is not lost.
- NicGit can review, compare and run checks on the session branch.

The service never writes Git objects. A client with the project checkout writes the commit; this keeps auth and credentials in the client and keeps the service independent of the repository engine.

## Client integration

The desktop app already has a local live host that queues requests and runs them on the app thread ([live.py](../python/kimbim/agent/live.py)). The network client should feed the same queue.

Rules:

- Apply remote operations on the model thread, between local transactions.
- Remote operations do not enter the local undo stack. Undo is per user.
- A local edit and a remote operation must not interleave inside one transaction.
- If the client is offline, local edits stay on the local session branch.
- On reconnect, exchange sequence numbers first, then replay, then resume live.

The first client integration surface should be small:

- connect and join a session;
- send a record delta after an undo step;
- apply a remote record delta;
- send and draw presence;
- write a checkpoint commit.

## Security

The single-studio deployment is now secure enough for a trusted network:

- the bearer token is compared in constant time, can come from `LIVE_TOKEN_FILE` (mode 0600), and is
  never written to disk by the relay;
- `401` answers carry `WWW-Authenticate: Bearer`;
- `LIVE_TLS_CERT`/`LIVE_TLS_KEY` serve HTTPS and WSS; clients verify with the system trust store or
  `LIVE_CA_FILE`; `LIVE_INSECURE=1` is a local test escape hatch only;
- join tokens are random and scoped to one session;
- operations and messages have size limits, and the replay buffer is bounded.

Still to add for a multi-tenant or hosted service:

- NicGit token introspection and project membership checks;
- device keys and signed operations;
- per-IP rate limits;
- end-to-end encryption of payloads;
- direct P2P (iroh) as the privacy-preserving transport.

The relay can see operation metadata and, unless payloads are encrypted end-to-end, model data.
Self-hosting and direct P2P are the near-term privacy answers.

## v0 exit test

The two-machine runbook is [2026-12-07-live-collab-demo](superpowers/plans/2026-12-07-live-collab-demo.md).
It covers items 1, 2, 6 (without the push) and 7 and measures item 3. Items 4, 5 and 8 are L3: the app has no
replay-from-zero or state-hash command and no checkpoint-resync path, and a relay restart still ends the session.
A transient socket drop now reconnects with the last sequence and replays the gap (tested with a proxy that is
killed and restarted).

1. Both join the same session.
2. Each moves a different wall and edits a different property.
3. Both see the other's change in under one second on LAN, and under two seconds through the hosted relay.
4. Each change gets a sequence number; replaying the sequence from zero produces the same state hash on both clients.
5. A third client joins late and catches up from the replay or the latest checkpoint.
6. A checkpoint commit appears on the session branch and can be pushed to NicGit.
7. Disconnecting one client does not stop the other.
8. Restarting the service loses the replay buffer, but the checkpoint still restores the model.

The auto/manual runs of 2026-12-08 used the open Mac and Windows apps through the LAN relay. **Auto:** a wall rename on each side reached the other with no push or pull. **Manual:** a held edit announced its lock; the peer's rename and property write were refused; the pushed operation stayed queued on the peer (its working IFC did not change) until Pull; both sides converged at sequence 2 after their pushes and pulls; the locks were released; a clean checkpoint committed; and a second checkpoint of the same state returned the existing commit. A model that is dirty but identical to the last version (an edit undone, a name restored) can start a session.

The two-app WSS run of 2026-12-09 used two Windows app instances, a token file and a self-signed CA. App B created a wall and pushed; app A pulled and applied it in place (`last_apply: in_place`). App A deleted the wall and pushed; app B pulled and removed it in place. Both apps used manual mode and the same CA; the edit and delete directions each kept the camera and undo stack.

## Phases

| Phase | Scope | Exit |
|---|---|---|
| **L0** | Protocol library and ordered session state; tests | `cargo test -p kimbim-live` passes |
| **L1** | WebSocket relay: create/join, op fan-out, replay, presence, health | Two clients can join and exchange ops through the service |
| **L2** | Desktop client: join, send record delta, apply remote delta, presence | Two app windows edit the same option live |
| **L3** | Checkpoint commits, reconnect, late join | Session survives a service restart |
| **L4** | iroh direct connections with relay fallback | Direct peer path works on LAN and across NAT |
| **L5** | Offline branches, host migration, CRDT only if needed | Disconnected edits reconcile without a central order |

## Open questions

- Exact record-delta envelope: one JSON object per operation, or a compact binary encoding?
- How the client host is elected and how it hands over.
- Whether the relay stores encrypted payloads from the start.
- How much presence state a joining client should receive.
- How soft locks are released when a client crashes.
- Peer identity vs connection identity: a reconnecting peer can reuse its id while the old socket is still closing. v0 has no connection registry; a later slice should make this explicit.
