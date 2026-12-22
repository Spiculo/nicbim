<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# 24 — Revit parity: an honest gap analysis

**Status: analysis, 2026-12-07.** This document answers one question: does NicBim have feature
parity with Revit, and which core features are missing? It is a planning input, not a commitment.
The closure plan is [25](25-revit-gap-closure-programme.md).

## Verdict

**No.** NicBim does not have feature parity with Revit, and full parity is an explicit non-goal
([00](00-vision-and-scope.md): "Reproducing Revit/ArchiCAD feature-for-feature"). NicBim covers the
core architectural workflow and a broad documentation workflow. Revit is a multi-discipline platform
with a family ecosystem, native file exchange, worksharing and twenty years of edge cases.

The useful question is not "are we equal?" but "which Revit workflows block a practice from using
NicBim?" This document ranks those.

## Why the current checklist can look like parity

[21](21-gap-checklist.md) reports **233 done, 0 deferred, 3 blocked**. That is accurate against
[14](14-tool-inventory.md), but the inventory is Archicad-shaped: it was written from the owner's
Archicad background, with Revit as a secondary column.

Several Revit-core rows are **absent from the inventory entirely**. A text search of doc 14 returns
zero matches for each of:

`RVT`, `workset`, `central model`, `rebar`, `assembly`, `parts`, `key schedule`, `scope box`,
`shared parameter`, `type catalog`, `gbXML`, `COBie`, `property line`, `matchline`, `legend view`,
`colour scheme`, `adaptive component`, `fabrication`.

So "233 done" means "the Archicad-shaped checklist is done". It does not mean Revit parity.

## What NicBim already covers

These are real and tested, not checkboxes:

- Architectural modelling: layered/curved/slanted walls, slabs, roofs, stairs, railings, ramps,
  curtain walls, ceilings, columns, beams, grids, rooms, terrain, pads, MEP runs.
- Documentation: plans, sections, elevations, details, 3D documents, worksheets, drafting, fills,
  underlays, dimensions, tags, keynotes, revision clouds, sheets, title blocks, schedules, PDF/SVG/
  DXF/DWG output.
- Data: IFC4/IFC2X3/IFC4X3, types, materials, composites, classifications, properties, quantities,
  IDS checks, schema validation, clash checks.
- Versioning: native Git history, branches, diff, three-way merge, milestones, object history,
  design options as branches, import reconciliation. Revit has no direct equivalent.
- Visualisation: shaded styles, sun and shadows, ray tracing, path tracing, walkthroughs, point
  clouds.
- Automation: Python console, `.py` add-ons, agent tools, linear visual scripts.

That is a strong architectural product. It is not the whole of Revit.

## Core gaps, ranked

### P0 — blocks adoption in a Revit office

| # | Area | Revit | NicBim today | Why it matters |
|---|------|-------|--------------|----------------|
| 1 | Native file exchange | Reads and writes `.rvt`; loads `.rfa` families; links Revit models | IFC only. No RVT, RFA, NWC, DGN, SAT or 3DM exchange | A practice cannot open, link or hand over Revit files. IFC is lossy and one-way in practice. This needs a commercial SDK or Autodesk agreement, not just code |
| 2 | Families and content | Family Editor: reference planes, constraints, dimensions, type/instance parameters, shared parameters, nested families, type catalogs, hosted and face-based families, annotation and MEP families, LOD | `.nicobj`: parameters, formulas, parts, anchors, repeats, nested `use`. No constraint solver, no reference planes, no hosted families, no shared parameters, no type catalogs, no authorable MEP/annotation families, no LOD. **28 bundled objects**, 24 MEP catalogue items | Content is how Revit practices work. A small object library and a JSON-tree editor do not replace a family ecosystem |
| 3 | Worksharing | Central model, local copies, worksets, element borrowing, Sync with Central, worksharing display, coordination review | Git branches, remotes and merge; live collaboration is **v0** (ordered relay, checkpoints, no permissions, no full P2P) ([23](23-live-collab.md)) | Teams expect concurrent editing with element-level ownership. Git is excellent for review and history, but it is a different workflow |
| 4 | Structural detailing | Rebar, rebar sets, area/path/fabric reinforcement, hooks, bend schedules, foundations (isolated, wall, slab), trusses, steel connections, precast | Frame analysis with loads, combinations and EN 1993/1995 checks, but **no rebar, foundations, trusses or connections** | Revit Structure is a separate discipline. Analysis without detailing cannot produce structural drawings |
| 5 | Assemblies and parts | Assemblies with assembly views, schedules, sheets and BOMs; Divide Parts; parts schedules; shop drawings | Groups and models. **Assemblies built (D273):** group a selection into an `IfcElementAssembly`, list members and quantities, delete keeping members. **Divide Parts built (D274):** walls split by length and slabs/roofs into strips as `IfcBuildingElementPart`, with merge restoring the original body. **Assembly views built (D277):** plan detail, section and 3D view per assembly, stored on it. **Parts workflow built (D278):** a Parts schedule, part tags, original-element link, merge and a parts/original display toggle. **Assembly BOM and part marks built (D279).** Shop-drawing sheets and PDF/DXF output remain | Prefabrication, panelisation and shop drawings are core Revit workflows |
| 6 | Schedules and view control | Filters, user sorting/grouping, conditional formatting, key schedules, embedded schedules, multi-category schedules, itemize controls; scope boxes, matchlines, view breaks, annotation crop, general legend views | Fields, formulas, filters, sorting/grouping with headers and subtotals, conditional formatting, merge, totals, CSV/XLSX; view templates, override rules, crop, view range. **Key schedules, embedded schedules, scope boxes, matchlines, view breaks, annotation crop and general legend views remain** | This is daily documentation productivity at building scale |
| 7 | MEP depth | Connector-based systems, spaces and zones, flex duct/pipe, insulation and lining, sprinklers and fire protection, fabrication parts and spooling, full fitting/accessory families, panel schedules | Ports, systems, network walk, duct/pipe/tray sizing, plumbing, drainage, electrical circuits and panel schedules; a **24-item box catalogue**; no fabrication, sprinklers, flex, insulation or separate spaces/zones | NicBim's calculations are credible, but the content and fabrication workflow are not a Revit MEP replacement |

### P1 — important, but not always a first blocker

| # | Area | Revit | NicBim today |
|---|------|-------|--------------|
| 8 | Site | Property lines, toposolid subregions, grading, site components | Terrain mesh, building pads, cut/fill, kerbs, planting, road markings, parking. **No property lines, subregions or grading tools** |
| 9 | Curtain, roof and stair depth | Curtain panel patterns, mullion profiles, curtain systems by face; roofs by extrusion, fascia, soffit, gutter; multistory stairs, stair by component, railing profiles and terminators | Uniform-grid curtain walls with per-bay panels; roofs by footprint with per-edge slopes; straight/L/U/spiral stairs and path railings. **No custom panel patterns, mullion profiles, roof fascia/soffit, or multistory stair tools** |
| 10 | Analysis exchange | gbXML, COBie, structural analysis exchange (SAF), EnergyPlus/Insight, external results import | Own steady-state energy report and own frame solver. **No gbXML, COBie, SAF or results import** |
| 11 | Cloud and CDE | Autodesk Docs/BIM 360, cloud worksharing, model coordination, Navisworks, issues | NicGit, BCF 2.1, self-contained HTML share. **No hosted CDE, cloud worksharing or Navisworks coordination** |
| 12 | Automation | Dynamo node graphs, adaptive components, the Revit API and a large add-in market | Python console, `.py` add-ons, agent tools, **linear** visual scripts. **No node graph, no adaptive components, no large add-in API surface** |
| 13 | Annotation and area detail | Room colour schemes, area boundaries and area tags, spot coordinates, material tags, model/symbolic lines, split face and paint | Room stamps, tags, dimensions, keynotes. **Spot coordinates and material tags built (D271); room colour schemes built (D272):** plans fill each room by name or number, with a colour picker. **Key schedules built (D275).** **Area boundaries and tags built (D276):** closed polylines mark gross/rentable areas, tags follow them and the area plan totals each scheme. **Face paint built (D280):** a picked planar face gets a thin material plate. **Model lines built (D283):** 2D lines convert to 3D model lines drawn in the viewport. Symbolic lines and split-face regions remain |
| 14 | Work planes and sketch mode | Named/reference planes; set a work plane by level, grid, name or face; sketch mode with constraints, pick lines/faces and closed loops; convert a sketch to a wall, slab, roof, ceiling or opening | **First slice built (D262/D266/D267):** a sketch is a worksheet on a level or any picked face — horizontal, tilted or vertical; the view aligns to the plane, the 2D tools draw in its coordinates, and closed loops become a slab/roof, a panel on the face, an opening through the picked host or a ceiling. **W16.5 first part built (D264):** curve a placed straight wall by radius and straighten it again. **W16.4 first part built (D265):** selected 2D lines/loops on any level or worksheet convert directly to walls/slab/roof. **Named work planes built (D268):** save a plane from a face, list and delete it, and start a sketch on it. **Pick Lines built (D269):** trace selected walls, slabs, roofs and other elements onto the sketch. **Regeneration built (D270):** update a sketch after its lines change. **Cut Geometry is built as solid operations (Edit › Solid cut/intersection/union, D-new); wall profiles are built too (save a closed shape as a profile, then choose it in Properties › Geometry › Profile). Grid planes built (D281). **Elements from picked faces built (D282):** a vertical face makes a wall along its base, a horizontal face a slab or roof. Constraints and split-face regions remain** | This is the missing link between 2D drawing and 3D modelling |

## Present but shallow

Some rows are "done" in the narrow sense but not at Revit depth. These are the most likely to
disappoint a Revit user after the first week.

| Feature | What exists | What is missing versus Revit |
|---|---|---|
| Area plans | Gross and rentable area report (`areas.plan`, D182) | Area boundary lines, area tags, area schemes, colour fills |
| Legends | Automatic renovation/override legend on sheets | General legend views with placed symbols, text and schedules |
| Rooms | `IfcSpace` rooms with stamps, areas and schedules | Room colour schemes, room separation lines, volume computation controls |
| Structural analysis | Frame solve, loads, EN combinations, utilisation and deflection | External analysis results, design-code breadth, connection design |
| Design options | Branches and Combine options | In-file design options with per-option visibility in one model |
| Visual programming | Linear visual scripts in project settings | Wired node graph (Dynamo), custom nodes, package ecosystem |
| MEP sizing | Equal-friction ducts, water/drainage, circuits and panels | Full system design, fittings pressure loss, fabrication, fire protection |
| Rendering | Built-in ray/path tracing, sun studies, walkthroughs | Cloud render farm (rarely a blocker) |

## Where NicBim is ahead

Do not lose these while chasing Revit:

- **Version control**: object-level diff, branches, merge, milestones, object history, review.
  Revit has backups and add-ins, not this.
- **Open format**: IFC-native, deterministic export, schema validation, no proprietary lock-in.
- **All-in-one**: modelling, documentation, rendering and automation in one GPL application.
- **Local-first and cross-platform**: Windows, Linux and macOS; no subscription.
- **Open automation**: Python console, add-ons and agent tools without a closed API.

## Recommended sequence

Full parity is not worth chasing. Pick a target and close the gaps that target actually needs.

### If the target is a small architecture practice

1. **Schedules and view control**: filters, conditional formatting, key schedules, user sort,
   scope boxes, matchlines, annotation crop, legend views. Self-contained, no external SDK, high
   daily value.
2. **Assemblies and parts**: assembly views, schedules and BOMs; Divide Parts. Medium size,
   strong documentation value.
3. **Family system v2**: hosted families, reference planes and constraints, shared parameters,
   type catalogs, annotation families. Large, but it unlocks content.
4. **RVT link/import**: decide the commercial SDK route first (ODA BIM or Autodesk). Without it,
   NicBim stays a parallel tool, not a replacement.
5. **Site**: property lines, subregions, grading.
6. **Content**: a real library programme (manufacturer objects, MEP fittings, structural sections,
   annotation families).

### If the target is multi-discipline

Add, in order: rebar and foundations, trusses and steel connections, MEP fabrication and fire
protection, gbXML/COBie/SAF exchange, then worksharing v1.

### If the target is enterprise

Worksharing with element ownership and permissions, cloud/CDE integration, Navisworks/model
coordination, and RVT exchange come before modelling depth.

## Not worth chasing

- Photorealistic cloud rendering as a service.
- A Dynamo-compatible node editor from scratch.
- Every Revit annotation and family template.
- Exact UI parity. The workflows matter; the buttons do not.

## How this was checked

- Read [00](00-vision-and-scope.md), [07](07-roadmap.md), [14](14-tool-inventory.md),
  [21](21-gap-checklist.md) and [23](23-live-collab.md).
- Searched the application and Python sources for Revit-specific features (`rebar`, `workset`,
  `assembly`, `key schedule`, `scope box`, `gbXML`, `COBie`, `RVT`, `shared parameter`,
  `type catalog`, `property line`, `fabrication`, and others). Absence in the source is evidence;
  partial implementations may still exist under different names.
- Counted bundled objects (28) and MEP catalogue entries (24).
- Read the object, schedule, MEP and structural analysis modules for depth.

Revit feature claims come from general product knowledge of Revit 2025/2026. Check current
Autodesk release notes before relying on a single row.
