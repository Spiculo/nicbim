<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# 17 — Agent tools: the in-app Assistant, the `kimbim` command line and MCP server

An AI agent (Claude, opencode, or any program that speaks MCP) can read, picture and change a NicBim project for
you. You ask *"make every window on the first floor 50 cm wider"*, the agent does it in seconds, and you review the
result in NicBim before anything reaches your model (decision D102,
[spec](superpowers/specs/2026-10-25-agent-tools-design.md)).

The same set of tools is available three ways. The **Assistant panel** inside the app is the main one; the other two
are optional transports for the same catalogue.

- **The Assistant panel** inside the app (View › Panels › Assistant), using your own model provider and API key. It
  loads the whole catalogue, so a new tool needs no setup to appear there.
- **`kimbim`**, a command line, for agents that run shell commands and for you. `kimbim elements find --elements
  '{"kind": "window"}'` is the same call as the MCP tool `elements_find`.
- **`kimbim mcp`**, an optional MCP server. Claude Desktop, Claude Code and opencode connect to it and see the
  tools; not required to add tooling or to use the Assistant.

Agents work **live**, while the project is open in NicBim, or **offline**, with the app closed. In live mode the
app hosts a local session: each write is one undo step, the views redraw, and a review bar lists finished agent
proposals. In offline mode a background worker keeps the project open between commands.

## What an agent can do

- **Read** the project: levels, element counts, settings, any element's type, dimensions, properties, host and
  openings, the drawings, sheets and schedules, the saved versions and design options.
- **Look** at it: a picture of the model in 3D, a floor plan, a section or elevation, any drawing or a sheet, drawn
  by NicBim itself, so it looks like what you see in the app. The picture can colour what the agent changed.
- **Change** it: resize doors and windows, move, rotate, copy, mirror, array, offset, fillet, scale, stretch, split,
  trim, join, rename and delete elements, edit slab outlines, set properties, layers and renovation status, add walls,
  slabs, columns, beams, doors, windows and rooms, place and adjust library objects, add levels, drawings and sheets.
- **Produce** outputs: export drawings (SVG, DXF), sheets (PDF, SVG, DXF), schedules (CSV) and versions (IFC), and
  run the model checks (schema, IDS, clash, model).

Agents never click in the app and never see your screen. Everything goes through these tools.

## Connecting an agent

`kimbim setup` writes the agent's configuration for you. It merges its entry into the existing file and keeps your
other servers and settings. In development, run it as `pixi run kimbim ...`.

| Agent | Command | What it writes |
|-------|---------|----------------|
| Claude Desktop | `kimbim setup claude-desktop` | `claude_desktop_config.json` (in `%APPDATA%\Claude` on Windows) |
| Claude Code | `kimbim setup claude-code --project house.nic` | `.mcp.json` and a short NicBim section in `CLAUDE.md`, in the project's folder |
| opencode | `kimbim setup opencode --project house.nic` | `opencode.json` and a short NicBim section in `AGENTS.md`, in the project's folder |

- With `--project`, the server always works on that project. Without it, the agent names the project in every call.
- `--print` shows the configuration instead of writing it. For Claude Code it prints the `claude mcp add` line.
- The section in `CLAUDE.md` or `AGENTS.md` tells the agent that the `kimbim` command line exists and how to use
  tasks. It sits between `<!-- kimbim:start -->` and `<!-- kimbim:end -->`, and running setup again replaces it
  instead of adding a second copy. Your own text in the file is kept.
- Restart the agent (or reload its MCP servers) after running setup.
- In the app, *Help › Connect an AI agent...* shows the same configuration with a Copy button.

The app starts its live server when a project finishes loading. While it runs, the status bar shows
*Agent: live* with a *Disconnect* button; disconnecting stops accepting commands for that window. The server is
not started for the windowless snapshot helper.

## Tasks and review

Every change an agent makes belongs to a **task**, such as *"Widen first-floor windows"*.

1. The agent starts the task (`task_start` with a title). NicBim creates a **design option** named
   `agent/widen-first-floor-windows` from your latest version. If your project has unsaved changes, NicBim first
   saves them as a version called *Before agent: Widen first-floor windows*, so the agent starts from what you see.
2. The agent makes its changes. They go into the option, never into your option.
3. The agent finishes the task (`task_finish` with a summary). The option gets one new version, authored by
   *"<agent> (agent)"*, with the title and the summary as its message. The task is now *ready for review*.

A write tool called without a task starts one on its own, so nothing skips review.

**Reviewing.** The app lists finished proposals in a bar above the status strip: *"Agent proposal: Widen first-floor
windows (4 changed)"* with **Review**, **Accept** and **Reject**.

| To | Do this |
|----|---------|
| See the proposal | **Review** opens the proposal window on the base option: **Changes** lists every added, modified and removed element and shows the selected element field by field (base vs agent, changed fields highlighted); **Conflicts** shows the common version, the base option and the agent option side by side, with a choice per conflict. *Show in 3D* selects the element in the view |
| Accept it | **Accept** combines the option into its base option, saves the combined version and deletes the agent option. If both sides changed the same property, the proposal window's **Conflicts** tab asks which value to keep before Accept is enabled |
| Reject it | **Reject** deletes the agent option and leaves your model unchanged |

The bar reads the project's ready task files even when the live agent session could not start (for example a
read-only window), so a waiting proposal is never invisible. Review/Accept/Reject try to start the session on
demand and say why if they cannot.

The same review works offline: open the project and the proposal appears. You can also use *Versions › Design
options*, *Combine options...* and *Delete option...* by hand. Agents cannot accept, combine or delete options, and
they cannot change the review rules below.

Compare reports only the elements whose content changed (since the fix of 2026-10-26, see
[03](03-versioning.md#diff-compare)). Widening four windows shows those four windows and their wall openings, not
every element that shares a placement with them.

## Settings only you can change

Two project settings decide how much freedom agents have. Agents can read them, but `project_set_settings` refuses
to change them.

| Setting | Values | Default |
|---------|--------|---------|
| `agent_changes` | `option`: changes go into a design option for review. `direct`: changes go straight into your model, and finishing the task saves them as a version *"<title> (agent)"*, so the version before it is your way back. `agent_decides`: the agent picks per task, option unless it asks for direct | `option` |
| `agent_scripts` | `true` lets agents run Python scripts in the project (`script_run`), like the [console](15-scripting.md) | `false` |

There is no dialog for them yet. Set them in the Python console, then save the project (Ctrl+S):

```python
import kimbim.settings
kimbim.settings.set_project_settings('{"agent_scripts": true}')
```

### Shortcuts and preferences

When an agent works on the open app, it can read and change your keyboard shortcuts and app preferences (D390).
Each change opens a dialog in NicBim with the old and the new values. Nothing changes until you accept it. There
is no setting that skips the dialog. API keys and tokens are never shown to agents.

## Snapshots

`snapshot_take` returns a picture (PNG) to the agent, and the file's path. Over MCP the picture is part of the
answer, so the agent sees it right away. Every field is optional:

| Field | What it does | Default |
|-------|--------------|---------|
| `view` | `3d`, `plan`, `section`, `elevation`, `drawing` or `sheet` | `3d` |
| `level`, `drawing`, `sheet` | Which plan, drawing or sheet | The lowest level, the first drawing or sheet |
| `elements`, `isolate`, `highlight` | Frame on some elements, show only them, or draw some in a highlight colour | The whole model |
| `changes` | `task` colours what the open task changed, like Compare. `{rev_a, rev_b}` compares two versions | None |
| `camera`, `style`, `purpose`, `cut` | 3D camera (a view cube preset or eye and target), style (`shaded`, `white`, `lines`, `textured`), pen set, horizontal cut height | `iso-se` framed on the target, `shaded`, the project's pen set, no cut |
| `size` | Picture size in pixels | 1024 × 768 |
| `format` | `png`, or `svg` for drawings and sheets | `png` |

3D pictures come from the app's own renderer, started without a window. Plans, sections, elevations and sheets
come from the same drawing generator as the *Drawings* tab. The first 3D picture of a session takes a few seconds
longer while the renderer starts. An SVG snapshot is returned as text, not as an image, because many MCP clients do
not display `image/svg+xml`.

`sequence_snapshot` gives a picture of the building on a date of the construction schedule, and `sequence_render` a
video of the whole schedule (it needs `ffmpeg`).

## Rules from a regulation

NicBim has no building code in it (D413). An agent can read one and propose its rules:

1. Give the agent the regulation: a PDF, text or HTML file (`rules_read` reads it, also in the Assistant), or a web page
   if the agent can open pages. For example: *"Read ~/normativa.pdf, chapter 3, and propose its rules for bedrooms."*
2. The agent proposes the rules (`rules_propose`). Each one has the article and its exact words.
3. The *Rules* tab of the Checks panel lists them under the name of the regulation as *To approve*. Double-click one to
   see the words and change the rule. A tick approves it; a tick on the regulation approves all of its rules. A rule that
   is not approved is never checked.

*File › Export...* saves approved rules as a file that other projects can load.

A scanned PDF has no text, so `rules_read` cannot read it.

The Montevideo rules for dwellings are ready as a file to load: [rules](rules/README.md).

## A returned IFC file

`exchange_review` compares an IFC file from Revit, Archicad or another program with the model and lists the changes, each
with an id. Give it the file that was sent too (`sent`): then it knows who made a change. `exchange_apply` merges the
changes with the given ids, or all that are safe to accept, as one undo step. See
[03](03-versioning.md#a-returned-ifc-file-in-the-app).

## A generated building

`generator_options` makes options for a house or a small apartment building from a brief: a room list, the plot and its
limits. NicBim calculates the plans; the agent only fills in the brief. `generator_limits` gives the plot of the site and the
limits of the project's rules. Show the options to the user, then call `generator_create` with the same brief and the id of
the chosen one. It is one undo step.

## The Assistant panel

*View › Panels › Assistant* docks a chat with the model. It uses the same tools and the same live session as an
external agent, so its changes are undo steps and its tasks appear in the review bar.

Set the provider in *Edit › Preferences › Assistant*: **Anthropic**, or **OpenAI-compatible** (a base URL and a
model name, which covers OpenRouter, DeepSeek, Ollama and similar). The API key is stored in the operating system's
credential store, never in `preferences.json` or the project. The panel sends the current selection and view, and
the current project state (option, recent versions, element counts, unsaved changes) plus a "since your previous
answer" delta, so the model knows the project changed between messages. Tool calls appear as compact lines and
snapshots inline.

The conversation is a **stored session** (D111, [18](18-agent-tools-and-sessions.md#4-sessions)): the picker at
the top lists the project's sessions with *New*, *Rename...*, *Fork*, *Archive* and *Delete...*. *Clear* starts a
new session; the old one stays in the list. The transcript lives in the app's data folder, not in the project. A
versioned folder project gets its own worktree per session, so the Assistant and the architect never write the same
working state; a `.nic`/IFC session uses the app's live document (one at a time). The agent's task and design
option stay in the project, and accepting or rejecting the proposal ends the session.

From the command line, `kimbim sessions list|new|show|rename|archive|delete|fork` manages them, and
`--session ID` (or `$KIMBIM_SESSION`) runs a tool command in one; `kimbim mcp --session ID` does the same over MCP.

## The tools

Tools are named `group_verb` over MCP and `kimbim group verb` on the command line (underscores become hyphens).
`kimbim <group> <verb> --help` lists a tool's parameters. Every write tool also takes `dry_run`: it reports what
would change and changes nothing. This table is the output of `kimbim help --markdown`.

<!-- tools:start -->
| Tool (MCP) | Command line | What it does | Changes the model |
|---|---|---|---|
| `project_get_info` | `kimbim project get-info` | The project information the title blocks show: number, name, client, address and the like. |  |
| `project_info` | `kimbim project info` | Describe the open project: name, schema, levels, element counts per kind, the current option and whether there are unsaved changes. |  |
| `project_open_partial` | `kimbim project open-partial` | Open an IFC with only selected levels, zones and disciplines. |  |
| `project_set_info` | `kimbim project set-info` | Set the project information the title blocks show (number, name, client, address); empty strings clear. | yes |
| `project_set_settings` | `kimbim project set-settings` | Change project settings (units, decimals, display options...) as one undo step. | yes |
| `project_settings` | `kimbim project settings` | Read the project settings (units, decimals, display options...), all or just the named keys. |  |
| `versions_create_option` | `kimbim versions create-option` | Create a design option from the current version and switch to it. | yes |
| `versions_diff` | `kimbim versions diff` | Compare two versions: the elements added, modified and removed from one to the other (WORKING is the open model with its unsaved changes); with detail, each modified element's attributes and properties. |  |
| `versions_element_history` | `kimbim versions element-history` | List the saved versions that changed an element, newest first. |  |
| `versions_export` | `kimbim versions export` | Write a version of the model as an IFC file (HEAD, the latest saved one, by default). |  |
| `versions_log` | `kimbim versions log` | List the saved versions of the current option, newest first: id, message, author, time, milestones. |  |
| `versions_milestone_create` | `kimbim versions milestone-create` | Tag the current version as a milestone. | yes |
| `versions_milestone_delete` | `kimbim versions milestone-delete` | Delete a milestone tag (the version stays). | yes |
| `versions_milestones` | `kimbim versions milestones` | List the milestones (named versions such as Concept or Schematic design). |  |
| `versions_options` | `kimbim versions options` | List the design options of the project and the current one. |  |
| `versions_save` | `kimbim versions save-version` | Save the open model as a new version in the current option (the pre-commit checks run first). | yes |
| `versions_switch_option` | `kimbim versions switch-option` | Switch the open model to another design option. |  |
| `task_abandon` | `kimbim task abandon` | Abandon the task: its changes are thrown away (its design option is deleted). |  |
| `task_finish` | `kimbim task finish` | Finish the task: save its changes as a version (on its option, ready for review, or in place in direct mode) and return what changed. |  |
| `task_start` | `kimbim task start` | Start a task: the changes that follow go in a design option agent/<title> for the architect to review (or straight into the model in direct mode). |  |
| `task_status` | `kimbim task status` | Show the open task (or the named one) with what it changed so far, and every task of the project. |  |
| `elements_align` | `kimbim elements align` | Align the selected elements on an axis at their min/max/center, to the selection or a reference. | yes |
| `elements_array` | `kimbim elements array` | Multiply elements: a linear row, a polar turn, or a rectangular grid of copies. | yes |
| `elements_copy` | `kimbim elements copy` | Copy elements, shifted by dx, dy, dz, optionally onto another level. | yes |
| `elements_copy_to_level` | `kimbim elements copy-to-level` | Copy elements to another level at the same plan position (walls bring their doors and windows). | yes |
| `elements_delete` | `kimbim elements delete` | Delete elements (and the doors/windows they host). | yes |
| `elements_fillet` | `kimbim elements fillet` | Round (fillet) or cut (chamfer) the corners of slabs, 2D polylines/fills, or two meeting walls. | yes |
| `elements_find` | `kimbim elements find` | Find elements and list them: GlobalId, label, kind and level, a page at a time. |  |
| `elements_get` | `kimbim elements get` | Describe elements in full: class, type, level, dimensions (metres), property sets, host and openings. |  |
| `elements_get_slab_outline` | `kimbim elements get-slab-outline` | A slab's outline points in world metres, for moving, adding or deleting corners. |  |
| `elements_get_slab_slope` | `kimbim elements get-slab-slope` | A slab's slope (rise over run). |  |
| `elements_group` | `kimbim elements group` | Group elements so moving or deleting one moves or deletes them all. | yes |
| `elements_join` | `kimbim elements join` | Join two walls (L or T) or merge two collinear walls or beams into the first. | yes |
| `elements_lock` | `kimbim elements lock` | Pin or unpin elements so they refuse moves, deletes and dimension edits. | yes |
| `elements_mirror` | `kimbim elements mirror` | Mirror elements across a line on the plan. | yes |
| `elements_move` | `kimbim elements move` | Move elements by dx, dy, dz. | yes |
| `elements_offset` | `kimbim elements offset` | Offset walls as a parallel copy and grow or shrink slabs in place (negative shrinks). | yes |
| `elements_remove_properties` | `kimbim elements remove-properties` | Remove properties from elements. | yes |
| `elements_rename` | `kimbim elements rename` | Give elements a name. | yes |
| `elements_resize` | `kimbim elements resize` | Scale elements about a point on the plan; thicknesses and heights stay. | yes |
| `elements_rotate` | `kimbim elements rotate` | Rotate elements around a point on the plan; joined walls follow. | yes |
| `elements_set_dimensions` | `kimbim elements set-dimensions` | Change dimensions of elements: width, height and sill of doors/windows, height or length of walls, columns and beams. | yes |
| `elements_set_layer` | `kimbim elements set-layer` | Move elements to a layer. | yes |
| `elements_set_properties` | `kimbim elements set-properties` | Set property values on elements, creating the property set when needed. | yes |
| `elements_set_slab_outline` | `kimbim elements set-slab-outline` | Give a slab a new outline (moving, adding or deleting corners); its thickness and level stay. | yes |
| `elements_set_slab_slope` | `kimbim elements set-slab-slope` | Tilt slabs: 0, 0 returns them to horizontal. | yes |
| `elements_set_status` | `kimbim elements set-status` | Set the renovation status of elements: existing, demolish, new, temporary or auxiliary. | yes |
| `elements_set_surface` | `kimbim elements set-surface` | Override the surface (3D colour and texture) of one side of the elements. | yes |
| `elements_set_wall_height` | `kimbim elements set-wall-height` | Set the height of one or more walls (one undo step). | yes |
| `elements_split` | `kimbim elements split` | Split a wall or beam at a point on its axis; doors and windows stay with the piece they are in. | yes |
| `elements_stretch` | `kimbim elements stretch` | Move one end of a wall to a point, stretching or shortening it; joins at that end are dropped. | yes |
| `elements_trim` | `kimbim elements trim` | Trim or extend a wall or beam to a boundary wall/beam or line, keeping the side the point is on. | yes |
| `elements_trim_corner` | `kimbim elements trim-corner` | Trim or extend two walls or beams to their corner, keeping the side each point is on. | yes |
| `elements_ungroup` | `kimbim elements ungroup` | Break the groups of the selected elements. | yes |
| `elements_unjoin` | `kimbim elements unjoin` | Break the joins between walls or beams (one element: all its joins), giving them plain ends. | yes |
| `create_beam` | `kimbim create beam` | Create a beam between two points on a level. | yes |
| `create_ceiling` | `kimbim create ceiling` | Create an IfcCovering CEILING over an outline at a height above a level. | yes |
| `create_ceiling_from_selection` | `kimbim create ceiling-from-selection` | Create a ceiling over a selected slab's outline or a closed loop of selected walls. | yes |
| `create_column` | `kimbim create column` | Create a column standing on a level. | yes |
| `create_curtain_panel` | `kimbim create curtain-panel` | Change one bay of a curtain wall: make it glass, glass that opens (vent), an opaque solid panel, or open. | yes |
| `create_curtain_panel_copy` | `kimbim create curtain-panel-copy` | Copy one bay's kind and thickness to other bays. | yes |
| `create_curtain_panel_move` | `kimbim create curtain-panel-move` | Swap two bays' kind and thickness. | yes |
| `create_curtain_wall` | `kimbim create curtain-wall` | Create an IfcCurtainWall on a level, with its glazed panel and mullion spacing. | yes |
| `create_curtain_wall_info` | `kimbim create curtain-wall-info` | Read a curtain wall's settings and its bays (index, span, kind, thickness). |  |
| `create_grid` | `kimbim create grid` | Create a rectangular grid system from a corner, with both directions' spacings and labels. | yes |
| `create_grid_axis` | `kimbim create grid-axis` | Add one grid line to a level's grid (letters for the near-vertical, numbers for the others). | yes |
| `create_opening` | `kimbim create opening` | Put a door or window in a wall. | yes |
| `create_railing` | `kimbim create railing` | Create a railing along a path on a level. | yes |
| `create_ramp` | `kimbim create ramp` | Create a ramp rising from start towards end, straight or L, at a slope in percent. | yes |
| `create_roof` | `kimbim create roof` | Create a roof from an eaves outline: flat, shed, gable or hip, with its pitch and thickness. | yes |
| `create_room` | `kimbim create room` | Create a room filling the walled-in space around a point. | yes |
| `create_slab` | `kimbim create slab` | Create a slab on a level from an outline or from a closed loop of walls (the outline follows their outer faces). | yes |
| `create_slab_edge` | `kimbim create slab-edge` | Add a raised edge around a slab, one IfcMember per side. | yes |
| `create_slab_opening` | `kimbim create slab-opening` | Cut a hole through a slab with the given outline. | yes |
| `create_stair` | `kimbim create stair` | Create a stair climbing from start towards end, with landings for L/U or along a walking line. | yes |
| `create_types` | `kimbim create types` | List the types you can create of a kind: GlobalId, name and size (wall thickness, default door/window sizes). |  |
| `create_update_curtain_wall` | `kimbim create update-curtain-wall` | Change a curtain wall's height, mullion spacing, panel thickness or bay widths and rebuild it. | yes |
| `create_wall` | `kimbim create wall` | Create a straight wall on a level. | yes |
| `create_wall_opening` | `kimbim create wall-opening` | Cut a rectangular hole through a wall without a door or window filling it. | yes |
| `objects_assign_version` | `kimbim objects assign-version` | Move placed library objects to a saved version. | yes |
| `objects_check_draft` | `kimbim objects check-draft` | Check a parametric object definition without saving it: every error with the field it is in. |  |
| `objects_library` | `kimbim objects library` | List the library objects (furniture, sanitary, kitchen...): id, name, category, IFC class, size (metres) and parameters with their kind, default and limits. |  |
| `objects_load_catalog` | `kimbim objects load-catalog` | Create library types from a CSV type catalog. | yes |
| `objects_on_curve` | `kimbim objects on-curve` | One occurrence every spacing metres from start to end, with both ends. | yes |
| `objects_on_face` | `kimbim objects on-face` | Repeat an object on a grid over a horizontal face. | yes |
| `objects_on_picked_face` | `kimbim objects on-picked-face` | Place an object on a picked horizontal face top or against a vertical face. | yes |
| `objects_on_points` | `kimbim objects on-points` | One occurrence of a library object at each point. | yes |
| `objects_on_roof` | `kimbim objects on-roof` | Place an object on the roof under a point, linked to the roof. | yes |
| `objects_on_slab` | `kimbim objects on-slab` | Place an object on the highest slab under a point, linked to the slab. | yes |
| `objects_on_surface` | `kimbim objects on-surface` | Repeat an object on a grid over an upward, possibly non-planar, surface. | yes |
| `objects_on_wall` | `kimbim objects on-wall` | Place an object with its back against the nearest wall face. | yes |
| `objects_place` | `kimbim objects place` | Place a library object on a level, optionally standing on the slab under it or fitted against a wall. | yes |
| `objects_place_picture` | `kimbim objects place-picture` | Place a picture standing in the 3D model (Archicad's Picture object): a thin panel showing a PNG or JPEG, e.g. | yes |
| `objects_save_catalog` | `kimbim objects save-catalog` | Write the object's current type sizes and defaults as a CSV type catalog. |  |
| `objects_save_draft` | `kimbim objects save-draft` | Save a parametric object definition into the project's library; place it with objects.place. | yes |
| `objects_set_parameters` | `kimbim objects set-parameters` | Change parameters of placed library objects. | yes |
| `objects_update_from_library` | `kimbim objects update-from-library` | Regenerate placed objects from the library's current definition (all of them when no elements are given). | yes |
| `objects_versions` | `kimbim objects versions` | List the saved versions of a library object (the project's and the office's) and its default values. |  |
| `drawings_annotation_crop` | `kimbim drawings annotation-crop` | Crop only a drawing's annotations (tags, dimensions, symbols) to a paper rectangle. | yes |
| `drawings_create` | `kimbim drawings create` | Create a drawing. | yes |
| `drawings_delete` | `kimbim drawings delete` | Delete a drawing and its marker; it is also taken off every sheet it was placed on. | yes |
| `drawings_dependent` | `kimbim drawings dependent` | A dependent cropped view that inherits its parent's view. | yes |
| `drawings_dependents` | `kimbim drawings dependents` | Every dependent view, or the dependents of one drawing. |  |
| `drawings_detail` | `kimbim drawings detail` | Set a drawing's detail level (coarse, medium, fine or empty). | yes |
| `drawings_export` | `kimbim drawings export` | Export a drawing as SVG, DXF or DWG (pdf: put it on a sheet and use sheets.export). |  |
| `drawings_hidden` | `kimbim drawings hidden` | The elements hidden in this drawing by its own list. |  |
| `drawings_hide` | `kimbim drawings hide` | Hide elements in this drawing only. | yes |
| `drawings_list` | `kimbim drawings list` | List the project's drawings: floor plans, sections and elevations with GlobalId, name, kind and level. |  |
| `drawings_rename` | `kimbim drawings rename` | Rename a drawing; its markers and the sheets it is placed on show the new name. | yes |
| `drawings_set_path` | `kimbim drawings set-path` | Replace a section or elevation marker's path: bend it with more points or curve a segment with a bulge. | yes |
| `drawings_set_scale` | `kimbim drawings set-scale` | Set a drawing's scale (1:N); coarser drawings use the project's model view options. | yes |
| `drawings_set_view` | `kimbim drawings set-view` | Change a drawing's view: its depth, a section's tilt and base height, or its crop rectangle. | yes |
| `drawings_show` | `kimbim drawings show` | Show elements hidden in this drawing. | yes |
| `drawings_show_all` | `kimbim drawings show-all` | Show every element hidden in this drawing. | yes |
| `sheets_create` | `kimbim sheets create` | Create an empty sheet; it gets the next number (A01, A02...). | yes |
| `sheets_delete` | `kimbim sheets delete` | Delete a sheet; the drawings placed on it are kept. | yes |
| `sheets_export` | `kimbim sheets export` | Export a sheet as PDF, SVG, DXF or DWG. |  |
| `sheets_get` | `kimbim sheets get` | Describe one sheet: its drawings, legends, symbols, title block fields and placed tables. |  |
| `sheets_list` | `kimbim sheets list` | List the sheets: number, title, paper size and the drawings placed on each. |  |
| `sheets_papers` | `kimbim sheets papers` | List the paper sizes a sheet can use, with their width and height in mm. |  |
| `sheets_place_drawing` | `kimbim sheets place-drawing` | Put a drawing on a sheet at a scale (1:100 by default). | yes |
| `sheets_place_legend` | `kimbim sheets place-legend` | Place the legend of the sheet's purpose (renovation statuses, fills) at a free spot. | yes |
| `sheets_place_picture` | `kimbim sheets place-picture` | Place a picture (PNG or JPEG) on a sheet, such as a logo, a render or a site photo. | yes |
| `sheets_place_schedule` | `kimbim sheets place-schedule` | Place a schedule table on a sheet; it prints with the sheet and updates with the model. | yes |
| `sheets_place_symbol` | `kimbim sheets place-symbol` | Place a north arrow, scale bar, revision cloud or a text on a sheet. | yes |
| `sheets_place_table` | `kimbim sheets place-table` | Place a fixed table on a sheet. | yes |
| `sheets_quantities` | `kimbim sheets quantities` | Make or update the bill-of-quantities sheets: counts, lengths, surfaces and volumes by type, materials, rooms. | yes |
| `sheets_remove_drawing` | `kimbim sheets remove-drawing` | Take a drawing off a sheet; the drawing itself is kept. | yes |
| `sheets_remove_item` | `kimbim sheets remove-item` | Take a legend, symbol or schedule table off a sheet. | yes |
| `sheets_set_drawing` | `kimbim sheets set-drawing` | Move a drawing already on a sheet, change its scale there, or retitle it. | yes |
| `sheets_set_purpose` | `kimbim sheets set-purpose` | Set the purpose (pen set, styles, renovation filter) a sheet prints with. | yes |
| `sheets_set_symbol` | `kimbim sheets set-symbol` | Move a sheet symbol or picture, or change its text, size or the drawing a scale bar follows. | yes |
| `sheets_set_title_block` | `kimbim sheets set-title-block` | Edit a sheet's title block fields or move the title block. | yes |
| `sheets_update` | `kimbim sheets update` | Change a sheet's title, number, paper size or background colour. | yes |
| `schedules_delete` | `kimbim schedules delete` | Delete a custom schedule, or reset a built-in one to its default definition. | yes |
| `schedules_embedded` | `kimbim schedules embedded` | The child schedule's rows related to the selected parent elements. |  |
| `schedules_export` | `kimbim schedules export` | Export a schedule as a CSV file. |  |
| `schedules_fields` | `kimbim schedules fields` | List the fields a schedule of these IFC classes can show: attributes, info, quantities and properties. |  |
| `schedules_get` | `kimbim schedules get` | Compute a schedule: its columns, rows (with the GlobalIds each row stands for), totals and count. |  |
| `schedules_list` | `kimbim schedules list` | List the schedules (door, window, wall... tables) with the classes and fields of each. |  |
| `schedules_save` | `kimbim schedules save` | Create or change a schedule definition (stored in the project settings). | yes |
| `sequence_add` | `kimbim sequence add` | Add a task to the construction schedule. | yes |
| `sequence_assign` | `kimbim sequence assign` | Give elements to a task. | yes |
| `sequence_calendar` | `kimbim sequence calendar` | Set the weekdays people work and the holidays. | yes |
| `sequence_delete` | `kimbim sequence delete` | Delete tasks and the tasks inside them. | yes |
| `sequence_generate` | `kimbim sequence generate` | Make a schedule from the model: a task for each trade on each level, linked in building order, with its elements. | yes |
| `sequence_import` | `kimbim sequence import` | Import a schedule from Microsoft Project (XML) or Primavera P6 (XER). | yes |
| `sequence_list` | `kimbim sequence list` | List the construction schedule: every task with its number, dates, working days, links, slack, whether it is on the critical path and its elements, and the work calendar. |  |
| `sequence_render` | `kimbim sequence render` | Render the construction schedule into a video, from its first day to the finished building. |  |
| `sequence_snapshot` | `kimbim sequence snapshot` | A 3D picture of the building as it stands on a date: what is not built yet is hidden, and what is being built, demolished, up for a while or worked on has a colour. |  |
| `sequence_unassign` | `kimbim sequence unassign` | Take elements out of a task, or out of every task. | yes |
| `sequence_unscheduled` | `kimbim sequence unscheduled` | The new elements that no task builds. |  |
| `sequence_update` | `kimbim sequence update` | Change a task of the construction schedule; the tasks that wait for it follow. | yes |
| `cost_estimate` | `kimbim cost estimate` | The bill of quantities: a row for each type with its quantity, price for one unit (labour, material, equipment, other) and cost, and the totals. |  |
| `cost_export` | `kimbim cost export` | Write a copy of the model with the bill in it as an IfcCostSchedule: an item for each type with its quantity, price and elements. |  |
| `cost_over_time` | `kimbim cost over-time` | The cost of the works in each period of the construction schedule, and the sum up to it. |  |
| `cost_set_prices` | `kimbim cost set-prices` | Set the prices of types and the project's currency. | yes |
| `checks_ids_report` | `kimbim checks ids-report` | Write the report of the last IDS check as a file. |  |
| `checks_run` | `kimbim checks run` | Run model checks: schema (IFC validation), ids (information requirements), clash (collisions), model (duplicates, rooms, zero-length walls...) and rules (the project's own limits, see rules.list). |  |
| `rules_delete` | `kimbim rules delete` | Delete rules of the project. | yes |
| `rules_export` | `kimbim rules export` | Write the project's rules as a JSON file, for another project. |  |
| `rules_fields` | `kimbim rules fields` | What a rule can ask of each subject (rooms, doors, stairs, building...): its fields, with their kind (length in m, area in m2, percent, count or text). |  |
| `rules_import` | `kimbim rules import` | Add the rules of a file made with rules.export. | yes |
| `rules_list` | `kimbim rules list` | The project's rules by name. |  |
| `rules_propose` | `kimbim rules propose` | Propose the rules of a regulation you read (rules.read, or a page the user pointed to). | yes |
| `rules_read` | `kimbim rules read` | Read the text of a regulation the user points to, some pages at a time, to propose its rules (rules.propose). |  |
| `rules_set` | `kimbim rules set` | Add or replace a rule: every element of the subject (that meets `when`) must have field op value, or `count` of them. | yes |
| `exchange_apply` | `kimbim exchange apply` | Merge changes of a returned IFC file into the model, as one undo step. | yes |
| `exchange_review` | `kimbim exchange review` | Compare an IFC file that comes back from another program with the model: moved, other shape, properties, new and missing elements. |  |
| `generator_create` | `kimbim generator create` | Build an option as normal, editable elements in one undo step: walls, slabs, stairs, rooms, doors, windows, a roof. | yes |
| `generator_limits` | `kimbim generator limits` | What a building generated here must follow: the plot of the site and the limits of the project's rules, with the defaults of a brief and the wall and slab types. |  |
| `generator_options` | `kimbim generator options` | Make options for a house or a small apartment building from a room list and the plot: size, room areas, coverage, height, cost and rule issues of each. |  |
| `levels_add` | `kimbim levels add` | Add a level at an elevation. | yes |
| `levels_delete` | `kimbim levels delete` | Delete a level. | yes |
| `levels_edit` | `kimbim levels edit` | Rename a level or move it to a new elevation. | yes |
| `levels_list` | `kimbim levels list` | List the levels from the lowest: GlobalId, name, elevation, height to the next level and element count. |  |
| `fonts_add` | `kimbim fonts add` | Keep a font file with the project, so every version, .nic file and PDF export carries it. | yes |
| `fonts_annotation` | `kimbim fonts annotation` | Set the font of one text, mark, leader or dimension annotation. | yes |
| `fonts_list` | `kimbim fonts list` | The project's font roles (body, heading and its own), the family each one prints with, and the font files kept with the project with their family and style. |  |
| `fonts_remove` | `kimbim fonts remove` | Stop keeping a font file with the project (older versions keep it). | yes |
| `fonts_set` | `kimbim fonts set` | Choose the families the project prints with: body (notes, dimensions, tags, tables, title block), heading (drawing titles, the project name, sheet titles, legend and table titles) and any own role. | yes |
| `selection_get` | `kimbim selection get` | Read the app's current selection. |  |
| `selection_set` | `kimbim selection set` | Select elements in the app's window. |  |
| `script_run` | `kimbim script run` | Run a Python script in the project's console (the model is `ifc`, NicBim commands are in `bridge`). | yes |
| `snapshot_take` | `kimbim snapshot take` | Take a picture of the model to check your work: a 3D view (optionally framed on elements, with what your task changed coloured as the app's Compare shows it), a floor plan, a section or elevation, any drawing, or a sheet. |  |
| `annotation_add` | `kimbim annotation add` | Add an annotation: text at a point, a dimension chain, a mark or a leader with text. | yes |
| `annotation_auto_dimension` | `kimbim annotation auto-dimension` | Add a dimension chain along a row of aligned elements. | yes |
| `annotation_grid_dimension` | `kimbim annotation grid-dimension` | Add one dimension chain between a level's grid axes. | yes |
| `annotation_overall_dimension` | `kimbim annotation overall-dimension` | Add one overall dimension across the selection's combined plan bounds. | yes |
| `annotation_symbol` | `kimbim annotation symbol` | Place a tag, north arrow, scale bar, revision cloud, angle/radius/diameter, level or spot symbol. | yes |
| `annotation_tag` | `kimbim annotation tag` | Tag an element with its Mark/size (or a chosen style and template). | yes |
| `annotation_tag_all` | `kimbim annotation tag-all` | Tag every untagged door, window and wall on a level (or the given elements). | yes |
| `app_preferences` | `kimbim app preferences` | List the user's preferences: the key, the value, the default, and the choices or range. |  |
| `app_set_preferences` | `kimbim app set-preferences` | Change the user's preferences, only when the user asks for it. |  |
| `app_set_shortcuts` | `kimbim app set-shortcuts` | Change keyboard shortcuts, only when the user asks for it. |  |
| `app_shortcuts` | `kimbim app shortcuts` | List the app's commands with their keyboard shortcuts: the command id, its name, its group, the keys now and the built-in keys. |  |
| `areas_boundaries` | `kimbim areas boundaries` | Every area boundary on a level with its scheme, name and area. |  |
| `areas_colors` | `kimbim areas colors` | The area colour scheme: value field, colours and every boundary's value and colour. |  |
| `areas_create` | `kimbim areas create` | Create an area with its tag (its name, or its scheme, and its area). | yes |
| `areas_create_boundary` | `kimbim areas create-boundary` | Create a closed area boundary on a level. | yes |
| `areas_delete_boundary` | `kimbim areas delete-boundary` | Remove an area boundary. | yes |
| `areas_mark_boundary` | `kimbim areas mark-boundary` | Mark an existing closed polyline or fill as an area boundary. | yes |
| `areas_plan` | `kimbim areas plan` | Gross and rentable areas of a level (m2), with each room's area. |  |
| `areas_set_colors` | `kimbim areas set-colors` | Change the area colour scheme. | yes |
| `areas_tag` | `kimbim areas tag` | Tag the area boundary that contains a point; the tag follows the boundary. | yes |
| `assembly_bom` | `kimbim assembly bom` | A bill of materials for an assembly: one row per type with count and quantity. |  |
| `assembly_create` | `kimbim assembly create` | Group selected elements of one level into an IFC assembly. | yes |
| `assembly_delete` | `kimbim assembly delete` | Remove an assembly; its members stay unless keep_members is false. | yes |
| `assembly_list` | `kimbim assembly list` | Every assembly with its members, count and total volume. |  |
| `assembly_mark_parts` | `kimbim assembly mark-parts` | Mark every part of an assembly's members in order (P1, P2...). | yes |
| `assembly_sheet` | `kimbim assembly sheet` | A sheet with the assembly's plan, section and 3D views. | yes |
| `assembly_views_create` | `kimbim assembly views-create` | Create a plan detail, a section and a 3D view for an assembly. | yes |
| `assembly_views_list` | `kimbim assembly views-list` | The views created for an assembly. |  |
| `attributes_catalogue` | `kimbim attributes catalogue` | List the project's attribute groups with their counts, and its layers, materials, surfaces and composites, so an attribute file can be exported or imported with the right groups selected. |  |
| `attributes_export` | `kimbim attributes export` | Write the project's pens, line types, fill patterns, element styles, visibility and override sets, layer combinations, purposes, renovation styles, layers, materials, surfaces and composites to one self-contained JSON file, to carry the office's standards to another project. |  |
| `attributes_import` | `kimbim attributes import` | Import an attribute file into the open project: settings tables merge by name, IFC layers, materials, surfaces and composites are created where missing (or updated with replace). | yes |
| `classifications_add_reference` | `kimbim classifications add-reference` | Add a code (reference) under a classification system. | yes |
| `classifications_assign` | `kimbim classifications assign` | Assign classification references to elements (one undo step). | yes |
| `classifications_create_system` | `kimbim classifications create-system` | Create a classification system (or use a shipped one by name). | yes |
| `classifications_list` | `kimbim classifications list` | List the classification systems and their references. |  |
| `classifications_of_element` | `kimbim classifications of-element` | List the classifications assigned to the given elements. |  |
| `classifications_unassign` | `kimbim classifications unassign` | Remove classification references from elements. | yes |
| `curtain_corner` | `kimbim curtain corner` | A square corner post where two curtain walls share an end. | yes |
| `curtain_corners` | `kimbim curtain corners` | Every curtain corner, or the corners that touch one wall. |  |
| `curtain_delete_corner` | `kimbim curtain delete-corner` | Remove a curtain corner. | yes |
| `curtain_delete_mitre` | `kimbim curtain delete-mitre` | Remove a curtain mitre. | yes |
| `curtain_mitre` | `kimbim curtain mitre` | A diagonal mitre plate where two curtain walls share a corner. | yes |
| `curtain_mitres` | `kimbim curtain mitres` | Every curtain mitre, or the mitres that touch one wall. |  |
| `curtain_mullion_family` | `kimbim curtain mullion-family` | Change every mullion of a curtain wall to rectangle, circle, L, T or I. | yes |
| `curtain_mullion_family_info` | `kimbim curtain mullion-family-info` | The mullion family and profile wall thickness of a curtain wall. |  |
| `curtain_pattern` | `kimbim curtain pattern` | Apply a repeating panel pattern to a curtain wall. | yes |
| `curtain_patterns` | `kimbim curtain patterns` | The available panel patterns and their options. |  |
| `deliver_package` | `kimbim deliver package` | Write the delivery package: the drawing set as one PDF and per sheet, DXF sheets, the IFC model (georeferenced when the project is on the map), schedules as CSV and a transmittal listing the contents, the version it describes and open issues; optionally zipped. |  |
| `draft_add` | `kimbim draft add` | Draw a line, polyline, arc, circle, rectangle, fill or spline on a level. | yes |
| `draft_apply_fill` | `kimbim draft apply-fill` | Put a building material on the walls behind a fill of an elevation, so the 3D model and the quantities have it. | yes |
| `draft_convert` | `kimbim draft convert` | Convert selected 2D lines to walls, or selected closed loops to a slab or a flat roof. | yes |
| `draft_edit_on_drawing` | `kimbim draft edit-on-drawing` | Move the points of a 2D element on a section or an elevation, trim or extend it, or make a parallel copy. | yes |
| `draft_fill_from_shape` | `kimbim draft fill-from-shape` | Fill a closed shape (a polyline, circle or fill) with a pattern, on the same level. | yes |
| `draft_fill_on_drawing` | `kimbim draft fill-on-drawing` | Fill the space around a point that the lines of a section or an elevation enclose, e.g. | yes |
| `draft_list_on_drawing` | `kimbim draft list-on-drawing` | The 2D elements drawn on a section, elevation or 3D document, with their points in metres on the drawing. |  |
| `draft_on_drawing` | `kimbim draft on-drawing` | Draw 2D linework, fills, text or dimensions on a section, elevation or 3D document, e.g. | yes |
| `draft_patterns` | `kimbim draft patterns` | List the fill patterns available to draft fills. |  |
| `draft_tag_on_drawing` | `kimbim draft tag-on-drawing` | Tag an element on a section or an elevation. | yes |
| `drainage_apply_sizes` | `kimbim drainage apply-sizes` | Write the drainage system's pipe sizes (one undo step). | yes |
| `drainage_size` | `kimbim drainage size` | Sanitary or storm flows, pipe and stack sizes and slope checks for a drainage system. |  |
| `electrical_apply_schedule` | `kimbim electrical apply-schedule` | Write the board's chosen breakers, cables and balanced phases to its circuits (one undo step). | yes |
| `electrical_circuits` | `kimbim electrical circuits` | List the distribution boards and circuits. |  |
| `electrical_create_circuit` | `kimbim electrical create-circuit` | Create a circuit from a board to devices. | yes |
| `electrical_panel_schedule` | `kimbim electrical panel-schedule` | A board's circuits with breakers, cables, voltage drop, phase loads and the main breaker. |  |
| `engineering_set_settings` | `kimbim engineering set-settings` | Change some of a discipline's engineering settings (codes, limits, tables). | yes |
| `engineering_settings` | `kimbim engineering settings` | Read a discipline's engineering settings and their defaults. |  |
| `export_cobie` | `kimbim export cobie` | Export the model as a COBie workbook (facility, floors, spaces, types, components, attributes). |  |
| `export_gbxml` | `kimbim export gbxml` | Export the model's rooms as gbXML (spaces, floors, roofs, walls) for energy analysis. |  |
| `export_ifc` | `kimbim export ifc` | Export the model as an IFC file. |  |
| `export_options` | `kimbim export options` | List what an IFC export can include: scopes, product classes with counts, levels and defaults. |  |
| `export_saf` | `kimbim export saf` | Export the columns, beams and members as SAF JSON for structural analysis. |  |
| `export_validate_cobie` | `kimbim export validate-cobie` | Check a COBie workbook's required sheets, columns and keys. |  |
| `face_curtain` | `kimbim face curtain` | A curtain wall along the base of a picked vertical face. | yes |
| `face_slab` | `kimbim face slab` | A slab or flat roof from a picked horizontal face. | yes |
| `face_wall` | `kimbim face wall` | A wall along the base of a picked vertical face. | yes |
| `fire_connect` | `kimbim fire connect` | Connect sprinkler heads with pipe rows, a fire system and a zone. | yes |
| `fire_demand` | `kimbim fire demand` | Heads, design area, flow and pressure for the sprinkler system. |  |
| `fire_sprinkler` | `kimbim fire sprinkler` | A sprinkler head on a level. | yes |
| `foundation_delete` | `kimbim foundation delete` | Remove a footing. | yes |
| `foundation_list` | `kimbim foundation list` | Every footing, or the footings on one level. |  |
| `foundation_pad` | `kimbim foundation pad` | A rectangular pad footing centred on a point. | yes |
| `foundation_raft` | `kimbim foundation raft` | A raft footing from a closed polygon. | yes |
| `foundation_reinforce` | `kimbim foundation reinforce` | A bottom, top or both-face bar mesh over a footing. | yes |
| `foundation_schedule` | `kimbim foundation schedule` | Footings grouped by kind, size and material with count, area and volume. |  |
| `foundation_strip` | `kimbim foundation strip` | A strip footing along a line. | yes |
| `graphics_purpose` | `kimbim graphics purpose` | Switch the view to a graphic purpose (renovation filter, visibility and overrides). |  |
| `graphics_set` | `kimbim graphics set` | Change a graphic setting (pen, visibility, override) in the project's graphics state. |  |
| `graphics_state` | `kimbim graphics state` | The current pen, purpose and graphics state of the model. |  |
| `graphics_tables` | `kimbim graphics tables` | The project's pens, line types, fills, element styles, overrides, purposes and filters. |  |
| `hvac_apply_sizes` | `kimbim hvac apply-sizes` | Write the air system's duct sizes and design flows (one undo step). | yes |
| `hvac_natural_ventilation` | `kimbim hvac natural-ventilation` | Estimate each room's natural ventilation through its windows, doors and curtain wall vents, and through other rooms, against the fresh air it needs. |  |
| `hvac_size` | `kimbim hvac size` | Room airflows, duct sizes (equal friction, velocity limits), pressure drop and fan duty for an air system. |  |
| `import_formats` | `kimbim import formats` | List the mesh file formats the importer reads (OBJ, STL, PLY, COLLADA, glTF/GLB and FBX). |  |
| `import_gbxml` | `kimbim import gbxml` | Create rooms from a gbXML file's spaces. | yes |
| `import_mesh` | `kimbim import mesh` | Import a mesh (OBJ, STL, PLY, COLLADA, glTF/GLB or FBX) as a proxy on a level, scaled, rotated about Z and moved. | yes |
| `import_pointcloud` | `kimbim import pointcloud` | Import a point cloud as a visible proxy on a level, decimated to a marker per point. | yes |
| `import_pointcloud_formats` | `kimbim import pointcloud-formats` | List the point-cloud file formats the importer reads (XYZ, PTS, CSV/TXT, LAS, LAZ and E57). |  |
| `import_saf` | `kimbim import saf` | Create columns and beams from a SAF file. | yes |
| `issues_comment` | `kimbim issues comment` | Add a comment to an issue. | yes |
| `issues_create` | `kimbim issues create` | Create a BCF issue with a viewpoint (camera, selected elements) and optional comments. | yes |
| `issues_export_bcf` | `kimbim issues export-bcf` | Export the project's issues as a BCF 2.1 .bcfzip for another BIM tool. |  |
| `issues_import_bcf` | `kimbim issues import-bcf` | Merge a .bcfzip into the project's issues by topic GUID; components are matched by IFC GlobalId. | yes |
| `issues_list` | `kimbim issues list` | List the project's BCF issues: id, title, type, status, priority, assignee, comments and viewpoint. |  |
| `issues_update` | `kimbim issues update` | Change an issue's title, description, type, status, priority, assignee, viewpoint or comments. | yes |
| `keynotes_delete` | `kimbim keynotes delete` | Remove a keynote from the table; the keynotes already placed keep the text they show. | yes |
| `keynotes_list` | `kimbim keynotes list` | List the project's keynotes: code, text and category, sorted by code. |  |
| `keynotes_place` | `kimbim keynotes place` | Place a keynote on a plan: its text at [x, y], optionally with a leader to another point. | yes |
| `keynotes_refresh` | `kimbim keynotes refresh` | Rewrite every placed keynote's text from the table (one undo step); returns how many changed. | yes |
| `keynotes_save` | `kimbim keynotes save` | Add or change a keynote in the table; run keynotes.refresh to rewrite the keynotes already placed. | yes |
| `keys_apply` | `kimbim keys apply` | Apply a key's property values to selected elements. | yes |
| `keys_clear` | `kimbim keys clear` | Remove the key label from selected elements (their values stay). | yes |
| `keys_delete` | `kimbim keys delete` | Remove a key schedule; values already applied stay. | yes |
| `keys_list` | `kimbim keys list` | Every key schedule with its keys and property values. |  |
| `keys_save` | `kimbim keys save` | Save a key schedule: named keys that assign shared property values. | yes |
| `layers_assign` | `kimbim layers assign` | Put elements on a layer (one undo step). | yes |
| `layers_create` | `kimbim layers create` | Create a layer. | yes |
| `layers_delete` | `kimbim layers delete` | Delete an empty layer; refuse when it still has elements. | yes |
| `layers_list` | `kimbim layers list` | List the project's layers, their visibility and lock state. |  |
| `layers_rename` | `kimbim layers rename` | Rename a layer (the elements on it follow). | yes |
| `legend_create` | `kimbim legend create` | A free-form legend view (a worksheet) that can be placed on sheets. | yes |
| `legend_list` | `kimbim legend list` | Every legend view with its worksheet and drawing. |  |
| `legend_place` | `kimbim legend place` | Place a legend view's drawing on a sheet. | yes |
| `library_check_package` | `kimbim library check-package` | Validate a manufacturer package and return its QA report. |  |
| `library_content_packs` | `kimbim library content-packs` | The project's registered content packs with their licence and object ids. |  |
| `library_import_package` | `kimbim library import-package` | Import a valid manufacturer package into a library folder. | yes |
| `library_install_pack` | `kimbim library install-pack` | Import a package and register it with its licence. | yes |
| `library_qa` | `kimbim library qa` | Check every library object and report errors, warnings, categories and content hashes. |  |
| `library_remove_pack` | `kimbim library remove-pack` | Remove a content pack from the project registry. | yes |
| `links_add` | `kimbim links add` | Link an IFC file as a read-only reference on a level (default the first), with a placement. | yes |
| `links_explode` | `kimbim links explode` | Turn a linked model into editable copies: every source product becomes a normal element tagged with its source identity; the read-only proxy is removed. | yes |
| `links_list` | `kimbim links list` | List the linked models: GlobalId, name, path, source element count, triangles, transform and update time. |  |
| `links_monitor_status` | `kimbim links monitor-status` | Report changed, removed and newly added source elements for every monitored (exploded) linked model. |  |
| `links_monitor_sync` | `kimbim links monitor-sync` | Apply changed source attributes/properties to unmodified host copies; report or resolve conflicts. | yes |
| `links_push_monitored` | `kimbim links push-monitored` | Write host edits of monitored copies back to their linked source IFC files. | yes |
| `links_refresh` | `kimbim links refresh` | Rebuild every linked model whose source file changed; unchanged links are left alone. | yes |
| `links_remove` | `kimbim links remove` | Remove a linked model from the project (the linked file itself is left alone). | yes |
| `links_set_transform` | `kimbim links set-transform` | Move, rotate or scale a linked model and rebuild it. | yes |
| `links_stale` | `kimbim links stale` | List linked models whose source file changed, is missing or is unreadable since the last update. |  |
| `links_update` | `kimbim links update` | Re-read a linked model's file and rebuild its geometry (same GlobalId). | yes |
| `live_checkpoint` | `kimbim live checkpoint` | Commit the current live records on a session branch and announce the checkpoint to peers. |  |
| `live_join` | `kimbim live join` | Join an existing live session at the same base version. |  |
| `live_pull` | `kimbim live pull` | Manual mode: apply the held remote edits after your own edits are pushed. |  |
| `live_push` | `kimbim live push` | Manual mode: send the held local edits and release their object locks. |  |
| `live_start` | `kimbim live start` | Create a live session from the current version and join it. |  |
| `live_status` | `kimbim live status` | The active live session: mode, peers, pending edits, locks, sequence, checkpoint and conflicts. |  |
| `live_stop` | `kimbim live stop` | Stop the active live session. |  |
| `matchline_create` | `kimbim matchline create` | A matchline with its label at the midpoint. | yes |
| `matchline_delete` | `kimbim matchline delete` | Remove a matchline and its label. | yes |
| `matchline_list` | `kimbim matchline list` | Every matchline on a level. |  |
| `materials_add_standard` | `kimbim materials add-standard` | Add the standard building materials to the project. | yes |
| `materials_assign` | `kimbim materials assign` | Give elements a building material, or a composite (walls and slabs take its thickness). | yes |
| `materials_list` | `kimbim materials list` | List the building materials and composites in the project. |  |
| `materials_purge` | `kimbim materials purge` | Remove unused materials. | yes |
| `measure_points` | `kimbim measure points` | Measure through points like the Measure tool: each segment, the total length, the 3D distance between the first and last point and, for a closed outline, its plan area and perimeter (metres). |  |
| `mep_assign` | `kimbim mep assign` | Put elements in a system; their ports of its domain take its kind. | yes |
| `mep_browser` | `kimbim mep browser` | A system's elements with design values and connections. |  |
| `mep_catalogue` | `kimbim mep catalogue` | List the terminal and equipment kinds (with ports and design values) and the system kinds. |  |
| `mep_connect` | `kimbim mep connect` | Connect every pair of free ports that touch (one system, or the whole model). | yes |
| `mep_create_system` | `kimbim mep create-system` | Create a distribution system of a kind (supply_air, cold_water, sanitary, power...). | yes |
| `mep_double_line_plan` | `kimbim mep double-line-plan` | A double-line MEP plan as SVG, with the real segment widths. |  |
| `mep_drain_run` | `kimbim mep drain-run` | Draw a drain pipe falling at a slope through plan points. | yes |
| `mep_families` | `kimbim mep families` | The project's authorable MEP families. |  |
| `mep_family_delete` | `kimbim mep family-delete` | Remove an authorable MEP family. | yes |
| `mep_family_save` | `kimbim mep family-save` | Save an authorable terminal, equipment, fitting or accessory family. | yes |
| `mep_fitting_loss` | `kimbim mep fitting-loss` | Override a fitting's K factor. | yes |
| `mep_fitting_table_set` | `kimbim mep fitting-table-set` | Change the project-editable fitting values. | yes |
| `mep_fitting_tables` | `kimbim mep fitting-tables` | The project-editable fitting-loss values for each discipline. |  |
| `mep_fitting_value` | `kimbim mep fitting-value` | The effective fitting loss: an element override, else the project table. |  |
| `mep_flex_run` | `kimbim mep flex-run` | A flexible duct or pipe through 3D points. | yes |
| `mep_insulation` | `kimbim mep insulation` | Insulation on ducts, pipes and cable trays. | yes |
| `mep_network` | `kimbim mep network` | A system's network: its source, tree, unreached elements, open ports and loops. |  |
| `mep_place` | `kimbim mep place` | Place a terminal or piece of equipment (diffuser, AHU, WC, basin, drain, board, socket, light...). | yes |
| `mep_riser_diagram` | `kimbim mep riser-diagram` | A riser diagram as SVG, with each segment at its real heights. |  |
| `mep_run` | `kimbim mep run` | Draw a connected duct/pipe/tray run through 3D points with elbows; its ends join touching ports or tee into a segment they land on. | yes |
| `mep_schematic` | `kimbim mep schematic` | A network schematic as SVG: unique segment ends as nodes, segments as edges. |  |
| `mep_set_design` | `kimbim mep set-design` | Set an MEP element's design values. | yes |
| `mep_single_line_plan` | `kimbim mep single-line-plan` | A single-line MEP plan as SVG, with riser circles. |  |
| `mep_space` | `kimbim mep space` | An MEP analysis space separate from rooms. | yes |
| `mep_spaces` | `kimbim mep spaces` | Every MEP space, or the spaces on one level. |  |
| `mep_systems` | `kimbim mep systems` | List the MEP distribution systems with their kind, domain, element count and open ports. |  |
| `mep_zone` | `kimbim mep zone` | Create an IfcZone grouping spaces. | yes |
| `mep_zone_equipment` | `kimbim mep zone-equipment` | Add equipment or spaces to a zone. | yes |
| `mep_zones` | `kimbim mep zones` | Every zone with its members. |  |
| `modellines_create` | `kimbim modellines create` | A 3D model line on a level. | yes |
| `modellines_delete` | `kimbim modellines delete` | Remove a model line. | yes |
| `modellines_from_shape` | `kimbim modellines from-shape` | Turn a selected 2D shape into a 3D model line at its level. | yes |
| `modellines_list` | `kimbim modellines list` | Every model line, or the lines on one level. |  |
| `models_create` | `kimbim models create` | Create an empty model container below the building; draw the unit in it, then place it on levels. | yes |
| `models_explode` | `kimbim models explode` | Unlink an instance: its elements become ordinary elements that no longer follow the model. | yes |
| `models_list` | `kimbim models list` | List the project's models (units drawn once and placed on levels) with their GlobalId, name, elevation and how many places use them. |  |
| `models_place` | `kimbim models place` | Place a model on a building level as one linked instance (a copy of its elements that follows later edits to the model). | yes |
| `models_update` | `kimbim models update` | Apply the model's current content to every place it is used; edits already do this automatically, so this is for a project loaded with stale instances. | yes |
| `paint_face` | `kimbim paint face` | Paint the planar face under the picked point. | yes |
| `paint_list` | `kimbim paint list` | Every painted face with its host and material. |  |
| `paint_remove` | `kimbim paint remove` | Remove a painted face. | yes |
| `paint_split_face` | `kimbim paint split-face` | Split a picked planar face into two painted regions with their own materials. | yes |
| `parameters_global_delete` | `kimbim parameters global-delete` | Remove a global parameter. | yes |
| `parameters_global_list` | `kimbim parameters global-list` | Every global parameter with its numeric value. |  |
| `parameters_global_set` | `kimbim parameters global-set` | Create or replace a numeric global parameter used by object formulas. | yes |
| `parameters_shared_apply` | `kimbim parameters shared-apply` | Write a shared parameter value on elements. | yes |
| `parameters_shared_delete` | `kimbim parameters shared-delete` | Remove a shared parameter definition. | yes |
| `parameters_shared_list` | `kimbim parameters shared-list` | Every shared parameter definition with its kind, property set and group. |  |
| `parameters_shared_remove` | `kimbim parameters shared-remove` | Remove a shared parameter value from elements. | yes |
| `parameters_shared_save` | `kimbim parameters shared-save` | Create or replace a shared parameter definition. | yes |
| `parcel_clear_site_boundary` | `kimbim parcel clear-site-boundary` | Remove the IfcSite footprint boundary. | yes |
| `parcel_create` | `kimbim parcel create` | A closed property line on the site. | yes |
| `parcel_delete` | `kimbim parcel delete` | Remove a parcel. | yes |
| `parcel_list` | `kimbim parcel list` | Every parcel with its area, perimeter and segment bearings. |  |
| `parcel_set_site_boundary` | `kimbim parcel set-site-boundary` | Use a parcel's outline as the IfcSite footprint boundary. | yes |
| `parcel_site_boundary` | `kimbim parcel site-boundary` | The IfcSite footprint boundary with points, area and perimeter. |  |
| `parcel_tag` | `kimbim parcel tag` | Tag a parcel with its name and area. | yes |
| `parts_divide` | `kimbim parts divide` | Divide straight walls by length, or slabs/roofs into strips. | yes |
| `parts_list` | `kimbim parts list` | Every divided element with its parts. |  |
| `parts_merge` | `kimbim parts merge` | Remove an element's parts and restore its own body. | yes |
| `parts_visibility` | `kimbim parts visibility` | Show an element's parts or its original body. | yes |
| `plugins_enable` | `kimbim plugins enable` | Enable or disable an installed plugin (disabled plugins do not load). | yes |
| `plugins_install` | `kimbim plugins install` | Copy a plugin into the plugins folder and record its hash. | yes |
| `plugins_list` | `kimbim plugins list` | Installed plugins with version, permissions, enabled state and a hash check. |  |
| `plugins_uninstall` | `kimbim plugins uninstall` | Remove an installed plugin's file and registry entry. | yes |
| `plumbing_apply_sizes` | `kimbim plumbing apply-sizes` | Write the water system's pipe sizes and design values (one undo step). | yes |
| `plumbing_size` | `kimbim plumbing size` | Peak flows, pipe sizes and the pressure left at each fixture for a cold or hot water system. |  |
| `precast_column` | `kimbim precast column` | A column built as stacked precast segments with marks. | yes |
| `precast_delete_joint` | `kimbim precast delete-joint` | Remove a precast joint. | yes |
| `precast_delete_lift` | `kimbim precast delete-lift` | Remove a lifting point. | yes |
| `precast_joint` | `kimbim precast joint` | A thin precast joint plate. | yes |
| `precast_lift` | `kimbim precast lift` | A lifting point on a precast element. | yes |
| `precast_lifts` | `kimbim precast lifts` | The lifting points on a precast element. |  |
| `precast_mark` | `kimbim precast mark` | Give elements sequential erection marks. | yes |
| `precast_schedule` | `kimbim precast schedule` | Marked precast elements with mark, type, class and level. |  |
| `precast_sheet` | `kimbim precast sheet` | A shop-drawing sheet with plan, section, elevation and the precast schedule. | yes |
| `precast_split` | `kimbim precast split` | Split a placed precast element and mark both pieces. | yes |
| `rebar_area` | `kimbim rebar area` | Two orthogonal sets of bars over a rectangular area. | yes |
| `rebar_bending` | `kimbim rebar bending` | The bending schedule rows: shape, segment lengths, bends and count. |  |
| `rebar_create` | `kimbim rebar create` | A reinforcing bar inside a host, straight or with end hooks. | yes |
| `rebar_delete` | `kimbim rebar delete` | Remove a reinforcing bar. | yes |
| `rebar_list` | `kimbim rebar list` | Every bar, or the bars of one host. |  |
| `rebar_path` | `kimbim rebar path` | Straight bars along each segment of a 3D path. | yes |
| `rebar_schedule` | `kimbim rebar schedule` | Bars grouped by mark, diameter and shape with count, length and weight. |  |
| `rebar_set` | `kimbim rebar set` | A set of parallel bars offset from one another. | yes |
| `rebar_sheet` | `kimbim rebar sheet` | A reinforcement sheet with a detail view, bar schedule and bending schedule. | yes |
| `rebar_stirrup` | `kimbim rebar stirrup` | A closed rectangular stirrup. | yes |
| `rebar_tags` | `kimbim rebar tags` | Tag every bar of a host. | yes |
| `results_import` | `kimbim results import` | Store member analysis results from a JSON file. | yes |
| `results_list` | `kimbim results list` | Every element with stored analysis results. |  |
| `roof_delete_edge` | `kimbim roof delete-edge` | Remove one roof edge element. | yes |
| `roof_delete_join` | `kimbim roof delete-join` | Remove a roof join. | yes |
| `roof_delete_opening` | `kimbim roof delete-opening` | Remove a roof opening. | yes |
| `roof_edge` | `kimbim roof edge` | A fascia, soffit or gutter along every eave of a roof. | yes |
| `roof_edges` | `kimbim roof edges` | The fascia, soffit and gutter elements of a roof. |  |
| `roof_join` | `kimbim roof join` | A valley or ridge member along the edge two roofs share. | yes |
| `roof_joins` | `kimbim roof joins` | Every roof join, or the joins that touch one roof. |  |
| `roof_opening` | `kimbim roof opening` | A polygonal opening cut through a roof. | yes |
| `roof_openings` | `kimbim roof openings` | Every roof opening, or the openings of one roof. |  |
| `rooms_color_scheme` | `kimbim rooms color-scheme` | The room colour scheme: the field, the colour per value, and every room's value and colour. |  |
| `rooms_dwelling` | `kimbim rooms dwelling` | Put rooms in a dwelling (an apartment or a house). | yes |
| `rooms_separator` | `kimbim rooms separator` | Draw a room separator: a line that bounds rooms where there is no wall. | yes |
| `rooms_set_color_scheme` | `kimbim rooms set-color-scheme` | Change the room colour scheme; plans fill each room with its colour. | yes |
| `scope_assign` | `kimbim scope assign` | Scope a drawing to a box, or clear it. | yes |
| `scope_create` | `kimbim scope create` | Save a named 3D scope box from its min and max corners. | yes |
| `scope_delete` | `kimbim scope delete` | Remove a scope box. | yes |
| `scope_list` | `kimbim scope list` | Every scope box with its id, name and corners. |  |
| `scope_selection_bounds` | `kimbim scope selection-bounds` | The world bounding box of selected elements, ready for scope.create. | yes |
| `site_contours` | `kimbim site contours` | Contour polylines of a terrain at a fixed elevation interval. |  |
| `site_get` | `kimbim site get` | Where the project is: the site's latitude, longitude, elevation and address, and its map conversion (CRS, eastings, northings, height, rotation) and true north. |  |
| `site_locate` | `kimbim site locate` | Place the project on the map: sets the site's latitude/longitude/elevation and address, an IFC map conversion from the project origin to projected coordinates (eastings/northings computed for the CRS) and true north. | yes |
| `site_plan` | `kimbim site plan` | A site-plan worksheet with contours, property lines and a north arrow. | yes |
| `sketch_convert` | `kimbim sketch convert` | Convert a sketch's lines to walls, or its closed loops to a slab or a flat roof. | yes |
| `sketch_create` | `kimbim sketch create` | Create a sketch worksheet at a height or on a plane: draw with the 2D tools, then convert. | yes |
| `sketch_delete` | `kimbim sketch delete` | Delete a sketch, its drawing and what is drawn on it; converted model elements stay. | yes |
| `sketch_delete_plane` | `kimbim sketch delete-plane` | Remove a named work plane. | yes |
| `sketch_grid_plane` | `kimbim sketch grid-plane` | Save a vertical work plane along a grid axis. | yes |
| `sketch_list` | `kimbim sketch list` | List the sketches: worksheets used for free 2D drawing on a plane, with their plane and last conversion. |  |
| `sketch_pick_lines` | `kimbim sketch pick-lines` | Trace selected elements' plan edges onto the sketch as lines. | yes |
| `sketch_save_plane` | `kimbim sketch save-plane` | Save a named work plane for reuse by sketches and reference geometry. | yes |
| `sketch_update` | `kimbim sketch update` | Re-run a sketch's last conversion after its lines changed. | yes |
| `sketch_work_planes` | `kimbim sketch work-planes` | List the named work planes: saved origins and frames for sketches and reference geometry. |  |
| `spool_bom` | `kimbim spool bom` | A spool's parts grouped by kind, size and material. |  |
| `spool_create` | `kimbim spool create` | An assembly of fabrication parts. | yes |
| `spool_delete` | `kimbim spool delete` | Remove a spool, keeping or deleting its parts. | yes |
| `spool_list` | `kimbim spool list` | Every spool, or the spools on one level. |  |
| `spool_part` | `kimbim spool part` | A generic fabrication part between two points. | yes |
| `spool_sheet` | `kimbim spool sheet` | A spool sheet with a detail view and the bill of materials. | yes |
| `steel_check` | `kimbim steel check` | Check bolt shear and plate bearing, or the weld, against a force. | yes |
| `steel_connection` | `kimbim steel connection` | A bolted or welded plate connection at a point. | yes |
| `steel_connections` | `kimbim steel connections` | Every steel connection, or the connections on one level. |  |
| `steel_delete_connection` | `kimbim steel delete-connection` | Remove a steel connection and its parts. | yes |
| `structure_analyse` | `kimbim structure analyse` | Analyse the structure after the project's design code: loads, wind, earthquake, second-order effects; checks of members, load-bearing walls, slabs and footings, with the concrete's reinforcement. |  |
| `structure_diagrams` | `kimbim structure diagrams` | Each member's peak force, moment or deflection, with where it is (envelope of the ULS combinations; SLS for deflection). |  |
| `structure_results` | `kimbim structure results` | The stored structural results on the members (from the last applied analysis). |  |
| `structure_save_results` | `kimbim structure save-results` | Analyse and store the results on the elements and the IFC analysis model (one undo step). | yes |
| `symbolic_create` | `kimbim symbolic create` | A view-only line attached to an element, shown in plans and details only. | yes |
| `symbolic_delete` | `kimbim symbolic delete` | Remove a symbolic line. | yes |
| `symbolic_from_shape` | `kimbim symbolic from-shape` | Turn a selected 2D shape into a symbolic line of an element. | yes |
| `symbolic_list` | `kimbim symbolic list` | Every symbolic line, or the lines of one host, with their world points. |  |
| `terrain_clear_pads` | `kimbim terrain clear-pads` | Remove a terrain's building pads and restore the surface kept before the first pad. | yes |
| `terrain_create` | `kimbim terrain create` | Create a terrain mesh from survey points ([x, y, z]) on a level, triangulated in plan. | yes |
| `terrain_create_subregion` | `kimbim terrain create-subregion` | A named terrain region with its own material and height offset. | yes |
| `terrain_delete` | `kimbim terrain delete` | Delete a terrain. | yes |
| `terrain_delete_subregion` | `kimbim terrain delete-subregion` | Remove a terrain subregion. | yes |
| `terrain_from_contours` | `kimbim terrain from-contours` | Create a terrain mesh from contour polylines, sampled along each segment before triangulating. | yes |
| `terrain_grade_line` | `kimbim terrain grade-line` | Flatten a corridor along a line to an elevation. | yes |
| `terrain_grade_point` | `kimbim terrain grade-point` | Flatten a circular area of a terrain to an elevation. | yes |
| `terrain_list` | `kimbim terrain list` | List the terrains: GlobalId, name, point count, triangle count and world bounds. |  |
| `terrain_pad` | `kimbim terrain pad` | Flatten the terrain vertices inside a closed outline to one elevation (a building pad). | yes |
| `terrain_pad_volumes` | `kimbim terrain pad-volumes` | Cut and fill volumes (m3) for each building pad, against the surface before the pads. |  |
| `terrain_pads` | `kimbim terrain pads` | List a terrain's building pads: outline points and elevation. |  |
| `terrain_slope` | `kimbim terrain slope` | The terrain's slope (percent) and downhill bearing at a point. |  |
| `terrain_slope_arrow` | `kimbim terrain slope-arrow` | A downhill arrow with a slope label. | yes |
| `terrain_split_subregion` | `kimbim terrain split-subregion` | Split the mesh along a subregion boundary and apply its height offset. | yes |
| `terrain_spot_elevation` | `kimbim terrain spot-elevation` | A spot elevation symbol at a plan point on the terrain. | yes |
| `terrain_spot_grid` | `kimbim terrain spot-grid` | Spot levels on a grid across the terrain. | yes |
| `terrain_spot_level` | `kimbim terrain spot-level` | A spot level cross and elevation label on a site plan. | yes |
| `terrain_subregions` | `kimbim terrain subregions` | The terrain's subregions with area, elevation range and cut/fill. |  |
| `truss_create` | `kimbim truss create` | A parallel-chord truss from start to end. | yes |
| `truss_delete` | `kimbim truss delete` | Remove a truss and its members. | yes |
| `truss_delete_load` | `kimbim truss delete-load` | Remove a truss point load. | yes |
| `truss_joints` | `kimbim truss joints` | The truss joints with world coordinates, bottom and top at each panel point. |  |
| `truss_list` | `kimbim truss list` | Every truss, or the trusses on one level. |  |
| `truss_load` | `kimbim truss load` | A point load at a truss joint. | yes |
| `truss_loads` | `kimbim truss loads` | The point loads on a truss with the joint position. |  |
| `underlays_add` | `kimbim underlays add` | Place a DXF, DWG, PDF or image file as an underlay on a level, to trace over or convert. | yes |
| `underlays_convert` | `kimbim underlays convert` | Turn a DXF, DWG or vector-PDF underlay's linework (and PDF text) into editable 2D elements on its level. | yes |
| `underlays_list` | `kimbim underlays list` | List the project's underlays: id, file, level, placement and display settings. |  |
| `underlays_remove` | `kimbim underlays remove` | Remove an underlay from the project (and its copied file once nothing uses it). | yes |
| `underlays_update` | `kimbim underlays update` | Move an underlay or change how it is shown (opacity, tint, clip, 3D, visibility...). | yes |
| `view_camera` | `kimbim view camera` | Put the app's 3D view camera at `eye` looking at `target`, in perspective (display only). |  |
| `view_hide` | `kimbim view hide` | Hide elements in the app's view (display only: the model does not change). |  |
| `view_isolate` | `kimbim view isolate` | Show only these elements in the app's view (display only). |  |
| `view_render_lod` | `kimbim view render-lod` | Set the 3D display level (full or simplified). | yes |
| `view_render_lod_skip` | `kimbim view render-lod-skip` | Choose IFC classes the simplified 3D display also skips. | yes |
| `view_section_box` | `kimbim view section-box` | Cut the app's 3D view to a section box (D217: six cut planes with drag handles) around elements or an explicit box, or remove it (display only; views.save keeps a box with `section_box`). |  |
| `view_set_work_plane` | `kimbim view set-work-plane` | Store a work plane on a level. | yes |
| `view_show_all` | `kimbim view show-all` | Show every element again in the app's view. |  |
| `view_style` | `kimbim view style` | Switch the app's view modes as the View menu does: lines only, white model, sketch style, x-ray, sun shadows and perspective. |  |
| `view_trace` | `kimbim view trace` | Trace reference in the app's plan view (Archicad's Trace & Reference): show the plan of the level below or above faintly under the active one, or turn it off (display only). |  |
| `view_work_plane` | `kimbim view work-plane` | The work plane stored on a level, or {} when it has none. |  |
| `view_zoom` | `kimbim view zoom` | Zoom the app's view to these elements, or to the whole model when none are given. |  |
| `viewfilters_assign` | `kimbim viewfilters assign` | Assign or remove a view filter on a drawing. | yes |
| `viewfilters_delete` | `kimbim viewfilters delete` | Remove a view filter. | yes |
| `viewfilters_list` | `kimbim viewfilters list` | Every view filter with its id, name and rules. |  |
| `viewfilters_save` | `kimbim viewfilters save` | Save a view filter. | yes |
| `views_apply` | `kimbim views apply` | Show a saved view in the app (its level, cuts, layers and style). | yes |
| `views_delete` | `kimbim views delete` | Delete a saved view. | yes |
| `views_list` | `kimbim views list` | List the project's saved views by name, with what each stores (level, plan or 3D, cuts, layers, style). |  |
| `views_save` | `kimbim views save` | Save a named view: the level, plan or 3D, the plan cut, 3D cut planes, hidden layers and style. | yes |
| `visual_custom_delete` | `kimbim visual custom-delete` | Remove a custom node. | yes |
| `visual_custom_list` | `kimbim visual custom-list` | Every custom node with its version, description and graph. |  |
| `visual_custom_run` | `kimbim visual custom-run` | Run a custom node's graph as one undo step. | yes |
| `visual_custom_save` | `kimbim visual custom-save` | Save a node graph as a reusable custom node. | yes |
| `visual_graph_save` | `kimbim visual graph-save` | Save a node graph as a visual script. | yes |
| `visual_graph_steps` | `kimbim visual graph-steps` | The steps a node graph runs, in dependency order. |  |
| `visual_ops` | `kimbim visual ops` | The operations a node graph can use, with their argument names. |  |
| `visual_package_export` | `kimbim visual package-export` | Write custom nodes as a versioned package file. |  |
| `visual_package_import` | `kimbim visual package-import` | Load custom nodes from a package file. | yes |
| `visual_run` | `kimbim visual run` | Run a saved visual script as one undo step. | yes |
| `visual_save` | `kimbim visual save` | Save a linear visual script. | yes |
| `visual_scripts` | `kimbim visual scripts` | Every saved visual script. |  |
| `void_create` | `kimbim void create` | A rectangular void through a wall at a plan point. | yes |
| `void_delete` | `kimbim void delete` | Remove a void and restore the wall. | yes |
| `void_list` | `kimbim void list` | Every void, or the voids of one wall. |  |
| `walkthrough_delete` | `kimbim walkthrough delete` | Delete a saved walkthrough. | yes |
| `walkthrough_list` | `kimbim walkthrough list` | List the project's walkthroughs (camera paths for a video): cameras in metres, duration, frame rate, size and frame count. |  |
| `walkthrough_render` | `kimbim walkthrough render` | Render a saved walkthrough into a video: one picture per frame with the windowless renderer, joined by ffmpeg. |  |
| `walkthrough_save` | `kimbim walkthrough save` | Add or replace a walkthrough: the camera moves along the cameras at an even speed for the duration. | yes |
| `walls_configure` | `kimbim walls configure` | Change wall settings: reference line, slant, top link and offset, or a complex profile. | yes |
| `walls_curve` | `kimbim walls curve` | Curve a placed straight wall by a radius, keeping its type, layer and properties. | yes |
| `walls_flip` | `kimbim walls flip` | Mirror layered walls' layers about their reference lines (inside becomes outside). | yes |
| `walls_options` | `kimbim walls options` | List the choices the wall settings take: reference lines (and the project default), top links, wall profiles and the surface sides of walls and slabs. |  |
| `walls_save_profile` | `kimbim walls save-profile` | Save a closed 2D shape as a named wall profile (a project setting). | yes |
| `walls_set_junctions` | `kimbim walls set-junctions` | Override how walls meet at their joins: run through, butt, or by material priority. | yes |
| `walls_straighten` | `kimbim walls straighten` | Replace a curved wall with the straight wall between its ends, keeping its settings. | yes |
| `worksheets_create` | `kimbim worksheets create` | Create a worksheet: a level of its own for 2D work, with its drawing. | yes |
| `worksheets_delete` | `kimbim worksheets delete` | Delete a worksheet, its 2D elements and its drawing. | yes |
| `worksheets_list` | `kimbim worksheets list` | List the worksheets (2D-only drawing areas for details and sketches) with their drawings. |  |
| `worksheets_rename` | `kimbim worksheets rename` | Rename a worksheet and its drawing. | yes |

## Commands for people

These commands are on the command line only. Agents don't get them.

| Command | What it does |
|---------|--------------|
| `kimbim project init [DIR]` | Makes a folder a NicBim project |
| `kimbim versions save [FILE.ifc] -m MESSAGE` | Saves a version: of an IFC file, or of the project's working model |
| `kimbim versions status FILE.ifc` | What saving that IFC file would change |
| `kimbim versions branch [NAME]`, `switch NAME` | Lists or creates design options, switches to one |
| `kimbim versions tag [NAME] [-m NOTE] [--delete]` | Lists, sets or deletes milestones |
| `kimbim versions merge OPTION [--resolve ID=CHOICE]` | Combines another option into the current one |
| `kimbim versions show KEY [--rev REV]` | Prints one stored record |
| `kimbim versions export-dxf OUT` | Writes a version's drawings and sheets as DXF |
| `kimbim script run FILE [MODEL.ifc]` | Runs a Python script on an IFC file (a batch job), or on the project as the agent tool does |
| `kimbim serve PROJECT` | Keeps a project open for agent commands (started for you when needed) |
| `kimbim mcp [--project P]` | The MCP server (agents start it from their configuration) |
| `kimbim setup CLIENT` | Connects an agent (above) |
| `kimbim help [--markdown]` | The help, or the tool table above |

Every command takes `--project P` (a project folder, a `.nic` or an `.ifc`). Without it, `kimbim` uses the current
folder when it is a project or holds exactly one `.nic`.

## How it runs

When the project is open in NicBim, the app hosts the **live** session: it writes its discovery file next to the
project (`.nic` files get `<name>.nic.agent-live.json`; folders get `.kimbim/agent-live.json`) and runs each call
on its own thread. The CLI and MCP server find it there first, so the same commands work with no worker. The
status bar shows *Agent: live* and a *Disconnect* button.

When no app has the project open, the first command starts a **background worker** (`kimbim serve`). It opens the
project once and keeps it open, so later commands are fast even on large models. While it runs it holds the
project's lock as *NicBim agent*, so the app opens the project read-only. The worker saves and lets go of the
project 10 minutes after the last command (`KIMBIM_AGENT_IDLE` sets other seconds), and it saves when a task
finishes.

Timings on Windows, 2026-10-26. The sample house is the exit check below (`tools/check_agent.py`, each step one
MCP call including the round trip to the worker). The Clinic (13 MB, IFC 2x3, 41,068 elements) was timed with the
same tools called in the worker's process, because two of its steps take longer than the client waits (see the
limits below).

| Step | Sample house (4 windows) | Clinic (10 windows) | Target |
|------|-------------------------:|--------------------:|--------|
| Open (the first call starts the worker) | 1.3 s | 42 s the first time, 1 to 3 s once its cache exists | |
| `elements_find` (windows) | 12 ms | 0.15 to 0.3 s | |
| Write: `elements_set_dimensions` +50 cm | 0.3 s | refused (below) | under 2 s |
| Write: `elements_rename` | | 50 to 75 ms | under 2 s |
| `snapshot_take`, 3D, first picture (starts the renderer) | 6.6 s with `changes: "task"` | 37 s | under 3 s |
| `snapshot_take`, 3D, next pictures | | 3.9 s | under 3 s |
| `snapshot_take`, 3D, `changes: "task"` | | 227 s (the compare alone: 204 s) | under 3 s |
| `task_finish` (saves the version and the .nic) | 3.6 s | 247 s | |

What these show:

- **Writes are fast** on both models. The Clinic's windows can't be resized: all 58 of its Revit windows answer
  *"the opening doesn't fit in the wall"*, even for 1 cm. NicBim measures where a window sits in its wall from the
  opening's placement, as its own windows are built, and Revit's openings are placed differently. The write was
  timed as a rename instead.
- **Pictures** are within a few seconds once the renderer has the model; its first load of a large model takes
  about half a minute.
- **Comparing is the slow part on large models.** Since compare works on content (see [03](03-versioning.md)), a
  compare on the Clinic takes about 200 s. `task_finish` and a snapshot with `changes` both compare, so they take
  minutes there. This is the next thing to speed up.

## Limits

- **Live needs the app open.** The app hosts the session when a project finishes loading; close it and later
  commands use an offline worker instead. `selection_get` and `selection_set` work live and answer `needs_app`
  offline.
- **One open task per client.** A second `task_start` from the same client answers `task_busy`; another client may
  have its own task and option. A stored session on a **versioned folder** project works in its own worktree, so the
  architect's view stays on their option; a `.nic`/IFC session (and every older ad-hoc CLI/MCP call) still shares
  the app's one working model, so each call switches to its task's option and the architect's view follows it.
- **Review is a bar, not a dialog.** A proposal with conflicting property edits opens the existing Combine dialog;
  otherwise Accept combines and saves in one step.
- **Long calls on large models.** The command line and the MCP server wait 120 s for an answer. On the Clinic,
  `task_finish` and a snapshot with `changes` take longer (above), so the agent is told `worker_failed`. The
  worker still completes the call, so the task does finish.
- **Resizing imported doors and windows** works for openings placed the way NicBim places them. Revit's (the
  Clinic's) are refused.
- **Option mode needs versions.** On a plain IFC file or a project without versions, `task_start` says to enable
  versioning or to use direct mode.

## The exit check

`pixi run agent` runs the request from the start of this page against the sample house, through MCP only. It finds
the Level 1 windows, starts *Widen first-floor windows*, makes them 50 cm wider, takes a snapshot of the task's
changes and finishes the task. It then reads the project's history and checks three things. The option
`agent/widen-first-floor-windows` holds one new version, and its difference from `main` is exactly the 4 windows at
1.7 m wide (their wall openings may also appear). `main` has not moved. The snapshot is a real picture (a PNG with
at least 100 colours). It prints one JSON line with the timings.

`test_agent_live` (part of `pixi run app-test`) runs the same request against the app's **live** session: it opens
the sample house, calls the CLI through the live discovery file, finishes a task, finds it in the proposal bar and
clicks **Accept**. It then checks that the combined model holds the change.
