# Open Questions

Resolve these, then record the answer in [decisions.md](decisions.md).

## Needs the owner (blocked)

These are not decisions the agent can make or verify:

| Item | What is needed | Why it blocks |
|------|----------------|---------------|
| Code signing | A `.pfx`/`.p12` certificate and its password (use `KIMBIM_SIGN_PASSWORD`, not the command line) | `kimbim sign` (D145) is implemented and tested with a fake runner; an actual signed build needs the owner's private key |
| SketchUp `.skp` import | Trimble SketchUp SDK access/licence and a redistribution decision | No conda-forge/PyPI importer exists; `.skp` is proprietary (D148 re-check) |
| VR | An OpenXR runtime and headset for testing, and an owner decision that VR is in scope | The SDK is available (`openxr-sdk`), but no runtime/headset exists here and VR cannot be verified; see [20](20-vr-feasibility.md) |

## Resolved (2026-10-03)

| Question | Answer | Decision |
|----------|--------|----------|
| License | GPL-3.0-or-later (AGPL for future server parts) | D08 |
| Git as storage layer | Yes | D18 |
| Canonical JSON instead of XML | Yes | D11 |
| Embedded Python runtime | Yes | D22 |
| UI vocabulary | Yes; may change from user feedback. UI in English + Spanish | D28, D29 |
| IFC schema | Compatible with IFC4 and IFC4X3; MVP ships IFC4; IFC4X3 per project since D241 | D30, D241 |
| Model resolution | 0.01 mm | D31 |

## Resolved (2026-10-20)

The owner answered the plan tab, renovation and view cube lists (D91) and set the rule for the rest: **make most
behaviour configurable, the agent decides what** (D92). Below, "setting" means the current behaviour stays the
default and becomes a setting at the scope in brackets. Built 2026-10-20 except the items marked backlog; what was left narrow is listed in the track notes ([plans and renovation](superpowers/notes/2026-10-20-plans-renovation.md), [settings sweep](superpowers/notes/2026-10-20-settings-sweep.md)).

**Plan tabs** (D91, owner): slice at 1.20 m [project, per level, per view] · which levels an element shows on:
ranges, rules, expressions [object, view] · view depth below [view, per object] · ceilings follow the same settings,
usually drawn transparent · plan symbols tracked; plan symbol vs 3D top view [object, project].

**Renovation** (D91, owner): add Temporary and Auxiliary · unmarked IFC elements default to Existing [setting] · filter
looks [setting per filter] · a door or window takes its host wall's status · legend lists every rule of the purpose when
it fits, else only the rules used [setting].

**View cube** (D91 owner, then D92): preset views always zoom to fit · shortcuts rebindable · home view: user can set
the current view as home (default SE iso) · north arrow on plans [view; on by default once true north is set] ·
field of view [preferences, 45°].

**Window chrome**: which controls the title bar holds [preferences] · Save version in Versions **and** File.

**Schedules**: inside and outside face lengths added as columns · minimum opening area to deduct [schedule, 0] ·
group-by fields [schedule, type and size] · units [schedule, m / m² / m³] · imported spaces listed (yes).

**Selection**: Select similar scope [preferences, same class and predefined type] · Ctrl+A with a tool active selects
that tool's elements (Archicad), with no tool everything · box mode: by direction (default) or Archicad's
partial/entire [preferences] · Find & Select "include hidden" [option, off].

**Measure and levels**: area unit [project, m²] · mesh vertex snaps [preferences, off] · elevation change moves
levels above [option, off] · insert level: push above (Archicad, default) or fit between (Revit) [option] · delete
level keeps both choices.

**Split, trim, join**: split pieces joined [preferences, joined; Ctrl inverts] · trim that drops an opening: refuse
(default), delete or keep inside [option] · merge: keep the first's properties (default) or refuse when they differ
[option] · imported walls: rebuild (default) or keep shape and cut [option] · shortcuts rebindable, Revit two-letter
codes available as a keymap preset.

**Checks**: building-material priorities decide wall/slab overlaps (Archicad); by default the slab cuts the walls
under it · tolerance and clearance [check settings, 2 / 50 mm] · ignore joined walls [option, on] · partial-overlap
duplicates [option, off] · warning exemptions [check rules] · IDS embedded (default) or linked from a shared folder.

**DXF export and underlays**: DXF now; DWG through a user-installed ODA File Converter [preferences, path] · layer
scheme: US NCS (default), ISO 13567, per pen [export setting] · poché on -PATT [option, on] · sheets as blocks
(default) or viewports, later [option] · colour mode: exact / ACI / lineweight [export setting] · DXF text in
underlays [option, on when built] · placement: centred (default) or survey coordinates [option] · opacity, grey,
tint defaults [preferences] · layer per underlay [option] · underlay edits become undo steps · explode and clip:
backlog.

**2D drafting**: keep rectangles rectangular [option, off] · fill outline pen, including none [fill] · pattern
scale: paper (default) or model [fill] · user-defined patterns; insulation zigzag (default) or loops · placeable
area label: backlog · shortcuts rebindable.

**Tags and annotation**: marker, tag and room stamp contents are templates (presets: "D1 / 0.90×2.10", "90/210",
ID in hexagon, sill height; wall tag by type or by a property; stamp fields incl. perimeter, height, finishes) ·
Tag all asks for categories · orphan tags: delete (default) or keep with "?" [option] · level dimension reference:
project zero (default), level, sea level · north arrow and scale bar symbols selectable · revision schedule: backlog ·
angle and radius decimals [project].

**Object library**: edit selection (default) or ask about the type [preferences] · origin per object (library keeps
left front) · plan symbols overridable per object · Shift+O and Tab rebindable · first-release objects to add:
lighting, office desks, parking spaces, potted plants.

**Stairs and railings**: stair rules [project: riser target, tread fixed or from 2R+G] · code presets (rule sets),
see below · flight split and well width editable · floor opening: whole outline (default) or headroom only [stair] ·
railing presets; wall handrail: backlog · plan arrow position and riser numbers [drawing setting] · winders and
spiral stairs: backlog.

**Tracker, guides, touchpad**: tracker always / when typing / off [preferences] · relative x/y default; user origin:
backlog · angle input: absolute (default), relative to previous segment, bearing [preferences] · typed length unit:
metres (default) or project unit [preferences] · dragged and permanent guides: backlog · Tab cycling reaches
annotations [option, on] · navigation presets (precision touchpad, Mac trackpad, mouse) [preferences].

**Tool palette (owner)**: replaced by D407: a toolbar with the user's own tools, order and shortcuts, icons only by
default, no groups or flyouts; users can pin any panel as a permanent tab · panels shrink first on small screens [option, off] ·
vertical icon strip with titles [option, off].

**Python console (owner)**: every run is one undo step, dropped when it changed nothing (no empty steps) · Scripting
menu with pinned scripts: with P2 plugins · `kimbim run script.py model.ifc` for batch jobs: yes.

## Presets (resolved 2026-10-20, D93)

Permit looks, stair code values, layer naming, marker styles, patterns and scales ship as editable presets (default
region Uruguay); the agent picks the defaults. Nothing here is waiting on anyone.

## Spikes (done)

S1–S5 ran in October 2026; the results are in [11-spike-results.md](11-spike-results.md).

## Design details

Most of these were settled while building; the remaining ones are marked open.

| Question | Status |
|----------|--------|
| Canonical JSON schema (attribute naming, SELECT and typed values, nested aggregates) | Settled by the decomposer (spike S3, then the Rust port): [02](02-data-model-and-format.md), [19](19-rust-decomposer.md) |
| Size threshold that moves geometry into separate records | Settled: heavy representation items become geometry records ([02](02-data-model-and-format.md) rule 7) |
| Ownership of non-rooted entities shared by several roots | Settled: content classes, shared nodes with a stable ID ([02](02-data-model-and-format.md), [11](11-spike-results.md)) |
| IFC2X3: convert on import or store by schema? | Settled: a project keeps its file's schema; changing it is an explicit, checked step (D241). New projects are IFC4 or IFC4X3 |
| Where saved views, drawings and library references live | Settled: in the model (`KIMBIM_Views` on `IfcProject`, D57; drawings as `IfcAnnotation`, D60) and in the versioned project settings (D72) |
| Undo across *Save version* | Open: not decided; restoring a saved version is the documented way back past one ([04](04-app-features.md)) |
| IFC round trip (D414) | Open: needed from the owner: one recent IFC export from Revit and one from Archicad, and someone who can open a NicBim file in both programs and send it back |
| Building generator (D415) | Open: L-shaped plans, lifts and parking are not made; the owner decides which comes first after using it |
| Uruguay rules (D413) | Partly settled: the owner approved the Montevideo dwelling values (2026-12-28), and they are a file to load ([rules](rules/README.md)). Open: compare them with the live official site from Uruguay; the rule for one room of 10 m² in each dwelling; if the national minimum areas (Ley 13.728, art. 18) apply to private permits |
| Spanish variant | Open: one Spanish translation (`kimbim_es`); presets default to Uruguay (D93) |
| Community: channel, relationship with OSArch / IfcOpenShell | Partly settled: code on GitHub (D226); channel and upstreaming plan still open |
