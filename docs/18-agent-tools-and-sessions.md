<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# 18 — Agent tools: full scope, parity and sessions

This is the reference for the agent side: what the agent can do today, what the user can do that it cannot, what to
add for full *user -> agent* parity, and how sessions should be stored. The day-to-day guide is
[17](17-agent-tools.md); the tool table there is generated from the catalogue and is the authoritative list.

## 1. What the agent has today

561 tools, all from one catalogue (`kimbim.agent.catalogue`), available first in the in-app **Assistant**, and also
over the `kimbim` CLI and MCP. Every write is one undo step; every change goes through a task and (by default) a
reviewable design option. `dry_run` reports without changing. The count is the exposed set (`_owner_save` is
internal): 159 registered, 158 listed by `kimbim help --markdown` and `list_tools`.

| Group | Tools | Covers |
|---|---|---|
| `project` | `info`, `settings`, `set_settings` | Read the project; settings are read, and the two agent settings are reserved to the owner |
| `versions` | `log`, `diff`, `options`, `milestones`, `element_history`, `export` | Read history and options, compare versions, export IFC |
| `live` | `start`, `join`, `status`, `stop`, `checkpoint` | Ordered live session, peers, checkpoints (docs/23) |
| `task` | `start`, `finish`, `abandon`, `status` | The task/review protocol |
| `elements` | `find`, `get`, `set_dimensions`, `set_properties`, `remove_properties`, `rename`, `move`, `rotate`, `copy`, `copy_to_level`, `mirror`, `delete`, `split`, `trim`, `trim_corner`, `join`, `unjoin`, `array`, `offset`, `fillet`, `resize`, `stretch`, `get_slab_outline`, `set_slab_outline`, `set_layer`, `set_status`, `set_slab_slope`, `get_slab_slope` | Select and edit existing elements |
| `create` | `wall`, `slab`, `slab_edge`, `column`, `beam`, `curtain_wall`, `update_curtain_wall`, `opening`, `room`, `types` | Basic construction and doors/windows |
| `levels` | `list`, `add`, `edit`, `delete` | The level table |
| `objects` | `library`, `versions`, `place`, `set_parameters`, `assign_version`, `update_from_library` | Library objects and their parameters |
| `drawings` | `list`, `create`, `export` | Plans, sections/elevations, SVG/DXF |
| `sheets` | `list`, `create`, `place_drawing`, `export` | Sheets, one placed drawing, PDF/SVG/DXF |
| `schedules` | `list`, `get`, `export` | Read and export schedules |
| `checks` | `run`, `ids_report` | Schema, IDS, clash and model checks |
| `selection` | `get`, `set` | Live selection only |
| `snapshot` | `take` | 3D, plan, section, elevation, drawing or sheet, with changes coloured |
| `script` | `run` | Python in the session, gated by the owner |
| `terrain` | `create`, `from_contours`, `pad`, `pads`, `clear_pads`, `list`, `delete` | Site meshes and building pads |
| `issues` | `list`, `create`, `update`, `comment`, `export_bcf`, `import_bcf` | BCF issues, viewpoints and comments |
| `links` | `add`, `list`, `update`, `set_transform`, `remove` | Linked IFC references |
| `models` | `create`, `place`, `update`, `explode`, `list` | Models drawn once and placed on levels |
| `export` | `options`, `ifc` | Configurable IFC export |
| `import` | `formats`, `mesh` | OBJ/STL/PLY mesh import |
| `attributes` | `catalogue`, `export`, `import` | Office standards between projects |
| `keynotes` | `list`, `save`, `delete`, `place`, `refresh` | Keynote table and annotations |

## 2. Parity: what the user can do that the agent cannot

The principle stays: **agents do not drive the GUI**. They use the same modelling and document operations the
GUI calls, so they never click, never depend on a screen, and never bypass review. Parity means a tool for the
*operation*, not for the widget.

The table below is the gap list for a full "what the user can do, the agent can do" promise. *Now* is a working
tool; *gap* is missing; *gated* is deliberate.

### Model and geometry

| User action | Agent today | Needed |
|---|---|---|
| Draw walls, slabs, columns, beams, curtain walls, doors/windows, rooms | yes | — |
| Wall settings: reference line, height, type, slant, double slant, top link, flip | `walls.configure` (reference line, slant, double slant, top link/offset, profile), `walls.flip`, `walls.set_junctions`, `elements.set_wall_height` | — |
| Complex profiles / profile manager | `walls.save_profile` (from a drawn shape), `walls.options`, `walls.configure` | — |
| Split, trim/extend, join/unjoin, merge | `elements.split`, `elements.trim`, `elements.trim_corner`, `elements.join`, `elements.unjoin` | — |
| Move/rotate/copy/mirror/delete | yes | — |
| Array/multiply, offset, fillet/chamfer, resize, stretch | `elements.array`, `elements.offset`, `elements.fillet`, `elements.resize`, `elements.stretch` | — |
| Slab outline, slab opening, slab edge | `elements.set_slab_outline`, `create.slab_opening`, `create.slab_edge` | — |
| Roofs, stairs, railings, ramps, slab openings | `create.roof/stair/ramp/railing/slab_opening` (D129) | — |
| Grid lines, grid systems | `create.grid`, `create.grid_axis` (D129) | — |
| 2D drafting: line, polyline, spline, arc/circle, rectangle, fill, hatch | `draft.add` (line, polyline, spline, arc, circle, rectangle, fill), `draft.fill_from_shape`, `draft.patterns` | — |
| Text, dimensions, marks, leaders, tags, angle/radial/level dimensions, keynotes | `annotation.*`, `keynotes.*` (D129) | — |
| Revision clouds, north arrows, scale bars | `annotation.symbol` on plans, `sheets.place_symbol` on sheets | — |
| Object placements and parameters | `objects.place` (with `gravity`), `objects.set_parameters` | fit to walls (the app computes it at the cursor) |
| Rooms: name, number, area, boundary | partial (`create.room`, `set_properties`) | `rooms.set_boundary`, room tag tools |
| Materials, surfaces, composites | `materials.*` (D130), `elements.set_surface` | — |
| Classifications, types, type manager | `classifications.*`, `create.types` (read) | types write (gated) |
| Layers: create, rename, delete, visibility, lock, active | `layers.*` (D130) | — |
| Visibility sets, overrides, pen sets, purposes, office standards | `graphics.*`, `attributes.*` (D130) | some visibility/override switches (gated) |
| Renovation status and filters | `elements.set_status` | renovation filters (gated) |
| Groups, zones, spaces | `elements.group/ungroup`, `create.room` (rooms are the app's zones; it has no IfcZone grouping) | — |
| Library object editor, object drafts | `objects.check_draft`, `objects.save_draft` (project library) | office-library saves (owner) |
| Place model, worksheets | `models.*`, `worksheets.list/create/rename/delete` | — |
| Underlays, pictures in 3D | `underlays.list/add/update/remove/convert` (incl. `show_3d`) | pictures placed in 3D |
| Measure, snaps, trace reference | `measure.points` (segments, length, distance, plan area, perimeter) | `view.trace_reference` |

### Documents and output

| User action | Agent today | Needed |
|---|---|---|
| Drawing settings: path, bend/curve, tilt, base, depth, hidden-line mode | `drawings.set_view` (depth, tilt, base, crop), `drawings.set_path` (bends, curves), `drawings.set_scale` | — (hidden-line mode is an app preference) |
| Rename/delete drawings | `drawings.rename`, `drawings.delete` (also takes it off its sheets) | — |
| Sheet data: title, number, paper, background | `sheets.get`, `sheets.update` (incl. background), `sheets.papers`, `sheets.delete` | — |
| Place/remove/move/scale drawings on a sheet | `sheets.place_drawing`, `sheets.set_drawing` (move, scale, title), `sheets.remove_drawing` | — |
| Title block: move and edit its fields | `sheets.set_title_block` | — |
| Legends, north arrows, scale bars, revision clouds, sheet text, pictures | `sheets.place_legend`, `sheets.place_symbol`, `sheets.set_symbol`, `sheets.place_picture`, `sheets.remove_item` | — |
| Sheet purpose | `sheets.set_purpose` | — |
| Export PDF/SVG/DXF/DWG | `drawings.export` (SVG/DXF/DWG), `sheets.export` (PDF/SVG/DXF/DWG) | — |
| Schedules: create/edit schemes, place on sheets | `schedules.fields/save/delete`, `sheets.place_schedule` | — |
| Checks: choose checks, save IDS/clash sets | `checks.run`, `checks.ids_report` | `checks.save_ids`, `checks.clash_sets`, `checks.report` |
| BCF / issue export | `issues.list/create/update/comment/import_bcf/export_bcf` | — |

### Project, history and application

| User action | Agent today | Needed |
|---|---|---|
| New/open/save/save as, recovery | gap | `project.new/open/save` (gated: opening another file is owner-only) |
| Save a version, milestone, branch/option | `versions.save`, `versions.milestone_create`, `versions.create_option`, `versions.switch_option` (D130) | combine/delete options (**gated**) |
| Combine options / resolve conflicts | gap (owner only) | Review dialog already gives the owner the merge view; agents stay out |
| Remotes: fetch/push/clone | gap | `remotes.*` (gated, owner only) |
| Project settings | read; two reserved | `settings.set` for safe keys only |
| Undo/redo, selection sets, clipboard | gap | `history.undo/redo` (probably owner-only), `selection.sets`, `clipboard.*` |
| Saved views (camera, cut planes, section box, style) | `views.list`, `views.save` (level, plan cut, 3D cut planes, layers, style; or `capture` in the app), `views.apply` (app), `views.delete` | section box |
| Hide/isolate/show all, zoom, view modes | `view.hide`, `view.isolate`, `view.show_all`, `view.zoom` (app; display only) | view modes outside a saved view |
| Panels, dialogs, menus, drag and drop | out of scope | none: agents never drive the GUI |
| Shortcuts and app preferences | `app.shortcuts`, `app.set_shortcuts`, `app.preferences`, `app.set_preferences` (D390; the open app, each change confirmed by the user) | none |
| API keys, `agent_changes`, `agent_scripts` | out of scope | owner-only settings; keys and tokens are never shown |
| Accept/reject proposals | out of scope | owner-only by design |

### The short list for "full control"

If the goal is the smallest set that lets an agent do almost anything an architect does, build these first:

1. **Editing operations**: ✅ built (split, trim/extend, join, array, offset, fillet/chamfer, resize, stretch and
   slab outline).
2. **Construction**: ✅ built (D129; wall settings and profiles 2026-11-11).
3. **Drafting and annotations**: ✅ built (D129; splines 2026-11-11).
4. **Documentation**: ✅ built (D239, D240).
5. **Attributes and graphics**: ✅ built (D130); types write, renovation filters and some visibility switches are
   gated.
6. **Project control**: ✅ built: save version/milestone and option create (D130); saved views with cut planes,
   and hide/isolate/show all/zoom in the running app (D240).
7. **Context and sessions**: ✅ built 2026-10-30 (D111): the state delta below, stored sessions with
   branches/worktrees, and the Assistant's session picker. Still pending: remote sync and worktree isolation for
   `.nic`/IFC sessions (§6).

Gated (owner-only) by design: accepting/rejecting/combining an agent's work, deleting options, the agent settings
(`agent_changes`, `agent_scripts`), remotes/credentials, opening another project, and anything that changes the
review rules.

## 3. Project-change context

The Assistant now receives, every turn:

- the current option, whether it has unsaved changes, and its level count;
- its element counts by kind (walls, windows, doors, ...);
- the five most recent versions (id, message);
- a **delta since the previous turn**: option changes, a newer version, saved/discarded unsaved work, and each
  element kind whose count changed (for example `windows 12 -> 15`).

The prompt tells the model not to read its earlier answer as a mistake when the model changed, but to say what
changed and re-read with `elements.find`, `versions.diff` or `versions.log` when it needs detail. This is the
answer to "how many windows?" then "add some" then "how many now?": the second answer sees the delta and does not
call the first one wrong.

The same context is available to CLI/MCP agents through `project.info`, `versions.log` and `versions.diff`; the
Assistant simply gets it without spending a tool round on it.

Future: a `session.status` tool that returns the full `git status`-equivalent (working tree vs HEAD, untracked
drawings/tasks, recent commits), and an explicit event when another window or the owner edits the project.

## 4. Sessions

The Assistant conversation used to live in the panel's memory only, and the agent's task lived in the project's
task file. A **stored session** makes a conversation resumable and binds it to the branch/worktree it works on.
Built 2026-10-30 (D111): `kimbim.agent.sessions` is the store; `kimbim sessions …` lists and manages it; the
Assistant panel has the picker; `kimbim <group> <verb> --session ID` (or `$KIMBIM_SESSION`) runs a command in a
session; `kimbim mcp --session ID` does the same for MCP.

### Local store (app data, not the project)

```
<data dir>/agent/sessions/<session-id>/
  session.json        id, project path/hash, title, created/updated, provider/model, base option/version,
                      status (open, parked, ready, merged, rejected, archived), branch/worktree, task ids
  transcript.jsonl    append-only: user, assistant, tool call, tool result, progress/status, snapshot paths
  attachments/        snapshots or files the session refers to (optional, content-addressed)
```

- One session is one conversation and one task/design option (`agent/<slug>`); its task file stays in the project
  so it travels with the `.nic`. The transcript stays in app data, so it is not versioned with the model.
- The Assistant panel gets a **session picker** (new, resume, rename, archive, delete, fork). `Clear` starts a new
  session instead of losing the old one.
- Sessions are listed per project (path hash) and per user. A session can be resumed after the app restarts; its
  task is resumed from the task file.
- Writes from two sessions must not share a working tree: each session gets its own **worktree** of the project
  repository, under the data dir (not OneDrive), checked out on its branch. The app's project window stays on the
  owner's option; a session's worktree is opened by its background worker or the live host on demand. Built: the
  Rust `Repo::open_worktree` keeps a per-worktree `.kimbim/HEAD` over the project's object store, and a stored
  **folder** session gets `<data dir>/agent/worktrees/<project hash>/<session id>/`. A `.nic` or a plain IFC has
  nowhere to check out a second copy; those sessions record `worktree: ""` and use the D102 open/lock/worker path
  (one at a time). The Assistant routes a folder session's tool calls to its background worker, so the app's
  model and the session's worktree never touch; it saves the architect's unsaved work as "Before agent: <title>"
  on the live host first.
- Branches are the model equivalent of opencode sessions: one branch per session, the base option/version recorded,
  and accepting a proposal is the merge. A session's branch is `agent/<slug>` and stays stable when the title
  changes.
- Deleting a session deletes its transcript and worktree; its branch only when the owner also asks for that, so a
  proposal under review is never lost silently (a `ready` session needs an explicit confirmation).

### Studio sessions (D423)

A stored session can also run a **studio agent**: a long-running runner process (`kimbim.agent.studio`) that plans,
builds, draws and delivers while the architect works in the app, steered at any time from `kimbim studio say/task`
or the app's **Studio** panel. It keeps `studio.json`, `inbox.jsonl`, `plan.md`, `notes.md` and `summary.md`
beside the session's transcript, opens one task for the whole session, runs helper agents in parallel
(`studio_spawn`) and sends snapshots back to the model as pictures. How to run a session:
[23](35-studio-session-playbook.md); design: [spec](superpowers/specs/2026-11-21-studio-sessions-design.md).

### Remote (future, opt-in)

- The same `session.json` + `transcript.jsonl` shape, synced to a server; the model history goes through the Git
  remote (or a server-side repository), the transcript through the session API.
- The server stores session metadata and a content-addressed transcript; attachments by hash. Push/pull is explicit
  (no automatic upload of a project without the owner's opt-in).
- Remote sessions can be resumed on another machine when the project is cloned and the branch is fetched; the
  transcript identifies the branch and base version so the worktree can be recreated.
- Security: a transcript can contain project data, prompts and tool results. It is opt-in per project, encrypted at
  rest on the server, and never sent with a normal model call. Keys stay in the OS credential store.

### Session lifecycle

| State | Meaning |
|---|---|
| `open` | the conversation is active; its task/branch is open |
| `parked` | the worker/app closed; work-in-progress version saved on the branch |
| `ready` | the task finished; the proposal is waiting for review |
| `merged` | the owner accepted it; the branch is combined |
| `rejected` | the owner rejected it; the branch is deleted |
| `archived` | the conversation is kept but cannot write |

### What the store does

- `Store.create|all|get|rename|archive|restore|delete|fork`, `transcript`, `messages`, `record_tool`,
  `attachment` and `ensure_worktree`; `session.json` is written atomically and a damaged file is skipped, not fatal.
- The transcript is append-only JSONL: `user`, `assistant`, `tool` (compact summary, snapshot path),
  `tool_result` (the envelope, truncated) and `status`. Resume rebuilds the model history from the user/assistant
  text only; the tool lines stay in the panel. Attachments are content-addressed by SHA-256.
- A session's branch is `agent/<slug>` and is reused by its tasks and its worktree. `session.json` keeps its
  task ids, so accepting or rejecting a proposal ends the session (`merged`/`rejected`) and `session.for_task`
  finds it from the review bar.
- Deleting a session removes its transcript and worktree; a `ready` proposal refuses unless `confirm` is given,
  and the branch is only deleted with `branch` (the picker keeps it, because the review bar still needs it).
- The Assistant's `Clear` starts a new session; `New`, `Rename…`, `Fork`, `Archive` and `Delete…` are in the picker.
  A fork copies the transcript and starts clean on the base (no branch), for "try another answer".

### Limits (now)

- Worktree isolation is for **versioned folder** projects. A `.nic`/IFC session falls back to the shared
  open/lock path, so two of them cannot write at once; the app's live document is still the only model for those.
- The Assistant in a folder session gets the session's view (its worktree/base), not the architect's unsaved
  model; "Before agent" saves that unsaved work first, and the review bar shows the finished proposal.
- Remote sync, encryption and resuming on another machine are designed in *Remote (future, opt-in)* but not built.

## 5. Deliberate limits

- Agents never accept, combine or delete their own work, and never change the review rules.
- Agents never open another project, change credentials, or turn scripts on.
- Agents never drive menus, docks, dialogs or drag and drop; UI-only actions are either exposed as an operation
  tool or stay owner-only.
- A write always belongs to a task; a task always has a way back (a design option or a saved version).

## 6. Pending integrations

This section is the current edge of the agent integration: what is wired to an agent today, and what is not. The
parity list in §2 covers operations inside the model; this covers the client, transport, settings and session work
around them.

### Wired today

- One catalogue (`kimbim.agent.catalogue`, **263 exposed tools**) shared by the in-app Assistant, the CLI and MCP.
- The **Assistant is the primary consumer**: *View › Panels › Assistant* gets the whole catalogue with no setup.
- Two execution modes: **live** (the app hosts the session; each write is an undo step) and **offline** (a background
  worker keeps the project open), plus the `kimbim group verb` CLI for scripts and batch work.
- Optional MCP setup for **Claude Desktop**, **Claude Code** and **opencode** (`kimbim setup ...`), including the
  marked `CLAUDE.md`/`AGENTS.md` section. MCP is a transport, not a requirement for adding or using tools.
- One MCP resource, `kimbim://project/info` (only when MCP is used), and the task/review protocol (design options,
  proposal bar, owner-only accept/reject/combine).

### Optional MCP clients and transport

The Assistant needs none of this. These are the external-agent paths and what is still missing around them.

| Item | Today | Pending |
|---|---|---|
| MCP clients | `kimbim setup` writes Claude Desktop, Claude Code and opencode | Verified configs for other MCP clients (Cursor, VS Code, Windsurf, Zed, Continue…); they can start `kimbim mcp` by hand, but setup does not write their files |
| Transport | stdio only (`kimbim mcp`) | HTTP/SSE or streamable HTTP for a remote agent, and authentication for it (local stdio needs none) |
| Config writer | Merges JSON, keeps other servers and settings; refuses a commented `opencode.jsonc` and prints a paste-ready snippet | In-place JSONC editing |
| MCP surface | 561 tools and the `kimbim://project/info` resource | More resources or prompts (current selection, current view, task state) to save round trips |

### Tool surface still to integrate

After D129, D130, D239, D240 and D250 only the operations **gated by design** have no tool: types write,
renovation filters, some visibility/override switches and office-library saves stay with the owner.

D250 closed the rest: **trace reference** (`view.trace` below/above/off), **fit to walls** (`objects.place` with
`fit_to_walls`, the app's `fitObjectToWall` in Python as `library.fit_to_wall`), **the section box** (`view.section_box`
around elements or a box, and `views.save` with `section_box`), **view modes outside a saved view** (`view.style`:
lines only, white model, sketch, x-ray, shadows, perspective; `view.camera`) and **pictures in 3D**
(`objects.place_picture`). D249 added the walkthrough tools (`walkthrough.*`)
D411 the construction schedule (`sequence.*`), D412 the cost estimate (`cost.*`) D413 the project rules (`rules.*`), D414 the
IFC round trip (`exchange.*`) and D415 the building generator (`generator.*`: the agent fills in the brief, NicBim
calculates the plans).

The view tools (`views.apply`, `view.*`, `views.save` with `capture`) need the app running (live mode): they
answer `needs_app` offline. They change only what the window shows, after the call (after the reload when the
call switched option), and never the model; a dry run sends nothing. `views.apply` is a write tool that starts
no task: like the app's Views menu it makes the view's purpose and layer states the project's current ones.

### Sessions and remote

- Built (D111): the local session store, transcript, session picker, branch/worktree per session, and the
  open/parked/ready/merged/rejected/archived lifecycle.
- Pending: remote session sync, encryption at rest on a server, and resuming a session on another machine (§4,
  *Remote (future, opt-in)*).
- Pending: worktree isolation for `.nic`/IFC projects. Those sessions still share the app's one working document and
  fall back to the open/lock path, so two such sessions cannot write at once.

### In-app settings and operational limits

- The Assistant speaks **Anthropic** and **OpenAI-compatible** APIs (Chat Completions or Responses); the key lives
  in the OS credential store. Other provider protocols are not integrated.
- There is no dialog for `agent_changes` or `agent_scripts` yet; they are set from the Python console and saved with
  the project. Scripts are off by default.
- Known limits that a client integration has to live with: the CLI/MCP client waits **120 s** per call (large-model
  `task_finish` and `changes` snapshots can exceed it); **one open task per client**; option mode needs saved
  versions; resizing imported Revit doors/windows is refused; the first 3D snapshot in a session starts the
  renderer and takes longer.
