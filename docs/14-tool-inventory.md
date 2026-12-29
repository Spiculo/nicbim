<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# 14 — Tool inventory: what architects get elsewhere, and what NicBim still lacks

A checklist of the tools that mainstream BIM and CAD apps give architects, with NicBim's status for each.
Use it to pick the next slices. [04](04-app-features.md) stays the source of decided priorities; this document is
wider and lists tools 04 does not mention yet.

**Status as of `main` (2026-11-03, after D112–D232).**

## How to read it

**Has** shows which apps have the tool:

| Code | App | Notes |
|------|-----|-------|
| **AC** | Graphisoft Archicad (28/29) | Main reference: the owner's background |
| **RV** | Autodesk Revit (2025/2026) | |
| **VW** | Vectorworks Architect (2025/2026) | |
| **BB** | Bonsai (BlenderBIM) / IfcOpenShell | Open source, IFC-native, so code may be reusable ([06](06-reuse-and-licensing.md)) |
| **AL** | Allplan | Listed only where it adds something |
| **SU** | SketchUp | Listed only where it adds something |

**NicBim**: ✅ done · 🟡 partly done · ⬜ not started · 🔮 deliberately left for later ([08](08-future.md)).
**Pri** is the priority from [04](04-app-features.md) where 04 gives one. `new` means 04 does not list the tool yet, so it needs a priority.

The **Has** column comes from general knowledge of each product. It was not checked against each vendor's current
release notes, so check before relying on a single cell.

This inventory is Archicad-shaped. Revit-only workflows that it does not list (RVT/RFA exchange, families with
constraints, worksharing, rebar and foundations, assemblies and parts, key schedules, scope boxes, gbXML/COBie)
are covered in [24](24-revit-parity-gaps.md).

---

## 1. Project and files

| Tool | Has | NicBim | Pri | Notes |
|------|-----|--------|-----|-------|
| Open / save IFC | AC RV VW BB | ✅ | P0 | IFC4; IFC2X3 opens, edits and saves (Duplex and Clinic corpus files; `test_e2e`, `test_levels`, `test_dxf`) |
| Installer / portable build | AC RV VW | 🟡 | P0 | `pixi run -e pack package` writes a relocatable `dist/NicBim` (app, Python, runtime); `pixi run check-package` launches it with pixi removed and exports the sample sheet. D139: `kimbim setup associations [--exe PATH] [--print|--remove]` adds per-user `.nic`/`.ifc` associations (HKCU registry on Windows, a `kimbim.desktop` + MIME package + `xdg-mime` on Linux). D144: `kimbim install [--source dist/NicBim] [--dest PATH] [--force] [--dry-run]` copies the portable build to the user's application folder, writes an install marker and wires the associations; `kimbim uninstall` removes only a marked installation and its associations. D145: `kimbim sign --certificate owner.pfx [--password|KIMBIM_SIGN_PASSWORD] [--verify] [--dry-run]` wraps signtool/osslsigncode; the certificate is the owner's, nothing is bundled and nothing is signed automatically |
| New project | all | ✅ | P0 | IFC4 in mm, levels |
| Project templates (units, levels, types, views, title blocks) | AC RV VW | ✅ | P0 | D72: office templates (File › New from template, Save as template) |
| Autosave, crash recovery | AC RV VW | ✅ | P0 | D72: recovery copies on a timer, offered again after a crash; D235: an operation log replays the steps since the last copy ([03](03-versioning.md)) |
| Recent projects | all | ✅ | P0 | File › Recent files |
| Open or import by dropping files on the window | AC RV VW SU | ✅ | new | D227: a `.nic`/`.ifc` (or a project folder) opens; DXF/DWG/PDF/PNG/JPEG become an underlay; OBJ/STL/PLY/COLLADA/glTF/FBX import as a mesh; XYZ/PTS/LAS/LAZ/E57 as a point cloud |
| Imperial units, unit preferences | all | ✅ | P0 | D108: project length units m/cm/mm/**ft/in** and areas m²/cm²/mm²/**ft²/in²**, in Project settings, every length/area field and format; the model stays in metres |
| Project info (address, client, number) used in title blocks | AC RV VW | ✅ | new | Slice 16: *File › Project info…*, in IFC fields (D63) |
| Survey point, project base point, georeferencing | AC RV VW BB | ✅ | P2 | D115: File › Georeferencing... (eastings, northings, height, rotation, scale, projected CRS and true north; `IfcMapConversion`/`IfcProjectedCRS`) |
| Story settings (levels table: edit heights, insert/delete) | AC RV | ✅ | P0 | D79: Model › Levels..., one undo step; elements follow. D123: imported storeys without a Name are numbered "Level 1", "Level 2"... in the level list and plan tabs |
| Purge unused types/materials | RV VW BB | ✅ | new | D96: Graphics › Purge unused materials (surfaces, materials, composites); D115: Model › Purge unused types |

## 2. Viewing and navigation

| Tool | Has | NicBim | Pri | Notes |
|------|-----|--------|-----|-------|
| Orbit, pan, zoom, fit all | all | ✅ | P0 | D48 preset |
| Plan view and 3D view | all | ✅ | P0 | P / 3 |
| View cube | RV VW BB | ✅ | P0 | D76: OCCT AIS_ViewCube, home button, drag to turn |
| Preset views (front, back, sides, isometric) | all | ✅ | P0 | D76: View › Views, Alt+1…Alt+0 |
| Perspective camera | all | ✅ | P0 | D76: View › Perspective (Shift+P), per view |
| Touchpad navigation | all | ✅ | P0 | D89: two-finger scroll pans, Shift orbits, pinch zooms; scroll preference |
| Walk / fly mode | AC RV VW SU | ✅ | P2 | D152: View > *Walk mode* (Shift+W): first-person perspective at the current camera, WASD/arrows move, Q/E or PageUp/PageDown fly up/down, Shift runs, drag looks, Esc exits; a plan view refuses it and switching views stops it |
| Hide, isolate, show all (per element, per level) | all | ✅ | P0 | |
| Hide / isolate by class or type | all | ✅ | P0 | View › Hide / Isolate selected (I); Edit › Select all of this class / Select similar first |
| Plan cut height | AC RV VW BB | ✅ | P1 | Slider beside the view |
| Poché on cut elements | AC RV VW | ✅ | P1 | D96: fill from the building material; composites cut layer by layer |
| Section box | AC RV VW BB | ✅ | P0 | D217: the box is six named cut planes (X/Y/Z min/max) with the standard cut-plane handle; each face drags along its normal, the top face is selected when the box is turned on, and View > *Section box* adds/removes all six |
| Free clipping planes, several at once | AC RV BB | ✅ | P0 | D95: the Cut planes panel (several, oblique, flip, offset) |
| Saved views (layers, level, plan/3D, cut) | AC RV VW BB | ✅ | P1 | D57 |
| Lines-only / hidden-line display | all | ✅ | — | L |
| Visual styles: shaded, textured, sketch, X-ray | all | ✅ | new | D96: shaded, textured, white model, lines only; D206: *Sketch style* (paper surfaces and dark contours) and *X-ray* (see-through surfaces) in the View menu |
| Shadows and sun position | AC RV VW SU | ✅ | new | D96: View › Sun shadows, View › Sun... (azimuth/altitude or place, date, time), White model |
| Hover info (name, type, level) | AC RV VW | ✅ | — | |
| Colour by property, class or type | AC RV VW BB | ✅ | P1 | D73 override rules (property, class, kind, layer, material) |
| Show multiple levels at once (ghost story / underlay) | AC RV VW | ✅ | new | D98: View › Trace reference (level below or above, snappable); Level above/below Ctrl+Up/Down |
| Split views / several windows side by side | AC RV VW | ✅ | new | D153: View > *Split view side by side* (Ctrl+\) opens another viewport of the active 3D or plan view in a new area beside it; the new view copies the camera/plan and cuts and keeps them independently. Drawings and sheets are not split |
| Navigator / project browser (tree of views, sheets) | AC RV VW | ✅ | new | D163: Model tree, levels and views; a *Sheets* heading lists every sheet (number and title), double-click or *Open* opens it. Drawings and other views stay in their own panels |
| Right-click (context) menu in the view | all | ✅ | new | D227: a right click without a drag selects the element under the cursor and offers its commands (properties, zoom, move/rotate/mirror/copy, select similar, hide/isolate, group, lock, pick up/inject, delete); with nothing selected, paste/show all/fit all; *Repeat* on top |

## 3. Selection

| Tool | Has | NicBim | Pri | Notes |
|------|-----|--------|-----|-------|
| Click, Ctrl/Shift add and toggle | all | ✅ | P0 | |
| Box selection (visible only; Alt goes through) | all | ✅ | P0 | D52 |
| Crossing vs window box (direction decides) | RV VW SU | ✅ | new | D78: right to left crosses (dashed band) |
| Select similar (same type or class) | AC RV VW BB | ✅ | P0 | D78: Ctrl+Shift+A (type), Select all of this class |
| Find & Select / query (by property values) | AC RV VW BB | ✅ | P0 | D78: Ctrl+F panel; class, kind, type, property, layer, level, status, material; AND/OR; saved criteria |
| Selection sets (saved selections) | AC VW BB | ✅ | new | D78: in the project settings (versioned) |
| Marquee (area selection for 2D export or editing) | AC | ✅ | new | D155: Edit > *Marquee selection* makes a dragged rectangle a crossing selection that includes every touched element, hidden ones too (left-drag, or the same through mode used for 2D export); the ordinary box behaviour returns when it is off |
| Magic wand (pick a shape from existing lines or edges) | AC VW | ✅ | new | D84/D165: Model > *Fill from selected shape* fills a selected closed polyline, circle or fill (magic wand); the Fill tool's Alt+click fills the closed shape around the click (`fill_at`) |
| Tab cycling through overlapping elements | RV AC | ✅ | new | D89: Tab / Shift+Tab, the click selects the highlighted one |

## 4. Editing tools (general)

| Tool | Has | NicBim | Pri | Notes |
|------|-----|--------|-----|-------|
| Undo / redo | all | ✅ | P0 | |
| Undo history (named steps, jump back several) | AC RV VW SU | ✅ | new | D227: the Undo history panel lists each step by the command or tool that made it; a click undoes or redoes to just after that step (`undo_history`, `undo_steps`, `redo_steps`) |
| Repeat last command | AC VW SU | ✅ | new | D227: Edit > *Repeat last command* (Ctrl+Shift+R) and the right-click menu's first item |
| Nudge the selection with the arrow keys | RV VW SU | ✅ | new | D227: 10 mm a press, Shift 100 mm, one *Nudge* undo step each |
| Move, drag to move | all | ✅ | P0 | Joined walls follow; Ctrl detaches (D54) |
| Rotate | all | ✅ | P0 | |
| Stretch / extend a wall end | all | ✅ | P0 | |
| Copy / paste in the project | all | ✅ | P0 | Slice 17 (Ctrl+C / Ctrl+V onto the active level) |
| Duplicate, drag a copy (Ctrl+drag) | all | ✅ | P0 | Slice 17 (Ctrl+D, Ctrl+drag) |
| Copy to another level | AC RV | ✅ | P0 | |
| Mirror | all | ✅ | P1 | Slice 17 (Ctrl+M; Ctrl mirrors a copy) |
| Array: linear, rectangular, polar | all | ✅ | P1 | Slice 17: linear and polar (Ctrl+U); D115: rectangular grid (nx by ny, the original in the first cell) |
| Offset (parallel copy) | all | ✅ | new | Slice 17: walls (parallel copy), slabs (grow/shrink) |
| Trim, extend to boundary, split, join | all | ✅ | new | D80: walls and beams (split, trim/extend to an element, a grid line or a corner, join/merge, unjoin; Shift+S, Shift+T, Shift+J). D98: curved walls split; D191: 2D lines trim/extend, split and corner, and curved walls trim/extend on their arc |
| Align (to an edge or face) | RV VW | ✅ | new | D154: Edit > *Align...* aligns the selected elements on X, Y or Z at their minimum, maximum or centre, to the selection combined bounds (or a reference element through `editing.align_elements`/`elements.align`); one undo step |
| Elevate (change vertical position) | AC RV | ✅ | P2 | D159: Edit > *Elevate...* moves the selection up or down by a distance without changing its plan position (hosted doors/windows follow); the `move_elements` `dz` path |
| Resize / scale | AC VW SU | ✅ | new | D98: Edit › Resize (about the selection's middle) |
| Pick up and inject settings (eyedropper / match properties) | AC RV VW | ✅ | new | D97: Edit › Pick up / Inject settings (Ctrl+Alt+C / V) |
| Edit by polygon points (add, move, delete vertices; curve an edge) | AC RV VW | ✅ | new | D98: Stretch tool on slabs and 2D shapes: move, add at an edge's middle, Ctrl+click delete; D218: Alt+click an edge's middle to curve/straighten it (drafting polylines/fills and slabs), with bulges stored and arcs tessellated for bodies, areas and drawings |
| Solid element operations (subtract, intersect, add) | AC RV VW | ✅ | new | Edit > *Solid cut*, *Solid intersection* and *Solid union* take the selected elements (target first, then one or more tools) and run `kimbim.solids.boolean_elements`, which folds `IfcBooleanResult` DIFFERENCE/INTERSECTION/UNION in the target's Body representation (one undo step). `kimbim.solids.boolean_batch` applies one operation to several targets with the same tools, also one undo step. Edit > *Solid operation on selection sets...* picks a saved target set, a tool set (or the current selection) and an operator, then runs that batch; named sets are managed in Find & Select |
| Lock / pin elements | AC RV VW | ✅ | P2 | D160: Edit > *Lock selection* / *Unlock selection* writes `KIMBIM_Lock` (`Locked`); locked elements refuse moves, deletes, align/resize/offset/fillet and dimension edits until unlocked; agent `elements.lock` |
| Group / ungroup | AC VW SU | ✅ | P1 | D162: Edit > *Group* / *Ungroup* stores a `KIMBIM_Group` id (agent `elements.group` / `elements.ungroup`); moving or deleting one member moves/deletes the whole group. Models (D58) remain the repeated-unit tool |

## 5. Input aids

| Tool | Has | NicBim | Pri | Notes |
|------|-----|--------|-----|-------|
| Snapping (endpoint, midpoint, on element, grid) | all | ✅ | P0 | |
| Ortho / angle steps | all | ✅ | P0 | 15° steps, Shift = ortho |
| Typed lengths | all | ✅ | P0 | |
| Typed angles | all | ✅ | P0 | D89: the tracker's angle box (`<`), locks the direction |
| Typed sums, units and feet-inches | AC RV VW | ✅ | new | D228: `3.6/2`, `1200+150`, `3600mm`, `12'`, `5'6"`, `5'-6 1/2"` in the tracker, the length box, drafting input and every length field (`LengthSpinBox`, in the project's unit) |
| Object-snap and ortho toggles | all | ✅ | new | D227: View > *Object snaps* (F3) and *Ortho* (F8; Shift then frees it), also as status-bar buttons |
| Coordinate input (absolute and relative x, y; polar) | AC VW | ✅ | new | D89: tracker beside the cursor in every point tool; Tab between boxes, `a`/`#` absolute |
| User origin for typed coordinates | AC VW | ✅ | new | D233: View > *Set user origin* clicks where typed absolute x, y are measured from (a project setting); *Reset user origin* |
| Guide lines, temporary references, inference lines | AC VW SU | ✅ | new | D89: temporary guides (rest 0.5 s on a snap point), extensions and parallels; D202: permanent guide lines in the project settings, added/cleared from the View menu and snapped like grid lines |
| Snap to perpendicular, tangent, intersection, wall faces | all | ✅ | P0 | D89: intersections and parallels; D188 adds **tangent** snapping: `snap_data` publishes the drafting circles' centres and radii and the snapper returns the tangent points from the previous point (closest within tolerance). Wall-face snapping is the dimensions' option (Slice 15) |
| Work planes (custom drawing planes) | AC RV VW SU | 🟡 | P0 | D219: free work plane at a user height, plan rotation and a tilt (0–85°)/bearing (0–360°); the viewport intersects the view ray with that plane for the cursor and the preview follows its elevation. **A created model element still goes on the active level** in normal drawing. W16 adds a plane-aligned sketch view for any picked face (D262/D266/D268): level, horizontal, tilted or vertical; drawing tools write in the plane's coordinates; closed loops become a panel on that plane. **Named work planes (D268):** save a plane from a picked face or a grid axis (D281), list and delete it, and start a sketch on it. **Pick Lines (D269):** trace selected walls, slabs, roofs and other elements onto the active sketch. **Regeneration (D270):** update a sketch after its lines change and the converted elements rebuild in one undo step. Cut Geometry is built as solid operations (Edit › Solid cut/intersection/union). Constraints, Pick Faces for element creation and per-view plane storage remain |
| Sketch on a level or face | AC RV VW | ✅ | P1 | D262/D266/D267 (W16 first slice): *Model › New sketch...* creates a worksheet on a level or on a picked face (horizontal, tilted or vertical). Every 2D tool works in the plane's coordinates. *Model › Convert sketch...* turns lines into joined walls, arcs into curved walls, and closed loops into a slab, a flat roof, a panel on the face, an opening through the picked host or a ceiling (horizontal sketch), in one undo step. Tilted/vertical walls, constraints and model-edge/face picking remain |
| Tool presets / favourites (saved tool settings) | AC VW | ✅ | new | D97: the Favourites button in the tool strip, kept in the project |

## 6. Building elements

| Tool | Has | NicBim | Pri | Notes |
|------|-----|--------|-----|-------|
| Walls: straight, layered, L/T joins | all | ✅ | P0 | |
| Walls: curved | all | ✅ | new | D97: Wall tool › Curved (3 points), layered, doors/windows, stretch, split, fillet, mitred joins with straight and curved walls |
| Walls: curve a placed wall / straighten | AC RV VW | ✅ | P1 | D264 (W16.5 first part): *Model › Curve wall...* curves one straight wall by a radius and side; *Model › Straighten wall* returns it to the straight line between its ends. Keeps type, height, reference line, layer, renovation status, group, property sets and joins. Walls with doors/windows are refused for now |
| Convert selected 2D shapes to walls/slab/roof | AC RV | ✅ | P1 | D265 (W16.4 first part): select drafting lines, polylines, arcs, circles or fills on a level or worksheet; *Model › Convert selected 2D...* makes joined walls (curved from arcs), a slab or a flat roof in one undo step. Model edges and faces are not picked yet |
| Walls: slanted, trapezoid, custom profile | AC RV VW | ✅ | new | D97: slant angle, double slant, complex profiles (Model › Save shape as wall profile) |
| Wall flip, reference line (core / face) | all | ✅ | P0 | D97: six reference lines (outside face default), Model › Flip walls |
| Junction priorities (which layers run through) | AC RV | ✅ | new | D97: building-material priority → `IfcMaterialLayer.Priority`, used by the wall regenerator; Model › Wall junctions overrides per wall |
| Wall attached to a slab or roof above | AC RV | ✅ | new | D97: top linked to the level above (Properties › Geometry › Top link); D164 adds *Slab or roof above*, which follows the underside of the lowest slab/roof over the wall; Model › Trim walls to roof |
| Slabs by outline or from walls | all | ✅ | P0 | |
| Slab openings | all | ✅ | P0 | |
| Sloped slabs, slab edges | AC RV VW | ✅ | new | D109: `elements.set_slab_slope` tilts a slab about its local X/Y (rise over run; 0 returns flat, base kept in `KIMBIM_Slab`) and `create.slab_edge` adds `IfcMember` edges around a slab. D168 adds slope X/Y and an Edge checkbox to the Slab tool strip, applied to each new slab |
| Doors and windows in walls (parametric) | all | ✅ | P0 | Basic types |
| Door/window variety: sliding, double, corner window, skylight, storefront | all | ✅ | new | D97: double, sliding and double sliding doors; two- and three-panel windows; D209: *Storefront 3600x2700* and *Skylight...* (horizontal window in a slab); D210: *Corner window...* (two windows meeting at a corner of two walls) |
| Door swing and window symbols in plan | all | ✅ | new | Door leaves and swing arcs in plan drawings (drawgen.door_swings) |
| Generic opening (wall or slab hole without a filling) | AC RV VW | ✅ | P2 | D157: Model > *Wall opening...* cuts a rectangular hole through a selected wall with no door or window filling it (along, width, height, sill); slab holes are `add_slab_opening`; agent `create.wall_opening` |
| Columns, beams from profiles | all | ✅ | P0 | |
| Slanted, tapered, segmented columns and beams | AC RV | ✅ | new | D205: the Column/Beam tool strip gains *Lean X/Y* (columns), *End rise* (beams), *Taper* (top size as a fraction; IFC4) and *Segments* (precast pieces); tapered solids and stacked segments are built by the engine |
| Grids | all | ✅ | P0 | D98: Grid system (numbered and lettered axes at once) |
| Stairs: straight flight | all | ✅ | P1 | |
| Stairs: landings, L/U shapes, spiral, by sketch | all | ✅ | P1 | D88: L, U, by sketch with landings, risers from the height, code warnings, floor opening, plan symbol; D207: spiral stairs (wedge steps about a central well, either turn); D208: *Winders* on L stairs (three winder steps at the inner corner) |
| Railings | all | ✅ | P1 | D88: on a stair or ramp's sides (they follow it) or by path; posts, top rail, balusters |
| Handrails fixed to walls | AC RV | ✅ | new | D233: Model > *Handrail on wall...*: a round IfcRailing HANDRAIL on the chosen face of each selected wall |
| Ramps | AC RV VW | ✅ | new | D88: straight and L, slope with a 1:12 warning, plan arrow |
| Roofs: flat | all | ✅ | P1 | Slice 19 (D66) |
| Roofs: pitched, hip, gable, multi-plane, by footprint | all | ✅ | P1 | Slice 19 (D66): shed, gable, hip, a slope per edge; walls trimmed to the roof |
| Shell / free-form roof | AC RV | ✅ | new | D204: the Roof tool's *Custom slopes* kind asks for a slope on each edge (0 = gable end) and builds an `IfcRoof` FREEFORM; the engine supports per-edge slopes (`roofs.create_roof` kind `custom`, tested in `test_roofs.py`) |
| Curtain walls (grids, mullions, panels) | AC RV VW | ✅ | P2 | D109: `create.curtain_wall` makes an `IfcCurtainWall` panel (`IfcCurtainWallType`, `KIMBIM_CurtainWall` height/spacing/panel thickness) with vertical mullions and top/bottom rails as aggregated IfcMembers; the Curtain wall tool is in the 3D palette. D116: Model > *Curtain wall settings...* edits height, mullion spacing, panel thickness and mullion/rail sizes and rebuilds the members; D126: the settings dialog lists every bay as Glass, Solid panel or Open, with its own thickness; `create.curtain_panel` and `create.curtain_wall_info` expose the same. D169: the panels take a building material (*Panel material*). D170: *Copy to all bays* and *Move bay down* in the dialog (engine `copy_curtain_panel`/`swap_curtain_panels`) move and copy individual panel settings |
| Ceilings | RV VW | ✅ | P2 | D156: Model > *Ceiling...* makes an `IfcCovering` (`PredefinedType=CEILING`) over a selected slab or a closed loop of walls, or a drawn outline; its underside sits at the level + offset (default 2.7 m), with a thickness (default 20 cm) in `KIMBIM_Ceiling`; one undo step, agent `create.ceiling` / `create.ceiling_from_selection` |
| Floor finishes, wall finishes and skirtings | AC RV VW | ✅ | new | D231: Model > *Finishes*: an `IfcCovering` FLOORING over each selected room, SKIRTINGBOARD or CLADDING as a band inside its walls; made again, it replaces the room's earlier finish |
| Shafts through several levels | AC RV | ✅ | new | D231: Model > *Shaft...*: two corners, then up to which level; the rectangle is cut through every slab between, one undo step |
| Beam systems (joists, rafters) | RV VW | ✅ | new | D232: Model > *Beam system...*: a beam type at a spacing and direction across two clicked corners, one undo step |
| Lintels, sills and reveals | AC RV | ✅ | new | D232: Model > *Lintels* puts an `IfcBeam` LINTEL over each selected door, window or opening; D234: *Sills* and *Reveals* (IfcCovering sills and jamb/head linings) |
| MEP runs (ducts, pipes, cable trays) | RV AC | ✅ | new | D231: Model > *MEP*: `IfcDuctSegment`, `IfcPipeSegment` and `IfcCableCarrierSegment` runs at a centreline height; D234: a run of clicked points gets elbow fittings at its bends and joins a named distribution system (coordination level: no sizing) |
| Zones / rooms / spaces (auto from walls, area, name, number) | all | ✅ | P1 | Slice 18 (D65): Room tool (Z), stamps, room schedule |
| Area plans (gross, rentable) | RV VW | ✅ | new | D182: File > *Area plan...* shows the active level's gross area (the union of its rooms, or its slab footprint) and rentable area (the sum of the rooms), with each room's area (`area_plan`, agent `areas.plan`) |
| Generic object (extrusion, revolve, mesh import) | all | ✅ | P1 | D197: D120 imports OBJ/STL/PLY as `IfcBuildingElementProxy` bodies; the parametric object system (D101, [16](16-parametric-objects.md)) authors generic objects from box/prism extrusions, revolve and sweep parts (tests in `test_objedit.py` and `test_library.py`), placed as proxy types |
| Morph / free-form modelling, push/pull | AC SU VW | ✅ | new | D220: `morph.push_pull` moves a massing box side/top/bottom (rebuilds the extrusion and the `KIMBIM_Massing` sizes) or every vertex on a named face of a triangulated mesh; `morph.move_vertices` moves chosen mesh vertices for free-form shaping. Model > *Push/pull...* (D229: click the face, then the distance); one undo step per call |
| Conceptual massing with floor areas | RV VW | ✅ | new | D201: Model > *Massing box...* makes an `IfcBuildingElementProxy` box on the active level (D229: from two clicked corners); `areas.massing_report` lists footprint and volume per box and sums floor area per level inside each box |
| Models / modules placed on several levels | AC RV VW | ✅ | — | D58 (Archicad Hotlinked Modules, Revit Groups); D237: edit an instance in place, nest models, share them through the library |

## 7. Site

| Tool | Has | NicBim | Pri | Notes |
|------|-----|--------|-----|-------|
| Terrain from survey points or contours | AC RV VW BB | ✅ | new | D114: Model > Terrain... (points or contour polylines, spacing; IFC4 `IfcGeographicElement`/`IfcTriangulatedFaceSet`, IFC2X3 shell model); D116: Model > *Building pad...* flattens a polygon and restores the base mesh; agent tools. D233: *Terrain from clicked points...* |
| Kerbs and planting areas | VW RV | ✅ | new | D233: Model > *Site > Kerb...* (along a clicked path, IfcCivilElement) and *Planting area...* (a clicked outline, IfcGeographicElement with its planting); D234: *Road marking...* paints solid, dashed or double lines |
| Building pad / cut-and-fill | RV VW | ✅ | new | D116: *Building pad...* flattens a polygonal part of a terrain to an elevation and stores/clears pads; D178 adds the automatic cut and fill volumes (m³) per pad, computed against the surface stored before the first pad (`pad_cut_fill`, agent `terrain.pad_volumes`); the dialog reports them in the status line |
| Hardscape, paths, parking | VW RV | ✅ | new | D194: bundled *Paving*, *Path* and *Parking space* objects in the site category (IFC geographic/proxy types, thin box bodies, plan symbols); D233: kerbs; no road-marking tool yet |
| Plants and landscape | VW AC | ✅ | new | D192: bundled *Tree*, *Shrub* and *Hedge* objects in the site category (IFC geographic/proxy types, body and plan symbol), placed like any library object; D233: planting areas |
| North direction, sun study | all | ✅ | new | D87: north arrow from IFC TrueNorth; D96: View › Sun... by place, date and time; no animation (§16) |

## 8. Objects and libraries

| Tool | Has | NicBim | Pri | Notes |
|------|-----|--------|-----|-------|
| Library browser (thumbnails, search, categories) | all | ✅ | P0 | D86: Library panel |
| Bundled library: furniture, sanitary, kitchen, lighting, people, trees, cars | all | ✅ | P0 | D86/D99: 23 objects as `.nicobj`, a material per part (D97); the chair fully customisable; D167 adds a *Lighting* category with floor and table lamps (IfcLightFixtureType) |
| Place a library object | all | ✅ | P0 | D86: Object tool (Shift+O), Tab turns |
| Object settings dialog with live preview; place or edit a placed object | AC RV | ✅ | P0 | D100: Library panel right click, Properties *Edit...*; modify all or create a new type |
| Saved object versions (project types, shared through the office library, quick switcher, last used) | RV | ✅ | P0 | D100: `kimbim-versions.ifc` in the office folder; a click places the last version, a right click in the Object tool switches |
| Parametric object authoring | AC RV VW | ✅ | new | D99: `.nicobj` definitions (parameters, formulas, parts, anchors, repeats, variants), stored on their types; D101: the Object Editor (new objects, edit office and project objects, *Customise a copy* of bundled or placed ones, save to the project or the office library). Archicad GDL, Revit Family Editor, Vectorworks plug-in objects. Design: [16](16-parametric-objects.md) |
| Office libraries (shared folder or repo) | AC RV VW | ✅ | P1 | D99: a configured folder of `.nicobj` files and IFC type files, listed, placed and versioned (D100); a git repo is a normal folder synchronized by git. Tested by `tests/python/test_library.py::test_office_library_nicobj_and_ifc_types` |
| Online object catalogues (BIMobject and others) | AC RV VW | ✅ | new | D216: the Library panel's *Download...* fetches a `.nicobj` or `.ifc` object from an http(s) or file link (5 MB limit), validates it, saves it in the office folder (or a chosen one) and reloads the library; catalogue-specific accounts and APIs remain external |
| Paste between projects (with types and materials) | all | ✅ | P1 | D193: Ctrl+C records the source project; Ctrl+V in another project appends the elements with their types, materials, properties and geometry (`project.append_asset`), placing them on the active level at their plan position and level height, in one undo step |

## 9. Organising the model

| Tool | Has | NicBim | Pri | Notes |
|------|-----|--------|-----|-------|
| Layers (shown, locked, active) | AC VW | ✅ | — | D57 |
| Layer combinations / view templates | AC RV VW | ✅ | new | D73: layer combinations in purposes; saved views store layer states. D186 adds *Save view template...* and a *View templates* menu: a named snapshot of the layer state, drawing scale and purpose, applied back to the project (every view follows); templates can be deleted |
| Graphic overrides / view filters (rules by property) | AC RV VW | ✅ | new | D73: override rules by property, class, kind, layer, material, chosen per purpose |
| Classifications (Uniclass, OmniClass, local) | AC RV VW BB | ✅ | P1 | D106: Model › Classifications..., `IfcClassificationReference` assignment, `classifications.*` bridge/CLI tools; shipped system metadata (Uniclass 2015, OmniClass, Local), codes typed by the office |
| Element types: assign, edit type, update all | all | ✅ | P0 | D50 type values and overrides; D106 type manager (Model › Type manager...): list, create from selection, assign, edit name/description/tag and properties, update all removes overrides |
| Property editing, psets, bulk edit | all | ✅ | P0 | |
| Dimensions group (length, height… edits the shape) | AC RV | ✅ | — | |
| Expression / calculated properties | AC RV VW | ✅ | new | D181: schedule fields with `source: formula` evaluate a safe expression over the row's earlier fields, e.g. `{quantity:volume} * 2` (numbers, + - * / // % **, min, max, round, abs); the schedule editor's *Formula...* button adds one and its label |
| Renovation status (existing / demolish / new) and filters | AC RV VW | ✅ | new | D74: Archicad statuses, renovation filters in purposes, legends; D234: Revit-style phases and phase filters (View > *Phases*) |
| Design options | AC RV VW | ✅ | P0 | NicBim uses branches (D56); Archicad and Revit store options inside one file |

## 10. Attributes and graphics standards

| Tool | Has | NicBim | Pri | Notes |
|------|-----|--------|-----|-------|
| Layered (composite) wall and slab types | all | ✅ | P0 | |
| Material editor (cut fill, surface, physical data) | all | ✅ | P0 | D96: Graphics › Building materials / Surfaces / Composites; IFC materials, styles and psets |
| Pen sets / line weights by scale | AC RV VW | ✅ | new | D73: pen sets (255 pens), element styles, purposes. D176: a pen keeps its paper weight at any drawing or placed scale (the sheet divides the weight by its scaling factor), tested by `tests/python/test_sheets.py::test_sheet_weights_do_not_scale` |
| Graphic overrides and model view options (visibility by kind, rules) | AC RV VW | ✅ | new | D73: visibility sets, override rules (property, layer, material), layer combinations in purposes. D138: model view options hide small furnishings at coarse drawing scales |
| Line types and fill patterns (hatches) | all | ✅ | new | D73: line types (dash patterns in mm); D84: fill patterns; D96: cut fills hatched on screen, in print and DXF |
| Surfaces / textures for 3D and rendering | all | ✅ | new | D96: surfaces (colour, transparency, shine, picture texture, box-mapped) per face in 3D, per-side overrides (D97); no rendering |
| Attribute manager (import/export standards between projects) | AC RV VW | ✅ | new | D121: Graphics > *Attribute manager...* exports/imports pens, line types, fills, styles, purposes, layers, materials, surfaces and composites (merge or replace, group selection) |

## 11. Drawings (views made from the model)

| Tool | Has | NicBim | Pri | Notes |
|------|-----|--------|-----|-------|
| Floor plan drawings (one per story, cut plane, symbols) | all | ✅ | P1 | Slice 15: cut at 1.10 m (Archicad), door swings, window glass, annotations and markers drawn on |
| Section views (marker in plan, linked view) | all | ✅ | P1 | Slice 14: Section tool (V), Archicad's three clicks; D110: Line, Polyline (bent) and Curve markers, unfolded strip by strip, and oblique tilt; D138 scale and detail level; D190 the scale in generation and a hand crop (View > *Crop drawing...*). SVG from IfcOpenShell's serializer, in a tab (D60, D61) |
| Elevations (building, interior) | all | ✅ | P1 | Slice 14: template N/S/E/W elevations in new projects, *Create elevations*, Elevation tool (Shift+V). D173 adds a depth choice to the Section/Elevation tool strip (infinite, cut only or a limited depth); a limited depth gives an interior elevation |
| Interior elevations from a room | AC RV | ✅ | new | D232: Model > *Annotation and 2D > Interior elevations*: one elevation per wall of the selected room, seen from inside it ("<room> Interior A"...) |
| Detail views (enlarged, cropped, with extra 2D) | all | ✅ | P1 | D98: worksheets (independent 2D, figures, on sheets); D112: linked detail drawings (region, 1:20 default, plan marker, sheet placement); D116: the View palette Detail tool draws the region and scale. D236: 2D shown only on one detail (*Show only on a detail...*) |
| Drafting views (2D only) | all | ✅ | new | D98: worksheets |
| 3D documents / axonometric drawings | AC RV VW | ✅ | new | D137: View > *3D document...* makes an orthographic axonometric from the active 3D view's direction and screen up, with hidden-line removal from the app's meshes; the camera is stored with the drawing, so it regenerates when the model changes and places on sheets like any drawing |
| Crop regions, view range, depth | AC RV VW | ✅ | new | D61 depth (infinite / limited / zero) in the bridge; Project settings sets a drawing's plan view depth. D134: View > *Crop region...* limits the active view to an X/Y rectangle with four clipping planes and *Clear crop region* removes it. D136: View > *View range...* sets the active view's cut height and an optional bottom limit. D185: generated plans/details already use the per-view depth (view → level → project) in the generation job and camera; model view options by scale are D138. Tested by `tests/python/test_drawings.py` (view depth and camera) |
| Model view options (detail level by scale) | AC RV VW | ✅ | new | D138: every drawing has a scale (1–1000); at 1:200 and coarser the project's `model_view_options.coarse_hidden_classes` (default furniture, furnishings, sanitary and appliances) are left out of plans, sections, elevations and 3D documents. Finer drawings keep everything; the table is a versioned project setting |
| Drawings update when the model changes | all | ✅ | P1 | Every edit marks the affected drawings stale; the out-of-date bar offers *Regenerate* and a drawing regenerates when brought to the front. `tests/python/test_drawings.py::test_editing_a_wall_makes_drawings_stale_and_regenerating_shows_it` checks staleness, regeneration and undo back to the cached SVG |

## 12. 2D drafting

| Tool | Has | NicBim | Pri | Notes |
|------|-----|--------|-----|-------|
| Lines, polylines, arcs, circles, splines | all | ✅ | new | D84: line, polyline, arc/circle, rectangle; D98: splines; snaps, typed lengths, grips; in plans, drawings, sheets, DXF |
| Fills / hatches (regions) | all | ✅ | new | D84: IfcAnnotationFillArea + IfcFillAreaStyleHatching; pattern table in project settings; pens fg/bg; area label; magic wand (Alt+click) |
| 2D symbols / blocks | AC VW | ✅ | new | D196: *Create 2D block...* saves selected drafting shapes by name in the project settings; *Insert 2D block...* places one on the active level at the plan view's centre, rotated and scaled, keeping each shape's pen and line type; one undo step |
| Detail components (repeating patterns such as insulation, brick) | RV VW | ✅ | new | D195: built-in *Brick* and *Insulation* (and *Zigzag*) fill patterns draw the repeating detail; fills print and export to DXF. They are patterns rather than placed library parts |
| Image and PDF underlays (trace over a scan) | all | ✅ | new | D85: PDF page (pypdfium2) or PNG/JPEG on a level at 1:N, calibrated by two points; opacity, greyscale, tint, layer, lock, also in 3D; stored in the project and its versions |

## 13. Annotation

| Tool | Has | NicBim | Pri | Notes |
|------|-----|--------|-----|-------|
| Text labels | all | ✅ | P1 | Screen-sized; paper-unit size is open (doc 13) |
| Linear dimension (two points) | all | ✅ | P1 | |
| Marks (circle with a tag) | AC | ✅ | P1 | |
| Dimension chains, overall dimensions | all | ✅ | P1 | D158: Slice 15 chains (Shift+click); Model > *Overall dimension...* adds one dimension across the selected elements' combined bounds on X, Y or the longer side, offset outside; agent `annotation.overall_dimension` |
| Snap dimensions to wall faces, openings and layers | all | ✅ | P1 | Slice 15: wall faces; D179 adds door/window jambs and each wall layer's boundary points at both wall ends to `snap_data`, so dimensions (and the other drawing tools) snap to openings and layer lines |
| Automatic dimensioning of walls and openings | AC RV VW | ✅ | new | D98: Model › *Dimension selected walls* (a chain per straight wall: ends and openings); D158 adds the selection's overall dimension; D166 adds *Dimension grid* (a chain between the level's grid axes, offset outside) |
| Angle, radius, arc-length, level and spot-elevation dimensions | all | ✅ | P1 | D87: angle, radius, diameter, level (plan: slab top or level; sections: story levels) and spot elevation; D161 adds the arc-length mode of the angle-dimension tool (start, a point on the arc, end, text point) |
| Associative labels and tags (show a property, follow the element) | all | ✅ | P1 | D87: Tag tool and Tag all; templates of schedule fields; styles (door/window marker, wall tag, room stamp, mark, label) in project settings; IfcRelAssignsToProduct |
| Leaders and arrows | all | ✅ | P1 | Slice 15: Leader tool (Shift+A) |
| Revision clouds | AC RV VW | ✅ | new | D87: on plans and sheets, revision in a triangle; D232: revision schedule on sheets |
| Section, elevation and detail markers | all | ✅ | P1 | Section and elevation markers in plan (Slice 14); D112: detail markers (bubble, leader, linked drawing) |
| North arrow, scale bar | all | ✅ | new | D87: on plans and sheets; north follows IFC TrueNorth; the sheet's bar shows its drawing's scale |
| Keynotes | RV VW AC | ✅ | new | D122: Model > *Keynotes...* table (code/text/category), `place_keynote` with optional leader, and refresh of placed keynotes from the table |
| Room / zone stamps (name, number, area) | all | ✅ | P1 | Slice 18; D87: their text is the Room stamp tag style |
| Area labels (placeable) | AC VW | ✅ | new | D233: Model > *Annotation and 2D > Area label...*: click an outline; its area goes in a text label at its middle |

## 14. Sheets and output

| Tool | Has | NicBim | Pri | Notes |
|------|-----|--------|-----|-------|
| Sheets / layouts with drawings placed at scale | all | ✅ | P1 | Slice 16 (M4 exit): A1/A3, numbered, drag to place (D62) |
| ISO and US paper sizes | all | ✅ | new | D233: A0–A4 and ANSI B/D, ARCH D/E1/E for sheets (Sheets panel > New > Other paper, sheet settings, project settings) |
| Title blocks filled from project data | all | ✅ | P1 | Slice 16: a built-in title block; D118: title block templates / master layouts (position, field overrides and paper in project settings; save, apply, rename, delete) |
| Project fonts (body, heading, per-text) on drawings, sheets and PDFs | AC RV VW | ✅ | new | D419: *Graphics › Fonts...*; font files kept with the project and embedded in PDF exports; agent tools `fonts.*` |
| Drawing and sheet lists (auto-numbered) | AC RV VW | ✅ | new | D112: Sheets › Place drawing list / Place sheet list (natural sort, live from the project; dragged and removed like drawings) |
| Revisions / issue management | AC RV VW | ✅ | new | D171: Project > *New revision...* stores revision records (`revisions` setting: code, date, description); a sheet's revision is set in its title block (*Revision:* field) and prints in the title block. Versions and milestones remain the history tools |
| Print, PDF export | all | ✅ | P1 | Slice 16: PDF and SVG per sheet (Qt, vector) |
| Print to a printer, with preview | all | ✅ | new | D227: File > *Print sheet...* (Ctrl+P): the open or selected sheet through Qt's print preview, fitted to the paper |
| Revision schedule on a sheet | AC RV VW | ✅ | new | D232: Sheets panel > *Place revision schedule*: each project revision (code, date, description) and the sheets that carry it, live |
| Batch publishing (sets of sheets to PDF/DWG) | AC RV VW | ✅ | new | File › *Export all sheets as PDF...* publishes every sheet to a folder (one PDF per sheet, collision-safe names); `kimbim-app --export-sheets OUT_DIR model.ifc [--sheets A01,A02]` does it headless. File › *Export DXF...* with the DWG format, or `app_bridge.export_dwg`, batch-converts every ticked drawing/sheet through LibreDWG (`dxf2dwg`); covered by `tests/python/test_batch_dwg.py`. LibreDWG is a separate pixi environment and is not bundled in the portable build, so DWG needs it installed (DXF always works). D172 adds *Publish sheet set...*: pick sheets (or a saved named set), optionally save the choice as a set, and publish only those PDFs (`sheet_sets`/`save_sheet_set`/`delete_sheet_set`) |
| DWG/DXF export | AC RV VW BB | ✅ | P1 | D83: DXF (ezdxf): drawings in model space at real size, sheets as paper-space layouts; lineweights, colours, linetypes from pens; poché hatches; real dimensions; layers by NicBim layer or kind. D180: DWG export writes DXF and converts it through LibreDWG when installed, tested by `tests/python/test_batch_dwg.py` (DWG headers for two sheets); DXF needs nothing extra |

## 15. Schedules and quantities

| Tool | Has | NicBim | Pri | Notes |
|------|-----|--------|-----|-------|
| Element schedules (doors, windows, walls), editable | all | ✅ | P1 | D77: built-in and custom schemes, rows select elements, Name/Mark/property cells edit the model (one undo step) |
| Schedule filters | AC RV VW | ✅ | P1 | D261 (W5.1): flat AND/OR rules over any field (attributes, info, quantities, properties, formulas), including fields that are not columns; thresholds use the schedule's unit; saved in the scheme |
| Schedule sorting and grouping | AC RV VW | ✅ | P1 | D261 (W5.2): ordered sort keys, group headers and footers, subtotals, grand totals; merged rows keep their group |
| Conditional formatting | RV VW | ✅ | P1 | D261 (W5.3): per-field rules with fill, text colour and bold; shown in the dialog, sheet SVG, PDF and XLSX (CSV has no styles) |
| Room / area schedules | all | ✅ | P1 | D77: the Rooms schedule (every IfcSpace) |
| Material take-off, quantities (area, volume, length) | all | ✅ | P1 | D77: length, height, areas (net/gross side, openings), volume, count from Qto_ sets, parameters or shape; merge identical items + totals. D96 adds the *Building materials* take-off: one row per material layer (material, thickness, area, volume, count), tested by `tests/python/test_materials.py::test_material_takeoff_schedule` |
| Schedule on a sheet | all | ✅ | new | D112: Sheets › Place schedule... (scheme, width, merge; vector table in PDF/SVG) |
| Export to CSV / XLSX | all | ✅ | P1 | D77 (openpyxl) |
| Cost estimating (5D) | BB AL | ✅ | new | D213, D412: *Cost estimate* has the bill of quantities by type, with a price for m³, m², m or pcs split in labour, material, equipment and other; it marks types without a price and elements without a quantity; the cost over the construction schedule by month, week or day; export as IFC cost items. Not included: price lists and databases, taxes and markups, costs that no element has (site set-up, demolition), actual costs |
| Construction sequencing (4D) | BB | ✅ | new | D411: a schedule kept as IFC tasks. *Construction sequence* has the task table and Gantt chart (links, slack, critical path, working days and holidays), a schedule made from the model, import from Microsoft Project XML and Primavera P6 XER, the building on each day in the 3D view, and a video. Not included: resources and costs on tasks, baselines and actual progress, more than one schedule, `.mpp` files |

## 16. Visualisation

| Tool | Has | NicBim | Pri | Notes |
|------|-----|--------|-----|-------|
| Real-time textured 3D | all | ✅ | new | D96: surface pictures box-mapped; drawn defaults for brick, timber, tiles, stone, roof tiles |
| Photorealistic rendering | AC RV VW | ✅ | new | Archicad CineRender, Revit cloud render, Twinmotion link. D146: File > *Export image...* renders the active view to PNG/JPEG at a chosen size. D147: *Photorealistic (ray tracing)* uses OCCT's ray tracer (materials, sun/shadows, reflections, adaptive AA) with a shaded fallback; the agent `snapshot.take` style `render` uses the same path. D149: *Global illumination (path tracing)* and `snapshot.take` style `pathtrace` use OCCT's path tracer with filmic tone mapping. VR is deferred (see [20](20-vr-feasibility.md)) |
| AI visualiser (sketch to image) | AC VW | ✅ | new | D225: `visualiser.render_sketch` sends a sketch and prompt (multipart) to an OpenAI-compatible image endpoint configured by `KIMBIM_IMAGE_ENDPOINT` / `KIMBIM_IMAGE_API_KEY` / `KIMBIM_IMAGE_MODEL` and saves the returned image; Model > *AI visualiser...* picks the sketch, prompt, output and size. The model is an external service (like D216); no key means a clear error, not a placeholder |
| Sun / shadow studies, animations | all | ✅ | new | D96: sun shadows for a place, date and time; D198: View > *Sun animation...* renders numbered PNG frames as the sun moves over a time range, at the chosen size and folder |
| Walkthrough video | AC RV VW | ✅ | P2 | D249: View > *Walkthrough...* places cameras from the 3D view, previews the path and renders an MP4/MOV/WebM through ffmpeg; agent `walkthrough.render` |
| VR | AC RV VW | 🔮 | P2 | Blocked: no OpenXR runtime or headset ([20](20-vr-feasibility.md)) |

## 17. Collaboration and versions

| Tool | Has | NicBim | Pri | Notes |
|------|-----|--------|-----|-------|
| Save version, History, Compare (colours and list) | — | ✅ | P0 | NicBim's own feature (Slice 8). Competitors have backups and Revit compare add-ins at most. D105: property-level attributes and properties, categories and the level tree in `versions diff --detail` (JSON or text) |
| Milestones, object history, before/after | — | ✅ | P0 | Slice 20 (M5) |
| Combine options with conflict UI | — | ✅ | P1 | Slice 22 (D69), M5 exit |
| Several people on one project (Teamwork, Worksharing, Project Sharing) | AC RV VW | ✅ | P2 | D211: Git-based collaboration (D107 remotes, D128 merge-aware pull, versioned history, per-session worktrees); several people work through branches and remotes, without live co-editing |
| External references (link another IFC/project, hotlinks, xrefs) | all | ✅ | new | D117: File > *Link model...* adds another IFC as one read-only triangulated `IfcBuildingElementProxy` (`KIMBIM_Link`); Model > *Links...* updates, transforms or unlinks it; D127 adds stale detection (source changed, missing or unreadable) and *Update changed* / agent `links.refresh`, so an externally edited link is pulled in without relinking. D140: linked files are watched; *Open source* opens the linked IFC in a second NicBim window, and saving it refreshes the host automatically. D151: *Push edits to source...* writes host edits of monitored copies back to the linked IFC (attributes, properties, geometry and placement, inverse link transform) with conflict strategies. The read-only proxy itself stays read-only; editing happens through monitored copies |
| Copy / monitor linked elements | RV | ✅ | new | D141: *Make editable...* explodes a linked IFC into normal editable elements tagged `KIMBIM_LinkMonitor` (Source, SourceGuid, signatures); *Monitor changes...* reports source elements that changed, disappeared or were added. D142: *Sync monitored...* applies changed source attributes/properties to unmodified host copies, leaves or resolves conflicts (`links.monitor_sync`, safe/source/host), and optionally deletes orphan copies. D143: sync also copies changed **local geometry and placement** (representations deep-copied, link transform applied). D151: *Push edits to source...* writes host edits of monitored copies back to the source IFC, with safe/host/source conflict strategies and a dry run |
| BCF issues (import, export, viewpoints) | AC RV VW BB | ✅ | new | D113: Model > Issues... (topics, status, priority, assignee, comments, viewpoint from the selection; BCF 2.1 import/export, merged by topic GUID); D119: *Show viewpoint* restores the camera and selects the components |
| Markups and comments in the model | AC RV VW | ✅ | new | D113: BCF 2.1 issues with viewpoints (camera and selected components), threaded comments and import/export, in the Issues dialog; D87 adds in-model revision clouds and text markups on plans. `tests/python/test_bcf.py` checks every export with bcf-client |
| Cloud sharing with clients (web viewer) | AC RV VW | ✅ | — | D215: File > *Share as web page...* writes a sheet as a self-contained HTML file (sheet SVG inline, pan/zoom, no server), ready to send or upload anywhere; hosting and live comments remain the user's |

## 18. Interoperability

| Tool | Has | NicBim | Pri | Notes |
|------|-----|--------|-----|-------|
| IFC export, valid against the schema | all | ✅ | P0 | Checked in CI: IfcOpenShell validator (schema + EXPRESS rules), web-ifc geometry and the independent xBIM .NET parser (`pixi run interop`, `pixi run interop-xbim`) |
| IFC export settings (what to export, property mapping) | AC RV VW | ✅ | new | D117: File > *Export IFC...* (all, selection, levels or classes; annotations/spaces/openings; property renames) through `ifcexport.export_ifc` |
| Merge a returned IFC (Revit, Archicad) | — | ✅ | new | D414: *File › Merge a returned IFC...* lists what the other program changed, marks what changed on both sides, and merges the ticked changes as one undo step. Tested with Revit 2011 and Archicad 18 files; a test with current versions is open |
| Generate a building from a room list | — | ✅ | new | D415: *Model › Massing and form › Generate building...*: options for houses and small apartment buildings on a plot, with plan, area, cost and rule issues; the chosen one is built from normal elements as one undo step. Rectangular plans only |
| Re-import with reconciliation report | — | ✅ | P1 | D104: `kimbim versions import` matches by GlobalId, Tag, then a reviewed heuristic; dry run and JSON report |
| DWG/DXF import (underlay and convert) | all | ✅ | new | D85: DXF as an underlay (units, exploded blocks, snapping to ends, midpoints, crossings), DWG through LibreDWG/ODA conversion; D199: *Convert underlay to 2D lines...* turns DXF/DWG/vector-PDF linework into editable drafting lines at the underlay's placement; D233: File > *Clip underlay...* keeps only what is inside a clicked rectangle |
| PDF import | AC RV VW | ✅ | new | D85: a PDF page as an underlay (an image); D132: a PDF placed as **vector linework** (PyMuPDF paths, selectable/snappable); D200: converting a vector PDF to 2D imports its **text** as editable free text |
| SketchUp, Rhino, OBJ, FBX import | AC RV VW | 🟡 | new | D120: OBJ, STL and PLY. D124: COLLADA (SketchUp's export), glTF/GLB (Rhino and modern tools) and ASCII FBX; D133 adds binary FBX through Assimp. The Rhino/Grasshopper live link is D221; SketchUp `.skp` remains blocked on Trimble's proprietary SDK. Re-checked 2026-11-03: conda-forge has no SketchUp package; `.skp` needs Trimble's SDK |
| Point clouds | AC RV VW | ✅ | new | D125: XYZ, PTS, CSV/TXT and uncompressed LAS scans imported as a decimated, visible marker proxy (`KIMBIM_PointCloud`); D132 adds LAZ (lazrs). D148 adds E57 through the `e57dump` C++ bridge built on conda-forge's `libe57format` (BSD-3); the bridge ships in the portable build |
| Rhino / Grasshopper live link | AC RV VW | ✅ | new | D221: file-based live link - a Rhino/Grasshopper mesh export (OBJ, STL, PLY, COLLADA, glTF/GLB, FBX) is imported as one proxy with `KIMBIM_MeshLink`; the link watcher refreshes it in place when the export changes, and Model > *Rhino/Grasshopper link...* lists the links (Add/Update/Remove). Pushing edits back needs Rhino itself |

## 19. Analysis and checking

| Tool | Has | NicBim | Pri | Notes |
|------|-----|--------|-----|-------|
| Measure distance, angle, area | all | ✅ | P1 | D79: Shift+M, snaps, 3D surfaces, copy to clipboard |
| IFC schema validation in the app | BB | ✅ | P1 | Checks panel, EXPRESS rules included (D81) |
| IDS checks | AC BB | ✅ | P1 | IfcTester; IDS files kept in the project; HTML/JSON report (D81) |
| Clash detection | AC RV VW BB | ✅ | P2 | Hard and clearance between classes or Find & Select criteria (D81); D232: the Checks panel's *Send to issues* makes a BCF issue of each finding |
| Model checks (duplicates, overlaps, rooms without a number) | AC RV | ✅ | P2 | Duplicates, rooms, zero-length walls, not on a level, hostless openings (D81) |
| Rules (building code, office standards) | AC RV | ✅ | new | D413, D433 (rules that count): the *Rules* tab of the Checks panel. Each rule has a subject, conditions, a limit, a severity and a reference; no limits are built in. Also run on Save version |
| Check while drawing | — | ✅ | new | D413: rules and clash sets are checked for the elements that each edit changes; the status bar shows the issues |
| Energy evaluation, daylight | AC RV VW | ✅ | new | D222: `energy.energy_report` gives a steady-state heating/lighting estimate and an average daylight factor per level from the envelope areas, rooms and `energy_settings` (U-values, glazing transmittance, air changes, degree days, lighting power, occupied hours); Model > *Energy and daylight...* shows the table, total and inputs. Early-stage comparison, not a compliance calculation |
| Structural analytical model | AC RV | ✅ | new | D224: `structural.create_analysis_model` derives an `IfcStructuralAnalysisModel` (LOADING_3D) from columns/beams (curve members along the extrusion axis) and slabs/roofs (surface members from the footprint), tagged with their source; re-derive replaces in place, removal leaves the physical model. Geometry-only idealisation, no loads/results |

## 20. Automation and customisation

| Tool | Has | NicBim | Pri | Notes |
|------|-----|--------|-----|-------|
| Python console with the model API | RV(pyRevit) BB | ✅ | P1 | D82: Console panel, `edit()` as one undo step, Stop; [15](15-scripting.md) |
| Visual programming | AC RV VW | ✅ | new | D223: linear visual scripts saved in the project (`visual_scripts`): whitelisted engine ops (massing, room, push/pull, move_vertices) run top to bottom as one undo step, with `"$n"` wiring an earlier step's element; Model > *Visual scripts...* lists/edits/runs/deletes them. D238: *Visual script graph...* edits it as wired nodes |
| Plugins / add-ons | all | ✅ | P2 | D212: `.py` add-ons in the app's `plugins` folder run at startup and on *Reload*; they may define `register(api)` with the `kimbim.app_bridge` module; Help > *Plugins...* lists loaded/failed files, reloads and opens the folder |
| Customisable shortcuts, toolbars and workspaces | all | ✅ | new | Help › *Keyboard shortcuts* lists every command with its keys (searchable) and lets you rebind it; changes are saved per user and Reset restores the built-in key. D131: View > *Workspaces* saves the current panel layout under a name and reapplies it; layouts live in the user preferences. D135: View > *Toolbars* shows or hides each toolbar and remembers the choice. D407: the user chooses the left toolbar's tools, their order and their shortcuts in *Customize tools...*, and can drag the toolbar and its buttons. D187 verifies all three with `test_shortcuts.cpp` (rebind/reset) and `test_preferences.cpp` (workspace and toolbar round-trips) |
| Command search | RV VW | ✅ | new | D227: Help > *Search commands...* (Ctrl+K): any menu command by words, with its menu path; D229 groups the Model menu into submenus |
| UI languages | all | ✅ | P0 | English and Spanish |
| AI assistant | AC RV VW | ✅ | — | D203: the in-app Assistant panel drives the same live agent tools as the CLI and MCP server, with Anthropic or OpenAI-compatible providers, keys in the OS credential store, a review bar, undo steps and session worktrees (`tests/python/test_agent_credentials.py`, `test_agent_modify.py`, `test_agent_sessions.py`) |

---

## Largest gaps

The first list (2026-10-07) is done except DWG: drawings and sheets (M4), rooms, roofs, everyday editing, the
object library, 2D drafting and fills, pen sets and cut fills, the navigation backlog and renovation status.

What now most often stops an architect from finishing a real project, roughly in the order it would come up:

1. ✅ **DWG in and out** (§14, §18): D109 converts DWG underlays through LibreDWG (`dwg2dxf`) and exports drawings/sheets with `dxf2dwg` (`versions export-dwg`). The converter lives in its own `dwg` pixi environment because conda-forge's libredwg cannot share IfcOpenShell's msys2 epoch; `KIMBIM_DWG_BIN` points at another install. The app's DXF export dialog has a DWG format.
2. ✅ **Parametric object authoring** (§8): make and customise objects without writing code. Done: the `.nicobj` engine (D99), the settings dialog with saved versions (D100) and the Object Editor (D101). Design: [16](16-parametric-objects.md).
3. ✅ **Imperial units** (§1): D108 (m/cm/mm/ft/in, matching areas; feet-and-inches text and imperial paper still to do).
4. ✅ **Curtain walls** (§6) and **sloped slabs / slab edges** (§6): D109 adds the data/model APIs (`create.curtain_wall`, `set_slab_slope`, `create.slab_edge`) and tests; the curtain wall has a palette tool; slopes and edges are Model menu actions. D116 adds the settings dialog (height, spacing, panel thickness, mullion/rail sizes); D126 adds per-bay panels (glass, solid, open, own thickness); D168 adds the slope/edge fields to the Slab tool strip; D169/D170 add panel materials and panel copy/move.
5. ✅ **Detail views and markers** linked to the model (§11, §13): D112 (region, 1:20 default, linked plan marker, sheet placement). D116 adds the View palette Detail tool; extra 2D on the detail and tag/room-stamp overlays are still to do.
6. ✅ **Schedules on sheets** and **drawing/sheet lists** (§14, §15): D112 (vector tables in PDF/SVG, dragged and removed on the sheet).
7. ✅ **Re-import with reconciliation** (§18): D104.
8. ✅ **Classifications and a type manager** (§9): D106.
9. ✅ **Terrain** (§7): D114 (points or contours, IFC4/IFC2X3, Model › Terrain..., agent tools). D116 adds building pads (flatten/clear); cut-and-fill volumes, hardscape/plants and an interactive point/contour tool are still to do.
10. ✅ **BCF issues** (§17): D113 (topics, viewpoints, comments, BCF 2.1 import/export, Issues dialog); D119 restores a viewpoint camera and components.
11. ✅ **Title block templates / master layouts** (§14): D118 (position, field overrides and paper in project settings; save, apply, rename, delete).
12. ✅ **IFC export settings and external references** (§18): D117 (scopes, include flags and property renames; linked models as read-only references). D127 refreshes changed links (`links.refresh`, *Update changed*). D140/D141/D142/D143/D151 add live links, editable copies, copy/monitor, two-way sync and push-back.
13. 🟡 **Point clouds and more imports** (§18): D120 adds OBJ/STL/PLY meshes, D124 COLLADA/glTF/GLB/ASCII FBX, D125 XYZ/PTS/CSV/LAS point clouds, D132 LAZ plus vector PDF underlays, D133 binary FBX and D148 E57; live links are in (D140–D143). SketchUp `.skp` is blocked on the Trimble SDK (D150).
14. 🟡 **The deeper documentation/visualisation tail** (§11, §16): D134/D136 add a live crop region and view range, D137 adds 3D documents, D138 model view options by drawing scale, D146 high-resolution image export, D147 ray-traced renders and D149 path-traced renders; D152 adds walk/fly mode and D153 split views; VR is deferred pending hardware/runtime ([20](20-vr-feasibility.md)).

Next step: the owner confirms or reorders the remaining list. 04 is then updated to match. The documentation pack (5, 6), BCF (10), terrain (9), title block templates (11), IFC export/linked models (12) and the deeper detail/curtain/pad UI are in; the largest remaining Archicad gaps are SketchUp `.skp` (proprietary SDK), VR (deferred pending hardware/runtime), true cross-file in-place editing, and owner-provided certificate/SketchUp SDK; D140-D143 give live links, editable copies, attribute/property and geometry sync. Every row is classified in the [final gap checklist](21-gap-checklist.md): 141 done, 65 deferred, 3 blocked.
