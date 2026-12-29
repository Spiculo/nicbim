<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# 25 — Revit gap closure programme

**Status: Proposed programme plan, 2026-12-07.** Source: [24](24-revit-parity-gaps.md).
This document turns the 13 gaps into workstreams, waves, decision gates and acceptance tests.
Each workstream still needs its own slice plan before implementation.

## 1. What "close all gaps" means

"Close" does not mean clone every Autodesk feature. It means each gap in [24](24-revit-parity-gaps.md)
reaches a defined parity level with evidence:

| Level | Meaning |
|---|---|
| **L1 Workflow** | The workflow exists end to end and produces valid IFC. Rough edges are acceptable |
| **L2 Competitive** | The common professional case works without workarounds. This is the target for every gap |
| **L3 Complete** | Edge cases, every option and exact UI parity. Not a target except where named |

Three items need a business or scope decision before they can reach L2:

- **RVT/RFA exchange** needs a proprietary SDK or an Autodesk agreement. That conflicts with the
  project rule against proprietary dependencies in the GPL core ([06](06-reuse-and-licensing.md)).
- **Worksharing** needs a security and permissions model. [33](33-organization-policy.md) (D399) defines it
  for protected options on NicGit. Live sessions, leases and worksets still need one.
- **Cloud/CDE** means a hosted server product. NicGit can close the workflow gap; it cannot be
  Autodesk Construction Cloud.

The plan gives each one a decision gate and a recommended path.

## 2. Programme rules

1. **IFC-first.** New data goes into IFC entities or versioned project settings. No private model
   format becomes the source of truth.
2. **No proprietary dependency in the GPL core.** Optional bridges are separate programs with
   their own licence and an open intermediate format.
3. **Every feature has three surfaces:** UI, CLI/agent tool, and tests. This follows
   [18](18-agent-tools-and-sessions.md).
4. **No silent model change.** Destructive operations are proposals with one undo step.
5. **No data loss.** Every new IFC entity round-trips. The interop suite (IfcOpenShell validator,
   web-ifc, xBIM) is part of the definition of done.
6. **Measured, not asserted.** Each wave has a benchmark or a fixture. "It works" needs a test.
7. **Reuse before build** ([06](06-reuse-and-licensing.md)). Evaluate GPL/LGPL prior art before
   writing a solver, a node editor or a rebar engine.
8. **EN/ES from the start.** UI strings and help go through the translation check.
9. **Pre-1.0.** File formats may change, but every change needs a migration test and a note in the
   decision log.
10. **No date commitments.** Sizes are relative slices, not calendar dates. The project has no
    timeline by owner decision.

A **slice** is one focused change with its tests and docs, usually 1–2 weeks for one engineer.
**Size** is relative: S (one slice), M (a few slices), L (a feature area), XL (a subsystem).

## 3. Programme shape

```text
Wave 0  Decisions, parity corpus, benchmarks          ── all later waves
Wave 1  Documentation depth: schedules/views,          ── independent, fastest visible win
        assemblies/parts, area/annotation, site
Wave 2  Families v2 and content, envelope depth,        ── needs Wave 0 G3
        work planes and sketch mode
Wave 3  Structural detailing, MEP depth, analysis      ── needs Wave 2 families/content
Wave 4  Worksharing, cloud/CDE                         ── needs Wave 0 G2
Wave 5  RVT bridge, automation                         ── needs Wave 0 G1/G6
Wave 6  Hardening, scale and release            ── continuous
```

Waves are ordered by dependency and risk, not by importance. Wave 1 can start immediately. Wave 5
can start only after its gates.

### Critical path

```text
G1 RVT decision ────────────────► W0 RVT bridge ───────► interop gate
G2 worksharing decision ────────► W2 worksharing ──────► W10 CDE
G3 family solver ───────────────► W1 families ─────────► W13 content
                                      │                    │
                                      ├──► W8 envelope
                                      ├──► W16 work planes/sketch ── needs W1.2
                                      ├──► W3 structural
                                      └──► W6 MEP
W5 schedules/views ──► W4 assemblies/parts ──► W12 area/annotation
W7 site ── independent
W9 analysis exchange ── independent
W11 automation ── needs W1
```

## 4. Workstreams

### W5 — Schedules and view control

**Gap:** [24](24-revit-parity-gaps.md) P0-6. **Target:** L2. **Wave:** 1.

**Today:** fields, formulas, filters, sorting/grouping with headers and subtotals, conditional
formatting, merge, totals, CSV/XLSX; view templates, override rules, crop and view range. Key and
embedded schedules, view filters, scope boxes, matchlines, view breaks, annotation crop and general
legend views remain.

| Epic | Outcome | Size |
|---|---|---|
| W5.1 Filters | **Built (D261).** Flat AND/OR rules over any field or formula, including fields that are not columns; values in the schedule unit; saved with the scheme | M |
| W5.2 Sort and grouping | **Built (D261).** Multiple sort keys, group headers and footers, subtotals, grand totals; merged rows keep their group | M |
| W5.3 Conditional formatting | **Built (D261).** Per-field rules with fill, text colour and bold; dialog, sheets, PDF and XLSX | S |
| W5.4 Key schedules | **Built (D275/D320):** a key table assigns shared property values and labels them, and normal schedules show Key and Key schedule columns. Embedded schedules remain | M |
| W5.5 Scope boxes | **Built (D285):** named 3D boxes from a selection, assigned to a drawing; only elements intersecting the box are drawn and the drawing frames it. Per-view visibility toggles remain | M |
| W5.6 Matchlines and dependent views | **Built (D298/D319):** matchlines with midpoint labels, and dependent cropped views that inherit their parent's view and crop/scale | L |
| W5.7 Annotation crop and legend views | **Built (D284/D305):** a second paper crop clips annotations, and free-form legend views (worksheets with symbols/text) place on sheets | M |
| W5.8 Schedule editor | **Built (D261/D275/D288/D340/D351):** fields, filters, sorting/grouping, formatting, preview, key schedules and embedded child schedules | M |
| W5.9 View filters | **Built (D286/D314):** named filters that hide or override matching elements per drawing (halftone, line colour and weight, fill, surface, transparency); sharing one filter with schedules remains | M |

**Closed when:** a 200-sheet documentation set uses filters, conditional formatting, key schedules,
view filters, scope boxes, matchlines and legend views with no manual workaround; the same schedule
renders in the dialog, on a sheet, in PDF and in XLSX; all edits are one undo step and have agent
tools.

**Depends on:** nothing. **Main files:** `python/kimbim/schedules.py`, `python/kimbim/sheets.py`,
`python/kimbim/graphics.py`, `app/src/SchedulesDialog.cpp`, `app/src/SheetsPanel.cpp`.
**Slice plan:** [2026-12-07-revit-wave-1-schedules](superpowers/plans/2026-12-07-revit-wave-1-schedules.md)
(W5.1–W5.3; W5.4–W5.9 follow).

### W4 — Assemblies and parts

**Gap:** P0-5. **Target:** L2. **Wave:** 1.

**Today:** groups and models. No `IfcElementAssembly`, no assembly views/schedules/BOMs,
no Divide Parts.

| Epic | Outcome | Size |
|---|---|---|
| W4.1 Assembly data | **Built (D273):** group a selection of one level into an `IfcElementAssembly`, list members with quantities, delete keeping or removing members; agent tools and app dialog | M |
| W4.2 Assembly views | **Built (D277/D360):** plan detail, section, elevation and 3D views per assembly, named and stored on it; the assembly sheet places all four plus a bill-of-materials table | M |
| W4.3 Divide parts | **Built (D274):** straight walls by length, slabs and roofs into strips along x or y, as `IfcBuildingElementPart`; merge restores the original body. Division by level, grid and a drawn boundary remains | M |
| W4.4 Parts workflow | **Built (D278):** a Parts schedule, part tags, original-element link, merge and a parts/original display toggle. Exclude and shop-drawing marks remain | M |
| W4.5 Shop drawings | **Built (D279/D316):** assembly BOM with totals and part marks, and an assembly sheet placing the plan, section and 3D views with the title block (sheet DXF export exists) | M |

**Closed when:** a precast panel or a steel frame is divided into parts, assembled, scheduled,
tagged, drawn on an assembly sheet and exported to IFC with the original links intact.

**Depends on:** W5 for schedule filters and sheet layout. **Main files:** new
`python/kimbim/assemblies.py`, `python/kimbim/parts.py`; `authoring.py`, `drawings.py`, `sheets.py`.

### W12 — Area and annotation detail

**Gap:** P1-13. **Target:** L2. **Wave:** 1.

**Today:** room stamps, tags, dimensions, keynotes. No room colour schemes, area boundaries/tags/
schemes, spot coordinates, material tags, model lines/symbolic lines, split face or paint.

| Epic | Outcome | Size |
|---|---|---|
| W12.1 Room colour schemes | **Built (D272/D312):** fill each room on plans by its name or number, with per-value colours, a default and an optional legend; the fill follows room edits | M |
| W12.2 Area plans | **Built (D276/D318):** area boundary lines, tags that follow them, gross/rentable totals, colour fills by scheme or name and a legend | M |
| W12.3 Spot coordinates and material tags | **Built (D271):** spot coordinate symbol (north/south and east/west, project unit, auto text) and a Material tag style from `info:material` | S |
| W12.4 Model and symbolic lines | **Built (D283/D322):** 3D model lines drawn in the viewport, and view-only symbolic lines attached to a host and shown only in plans/details | M |
| W12.5 Split face and paint | **Built (D280/D313):** a picked planar face gets a thin `IfcPlate` with a building material, and a split along a line creates two painted regions with their own materials | M |

**Closed when:** a permit set shows room colour schemes, area plans with boundaries and tags, spot
coordinates and material tags; model lines appear in 3D and drawings; a painted face survives
IFC export and reopen.

**Depends on:** W5 for legend views. **Main files:** `python/kimbim/rooms.py`,
`python/kimbim/areas.py`, `python/kimbim/symbols.py`, `python/kimbim/drafting.py`,
`python/kimbim/graphics.py`.

### W7 — Site

**Gap:** P1-8. **Target:** L2. **Wave:** 1.

**Today:** terrain mesh, building pads, cut/fill, kerbs, planting, road markings, parking.
No property lines, toposolid subregions or grading tools.

| Epic | Outcome | Size |
|---|---|---|
| W7.1 Property lines | **Built (D292/D323):** closed parcel lines with areas, bearings and tags, and a parcel exported as the IfcSite footprint boundary | M |
| W7.2 Subregions | **Built (D294/D310):** named terrain regions with material, height offset, cut/fill reporting and a mesh split that applies the offset along the boundary | M |
| W7.3 Grading | **Built (D295/D304):** grade a circular area or a corridor to an elevation, spot elevations from the terrain, and slope arrows with percentage labels | M |
| W7.4 Site drawings | **Built (D293/D311):** a site-plan worksheet with terrain contours, property lines, a north arrow and spot levels (single or on a grid) | S |

**Closed when:** a site plan shows a parcel, a graded building platform with subregions, spot
levels and contours; cut/fill matches the terrain; IFC opens in Bonsai and a commercial viewer.

**Depends on:** nothing. **Main files:** `python/kimbim/terrain.py`, `python/kimbim/georef.py`,
`python/kimbim/drawgen.py`.

### W1 — Family system v2

**Gap:** P0-2. **Target:** L2 for authored families. **Wave:** 2.

**Today:** `.nicobj` parameters, formulas, parts, anchors, repeats and nested `use`. No constraints,
reference planes, hosted families, shared parameters, type catalogs, annotation or MEP families,
or LOD.

| Epic | Outcome | Size |
|---|---|---|
| W1.1 Spec and migration | **Built (D346):** the `.nicobj` data model with parameters, formulas, nested parts and stored definitions, a migration hook for older files and the policy in `docs/27-nicobj-format.md` | M |
| W1.2 Constraint sketch | Reference planes, dimensions and a 2D constraint solver (coincident, distance, angle, parallel, perpendicular, equal, tangent). Recommendation (D387): SolveSpace `libslvs`; `sketch_solver` preference defaults to it. Integration is gated by G3 | XL |
| W1.3 Parameters | **Built (D341/D344/D347):** type parameters, formulas, global and shared parameter tables and CSV type catalogs. Per-instance parameter overrides remain | L |
| W1.4 Hosted families | **Built (D343/D345/D350/D353/D355):** objects host on wall faces, slab/ceiling tops, roofs and picked horizontal or vertical faces, and rectangular wall voids cut openings | L |
| W1.5 Nested families | **Built (D99):** library objects use other objects as nested parts with parameter mapping and shared geometry through the type | M |
| W1.6 Annotation families | **Built (D87/D91):** tag, dimension, symbol and title-block styles/templates, edited per project and carried on sheets | M |
| W1.7 MEP families | **Built (D242):** catalogue parts carry connectors, flow direction, design values and a system kind | L |
| W1.8 LOD and visibility | **Built (D338):** coarse/medium/fine detail levels, symbolic lines and per-view hide/show | M |
| W1.9 Family browser | **Built (D99/D100):** categories, search, thumbnails/previews, office library and saved versions | M |

**Closed when:** a user authors a hosted door family with a constrained frame, a nested panel, two
type parameters, a shared parameter and a type catalog; places it in a wall; schedules it; exports
valid IFC; and another user can download and place it without code.

**Depends on:** G3 (solver choice). **Main files:** `python/kimbim/objects.py`,
`python/kimbim/objbuild.py`, `python/kimbim/objedit.py`, `python/kimbim/objexpr.py`,
new `python/kimbim/constraints.py`; `app/src/ObjectEditorDialog.cpp`, `app/src/ObjectSettingsDialog.cpp`.

### W13 — Content programme

**Gap:** P0-2 content. **Target:** L2 for core categories. **Wave:** 2, continuous.

**Today:** 28 bundled objects; 24 MEP catalogue entries; office library and download from a URL.

| Epic | Outcome | Size |
|---|---|---|
| W13.1 Core architectural set | Doors, windows, furniture, sanitary, kitchen, lighting, people, planting, site | Ongoing |
| W13.2 Structural set | Sections, connections, foundations, rebar shapes, trusses | Ongoing |
| W13.3 MEP set | Fittings, accessories, terminals, equipment, sprinklers, panels | Ongoing |
| W13.4 Annotation set | Tags, dimensions, symbols, title blocks, keynotes | Ongoing |
| W13.5 Manufacturer import | **Built (D371/D385):** a `kimbim-package/1` manifest with object definitions, a QA checklist, import into a library folder, conflict handling and a project content-pack registry with licence metadata; IFC type files remain a library option | M |
| W13.6 Library QA | **Built (D372):** a QA report over every bundled and office object (ids, IFC class, category, default shape, symbol, materials, licence/version metadata, content hashes); object metadata is optional in `.nicobj` | M |

**Closed when:** at least 300 production objects across the core categories, each with a test that
places it, schedules it and exports it; a manufacturer can submit an object through a documented
process.

**Depends on:** W1. **Main files:** `python/kimbim/bundled_objects/`, `python/kimbim/library.py`,
`python/kimbim/objversions.py`, `python/kimbim/objedit.py`.

### W8 — Curtain, roof and stair depth

**Gap:** P1-9. **Target:** L2. **Wave:** 2.

**Today:** uniform-grid curtain walls with per-bay panels; roofs by footprint with per-edge
slopes; straight/L/U/spiral stairs and path railings.

| Epic | Outcome | Size |
|---|---|---|
| W8.1 Curtain patterns | **Built (D327/D375):** uniform grid, custom bay widths, per-bay glass/solid/open panels and checker/band/solid/glass patterns by face. Panel families remain | L |
| W8.2 Mullion profiles | **Built (D328/D369/D377/D378):** rectangular, circular, L, T and I mullion sections, square corner posts and diagonal mitre plates where two curtain walls meet | M |
| W8.3 Curtain by face | **Built (D331):** a picked vertical face (mass or wall) becomes a curtain wall along its base | M |
| W8.4 Roof depth | **Built (D330/D370/D376):** roof by extrusion, fascia/soffit/gutter, polygonal roof openings and valley/ridge joins between roofs that share an edge | M |
| W8.5 Stair components | **Built (D332/D339):** flights, landings and optional stringer supports as components, plus a multistory stair set over consecutive levels | L |
| W8.6 Railing depth | **Built (D329):** railings host on stairs/ramps/paths, with rectangular or circular rails, an optional mid guardrail and end terminators | M |

**Closed when:** a glazed façade with three panel patterns and profiled mullions, a roof with
fascia and soffit, and a multistory stair with component railings all model, draw and export
without workarounds.

**Depends on:** W1 for panel/mullion/profile families. **Main files:** `python/kimbim/authoring.py`,
`python/kimbim/roofs.py`, `python/kimbim/stairs.py`, `python/kimbim/drawgen.py`.

### W3 — Structural detailing

**Gap:** P0-4. **Target:** L2 for concrete and steel detailing. **Wave:** 3.

**Today:** frame analysis with loads, EN combinations, utilisation and deflection. No rebar,
foundations, trusses, connections or precast.

| Epic | Outcome | Size |
|---|---|---|
| W3.1 Rebar data | **Built (D335/D362):** straight, L/U hooked and closed stirrup `IfcReinforcingBar` bars with diameter, cover, mark, material, segment lengths, bend counts and a bending schedule | L |
| W3.2 Rebar placement | **Built (D335/D361):** single bars, sets by count or spacing, area reinforcement over a rectangle and path reinforcement along a 3D path, all aggregated to a host element | L |
| W3.3 Rebar documentation | **Built (D335/D362/D367):** bar marks and a bar schedule, bending schedule, rebar tags and a reinforcement sheet with a detail view and both schedules | M |
| W3.4 Foundations | **Built (D333/D363):** pad, strip and raft footings with materials, dimensions, bottom/top bar meshes and a foundation schedule | M |
| W3.5 Trusses | **Built (D334/D364):** a parametric parallel-chord truss with chords, webs and an assembly, joint coordinates, and point loads at joints | M |
| W3.6 Steel connections | **Built (D336/D365):** bolted and welded connection assemblies with a plate, bolts or a weld bead, and bolt-shear, plate-bearing or weld design checks with stored utilisation | L |
| W3.7 Precast | **Built (D337/D366):** erection marks, segmented column pieces, joint plates, a precast schedule, splits of placed columns/walls/beams, lifts and shop-drawing sheets | L |

**Closed when:** a beam, a column, a slab and a foundation carry rebar with covers and hooks; a bar
schedule and bending detail print on a sheet; IFC exports to a structural checker; a truss and a
steel connection place, schedule and draw.

**Depends on:** W1 for families; G4 reuse scan. **Main files:** new `python/kimbim/rebar.py`,
`python/kimbim/foundations.py`, `python/kimbim/trusses.py`, `python/kimbim/connections.py`;
`python/kimbim/structural.py`, `python/kimbim/structanalysis.py`, `python/kimbim/drawgen.py`.

### W6 — MEP depth

**Gap:** P0-7. **Target:** L2 for design and coordination; L1 for fabrication. **Wave:** 3.

**Today:** ports, systems, network walk, duct/pipe/tray sizing, plumbing, drainage, circuits and
panel schedules; a 24-item box catalogue; no fabrication, sprinklers, flex, insulation or separate
spaces/zones.

| Epic | Outcome | Size |
|---|---|---|
| W6.1 MEP families | **Built (D380):** authorable terminals, equipment, fittings and accessories with ports, sizes and design values, merged into the placement catalogue | L |
| W6.2 Flex and insulation | **Built (D297/D315):** insulation on ducts, pipes and trays, and flexible duct/pipe runs as one smooth tessellated segment with ports and optional system membership | M |
| W6.3 Fire protection | **Built (D306/D317):** sprinkler heads with ports, a hydraulic demand, and networks of heads connected by pipe rows into a fire system and zone | L |
| W6.4 Spaces and zones | **Built (D307):** MEP spaces separate from rooms, `IfcZone` groups of spaces and equipment, with app dialogs and agent tools | M |
| W6.5 Fitting losses | **Built (D299/D381/D384):** per-fitting K overrides, project-editable HVAC K values and plumbing fittings allowance, and a unified fitting-loss lookup. Standard coefficient tables for every discipline remain a content/data decision | L |
| W6.6 Fabrication and spools | **Built (D368):** generic round or rectangular fabrication parts, spool assemblies, a grouped BOM and a spool sheet with a detail view and the BOM table | XL |
| W6.7 System drawings | **Built (D374):** single-line and double-line MEP plans, riser diagrams and network schematics as SVG, coloured by system | L |

**Closed when:** an HVAC, plumbing and electrical system built from real families calculates with
fitting losses, includes sprinklers and a zone, produces a coordinated plan and a spool drawing,
and exports to IFC with systems, ports and results.

**Depends on:** W1 and W13. **Main files:** `python/kimbim/mep.py`, `python/kimbim/hvac.py`,
`python/kimbim/plumbing.py`, `python/kimbim/drainage.py`, `python/kimbim/electrical.py`,
`python/kimbim/mepcalc.py`, `python/kimbim/drawgen.py`.

### W9 — Analysis exchange

**Gap:** P1-10. **Target:** L2. **Wave:** 3.

**Today:** own steady-state energy report and own frame solver. No gbXML, COBie, SAF or results
import.

| Epic | Outcome | Size |
|---|---|---|
| W9.1 gbXML | **Built (D289/D301):** export spaces with floors, roofs and exterior walls; import spaces as rooms with areas and heights. Constructions and layered surfaces remain | M |
| W9.2 COBie | **Built (D290/D303/D309):** export Facility, Floor, Space, Type, Component, Attribute, System, Zone, Contact and Document sheets; validate required sheets, columns and keys | M |
| W9.3 SAF | **Built (D296/D302):** export nodes, materials, sections and structural elements; import them back as columns and beams with profiles and materials | M |
| W9.4 Results import | **Built (D291/D300):** import member results from JSON into `KIMBIM_StructuralResult`, list them, and colour members/surfaces with the *Structural results* purpose (red/orange/yellow/green by utilisation) | M |

**Closed when:** a model exports gbXML that opens in an energy tool, exports COBie that validates,
round-trips SAF with a structural tool, and shows an imported result set in the 3D view.

**Depends on:** W3 for structural members. **Main files:** new `python/kimbim/exchange/`;
`python/kimbim/energy.py`, `python/kimbim/structanalysis.py`.

### W2 — Worksharing v1

**Gap:** P0-3. **Target:** L2 for a studio team. **Wave:** 4.

**Today:** Git branches, remotes and merge; live collaboration v0 with an ordered relay,
checkpoints, presence and no permissions ([23](23-live-collab.md)).

| Epic | Outcome | Size |
|---|---|---|
| W2.1 Central session | A project session with a central authority, auth and reconnect. Recommendation (D388): local-first central server, role-based permissions, tokens in the OS keychain; gated by G2 | L |
| W2.2 Worksets | Logical partitions with ownership; default sets by discipline and level | L |
| W2.3 Element leases | Borrow/return element groups; lease timeout; no lost update | XL |
| W2.4 Sync and offline | Sync with central, offline queue, replay, conflict detection and merge | XL |
| W2.5 Permissions and audit | Roles, per-workset rights, signed operations and an audit log | L |
| W2.6 Worksharing display | Colour by owner, workset, outdated or borrowed; coordination review | M |
| W2.7 Checkpoints and review | Session branches, checkpoint commits, review before merge to the option | M |

**Closed when:** two clients edit different worksets on one central project, see each other's
changes, borrow an element without conflict, work offline and sync without loss; a third client
with read-only rights cannot edit; the audit log reconstructs who changed what.

**Depends on:** G2 (security model), W5 for coordination views. **Main files:**
`crates/kimbim-live/`, `python/kimbim/live_*.py`, `app/src/MainWindow.cpp`, new server code.

### W10 — Cloud and CDE

**Gap:** P1-11. **Target:** L2 for a self-hosted CDE. **Wave:** 4.

**Today:** NicGit, BCF 2.1, self-contained HTML share. No hosted CDE, cloud worksharing or
Navisworks coordination.

| Epic | Outcome | Size |
|---|---|---|
| W10.1 NicGit server | Projects, users, roles, tokens, quotas and audit. Recommendation (D388): local-first server, role-based permissions, tokens in the OS keychain; gated by G2 | L |
| W10.2 Web viewer | Open an IFC/`.nic` version in the browser with levels, selection and properties | L |
| W10.3 Compare and review | Version compare, coloured diff, comments, approvals | L |
| W10.4 Issues | BCF topics, viewpoints, assignees and status in the browser | M |
| W10.5 Desktop integration | Publish, open from URL, pull, push and live session join | M |
| W10.6 Operations | Backup, upgrade, metrics, self-host guide and a hosted reference deployment | M |
| W10.7 Model coordination | Federated linked models, cross-link clash, viewpoints and BCF issues; native NWC stays open | M |

**Closed when:** a studio hosts NicGit, uploads a model, reviews a version, raises and closes a BCF
issue, approves it, and a desktop client opens and syncs it; a federated clash is reviewed and
raised as an issue; the server is AGPL and self-hostable.

**Depends on:** W2. **Main files:** `python/kimbim/nicgit.py`, `python/kimbim/gitremote.py`,
new `server/` and `webapp/`, `protocol/`.

### W0 — RVT/RFA and CAD exchange

**Gap:** P0-1. **Target:** L2 for exchange. **Wave:** 5, gated.

**Today:** none. IFC only.

**Decision gate G1 comes first.** If the answer is "GPL core only", this gap stays open and the
plan closes it with better IFC mapping instead.

| Epic | Outcome | Size |
|---|---|---|
| W0.1 Decision and licence | SDK choice, legal review, distribution model. Recommendation (D386): open bridge contract first; RVT/RFA needs an Autodesk SDK/agreement; SKP/NWC vendor SDKs | Gate |
| W0.2 Bridge contract | A separate process and an open intermediate format; core detects the bridge | M |
| W0.3 RVT read | Geometry, types, materials, properties, levels and links; sheets where the SDK exposes them | XL |
| W0.4 Revit add-in write | A C# add-in in Revit reads the open intermediate and creates native elements, types, materials and sheets | L |
| W0.5 RFA read | RFA families into `.nicobj`/IFC types with parameters; no RFA write | L |
| W0.6 Round-trip corpus | Revit sample files, expected results and regression tests | L |
| W0.7 Adjacent CAD formats | 3DM import (OpenNURBS); SAT import/export and DGN import when the ODA gate allows; SKP and NWC stay blocked by vendor SDKs | M |

**Closed when:** a Revit 2025 sample opens or links with usable geometry, types, materials and
properties; a Revit add-in imports a NicBim model and creates native elements; a family round-trips
with parameters; the bridge is optional and the GPL core still builds without it; 3DM imports, and
SAT/DGN work when G1 allows them.

**Depends on:** G1. **Main files:** new `bridges/rvt/`, `python/kimbim/ifcexport.py`,
`python/kimbim/links.py`, `app/src/MainWindow.cpp`.

### W11 — Automation depth

**Gap:** P1-12. **Target:** L2 for in-app automation. **Wave:** 5.

**Today:** Python console, `.py` add-ons, agent tools, linear visual scripts.

| Epic | Outcome | Size |
|---|---|---|
| W11.1 Node graph model | **Built (D238/D358):** typed operation nodes, wired inputs, dependency order, positions and cycle refusal | L |
| W11.2 Node editor | **Built (D238/D358):** the app's visual script graph editor edits nodes and wires, with undo through the project history | L |
| W11.3 Custom nodes and packages | **Built (D356):** save a graph as a versioned custom node, list/delete/run it, and export/import a `kimbim-nodes/1` package | M |
| W11.4 Adaptive components | **Built (D342/D349/D359):** families repeated on points with per-point heights, along a curve, on a grid over horizontal or tilted planar faces, and over upward non-planar surfaces | L |
| W11.5 Public API | **Built (D325):** a stable `kimbim.api` with typed helpers, semantic-versioning and deprecation policy, and samples in `docs/26-python-api.md` | M |
| W11.6 Node library | **Built (D357):** massing, room, wall, slab, column, move, set-property, count, drawing and IFC-export nodes plus value/arithmetic nodes | M |
| W11.7 Plugin registry | **Built (D308):** install with a manifest, hash verification, enable/disable, uninstall and listing; remote index and signing remain | M |

**Closed when:** a user builds a graph that places adaptive components on a divided surface, saves
it as a custom node, runs it from the assistant and the CLI, and gets the same result; a plugin
installs, updates and runs from the registry; the public API has reference docs and compatibility
tests.

**Depends on:** W1; G6 (build or integrate editor). **Main files:** new `python/kimbim/nodes.py`,
`app/src/NodeEditor*.cpp`; `python/kimbim/agent/`, `docs/15-scripting.md`.

### W16 — Work planes and sketch mode

**Gap:** [24](24-revit-parity-gaps.md) P1-14. **Target:** L2. **Wave:** 2.

**Today:** D219 moves the cursor and the preview to a free, rotated or tilted plane, but a normal
drawing command still uses the active level. **First slice built (D262/D266):** a sketch is a
worksheet on a level or any picked face — horizontal, tilted or vertical; the view aligns to the
plane, the 2D tools draw in its coordinates, and closed loops become a slab/roof or a panel on the
face. Named planes, Pick Lines, regeneration, openings and wall profiles are built; constraints and model-edge/face picking remain.

| Epic | Outcome | Size |
|---|---|---|
| W16.1 Plane selection | **Built:** level, picked face, named and grid work planes (D262/D266/D268/D281), Pick Lines (D269), elements from faces (D282) and per-view hide/show (D321) | L |
| W16.2 Sketch mode | **Free lines, arcs and rectangles in a plane-aligned view built (D262/D266).** Constraints, dimensions and a dedicated sketch view remain | XL |
| W16.3 Loop to element | **Built:** walls and flat slab/roof on a level, panels on a face, openings through a picked host, ceilings and regeneration on edit (D262/D266/D267/D270), plus wall profiles from drawn sections (D97) | L |
| W16.4 Pick lines and faces | **Built:** 2D shapes convert directly (D265), a horizontal face starts a sketch (D262), Pick Lines traces elements (D269), and a picked vertical face makes a wall while a horizontal face makes a slab or roof (D282) | L |
| W16.5 Wall edit depth | **Built:** curve/straighten (D264), solid cut operations (Edit menu), and split-face/paint regions (D280/D313) | M |

**Closed when:** a wall can be drawn on a sloped roof face and a vertical face; a constrained sketch
loop becomes a slab; Pick Lines creates a wall from an existing edge; a placed straight wall is
switched to curved by radius; a face is split and painted; all export to IFC and regenerate.

**Closed when:** a wall can be drawn on a sloped roof face and a vertical face; a constrained sketch
loop becomes a slab; Pick Lines creates a wall from an existing edge; a placed straight wall is
switched to curved by radius; a face is split and painted; all export to IFC and regenerate.

**Depends on:** W1.2 (the constraint solver is shared). **Main files:** `app/src/Viewport.*`,
`app/src/MainWindow.cpp`, new `python/kimbim/sketch.py`, `python/kimbim/authoring.py`,
`python/kimbim/curved_walls.py`, `app/src/DraftTool.*`.

### W14 — Scale and performance enabler

**Gap:** cross-cutting; not in [24](24-revit-parity-gaps.md) but required for L2 at building scale.
**Wave:** 6 (continuous).

**Today:** `bench-100k` is the release gate; 1M objects is future work ([08](08-future.md)).

| Epic | Outcome | Size |
|---|---|---|
| W14.1 Bench-1m | **Built (D324):** a 1M synthetic fixture and a repeatable benchmark with first-frame, load and decomposition limits (`bench-model-1m`, `bench-1m`) | M |
| W14.2 Partial loading | **Built (D348/D352):** open an IFC filtered by levels, zones or disciplines (architecture, structure, MEP); the viewport streams geometry in mesh chunks | L |
| W14.3 Renderer LOD | **Built (D354/D379/D383):** simplified mode, per-type skip list and repeated-geometry instancing (one representative plus transforms, expanded in `MeshChunk`). GPU-level instancing remains a performance step | L |
| W14.4 Edit latency | **Built (D326):** a repeatable benchmark with budgets for move, property edit, undo and plan regeneration (`pixi run bench-edit`) | M |

**Closed when:** a 1M-object model opens in under 20 s, orbits at 60 fps and edits within the
budget; the benchmark runs in CI on a reference machine.

**Depends on:** nothing; runs beside W1–W10. **Main files:** `tools/bench_100k.py`, `app/src/Viewport.*`,
`crates/kimbim-repo/`, `python/kimbim/records.py`.

## 5. Decision gates

| Gate | Question | Options | Recommendation | Blocks |
|---|---|---|---|---|
| **G1** | How do we exchange RVT/RFA? | A. Optional proprietary reader on ODA BIM plus an optional Revit add-in for write, separate distribution; B. IFC-only with better mapping; C. APS cloud translation | **A** if Revit exchange is a product requirement; otherwise B | W0 |
| **G2** | Do we change "security is not a goal" to support worksharing? | A. Central sessions with auth, worksets, leases and roles; B. keep Git-only and accept the gap | **A**, with AGPL server components. **Partly decided (D399):** roles and approval for protected options ([33](33-organization-policy.md)). Open: live sessions, leases, worksets | W2, W10 |
| **G3** | Build or reuse a 2D constraint solver? | A. SolveSpace `libslvs` (GPL-3); B. FreeCAD `planegcs` (LGPL-2.1); C. build | **A or B after a 2-week spike** | W1 |
| **G4** | Build or reuse rebar logic? | A. Port from Bonsai/IfcOpenShell if present; B. build on IFC entities | **A after a scan; B if no reusable code** | W3 |
| **G5** | What is the CDE? | A. Self-hosted NicGit CDE (web viewer, issues, review); B. optional ACC connector | **A**; B only for enterprise demand | W10 |
| **G6** | Build or integrate a node editor? | A. Integrate a BSD/Qt node editor; B. build | **A after a spike** | W11 |
| **G7** | How does content scale? | A. In-house core set + manufacturer import; B. partner catalogue | **A**, with B later | W13 |

G1, G2 and G3 must be decided before their waves start. G1 needs legal review; it is not a coding
decision.

## 6. Quality and acceptance

### Parity corpus

One fixture set used by every wave:

- `practice-house.ifc`: two storeys, every architectural element, annotations, sheets.
- `office-block.ifc`: curtain wall, core, stairs, structure, MEP, site.
- `revit-export.ifc` and, when G1 allows, `revit-export.rvt`: a model exported from Revit 2025.
- `families/`: door, window, furniture, MEP, annotation and structural families.
- `expected/`: schedules, sheets, PDFs, DXF and IFC validation results.

Tests run in CI: open, edit, save, reopen, validate, compare, export. A wave is not done until its
corpus tests pass.

### Release gates per wave

| Wave | Gate |
|---|---|
| 1 | A 200-sheet documentation set with filters, key schedules, assemblies, parts, area plans and a site plan, produced without workarounds |
| 2 | A building modelled with hosted families and 300 QA'd objects; IFC validates; drawings regenerate |
| 3 | A multi-discipline sample with rebar, foundations, trusses, MEP systems, sprinklers, gbXML/COBie/SAF exchange |
| 4 | Two clients workshare a central project; a third reviews it in the browser CDE; audit log complete |
| 5 | RVT round-trip (if G1=A); a node graph with adaptive components runs in UI, CLI and assistant |
| 6 | 1M objects within the performance budget; no P0 data-loss bugs |

### Cross-cutting checks

- IFC schema validation, IDS, web-ifc and xBIM on every export.
- Deterministic records and round-trip on every new entity.
- EN/ES translation check.
- Agent tool coverage: every user action has a tool or an explicit exception.
- App tests for every dialog and tool.
- `pixi run test`, `pixi run golden`, `pixi run interop`, `pixi run bench-100k`.

### Governance

- Each workstream starts with a decision row and its own slice plan.
- Each wave ends with a demo against the parity corpus and a written status in this document.
- [24](24-revit-parity-gaps.md) is updated when a gap changes level.
- A gate is closed only by a written decision in [decisions.md](decisions.md), not by a code branch.
- Content and interop have named owners; they are not "everyone's side task".

## 7. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| RVT licence is unavailable or incompatible with GPL | P0-1 stays open | Decide G1 early; keep the IFC path strong; isolate any bridge |
| Worksharing distributed consistency | Lost edits, corrupt models | Lease protocol, idempotent operations, replay tests, checkpoints |
| Family solver is harder than expected | W1 slips, W3/W6/W8 blocked | Spike G3 first; ship reference planes and dimensions before full constraints |
| Rebar code is wrong or incomplete | Structural drawings are unsafe | Port tested code if possible; bar-shape library with regression tests; design-aid disclaimer |
| MEP fabrication content is proprietary | W6.6 stalls | Generic IFC fabrication parts; L1 target; partner content later |
| Content programme is underestimated | Families exist but nobody has objects | Dedicated content owner; QA pipeline; manufacturer import |
| Performance regresses | Large projects unusable | W14 budgets in CI; no wave merges without benchmarks |
| Scope creep from "all gaps" | Nothing ships | Waves with exit criteria; each workstream has a slice plan and a stop rule |
| Autodesk changes Revit/IFC behaviour | Interop breaks | Corpus with real Revit exports; versioned fixtures; contract tests |

## 8. First 90 days

These tasks can run in parallel. They do not depend on the Friday demo.

| # | Task | Output | Size |
|---|---|---|---|
| 1 | G1 brief | RVT options, licence cost, GPL analysis, recommendation | S |
| 2 | G2 threat model | Worksharing roles, leases, server auth, AGPL boundary | S |
| 3 | G3 solver spike | `libslvs` vs `planegcs` vs build; prototype constraints | M |
| 4 | G4 rebar scan | What Bonsai/IfcOpenShell already provides; port list | S |
| 5 | Parity corpus v1 | House + office fixtures, expected outputs, CI job | M |
| 6 | W5.1 filters | Schedule filters with AND/OR and saved criteria | M |
| 7 | W5.2 sort and grouping | Multiple sort keys, headers, totals, itemize | M |
| 8 | W5.3 conditional formatting | Cell colour rules in dialog, sheet and export | S |
| 9 | W4.1 assembly data | Create an assembly and list its members | M |
| 10 | W12.1 room colour schemes | Colour/hatch by room parameter with a legend | M |
| 11 | W7.1 property lines | Parcel lines, area and tags on a site plan | M |
| 12 | W14.1 bench-1m | 1M fixture and baseline numbers | M |

After 90 days the programme should have: four decisions, a parity corpus in CI, and the first
documentation-depth features shipped. Wave 2 starts only when G3 is decided.

W5.1–W5.3 are built and tested (D261): schedule filters, sorting/grouping and conditional formatting,
with sheet, PDF, XLSX and agent support. The detailed slice plan is in
[2026-12-07-revit-wave-1-schedules](superpowers/plans/2026-12-07-revit-wave-1-schedules.md).

## 9. What stays open

These are not closed at L2 even if every wave ships:

- **Autodesk Construction Cloud service parity.** NicGit CDE is the equivalent, not the same service.
- **Native Navisworks/NWC coordination.** NicBim coordinates through IFC links, clash and BCF, not NWC files.
- **SketchUp `.skp` import.** It stays blocked by Trimble's SDK and licence, as in [21](21-gap-checklist.md).
- **Dynamo package ecosystem compatibility.** NicBim gets a node graph and a Python API, not
  Dynamo's package market.
- **Revit add-in binary compatibility.** NicBim plugins are Python/API-based; they are not .NET
  Revit add-ins.
- **Certified or stamped calculations.** Every engineering result stays a design aid.
- **Every manufacturer and every Revit family template.** Content is a programme, not a finite task.
- **Exact UI parity.** Workflows matter; buttons do not.
- **RVT/RFA**, if G1 chooses IFC-only.

## 10. Programme size

| Workstream | Size |
|---|---|
| W5 schedules and views | L |
| W4 assemblies and parts | M |
| W12 area and annotation | M |
| W7 site | M |
| W1 families | XL |
| W13 content | ongoing |
| W8 envelope depth | L |
| W3 structural detailing | XL |
| W6 MEP depth | XL |
| W9 analysis exchange | M |
| W2 worksharing | XL |
| W10 cloud CDE | XL |
| W0 RVT and CAD exchange | XL |
| W11 automation | XL |
| W16 work planes and sketch | L/XL |
| W14 scale | L |

**This is a multi-year programme.** The first usable architecture release is Waves 0–2. The full
multi-discipline and platform programme is Waves 3–6. With one engineer, plan years; with a team of
four, still multiple years, because W1, W2, W3, W6, W10, W11 and W0 are each XL. The wave order is
the commitment; dates are not.
