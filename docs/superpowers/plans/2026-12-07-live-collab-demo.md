<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Live collaboration demo plan

**Goal:** show two NicBim desktop instances editing the same design option through the ordered live relay,
with a checkpoint commit on a session branch.

**Demo state:** local development only. The relay uses `LIVE_DEV_TOKEN`; there is no NicGit auth, no direct
P2P, and remote operations currently reload the IFC instead of applying records incrementally.

**Spec:** [docs/23](../../23-live-collab.md). **Wire contract:** [protocol/live-v0.md](../../../protocol/live-v0.md).

## What the demo proves

- App A creates a session from a clean base commit.
- App B joins the same session from a clone at the same commit.
- A wall rename in A appears in B.
- A wall move in B appears in A.
- Both windows keep their selection across the remote reload.
- A checkpoint commit appears on a `live/<name>` branch.
- Closing or stopping one side leaves the other working.

Not in this demo: NicGit login, self-hosted deployment, browser client, P2P, CRDT, offline concurrent merge,
incremental model apply.

## Topology

```text
relay: LIVE_DEV_TOKEN=demo pixi run live
       http://127.0.0.1:8095

App A (data dir A)  ◄── project clone A ──►  relay  ◄── project clone B ──►  App B (data dir B)
```

Each app needs its own clone and its own data dir. Two windows must not share a folder lock or a data dir.

## Preflight

- [ ] `pixi run live-test` passes (relay, client, project apply, app runtime).
- [ ] `pixi run ctest --test-dir build/app -R 'test_main_window|test_agent_live'` passes.
- [ ] `pixi run app-build` is current.
- [ ] A versioned project exists, with a wall to rename and move.
- [ ] Port `8095` is free.

```bash
pixi run live-test
pixi run ctest --test-dir build/app -R 'test_main_window|test_agent_live' --output-on-failure
```

## Setup

- [ ] Start the relay in its own terminal.

```bash
cd /Users/felipelecot/nicbim
LIVE_DEV_TOKEN=demo pixi run live
```

Expected: `kimbim-live listening on http://127.0.0.1:8095`.

- [ ] Clone the project twice. `--no-checkout` matches how NicBim opens a record store.

```bash
rm -rf /tmp/live-demo-a /tmp/live-demo-b /tmp/live-data-a /tmp/live-data-b
git clone --no-checkout /path/to/project /tmp/live-demo-a
git clone --no-checkout /path/to/project /tmp/live-demo-b
```

- [ ] Confirm both clones are at the same commit.

```bash
git -C /tmp/live-demo-a rev-parse HEAD
git -C /tmp/live-demo-b rev-parse HEAD
```

- [ ] Start app A with its own data dir.

```bash
KIMBIM_DATA_DIR=/tmp/live-data-a pixi run app -- /tmp/live-demo-a
```

- [ ] Start app B with its own data dir.

```bash
KIMBIM_DATA_DIR=/tmp/live-data-b pixi run app -- /tmp/live-demo-b
```

- [ ] Confirm both windows show the same option and the same model.

## Start and join

Use the Assistant if it is configured with a provider. Otherwise use the Python console in each window:
**View › Panels › Python console**.

- [ ] In A:

```python
from kimbim import app_bridge as B
print(B.live_collab_start("http://127.0.0.1:8095", "demo"))
```

Expected JSON: `active: true`, a `session`, a `join_token`, `option`, `base_commit`, `peer`.

- [ ] Copy `session` and `join_token` to B.

- [ ] In B:

```python
from kimbim import app_bridge as B
print(B.live_collab_join("http://127.0.0.1:8095", "SESSION", "JOIN_TOKEN"))
```

Expected: `active: true`, peers include both ids, `last_seq` starts near 0.

- [ ] In either window, check status:

```python
print(B.live_collab_status())
```

Expected: both peer ids, `last_seq`, empty or small `conflicts`.

## Demo actions

### 1. Rename a wall in A

- [ ] Select one wall in A, change its name in Properties.
- [ ] Wait for the live poll and reload in B (about one second).
- [ ] Confirm B shows the new name.

Expected: A sends one record delta; B applies it, writes the working IFC, reloads and restores the selection.

### 2. Move a wall in B

- [ ] Select another wall in B, move it 1 m.
- [ ] Confirm A shows the move and the wall's new placement.
- [ ] Confirm both windows still have their previous selection.

### 3. Check the operation log

- [ ] In either window:

```python
print(B.live_collab_status())
```

Expected: two or more operations, `last_seq` advanced, no connection error.

### 4. Checkpoint

- [ ] In A:

```python
print(B.live_collab_checkpoint("live/demo", "Live demo"))
```

Expected: a commit id.

- [ ] Inspect the session branch:

```bash
git -C /tmp/live-demo-a log live/demo --oneline -3
git -C /tmp/live-demo-a show --stat live/demo
```

Expected: the checkpoint commit with the live changes. The app's own `main` checkout is unchanged.

### 5. Stop

- [ ] In both windows:

```python
print(B.live_collab_stop())
```

Expected: `active: false` in both. No process keeps the session socket open.

## Conflict check (optional, 1 minute)

- [ ] Both windows rename the **same** wall to different names at nearly the same time.
- [ ] Let both operations settle.
- [ ] Check `B.live_collab_status()`.

Expected: the later server sequence wins; the overwritten side appears in `conflicts`. The demo should say this
out loud: v0 is last-writer-wins per record, not a silent merge.

## Demo script (10 minutes)

1. **0:00** Show the two clone windows at the same version. One sentence: “Same project, two checkouts, one live session.”
2. **1:00** Start the relay. Show `/health` if useful.
3. **1:30** Start A, join B. Show peer ids and `last_seq`.
4. **3:00** Rename a wall in A. B updates.
5. **4:30** Move a wall in B. A updates.
6. **6:00** Show `live_collab_status`: peers, sequence, no error.
7. **7:00** Checkpoint `live/demo`. Show `git log` and `git show --stat`.
8. **8:30** Optional conflict: both rename the same wall. Explain last-writer-wins.
9. **9:30** Stop both sessions. State the next steps: NicGit auth, incremental apply, P2P.

## Failure fallbacks

| Failure | Fallback |
|---|---|
| Two app windows cannot share the demo machine | Run one app and one headless `LiveConnection` peer; show the runtime test |
| Relay port busy | `LIVE_ADDR=127.0.0.1:8096`; use the same URL in both windows |
| Clones differ at HEAD | Reclone both from the same commit |
| Project ids differ | Both clones must have the same `origin` URL |
| B cannot join | Check `live_collab_status`; the base commit or option differs |
| Remote reload is slow | Use the sample house; say incremental apply is next |
| Selection lost | Known v0 limit; the reload path tries to restore it |
| Console unavailable | Use the Assistant tools `live.start`, `live.join`, `live.status`, `live.checkpoint`, `live.stop` |

## Exit criteria

- [ ] Both windows show each other's edits.
- [ ] `last_seq` increases on both.
- [ ] Checkpoint commit exists on `live/demo`.
- [ ] Main checkout is unchanged.
- [ ] `pixi run live-test` and the two app tests pass after the demo.

## Known limits to say out loud

- The relay is a development service with one shared token.
- Remote operations reload the IFC; this is not yet an incremental apply.
- Undo after a remote reload is not preserved.
- There is no presence, cursor or soft lock UI yet.
- There is no direct P2P or CRDT yet.

## Next after the demo

1. Add a small live-session dialog (server, token, create, join, status, stop, checkpoint).
2. Measure the reload path on the sample house and a 10k/100k model.
3. Build incremental record apply and preserve undo/camera.
4. Add presence and soft locks.
5. Replace `LIVE_DEV_TOKEN` with NicGit auth.
6. Add iroh direct P2P with relay fallback.
