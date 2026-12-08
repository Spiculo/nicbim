<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Live collaboration demo plan

**Goal:** show two NicBim desktop instances, on two machines on the same LAN, editing the same design option
through the ordered live relay, with a checkpoint commit on a session branch.

**Demo state:** a secure single-studio LAN deployment. The relay uses a bearer token (`LIVE_TOKEN` or a
`LIVE_TOKEN_FILE`) and optional TLS (`LIVE_TLS_CERT`/`LIVE_TLS_KEY`); clients verify with `LIVE_CA_FILE`.
There is no NicGit introspection or direct P2P yet; rooted edits apply in place, while adds/deletes reload.

**Spec:** [docs/23](../../23-live-collab.md). **Wire contract:** [protocol/live-v0.md](../../../protocol/live-v0.md).

## What the demo proves

- Two machines open the same project, option and base commit.
- App A creates a session; App B joins it across the LAN.
- A wall rename in A appears in B.
- A wall move in B appears in A.
- A checkpoint commit appears on a `live/<name>` branch on A.
- Stopping either app leaves the other working.
- Two simultaneous edits to the **same** record converge on the later server sequence, with the overwrite reported.

Not in this demo: NicGit login, self-hosted deployment, a browser client, P2P, CRDT, offline concurrent merge,
or incremental model apply.

## Roles and topology

The examples use **A = the machine that runs the relay (Windows)** and **B = the second machine (macOS)**.
Either machine can host; swap the commands if you would rather run the relay on the Mac.

```text
A: relay host (Windows)                         B: second machine (macOS)
  App A ── project copy A ──┐                 ┌── project copy B ── App B
                            ├── relay :8095 ───┤
                            └── 192.168.x.y ───┘
```

Each machine has its own project copy and its own data directory. They must not share a folder over the network:
the app takes a folder lock and writes its own working copy.

The live join compares `{project, option, base_commit}`. The project id is the `origin` URL when the project has
one, otherwise the folder name. So the two copies stay consistent if either:

- both were cloned from the **same** remote URL, or
- both are copies of the same folder with the **same basename** (simplest with no remote).

Do not clone from a different machine-local path on each side: the origin URLs would differ and the join would be
refused with "welcome describes another option or base commit".

## Preflight (on both machines)

Run every `pixi` command below from the repository root.

- [ ] Both checkouts are on the same commit of `feature/live-collab-and-tooling`.
- [ ] `pixi install`, `pixi run build` and `pixi run app-build` are current.
- [ ] `pixi run live-test` passes. It now runs all six live test files, including the relay tests, on Windows too.
- [ ] `pixi run test-rust` passes (this includes the relay's protocol and ordering tests).
- [ ] The app tests pass.
- [ ] Port `8095` is free on the relay host.

```bash
git rev-parse --short HEAD
pixi install
pixi run build
pixi run app-build
pixi run live-test
pixi run test-rust
pixi run ctest --test-dir build/app -R 'test_main_window|test_agent_live' --output-on-failure
```

The last command is the same in PowerShell. The preflight is not optional on the Mac: the macOS app build and the
live runtime are the two paths most likely to differ between the machines.

## Project on both machines

Build one versioned project with walls on A:

```powershell
pixi run python tools/demo/build_demo_projects.py C:\live-demo --only casa-patio
```

This writes `C:\live-demo\casa-patio`. Its last saved version is the base both apps must open.

Replace the uppercase placeholders (`REMOTE_URL`, `NICGIT_URL`, `RELAY_IP`, `PROJECT_A`, `PROJECT_B`, `SESSION`,
`JOIN_TOKEN`) with your values.

### If both machines can reach a Git remote

This is the reliable way to keep the project identity and the base commit identical.

```powershell
# A: add the remote and push the project once (skip the add if an origin already exists)
git -C C:\live-demo\casa-patio remote add origin REMOTE_URL
git -C C:\live-demo\casa-patio push -u origin main

# A: keep this copy, or re-clone it from the same remote; either way its origin is the remote
```

```bash
# B:
git clone --no-checkout REMOTE_URL ~/live-demo/casa-patio
```

NicGit users can create the remote with `pixi run kimbim --project C:\live-demo\casa-patio nicgit create
owner/casa-patio --url NICGIT_URL` and clone the URL it prints.

### If there is no shared remote

Copy the whole project folder (including `.git` and the hidden `.kimbim` folder) to B, keeping the basename:

```text
A: C:\live-demo\casa-patio
B: ~/live-demo/casa-patio
```

A zip or `scp -r` works; make sure dotfiles come along. Do not rename the folder on one side if the project has no
`origin`, because the folder name is then the project id. Close NicBim on the source before copying, and delete a
stale `.kimbim/lock` in the copy if the app reports the project as in use.

### Check before starting

```bash
git -C PROJECT_A rev-parse HEAD
git -C PROJECT_B rev-parse HEAD
git -C PROJECT_A remote get-url origin   # same URL on both, or "no such remote"
git -C PROJECT_B remote get-url origin
```

The two HEADs must match, and both apps must open the same option. Start and join **before** editing: an unsaved
edit at start/join is committed automatically (`_save_before_live`), which moves HEAD and makes the other machine's
base commit stale.

## Start the relay on A

Windows PowerShell:

```powershell
$env:LIVE_TOKEN = "use-a-long-random-token"
$env:LIVE_ADDR = "0.0.0.0:8095"
pixi run live
```

For HTTPS/WSS, add `LIVE_TLS_CERT` and `LIVE_TLS_KEY`. A studio can keep the token in
`LIVE_TOKEN_FILE` (mode 0600) instead of the environment. `LIVE_DEV_TOKEN` still works for old scripts.

macOS, if the Mac is the relay host:

```bash
LIVE_TOKEN="use-a-long-random-token" LIVE_ADDR=0.0.0.0:8095 pixi run live
```

Expected: `kimbim-live listening on http://0.0.0.0:8095`. `0.0.0.0` means "all interfaces"; it is not an address
clients can use. Use the relay machine's LAN address.

Find that address:

- Windows: `ipconfig`, the IPv4 address of the active adapter (for example `192.168.1.42`).
- macOS: `ipconfig getifaddr en0` for Wi-Fi (or `en1`).

Allow inbound TCP `8095` on the relay machine:

```powershell
# Windows, in an administrator PowerShell; Private is the trusted home/office profile
New-NetFirewallRule -DisplayName "NicBim live relay" -Direction Inbound -Protocol TCP `
  -LocalPort 8095 -Action Allow -Profile Private
```

If the active adapter is on the Public profile and you trust the LAN, switch the network to Private or use
`-Profile Any` for this test.

If the Mac is the host, allow incoming connections for the terminal or `pixi` in
**System Settings > Network > Firewall > Options**.

From B, verify the relay before starting the apps:

```bash
curl http://RELAY_IP:8095/health
# with TLS: curl --cacert studio-ca.pem https://RELAY_IP:8095/health
```

Expected: `{"ok":true,"service":"kimbim-live","version":"0.1.0"}`. In PowerShell use `curl.exe`, not the
`Invoke-WebRequest` alias. If this fails, fix the address, the firewall or the network before going further.

Security: use a long random token (or `LIVE_TOKEN_FILE` with mode 0600) and TLS
(`LIVE_TLS_CERT`/`LIVE_TLS_KEY`) for anything beyond a trusted LAN. Anyone who can reach the port and
knows the token can create a session; do not port-forward a plain HTTP relay. Keep `LIVE_ADDR` on
`127.0.0.1` when you are not testing across machines. Clients trust a studio CA with
`LIVE_CA_FILE`; `LIVE_INSECURE=1` is only for a local certificate test.

## Start the apps

Use a separate data directory on each machine so live worktrees never mix with other runs.

A (Windows):

```powershell
$env:KIMBIM_DATA_DIR = "C:\live-data-a"
pixi run app -- C:\live-demo\casa-patio
```

B (macOS):

```bash
KIMBIM_DATA_DIR="$HOME/live-data-b" pixi run app -- "$HOME/live-demo/casa-patio"
```

Confirm both windows show the same option (the demo project opens on `main`) and the same model. If one side has
uncommitted edits, save or discard them before starting; the start/join path will otherwise commit them and change
the base.

## Start and join

The app hosts an agent live server and `kimbim` discovers it at `<project>/.kimbim/agent-live.json`.
A CLI call runs on the app's thread, exactly like the window's own edit, so the live runtime sends it.
This is the scripted path; the console steps after it are the manual fallback.

On Windows set `KIMBIM_DATA_DIR` to the app's data dir. On macOS leave it unset: the app uses its
default data directory, and setting a different one made the CLI miss the live host.

### Scripted from the CLI

Start on A and join on B (replace the session id and token with A's output):

```powershell
# Windows A: the relay token comes from the environment, not the command line
$env:KIMBIM_DATA_DIR = "C:\live-data-win"
$env:LIVE_TOKEN = "use-a-long-random-token"   # or $env:LIVE_TOKEN_FILE = "C:\path\token"
pixi run kimbim --project C:\live-demo\casa-patio live start `
  --server https://192.168.1.121:8095 --json

# Windows B (or the Mac; omit KIMBIM_DATA_DIR on macOS). The join token is A's `join_token`.
pixi run kimbim --project C:\live-demo\casa-patio live join `
  --server https://192.168.1.121:8095 --session-id SESSION --token JOIN_TOKEN --json

pixi run kimbim --project C:\live-demo\casa-patio live status --json
```

Edit, checkpoint and stop through the same host:

```powershell
pixi run kimbim --project C:\live-demo\casa-patio elements rename `
  --elements 'WALL_GUID' --name "Live from Windows" --json
pixi run kimbim --project C:\live-demo\casa-patio elements move `
  --elements 'WALL_GUID' --dx 1m --json
pixi run kimbim --project C:\live-demo\casa-patio live checkpoint `
  --branch live/demo --message "Live demo" --json
pixi run kimbim --project C:\live-demo\casa-patio live stop --json
```

Quote the wall GUID in PowerShell: GUIDs can contain `$`.

### Manual console fallback

Use the Assistant if it is configured with a provider. Otherwise open the Python console in each window:
**View > Panels > Python console**.

- [ ] In A:

```python
from kimbim import app_bridge as B
print(B.live_collab_start("http://RELAY_IP:8095", "demo"))
```

Expected JSON: `ok: true`, `active: true`, `session`, `join_token`, `option`, `base_commit`, `peer`.
The second argument is the relay token (`LIVE_TOKEN`, `LIVE_DEV_TOKEN` or the contents of
`LIVE_TOKEN_FILE`); it must be the same string the relay was started with.

- [ ] Copy `session` and `join_token` to B.

- [ ] In B:

```python
from kimbim import app_bridge as B
print(B.live_collab_join("http://RELAY_IP:8095", "SESSION", "JOIN_TOKEN"))
```

Expected: `active: true`, both peer ids in `peers`, and `last_seq` at 0 (or at the latest replayed sequence).

- [ ] In either window:

```python
print(B.live_collab_status())
```

Expected: both peer ids, `last_seq`, no `error`, and an empty or small `conflicts` list.

If B cannot join, read the JSON returned by `live_collab_join`: a failed join returns `ok: false` with the reason,
while `live_collab_status` afterwards only reports `active: false`.

## Demo actions

### 1. Rename a wall in A

- [ ] Select one wall in A and change its name in Properties.
- [ ] Wait for B's live poll and reload.
- [ ] Confirm B shows the new name.

Expected: A sends one record delta; B applies it, writes the working IFC, reloads and tries to restore the
selection. The app polls every 150 ms and waits 350 ms for the edit to settle, then composes and writes the IFC;
on the sample house expect roughly one to two seconds on the LAN. Record the measured time rather than asserting
"under one second".

Scripted alternative (runs in the open app, not a separate process):

```powershell
pixi run kimbim --project C:\live-demo\casa-patio elements rename `
  --elements 'WALL_GUID' --name "Live from Windows" --json
```

### 2. Move a wall in B

- [ ] Select another wall in B and move it 1 m.
- [ ] Confirm A shows the move and the wall's new placement.
- [ ] Selection is restored on a best-effort basis on both sides; do not treat a lost selection as a demo failure.

Scripted alternative:

```powershell
pixi run kimbim --project C:\live-demo\casa-patio elements move `
  --elements 'WALL_GUID' --dy 1m --json
```

### 2b. Reciprocal checks (optional)

- [ ] Move a second wall in A; B shows the move.
- [ ] Edit a property on a second wall in B; A shows it.

This covers both directions for both kinds of edit, as docs/23's exit test asks.

### 3. Check the operation log

- [ ] In either window:

```python
print(B.live_collab_status())
```

Expected: two or more operations, `last_seq` advanced, no `error`.

### 4. Checkpoint

- [ ] Wait until both windows have applied each other's edits before checkpointing.
- [ ] In A:

```python
print(B.live_collab_checkpoint("live/demo", "Live demo"))
```

Expected: `ok: true` with a `commit` id.

Scripted: `pixi run kimbim --project C:\live-demo\casa-patio live checkpoint --branch live/demo
--message "Live demo" --json`.

- [ ] Inspect the session branch on A:

Windows:

```powershell
git -C C:\live-demo\casa-patio log live/demo --oneline -3
git -C C:\live-demo\casa-patio show --stat live/demo
```

macOS:

```bash
git -C "$HOME/live-demo/casa-patio" log live/demo --oneline -3
git -C "$HOME/live-demo/casa-patio" show --stat live/demo
```

Expected: the checkpoint commit with the live changes. The app's own `main` checkout is unchanged. The checkpoint
is local to A; B sees it only if you push or fetch the session branch.

### 5. Stop

- [ ] In both windows:

```python
print(B.live_collab_stop())
```

Expected: `active: false` in both. Stop one side first and confirm the other still works (status returns no error
and `last_seq` is unchanged) before stopping it.

Scripted: `pixi run kimbim --project C:\live-demo\casa-patio live stop --json`.

## Conflict check (optional, 1 minute)

- [ ] Both windows rename the **same** wall to different names at nearly the same time.
- [ ] Let both operations settle.
- [ ] Confirm both windows show the later server sequence's name.
- [ ] Check `live_collab_status()` on each side; the overwritten side reports an `overwrite` in `conflicts`.

Expected: the later server sequence wins per record. The overwritten side reports the conflict (the winner may too,
if its edit was applied against the other value); v0 is last-writer-wins per record, not a field-level merge. The
automated test `test_a_concurrent_same_record_edit_converges_on_the_server_order` covers this path.

## Demo script (10 minutes)

1. **0:00** Show both machines with the same project version. One sentence: "Same project, two machines, one live
   session."
2. **1:00** Show `curl http://RELAY_IP:8095/health` from B.
3. **1:30** Start A, join B. Show peer ids and `last_seq`.
4. **3:00** Rename a wall in A. B updates; say the measured latency.
5. **4:30** Move a wall in B. A updates.
6. **6:00** Show `live_collab_status`: peers, sequence, no error.
7. **7:00** Checkpoint `live/demo` on A. Show `git log` and `git show --stat`.
8. **8:30** Optional conflict: both rename the same wall; both converge on the later value and report the overwrite.
9. **9:30** Stop B, show A still works; stop A. State the next steps: NicGit auth and TLS, incremental apply,
   presence, P2P.

## Failure fallbacks

| Failure | Fallback |
|---|---|
| B cannot reach the relay | Run `curl http://RELAY_IP:8095/health` from B. Check the IP, that both machines are on the same subnet, the Windows firewall rule, and that a VPN is not routing the traffic elsewhere |
| Relay prints `http://0.0.0.0:8095` | That is the bind address. Use the relay machine's LAN IPv4 address in both apps |
| Relay port busy | Restart it with `LIVE_ADDR=0.0.0.0:8096` (PowerShell: `$env:LIVE_ADDR = "0.0.0.0:8096"`) and use `http://RELAY_IP:8096` in both apps |
| B cannot join | Read the join return. Check both `git rev-parse HEAD`, both on the same option, and the same project id (same `origin` URL or same folder name). The relay does not validate the project; the client compares the welcome info |
| Project ids differ | Clone both from the same remote URL, or use copies with the same folder name and no conflicting `origin` |
| HEAD differs | Start/join before editing. An unsaved edit at start/join is committed and moves HEAD; save and re-copy/re-clone both sides, or reset both to the same base |
| Windows `live-test` skipped everything | Re-run `pixi run live-build`; the fixture now looks for `target\debug\kimbim-live.exe`. If it still skips, run the tests under WSL or macOS and report the fixture |
| Remote reload is slow | Use the sample house; say incremental apply is next. Do not claim a sub-second update on a large model |
| Selection lost | Known best-effort behavior; the reload path tries to restore it. Not a failure |
| Python console unavailable | Use the Assistant tools `live.start`, `live.join`, `live.status`, `live.checkpoint`, `live.stop` |
| Mac app will not build/open | Run `pixi run build` and `pixi run app-build` on the Mac; the branch carries the macOS offscreen/render fixes |
| `pixi install` or `pixi run` fails with "being used by another process" | OneDrive is holding files under `.pixi`. Pause OneDrive while pixi relinks, or copy the repo to a folder that is not synced and run `pixi install` there |

## Exit criteria

- [ ] Both machines show each other's edits.
- [ ] `last_seq` increases on both.
- [ ] A checkpoint commit exists on `live/demo` on A.
- [ ] The checkpoint did not change A's `main`. An agent write through the CLI may add a `Before agent` version
  on `main` first, so `main` can advance by that pre-edit save; the live changes are on `live/<name>`.
- [ ] Stopping B leaves A working (and vice versa).
- [ ] `pixi run live-test`, `pixi run test-rust` and the two app tests pass on both machines.
- [ ] Selection is restored where possible; it is not a pass/fail criterion.

## Known limits to say out loud

- The relay is a development service with one shared token, no TLS and no auth; trust the LAN.
- The session lives in the relay's memory. A dropped socket is not resumed, and restarting the relay ends the
  session even though the checkpoint commit survives in Git.
- Rooted edits, added/removed objects and shared-node changes apply in place when the resulting model verifies
  against the session; a mismatch reloads the IFC.
- In-place edits keep undo and the camera; a reload resets undo (the selection is restored).
- Same-record edits are last-writer-wins per record, not a field-level merge; the overwritten side reports the conflict.
- An agent write through the CLI may add a `Before agent` version on `main`; the live checkpoint itself does not
  write `main`.
- Peer selections are tinted in the viewport and locked objects are amber; there is no cursor or pointer UI yet.
- Checkpoints are written on demand by `live.checkpoint`; there is no periodic checkpoint timer in v0.
- There is no direct P2P or CRDT yet.

## How this maps to docs/23's "v0 exit test"

| docs/23 item | This demo |
|---|---|
| 1. Both join the same session | Covered |
| 2. Each moves a different wall and edits a different property | Covered by actions 1, 2 and the reciprocal checks |
| 3. Updates under 1 s on LAN, 2 s through the hosted relay | Measured on the LAN; the hosted relay and the two-second claim are not in v0 |
| 4. Replay from zero gives the same state hash on both clients | L3: no app command or tool exposes replay-from-zero or the state hash yet |
| 5. A third client joins late and catches up | L3: replay within the buffer works, but the checkpoint-resync path raises `resync_required` and has no client implementation |
| 6. A checkpoint on the session branch can be pushed to NicGit | Checkpoint covered; pushing is a manual Git step, and NicGit auth is not in v0 |
| 7. Disconnecting one client does not stop the other | Covered for an app disconnect; a relay stop ends both |
| 8. Restarting the service restores the model from the checkpoint | L3: the commit survives, but there is no reconnect or automatic restore |

## Next after the demo

1. Add a small live-session dialog (server, token, create, join, status, stop, checkpoint).
2. Measure the reload path on the sample house and on a 10k/100k model, over the LAN.
3. ~~Build incremental record apply and preserve undo/camera.~~ Done for rooted edits; added/removed objects and
   shared-node changes still reload.
4. ~~Add presence and soft locks~~ Peer selections and hard locks are drawn; a cursor/pointer UI and a decision on
   field-level merges remain.
5. ~~Replace `LIVE_DEV_TOKEN` with a secure token and TLS~~ A token file, constant-time check and
   HTTPS/WSS are in; NicGit introspection and project membership remain.
6. Add iroh direct P2P with relay fallback.
