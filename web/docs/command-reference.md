---
description: Every kimbim command that reads or changes a project, grouped by subject.
section: Automate
order: 630
---

# Command reference

These commands read or change a project. AI agents use the same commands as tools. A tool's name joins
the two words with an underscore: `kimbim elements find` is `elements_find`.

To see the parameters of a command:

```bash
pixi run kimbim elements find --help
```

Every command that changes the model accepts `--dry-run`. It reports the changes and does not make them.
See [Command line](command-line.md) for the common options and for the commands that only people use.

## Projects and versions

| Command | What it does | Changes the model |
|---|---|---|
| `project get-info` | The project information the title blocks show: number, name, client, address and the like. |  |
| `project info` | Describe the open project: name, schema, levels, element counts per kind, the current option and whether there are unsaved changes. |  |
| `project open-partial` | Open an IFC with only selected levels, zones and disciplines. |  |
| `project set-info` | Set the project information the title blocks show (number, name, client, address); empty strings clear. | Yes |
| `project set-settings` | Change project settings (units, decimals, display options...) as one undo step. | Yes |
| `project settings` | Read the project settings (units, decimals, display options...), all or just the named keys. |  |
| `versions create-option` | Create a design option from the current version and switch to it. | Yes |
| `versions diff` | Compare two versions: the elements added, modified and removed from one to the other (WORKING is the open model with its unsaved changes); with detail, each modified element's attributes and properties. |  |
| `versions element-history` | List the saved versions that changed an element, newest first. |  |
| `versions export` | Write a version of the model as an IFC file (HEAD, the latest saved one, by default). |  |
| `versions log` | List the saved versions of the current option, newest first: id, message, author, time, milestones. |  |
| `versions milestone-create` | Tag the current version as a milestone. | Yes |
| `versions milestone-delete` | Delete a milestone tag (the version stays). | Yes |
| `versions milestones` | List the milestones (named versions such as Concept or Schematic design). |  |
| `versions options` | List the design options of the project and the current one. |  |
| `versions save-version` | Save the open model as a new version in the current option (the pre-commit checks run first). | Yes |
| `versions switch-option` | Switch the open model to another design option. |  |
| `task abandon` | Abandon the task: its changes are thrown away (its design option is deleted). |  |
| `task finish` | Finish the task: save its changes as a version (on its option, ready for review, or in place in direct mode) and return what changed. |  |
| `task start` | Start a task: the changes that follow go in a design option agent/&lt;title> for you to review (or straight into the model in direct mode). |  |
| `task status` | Show the open task (or the named one) with what it changed so far, and every task of the project. |  |

## Levels and grids

| Command | What it does | Changes the model |
|---|---|---|
| `levels add` | Add a level at an elevation. | Yes |
| `levels delete` | Delete a level. | Yes |
| `levels edit` | Rename a level or move it to a new elevation. | Yes |
| `levels list` | List the levels from the lowest: GlobalId, name, elevation, height to the next level and element count. |  |

## Create elements

| Command | What it does | Changes the model |
|---|---|---|
| `create beam` | Create a beam between two points on a level. | Yes |
| `create ceiling` | Create an IfcCovering CEILING over an outline at a height above a level. | Yes |
| `create ceiling-from-selection` | Create a ceiling over a selected slab's outline or a closed loop of selected walls. | Yes |
| `create column` | Create a column standing on a level. | Yes |
| `create curtain-panel` | Change one bay of a curtain wall: make it glass, glass that opens (vent), an opaque solid panel, or open. | Yes |
| `create curtain-panel-copy` | Copy one bay's kind and thickness to other bays. | Yes |
| `create curtain-panel-move` | Swap two bays' kind and thickness. | Yes |
| `create curtain-wall` | Create an IfcCurtainWall on a level, with its glazed panel and mullion spacing. | Yes |
| `create curtain-wall-info` | Read a curtain wall's settings and its bays (index, span, kind, thickness). |  |
| `create grid` | Create a rectangular grid system from a corner, with both directions' spacings and labels. | Yes |
| `create grid-axis` | Add one grid line to a level's grid (letters for the near-vertical, numbers for the others). | Yes |
| `create opening` | Put a door or window in a wall. | Yes |
| `create railing` | Create a railing along a path on a level. | Yes |
| `create ramp` | Create a ramp rising from start towards end, straight or L, at a slope in percent. | Yes |
| `create roof` | Create a roof from an eaves outline: flat, shed, gable or hip, with its pitch and thickness. | Yes |
| `create room` | Create a room filling the walled-in space around a point. | Yes |
| `create slab` | Create a slab on a level from an outline or from a closed loop of walls (the outline follows their outer faces). | Yes |
| `create slab-edge` | Add a raised edge around a slab, one IfcMember per side. | Yes |
| `create slab-opening` | Cut a hole through a slab with the given outline. | Yes |
| `create stair` | Create a stair climbing from start towards end, with landings for L/U or along a walking line. | Yes |
| `create types` | List the types you can create of a kind: GlobalId, name and size (wall thickness, default door/window sizes). |  |
| `create update-curtain-wall` | Change a curtain wall's height, mullion spacing, panel thickness or bay widths and rebuild it. | Yes |
| `create wall` | Create a straight wall on a level. | Yes |
| `create wall-opening` | Cut a rectangular hole through a wall without a door or window filling it. | Yes |
| `face curtain` | A curtain wall along the base of a picked vertical face. | Yes |
| `face slab` | A slab or flat roof from a picked horizontal face. | Yes |
| `face wall` | A wall along the base of a picked vertical face. | Yes |
| `void create` | A rectangular void through a wall at a plan point. | Yes |
| `void delete` | Remove a void and restore the wall. | Yes |
| `void list` | Every void, or the voids of one wall. |  |

## Generated buildings

| Command | What it does | Changes the model |
|---|---|---|
| `generator create` | Build an option as normal, editable elements in one undo step: walls, slabs, stairs, rooms, doors, windows, a roof. | Yes |
| `generator limits` | What a building generated here must follow: the plot of the site and the limits of the project's rules, with the defaults of a brief and the wall and slab types. |  |
| `generator options` | Make options for a house or a small apartment building from a room list and the plot: size, room areas, coverage, height, cost and rule issues of each. |  |

## Edit elements

| Command | What it does | Changes the model |
|---|---|---|
| `elements align` | Align the selected elements on an axis at their min/max/center, to the selection or a reference. | Yes |
| `elements array` | Multiply elements: a linear row, a polar turn, or a rectangular grid of copies. | Yes |
| `elements copy` | Copy elements, shifted by dx, dy, dz, optionally onto another level. | Yes |
| `elements copy-to-level` | Copy elements to another level at the same plan position (walls bring their doors and windows). | Yes |
| `elements delete` | Delete elements (and the doors/windows they host). | Yes |
| `elements fillet` | Round (fillet) or cut (chamfer) the corners of slabs, 2D polylines/fills, or two meeting walls. | Yes |
| `elements find` | Find elements and list them: GlobalId, label, kind and level, a page at a time. |  |
| `elements get` | Describe elements in full: class, type, level, dimensions (metres), property sets, host and openings. |  |
| `elements get-slab-outline` | A slab's outline points in world metres, for moving, adding or deleting corners. |  |
| `elements get-slab-slope` | A slab's slope (rise over run). |  |
| `elements group` | Group elements so moving or deleting one moves or deletes them all. | Yes |
| `elements join` | Join two walls (L or T) or merge two collinear walls or beams into the first. | Yes |
| `elements lock` | Pin or unpin elements so they refuse moves, deletes and dimension edits. | Yes |
| `elements mirror` | Mirror elements across a line on the plan. | Yes |
| `elements move` | Move elements by dx, dy, dz. | Yes |
| `elements offset` | Offset walls as a parallel copy and grow or shrink slabs in place (negative shrinks). | Yes |
| `elements remove-properties` | Remove properties from elements. | Yes |
| `elements rename` | Give elements a name. | Yes |
| `elements resize` | Scale elements about a point on the plan; thicknesses and heights stay. | Yes |
| `elements rotate` | Rotate elements around a point on the plan; joined walls follow. | Yes |
| `elements set-dimensions` | Change dimensions of elements: width, height and sill of doors/windows, height or length of walls, columns and beams. | Yes |
| `elements set-layer` | Move elements to a layer. | Yes |
| `elements set-properties` | Set property values on elements, creating the property set when needed. | Yes |
| `elements set-slab-outline` | Give a slab a new outline (moving, adding or deleting corners); its thickness and level stay. | Yes |
| `elements set-slab-slope` | Tilt slabs: 0, 0 returns them to horizontal. | Yes |
| `elements set-status` | Set the renovation status of elements: existing, demolish, new, temporary or auxiliary. | Yes |
| `elements set-surface` | Override the surface (3D colour and texture) of one side of the elements. | Yes |
| `elements set-wall-height` | Set the height of one or more walls (one undo step). | Yes |
| `elements split` | Split a wall or beam at a point on its axis; doors and windows stay with the piece they are in. | Yes |
| `elements stretch` | Move one end of a wall to a point, stretching or shortening it; joins at that end are dropped. | Yes |
| `elements trim` | Trim or extend a wall or beam to a boundary wall/beam or line, keeping the side the point is on. | Yes |
| `elements trim-corner` | Trim or extend two walls or beams to their corner, keeping the side each point is on. | Yes |
| `elements ungroup` | Break the groups of the selected elements. | Yes |
| `elements unjoin` | Break the joins between walls or beams (one element: all its joins), giving them plain ends. | Yes |
| `selection get` | Read the app's current selection. |  |
| `selection set` | Select elements in the app's window. |  |
| `layers assign` | Put elements on a layer (one undo step). | Yes |
| `layers create` | Create a layer. | Yes |
| `layers delete` | Delete an empty layer; refuse when it still has elements. | Yes |
| `layers list` | List the project's layers, their visibility and lock state. |  |
| `layers rename` | Rename a layer (the elements on it follow). | Yes |
| `parts divide` | Divide straight walls by length, or slabs/roofs into strips. | Yes |
| `parts list` | Every divided element with its parts. |  |
| `parts merge` | Remove an element's parts and restore its own body. | Yes |
| `parts visibility` | Show an element's parts or its original body. | Yes |
| `paint face` | Paint the planar face under the picked point. | Yes |
| `paint list` | Every painted face with its host and material. |  |
| `paint remove` | Remove a painted face. | Yes |
| `paint split-face` | Split a picked planar face into two painted regions with their own materials. | Yes |

## Walls

| Command | What it does | Changes the model |
|---|---|---|
| `walls configure` | Change wall settings: reference line, slant, top link and offset, or a complex profile. | Yes |
| `walls curve` | Curve a placed straight wall by a radius, keeping its type, layer and properties. | Yes |
| `walls flip` | Mirror layered walls' layers about their reference lines (inside becomes outside). | Yes |
| `walls options` | List the choices the wall settings take: reference lines (and the project default), top links, wall profiles and the surface sides of walls and slabs. |  |
| `walls save-profile` | Save a closed 2D shape as a named wall profile (a project setting). | Yes |
| `walls set-junctions` | Override how walls meet at their joins: run through, butt, or by material priority. | Yes |
| `walls straighten` | Replace a curved wall with the straight wall between its ends, keeping its settings. | Yes |

## Curtain walls

| Command | What it does | Changes the model |
|---|---|---|
| `curtain corner` | A square corner post where two curtain walls share an end. | Yes |
| `curtain corners` | Every curtain corner, or the corners that touch one wall. |  |
| `curtain delete-corner` | Remove a curtain corner. | Yes |
| `curtain delete-mitre` | Remove a curtain mitre. | Yes |
| `curtain mitre` | A diagonal mitre plate where two curtain walls share a corner. | Yes |
| `curtain mitres` | Every curtain mitre, or the mitres that touch one wall. |  |
| `curtain mullion-family` | Change every mullion of a curtain wall to rectangle, circle, L, T or I. | Yes |
| `curtain mullion-family-info` | The mullion family and profile wall thickness of a curtain wall. |  |
| `curtain pattern` | Apply a repeating panel pattern to a curtain wall. | Yes |
| `curtain patterns` | The available panel patterns and their options. |  |

## Roofs

| Command | What it does | Changes the model |
|---|---|---|
| `roof delete-edge` | Remove one roof edge element. | Yes |
| `roof delete-join` | Remove a roof join. | Yes |
| `roof delete-opening` | Remove a roof opening. | Yes |
| `roof edge` | A fascia, soffit or gutter along every eave of a roof. | Yes |
| `roof edges` | The fascia, soffit and gutter elements of a roof. |  |
| `roof join` | A valley or ridge member along the edge two roofs share. | Yes |
| `roof joins` | Every roof join, or the joins that touch one roof. |  |
| `roof opening` | A polygonal opening cut through a roof. | Yes |
| `roof openings` | Every roof opening, or the openings of one roof. |  |

## Foundations

| Command | What it does | Changes the model |
|---|---|---|
| `foundation delete` | Remove a footing. | Yes |
| `foundation list` | Every footing, or the footings on one level. |  |
| `foundation pad` | A rectangular pad footing centred on a point. | Yes |
| `foundation raft` | A raft footing from a closed polygon. | Yes |
| `foundation reinforce` | A bottom, top or both-face bar mesh over a footing. | Yes |
| `foundation schedule` | Footings grouped by kind, size and material with count, area and volume. |  |
| `foundation strip` | A strip footing along a line. | Yes |

## Steel connections

| Command | What it does | Changes the model |
|---|---|---|
| `steel check` | Check bolt shear and plate bearing, or the weld, against a force. | Yes |
| `steel connection` | A bolted or welded plate connection at a point. | Yes |
| `steel connections` | Every steel connection, or the connections on one level. |  |
| `steel delete-connection` | Remove a steel connection and its parts. | Yes |

## Trusses

| Command | What it does | Changes the model |
|---|---|---|
| `truss create` | A parallel-chord truss from start to end. | Yes |
| `truss delete` | Remove a truss and its members. | Yes |
| `truss delete-load` | Remove a truss point load. | Yes |
| `truss joints` | The truss joints with world coordinates, bottom and top at each panel point. |  |
| `truss list` | Every truss, or the trusses on one level. |  |
| `truss load` | A point load at a truss joint. | Yes |
| `truss loads` | The point loads on a truss with the joint position. |  |

## Reinforcement

| Command | What it does | Changes the model |
|---|---|---|
| `rebar area` | Two orthogonal sets of bars over a rectangular area. | Yes |
| `rebar bending` | The bending schedule rows: shape, segment lengths, bends and count. |  |
| `rebar create` | A reinforcing bar inside a host, straight or with end hooks. | Yes |
| `rebar delete` | Remove a reinforcing bar. | Yes |
| `rebar list` | Every bar, or the bars of one host. |  |
| `rebar path` | Straight bars along each segment of a 3D path. | Yes |
| `rebar schedule` | Bars grouped by mark, diameter and shape with count, length and weight. |  |
| `rebar set` | A set of parallel bars offset from one another. | Yes |
| `rebar sheet` | A reinforcement sheet with a detail view, bar schedule and bending schedule. | Yes |
| `rebar stirrup` | A closed rectangular stirrup. | Yes |
| `rebar tags` | Tag every bar of a host. | Yes |

## Precast

| Command | What it does | Changes the model |
|---|---|---|
| `precast column` | A column built as stacked precast segments with marks. | Yes |
| `precast delete-joint` | Remove a precast joint. | Yes |
| `precast delete-lift` | Remove a lifting point. | Yes |
| `precast joint` | A thin precast joint plate. | Yes |
| `precast lift` | A lifting point on a precast element. | Yes |
| `precast lifts` | The lifting points on a precast element. |  |
| `precast mark` | Give elements sequential erection marks. | Yes |
| `precast schedule` | Marked precast elements with mark, type, class and level. |  |
| `precast sheet` | A shop-drawing sheet with plan, section, elevation and the precast schedule. | Yes |
| `precast split` | Split a placed precast element and mark both pieces. | Yes |

## Rooms and areas

| Command | What it does | Changes the model |
|---|---|---|
| `rooms color-scheme` | The room colour scheme: the field, the colour per value, and every room's value and colour. |  |
| `rooms dwelling` | Put rooms in a dwelling (an apartment or a house). | Yes |
| `rooms separator` | Draw a room separator: a line that bounds rooms where there is no wall. | Yes |
| `rooms set-color-scheme` | Change the room colour scheme; plans fill each room with its colour. | Yes |
| `areas boundaries` | Every area boundary on a level with its scheme, name and area. |  |
| `areas colors` | The area colour scheme: value field, colours and every boundary's value and colour. |  |
| `areas create` | Create an area with its tag (its name, or its scheme, and its area). | Yes |
| `areas create-boundary` | Create a closed area boundary on a level. | Yes |
| `areas delete-boundary` | Remove an area boundary. | Yes |
| `areas mark-boundary` | Mark an existing closed polyline or fill as an area boundary. | Yes |
| `areas plan` | Gross and rentable areas of a level (m2), with each room's area. |  |
| `areas set-colors` | Change the area colour scheme. | Yes |
| `areas tag` | Tag the area boundary that contains a point; the tag follows the boundary. | Yes |

## Library objects

| Command | What it does | Changes the model |
|---|---|---|
| `objects assign-version` | Move placed library objects to a saved version. | Yes |
| `objects check-draft` | Check a parametric object definition without saving it: every error with the field it is in. |  |
| `objects library` | List the library objects (furniture, sanitary, kitchen...): id, name, category, IFC class, size (metres) and parameters with their kind, default and limits. |  |
| `objects load-catalog` | Create library types from a CSV type catalog. | Yes |
| `objects on-curve` | One occurrence every spacing metres from start to end, with both ends. | Yes |
| `objects on-face` | Repeat an object on a grid over a horizontal face. | Yes |
| `objects on-picked-face` | Place an object on a picked horizontal face top or against a vertical face. | Yes |
| `objects on-points` | One occurrence of a library object at each point. | Yes |
| `objects on-roof` | Place an object on the roof under a point, linked to the roof. | Yes |
| `objects on-slab` | Place an object on the highest slab under a point, linked to the slab. | Yes |
| `objects on-surface` | Repeat an object on a grid over an upward, possibly non-planar, surface. | Yes |
| `objects on-wall` | Place an object with its back against the nearest wall face. | Yes |
| `objects place` | Place a library object on a level, optionally standing on the slab under it or fitted against a wall. | Yes |
| `objects place-picture` | Place a picture standing in the 3D model: a thin panel showing a PNG or JPEG. | Yes |
| `objects save-catalog` | Write the object's current type sizes and defaults as a CSV type catalog. |  |
| `objects save-draft` | Save a parametric object definition into the project's library; place it with objects.place. | Yes |
| `objects set-parameters` | Change parameters of placed library objects. | Yes |
| `objects update-from-library` | Regenerate placed objects from the library's current definition (all of them when no elements are given). | Yes |
| `objects versions` | List the saved versions of a library object (the project's and the office's) and its default values. |  |
| `library check-package` | Validate a manufacturer package and return its QA report. |  |
| `library content-packs` | The project's registered content packs with their licence and object ids. |  |
| `library import-package` | Import a valid manufacturer package into a library folder. | Yes |
| `library install-pack` | Import a package and register it with its licence. | Yes |
| `library qa` | Check every library object and report errors, warnings, categories and content hashes. |  |
| `library remove-pack` | Remove a content pack from the project registry. | Yes |
| `parameters global-delete` | Remove a global parameter. | Yes |
| `parameters global-list` | Every global parameter with its numeric value. |  |
| `parameters global-set` | Create or replace a numeric global parameter used by object formulas. | Yes |
| `parameters shared-apply` | Write a shared parameter value on elements. | Yes |
| `parameters shared-delete` | Remove a shared parameter definition. | Yes |
| `parameters shared-list` | Every shared parameter definition with its kind, property set and group. |  |
| `parameters shared-remove` | Remove a shared parameter value from elements. | Yes |
| `parameters shared-save` | Create or replace a shared parameter definition. | Yes |

## Models and assemblies

| Command | What it does | Changes the model |
|---|---|---|
| `models create` | Create an empty model container below the building; draw the unit in it, then place it on levels. | Yes |
| `models explode` | Unlink an instance: its elements become ordinary elements that no longer follow the model. | Yes |
| `models list` | List the project's models (units drawn once and placed on levels) with their GlobalId, name, elevation and how many places use them. |  |
| `models place` | Place a model on a building level as one linked instance (a copy of its elements that follows later edits to the model). | Yes |
| `models update` | Apply the model's current content to every place it is used; edits already do this automatically, so this is for a project loaded with stale instances. | Yes |
| `assembly bom` | A bill of materials for an assembly: one row per type with count and quantity. |  |
| `assembly create` | Group selected elements of one level into an IFC assembly. | Yes |
| `assembly delete` | Remove an assembly; its members stay unless keep_members is false. | Yes |
| `assembly list` | Every assembly with its members, count and total volume. |  |
| `assembly mark-parts` | Mark every part of an assembly's members in order (P1, P2...). | Yes |
| `assembly sheet` | A sheet with the assembly's plan, section and 3D views. | Yes |
| `assembly views-create` | Create a plan detail, a section and a 3D view for an assembly. | Yes |
| `assembly views-list` | The views created for an assembly. |  |
| `spool bom` | A spool's parts grouped by kind, size and material. |  |
| `spool create` | An assembly of fabrication parts. | Yes |
| `spool delete` | Remove a spool, keeping or deleting its parts. | Yes |
| `spool list` | Every spool, or the spools on one level. |  |
| `spool part` | A generic fabrication part between two points. | Yes |
| `spool sheet` | A spool sheet with a detail view and the bill of materials. | Yes |

## Site

| Command | What it does | Changes the model |
|---|---|---|
| `terrain clear-pads` | Remove a terrain's building pads and restore the surface kept before the first pad. | Yes |
| `terrain create` | Create a terrain mesh from survey points ([x, y, z]) on a level, triangulated in plan. | Yes |
| `terrain create-subregion` | A named terrain region with its own material and height offset. | Yes |
| `terrain delete` | Delete a terrain. | Yes |
| `terrain delete-subregion` | Remove a terrain subregion. | Yes |
| `terrain from-contours` | Create a terrain mesh from contour polylines, sampled along each segment before triangulating. | Yes |
| `terrain grade-line` | Flatten a corridor along a line to an elevation. | Yes |
| `terrain grade-point` | Flatten a circular area of a terrain to an elevation. | Yes |
| `terrain list` | List the terrains: GlobalId, name, point count, triangle count and world bounds. |  |
| `terrain pad` | Flatten the terrain vertices inside a closed outline to one elevation (a building pad). | Yes |
| `terrain pad-volumes` | Cut and fill volumes (m3) for each building pad, against the surface before the pads. |  |
| `terrain pads` | List a terrain's building pads: outline points and elevation. |  |
| `terrain slope` | The terrain's slope (percent) and downhill bearing at a point. |  |
| `terrain slope-arrow` | A downhill arrow with a slope label. | Yes |
| `terrain split-subregion` | Split the mesh along a subregion boundary and apply its height offset. | Yes |
| `terrain spot-elevation` | A spot elevation symbol at a plan point on the terrain. | Yes |
| `terrain spot-grid` | Spot levels on a grid across the terrain. | Yes |
| `terrain spot-level` | A spot level cross and elevation label on a site plan. | Yes |
| `terrain subregions` | The terrain's subregions with area, elevation range and cut/fill. |  |
| `site contours` | Contour polylines of a terrain at a fixed elevation interval. |  |
| `site get` | Where the project is: the site's latitude, longitude, elevation and address, and its map conversion (CRS, eastings, northings, height, rotation) and true north. |  |
| `site locate` | Place the project on the map: sets the site's latitude/longitude/elevation and address, an IFC map conversion from the project origin to projected coordinates (eastings/northings computed for the CRS) and true north. | Yes |
| `site plan` | A site-plan worksheet with contours, property lines and a north arrow. | Yes |
| `parcel clear-site-boundary` | Remove the IfcSite footprint boundary. | Yes |
| `parcel create` | A closed property line on the site. | Yes |
| `parcel delete` | Remove a parcel. | Yes |
| `parcel list` | Every parcel with its area, perimeter and segment bearings. |  |
| `parcel set-site-boundary` | Use a parcel's outline as the IfcSite footprint boundary. | Yes |
| `parcel site-boundary` | The IfcSite footprint boundary with points, area and perimeter. |  |
| `parcel tag` | Tag a parcel with its name and area. | Yes |

## 2D drawing and sketches

| Command | What it does | Changes the model |
|---|---|---|
| `draft add` | Draw a line, polyline, arc, circle, rectangle, fill or spline on a level. | Yes |
| `draft apply-fill` | Put a building material on the walls behind a fill of an elevation, so the 3D model and the quantities have it. | Yes |
| `draft convert` | Convert selected 2D lines to walls, or selected closed loops to a slab or a flat roof. | Yes |
| `draft edit-on-drawing` | Move the points of a 2D element on a section or an elevation, trim or extend it, or make a parallel copy. | Yes |
| `draft fill-from-shape` | Fill a closed shape (a polyline, circle or fill) with a pattern, on the same level. | Yes |
| `draft fill-on-drawing` | Fill the space around a point that the lines of a section or an elevation enclose. | Yes |
| `draft list-on-drawing` | The 2D elements drawn on a section, elevation or 3D document, with their points in metres on the drawing. |  |
| `draft on-drawing` | Draw 2D linework, fills, text or dimensions on a section, elevation or 3D document. | Yes |
| `draft patterns` | List the fill patterns available to draft fills. |  |
| `draft tag-on-drawing` | Tag an element on a section or an elevation. | Yes |
| `sketch convert` | Convert a sketch's lines to walls, or its closed loops to a slab or a flat roof. | Yes |
| `sketch create` | Create a sketch worksheet at a height or on a plane: draw with the 2D tools, then convert. | Yes |
| `sketch delete` | Delete a sketch, its drawing and what is drawn on it; converted model elements stay. | Yes |
| `sketch delete-plane` | Remove a named work plane. | Yes |
| `sketch grid-plane` | Save a vertical work plane along a grid axis. | Yes |
| `sketch list` | List the sketches: worksheets used for free 2D drawing on a plane, with their plane and last conversion. |  |
| `sketch pick-lines` | Trace selected elements' plan edges onto the sketch as lines. | Yes |
| `sketch save-plane` | Save a named work plane for reuse by sketches and reference geometry. | Yes |
| `sketch update` | Re-run a sketch's last conversion after its lines changed. | Yes |
| `sketch work-planes` | List the named work planes: saved origins and frames for sketches and reference geometry. |  |
| `worksheets create` | Create a worksheet: a level of its own for 2D work, with its drawing. | Yes |
| `worksheets delete` | Delete a worksheet, its 2D elements and its drawing. | Yes |
| `worksheets list` | List the worksheets (2D-only drawing areas for details and sketches) with their drawings. |  |
| `worksheets rename` | Rename a worksheet and its drawing. | Yes |
| `modellines create` | A 3D model line on a level. | Yes |
| `modellines delete` | Remove a model line. | Yes |
| `modellines from-shape` | Turn a selected 2D shape into a 3D model line at its level. | Yes |
| `modellines list` | Every model line, or the lines on one level. |  |
| `symbolic create` | A view-only line attached to an element, shown in plans and details only. | Yes |
| `symbolic delete` | Remove a symbolic line. | Yes |
| `symbolic from-shape` | Turn a selected 2D shape into a symbolic line of an element. | Yes |
| `symbolic list` | Every symbolic line, or the lines of one host, with their world points. |  |

## Annotation

| Command | What it does | Changes the model |
|---|---|---|
| `annotation add` | Add an annotation: text at a point, a dimension chain, a mark or a leader with text. | Yes |
| `annotation auto-dimension` | Add a dimension chain along a row of aligned elements. | Yes |
| `annotation grid-dimension` | Add one dimension chain between a level's grid axes. | Yes |
| `annotation overall-dimension` | Add one overall dimension across the selection's combined plan bounds. | Yes |
| `annotation symbol` | Place a tag, north arrow, scale bar, revision cloud, angle/radius/diameter, level or spot symbol. | Yes |
| `annotation tag` | Tag an element with its Mark/size (or a chosen style and template). | Yes |
| `annotation tag-all` | Tag every untagged door, window and wall on a level (or the given elements). | Yes |
| `keynotes delete` | Remove a keynote from the table; the keynotes already placed keep the text they show. | Yes |
| `keynotes list` | List the project's keynotes: code, text and category, sorted by code. |  |
| `keynotes place` | Place a keynote on a plan: its text at [x, y], optionally with a leader to another point. | Yes |
| `keynotes refresh` | Rewrite every placed keynote's text from the table (one undo step); returns how many changed. | Yes |
| `keynotes save` | Add or change a keynote in the table; run keynotes.refresh to rewrite the keynotes already placed. | Yes |
| `matchline create` | A matchline with its label at the midpoint. | Yes |
| `matchline delete` | Remove a matchline and its label. | Yes |
| `matchline list` | Every matchline on a level. |  |

## Drawings and sheets

| Command | What it does | Changes the model |
|---|---|---|
| `drawings annotation-crop` | Crop only a drawing's annotations (tags, dimensions, symbols) to a paper rectangle. | Yes |
| `drawings create` | Create a drawing. | Yes |
| `drawings delete` | Delete a drawing and its marker; it is also taken off every sheet it was placed on. | Yes |
| `drawings dependent` | A dependent cropped view that inherits its parent's view. | Yes |
| `drawings dependents` | Every dependent view, or the dependents of one drawing. |  |
| `drawings detail` | Set a drawing's detail level (coarse, medium, fine or empty). | Yes |
| `drawings export` | Export a drawing as SVG, DXF or DWG (pdf: put it on a sheet and use sheets.export). |  |
| `drawings hidden` | The elements hidden in this drawing by its own list. |  |
| `drawings hide` | Hide elements in this drawing only. | Yes |
| `drawings list` | List the project's drawings: floor plans, sections and elevations with GlobalId, name, kind and level. |  |
| `drawings rename` | Rename a drawing; its markers and the sheets it is placed on show the new name. | Yes |
| `drawings set-path` | Replace a section or elevation marker's path: bend it with more points or curve a segment with a bulge. | Yes |
| `drawings set-scale` | Set a drawing's scale (1:N); coarser drawings use the project's model view options. | Yes |
| `drawings set-view` | Change a drawing's view: its depth, a section's tilt and base height, or its crop rectangle. | Yes |
| `drawings show` | Show elements hidden in this drawing. | Yes |
| `drawings show-all` | Show every element hidden in this drawing. | Yes |
| `sheets create` | Create an empty sheet; it gets the next number (A01, A02...). | Yes |
| `sheets delete` | Delete a sheet; the drawings placed on it are kept. | Yes |
| `sheets export` | Export a sheet as PDF, SVG, DXF or DWG. |  |
| `sheets get` | Describe one sheet: its drawings, legends, symbols, title block fields and placed tables. |  |
| `sheets list` | List the sheets: number, title, paper size and the drawings placed on each. |  |
| `sheets papers` | List the paper sizes a sheet can use, with their width and height in mm. |  |
| `sheets place-drawing` | Put a drawing on a sheet at a scale (1:100 by default). | Yes |
| `sheets place-legend` | Place the legend of the sheet's purpose (renovation statuses, fills) at a free spot. | Yes |
| `sheets place-picture` | Place a picture (PNG or JPEG) on a sheet, such as a logo, a render or a site photo. | Yes |
| `sheets place-schedule` | Place a schedule table on a sheet; it prints with the sheet and updates with the model. | Yes |
| `sheets place-symbol` | Place a north arrow, scale bar, revision cloud or a text on a sheet. | Yes |
| `sheets place-table` | Place a fixed table on a sheet. | Yes |
| `sheets quantities` | Make or update the bill-of-quantities sheets: counts, lengths, surfaces and volumes by type, materials, rooms. | Yes |
| `sheets remove-drawing` | Take a drawing off a sheet; the drawing itself is kept. | Yes |
| `sheets remove-item` | Take a legend, symbol or schedule table off a sheet. | Yes |
| `sheets set-drawing` | Move a drawing already on a sheet, change its scale there, or retitle it. | Yes |
| `sheets set-purpose` | Set the purpose (pen set, styles, renovation filter) a sheet prints with. | Yes |
| `sheets set-symbol` | Move a sheet symbol or picture, or change its text, size or the drawing a scale bar follows. | Yes |
| `sheets set-title-block` | Edit a sheet's title block fields or move the title block. | Yes |
| `sheets update` | Change a sheet's title, number, paper size or background colour. | Yes |
| `fonts add` | Keep a font file with the project, so every version, .nic file and PDF export carries it. | Yes |
| `fonts annotation` | Set the font of one text, mark, leader or dimension annotation. | Yes |
| `fonts list` | The project's font roles (body, heading and its own), the family each one prints with, and the font files kept with the project with their family and style. |  |
| `fonts remove` | Stop keeping a font file with the project (older versions keep it). | Yes |
| `fonts set` | Choose the families the project prints with: body (notes, dimensions, tags, tables, title block), heading (drawing titles, the project name, sheet titles, legend and table titles) and any own role. | Yes |
| `deliver package` | Write the delivery package: the drawing set as one PDF and per sheet, DXF sheets, the IFC model (georeferenced when the project is on the map), schedules as CSV and a transmittal listing the contents, the version it describes and open issues; optionally zipped. |  |
| `legend create` | A free-form legend view (a worksheet) that can be placed on sheets. | Yes |
| `legend list` | Every legend view with its worksheet and drawing. |  |
| `legend place` | Place a legend view's drawing on a sheet. | Yes |
| `viewfilters assign` | Assign or remove a view filter on a drawing. | Yes |
| `viewfilters delete` | Remove a view filter. | Yes |
| `viewfilters list` | Every view filter with its id, name and rules. |  |
| `viewfilters save` | Save a view filter. | Yes |
| `scope assign` | Scope a drawing to a box, or clear it. | Yes |
| `scope create` | Save a named 3D scope box from its min and max corners. | Yes |
| `scope delete` | Remove a scope box. | Yes |
| `scope list` | Every scope box with its id, name and corners. |  |
| `scope selection-bounds` | The world bounding box of selected elements, ready for scope.create. | Yes |

## Schedules

| Command | What it does | Changes the model |
|---|---|---|
| `schedules delete` | Delete a custom schedule, or reset a built-in one to its default definition. | Yes |
| `schedules embedded` | The child schedule's rows related to the selected parent elements. |  |
| `schedules export` | Export a schedule as a CSV file. |  |
| `schedules fields` | List the fields a schedule of these IFC classes can show: attributes, info, quantities and properties. |  |
| `schedules get` | Compute a schedule: its columns, rows (with the GlobalIds each row stands for), totals and count. |  |
| `schedules list` | List the schedules (door, window, wall... tables) with the classes and fields of each. |  |
| `schedules save` | Create or change a schedule definition (stored in the project settings). | Yes |
| `keys apply` | Apply a key's property values to selected elements. | Yes |
| `keys clear` | Remove the key label from selected elements (their values stay). | Yes |
| `keys delete` | Remove a key schedule; values already applied stay. | Yes |
| `keys list` | Every key schedule with its keys and property values. |  |
| `keys save` | Save a key schedule: named keys that assign shared property values. | Yes |

## Cost and construction sequence

| Command | What it does | Changes the model |
|---|---|---|
| `cost estimate` | The bill of quantities: a row for each type with its quantity, price for one unit (labour, material, equipment, other) and cost, and the totals. |  |
| `cost export` | Write a copy of the model with the bill in it as an IfcCostSchedule: an item for each type with its quantity, price and elements. |  |
| `cost over-time` | The cost of the works in each period of the construction schedule, and the sum up to it. |  |
| `cost set-prices` | Set the prices of types and the project's currency. | Yes |
| `sequence add` | Add a task to the construction schedule. | Yes |
| `sequence assign` | Give elements to a task. | Yes |
| `sequence calendar` | Set the weekdays people work and the holidays. | Yes |
| `sequence delete` | Delete tasks and the tasks inside them. | Yes |
| `sequence generate` | Make a schedule from the model: a task for each trade on each level, linked in building order, with its elements. | Yes |
| `sequence import` | Import a schedule from Microsoft Project (XML) or Primavera P6 (XER). | Yes |
| `sequence list` | List the construction schedule: every task with its number, dates, working days, links, slack, whether it is on the critical path and its elements, and the work calendar. |  |
| `sequence render` | Render the construction schedule into a video, from its first day to the finished building. |  |
| `sequence snapshot` | A 3D picture of the building as it stands on a date: what is not built yet is hidden, and what is being built, demolished, up for a while or worked on has a colour. |  |
| `sequence unassign` | Take elements out of a task, or out of every task. | Yes |
| `sequence unscheduled` | The new elements that no task builds. |  |
| `sequence update` | Change a task of the construction schedule; the tasks that wait for it follow. | Yes |

## Graphics and materials

| Command | What it does | Changes the model |
|---|---|---|
| `graphics purpose` | Switch the view to a graphic purpose (renovation filter, visibility and overrides). |  |
| `graphics set` | Change a graphic setting (pen, visibility, override) in the project's graphics state. |  |
| `graphics state` | The current pen, purpose and graphics state of the model. |  |
| `graphics tables` | The project's pens, line types, fills, element styles, overrides, purposes and filters. |  |
| `materials add-standard` | Add the standard building materials to the project. | Yes |
| `materials assign` | Give elements a building material, or a composite (walls and slabs take its thickness). | Yes |
| `materials list` | List the building materials and composites in the project. |  |
| `materials purge` | Remove unused materials. | Yes |
| `attributes catalogue` | List the project's attribute groups with their counts, and its layers, materials, surfaces and composites, so an attribute file can be exported or imported with the right groups selected. |  |
| `attributes export` | Write the project's pens, line types, fill patterns, element styles, visibility and override sets, layer combinations, purposes, renovation styles, layers, materials, surfaces and composites to one self-contained JSON file, to carry the office's standards to another project. |  |
| `attributes import` | Import an attribute file into the open project: settings tables merge by name, IFC layers, materials, surfaces and composites are created where missing (or updated with replace). | Yes |
| `classifications add-reference` | Add a code (reference) under a classification system. | Yes |
| `classifications assign` | Assign classification references to elements (one undo step). | Yes |
| `classifications create-system` | Create a classification system (or use a shipped one by name). | Yes |
| `classifications list` | List the classification systems and their references. |  |
| `classifications of-element` | List the classifications assigned to the given elements. |  |
| `classifications unassign` | Remove classification references from elements. | Yes |

## Views and pictures

| Command | What it does | Changes the model |
|---|---|---|
| `view camera` | Put the app's 3D view camera at `eye` looking at `target`, in perspective (display only). |  |
| `view hide` | Hide elements in the app's view (display only: the model does not change). |  |
| `view isolate` | Show only these elements in the app's view (display only). |  |
| `view render-lod` | Set the 3D display level (full or simplified). | Yes |
| `view render-lod-skip` | Choose IFC classes the simplified 3D display also skips. | Yes |
| `view section-box` | Cut the app's 3D view to a section box around elements or an explicit box, or remove it (display only; views.save keeps a box with `section_box`). |  |
| `view set-work-plane` | Store a work plane on a level. | Yes |
| `view show-all` | Show every element again in the app's view. |  |
| `view style` | Switch the app's view modes as the View menu does: lines only, white model, sketch style, x-ray, sun shadows and perspective. |  |
| `view trace` | Trace reference in the app's plan view: show the plan of the level below or above faintly under the active one, or turn it off (display only). |  |
| `view work-plane` | The work plane stored on a level, or {} when it has none. |  |
| `view zoom` | Zoom the app's view to these elements, or to the whole model when none are given. |  |
| `views apply` | Show a saved view in the app (its level, cuts, layers and style). | Yes |
| `views delete` | Delete a saved view. | Yes |
| `views list` | List the project's saved views by name, with what each stores (level, plan or 3D, cuts, layers, style). |  |
| `views save` | Save a named view: the level, plan or 3D, the plan cut, 3D cut planes, hidden layers and style. | Yes |
| `snapshot take` | Take a picture of the model to check your work: a 3D view (optionally framed on elements, with what your task changed coloured as the app's Compare shows it), a floor plan, a section or elevation, any drawing, or a sheet. |  |
| `walkthrough delete` | Delete a saved walkthrough. | Yes |
| `walkthrough list` | List the project's walkthroughs (camera paths for a video): cameras in metres, duration, frame rate, size and frame count. |  |
| `walkthrough render` | Render a saved walkthrough into a video: one picture per frame with the windowless renderer, joined by ffmpeg. |  |
| `walkthrough save` | Add or replace a walkthrough: the camera moves along the cameras at an even speed for the duration. | Yes |
| `measure points` | Measure through points like the Measure tool: each segment, the total length, the 3D distance between the first and last point and, for a closed outline, its plan area and perimeter (metres). |  |

## Import, export and links

| Command | What it does | Changes the model |
|---|---|---|
| `import formats` | List the mesh file formats the importer reads (OBJ, STL, PLY, COLLADA, glTF/GLB and FBX). |  |
| `import gbxml` | Create rooms from a gbXML file's spaces. | Yes |
| `import mesh` | Import a mesh (OBJ, STL, PLY, COLLADA, glTF/GLB or FBX) as a proxy on a level, scaled, rotated about Z and moved. | Yes |
| `import pointcloud` | Import a point cloud as a visible proxy on a level, decimated to a marker per point. | Yes |
| `import pointcloud-formats` | List the point-cloud file formats the importer reads (XYZ, PTS, CSV/TXT, LAS, LAZ and E57). |  |
| `import saf` | Create columns and beams from a SAF file. | Yes |
| `export cobie` | Export the model as a COBie workbook (facility, floors, spaces, types, components, attributes). |  |
| `export gbxml` | Export the model's rooms as gbXML (spaces, floors, roofs, walls) for energy analysis. |  |
| `export ifc` | Export the model as an IFC file. |  |
| `export options` | List what an IFC export can include: scopes, product classes with counts, levels and defaults. |  |
| `export saf` | Export the columns, beams and members as SAF JSON for structural analysis. |  |
| `export validate-cobie` | Check a COBie workbook's required sheets, columns and keys. |  |
| `exchange apply` | Merge changes of a returned IFC file into the model, as one undo step. | Yes |
| `exchange review` | Compare an IFC file that comes back from another program with the model: moved, other shape, properties, new and missing elements. |  |
| `links add` | Link an IFC file as a read-only reference on a level (default the first), with a placement. | Yes |
| `links explode` | Turn a linked model into editable copies: every source product becomes a normal element tagged with its source identity; the read-only proxy is removed. | Yes |
| `links list` | List the linked models: GlobalId, name, path, source element count, triangles, transform and update time. |  |
| `links monitor-status` | Report changed, removed and newly added source elements for every monitored (exploded) linked model. |  |
| `links monitor-sync` | Apply changed source attributes/properties to unmodified host copies; report or resolve conflicts. | Yes |
| `links push-monitored` | Write host edits of monitored copies back to their linked source IFC files. | Yes |
| `links refresh` | Rebuild every linked model whose source file changed; unchanged links are left alone. | Yes |
| `links remove` | Remove a linked model from the project (the linked file itself is left alone). | Yes |
| `links set-transform` | Move, rotate or scale a linked model and rebuild it. | Yes |
| `links stale` | List linked models whose source file changed, is missing or is unreadable since the last update. |  |
| `links update` | Re-read a linked model's file and rebuild its geometry (same GlobalId). | Yes |
| `underlays add` | Place a DXF, DWG, PDF or image file as an underlay on a level, to trace over or convert. | Yes |
| `underlays convert` | Turn a DXF, DWG or vector-PDF underlay's linework (and PDF text) into editable 2D elements on its level. | Yes |
| `underlays list` | List the project's underlays: id, file, level, placement and display settings. |  |
| `underlays remove` | Remove an underlay from the project (and its copied file once nothing uses it). | Yes |
| `underlays update` | Move an underlay or change how it is shown (opacity, tint, clip, 3D, visibility...). | Yes |

## Checks and issues

| Command | What it does | Changes the model |
|---|---|---|
| `checks ids-report` | Write the report of the last IDS check as a file. |  |
| `checks run` | Run model checks: schema (IFC validation), ids (information requirements), clash (collisions), model (duplicates, rooms, zero-length walls...) and rules (the project's own limits, see rules.list). |  |
| `rules delete` | Delete rules of the project. | Yes |
| `rules export` | Write the project's rules as a JSON file, for another project. |  |
| `rules fields` | What a rule can ask of each subject (rooms, doors, stairs, building...): its fields, with their kind (length in m, area in m2, percent, count or text). |  |
| `rules import` | Add the rules of a file made with rules.export. | Yes |
| `rules list` | The project's rules by name. |  |
| `rules propose` | Propose the rules of a regulation you read (rules.read, or a page the user pointed to). | Yes |
| `rules read` | Read the text of a regulation the user points to, some pages at a time, to propose its rules (rules.propose). |  |
| `rules set` | Add or replace a rule: every element of the subject (that meets `when`) must have field op value, or `count` of them. | Yes |
| `issues comment` | Add a comment to an issue. | Yes |
| `issues create` | Create a BCF issue with a viewpoint (camera, selected elements) and optional comments. | Yes |
| `issues export-bcf` | Export the project's issues as a BCF 2.1 .bcfzip for another BIM tool. |  |
| `issues import-bcf` | Merge a .bcfzip into the project's issues by topic GUID; components are matched by IFC GlobalId. | Yes |
| `issues list` | List the project's BCF issues: id, title, type, status, priority, assignee, comments and viewpoint. |  |
| `issues update` | Change an issue's title, description, type, status, priority, assignee, viewpoint or comments. | Yes |

## MEP

| Command | What it does | Changes the model |
|---|---|---|
| `mep assign` | Put elements in a system; their ports of its domain take its kind. | Yes |
| `mep browser` | A system's elements with design values and connections. |  |
| `mep catalogue` | List the terminal and equipment kinds (with ports and design values) and the system kinds. |  |
| `mep connect` | Connect every pair of free ports that touch (one system, or the whole model). | Yes |
| `mep create-system` | Create a distribution system of a kind (supply_air, cold_water, sanitary, power...). | Yes |
| `mep double-line-plan` | A double-line MEP plan as SVG, with the real segment widths. |  |
| `mep drain-run` | Draw a drain pipe falling at a slope through plan points. | Yes |
| `mep families` | The project's authorable MEP families. |  |
| `mep family-delete` | Remove an authorable MEP family. | Yes |
| `mep family-save` | Save an authorable terminal, equipment, fitting or accessory family. | Yes |
| `mep fitting-loss` | Override a fitting's K factor. | Yes |
| `mep fitting-table-set` | Change the project-editable fitting values. | Yes |
| `mep fitting-tables` | The project-editable fitting-loss values for each discipline. |  |
| `mep fitting-value` | The effective fitting loss: an element override, else the project table. |  |
| `mep flex-run` | A flexible duct or pipe through 3D points. | Yes |
| `mep insulation` | Insulation on ducts, pipes and cable trays. | Yes |
| `mep network` | A system's network: its source, tree, unreached elements, open ports and loops. |  |
| `mep place` | Place a terminal or piece of equipment (diffuser, AHU, WC, basin, drain, board, socket, light...). | Yes |
| `mep riser-diagram` | A riser diagram as SVG, with each segment at its real heights. |  |
| `mep run` | Draw a connected duct/pipe/tray run through 3D points with elbows; its ends join touching ports or tee into a segment they land on. | Yes |
| `mep schematic` | A network schematic as SVG: unique segment ends as nodes, segments as edges. |  |
| `mep set-design` | Set an MEP element's design values. | Yes |
| `mep single-line-plan` | A single-line MEP plan as SVG, with riser circles. |  |
| `mep space` | An MEP analysis space separate from rooms. | Yes |
| `mep spaces` | Every MEP space, or the spaces on one level. |  |
| `mep systems` | List the MEP distribution systems with their kind, domain, element count and open ports. |  |
| `mep zone` | Create an IfcZone grouping spaces. | Yes |
| `mep zone-equipment` | Add equipment or spaces to a zone. | Yes |
| `mep zones` | Every zone with its members. |  |
| `hvac apply-sizes` | Write the air system's duct sizes and design flows (one undo step). | Yes |
| `hvac natural-ventilation` | Estimate each room's natural ventilation through its windows, doors and curtain wall vents, and through other rooms, against the fresh air it needs. |  |
| `hvac size` | Room airflows, duct sizes (equal friction, velocity limits), pressure drop and fan duty for an air system. |  |
| `plumbing apply-sizes` | Write the water system's pipe sizes and design values (one undo step). | Yes |
| `plumbing size` | Peak flows, pipe sizes and the pressure left at each fixture for a cold or hot water system. |  |
| `drainage apply-sizes` | Write the drainage system's pipe sizes (one undo step). | Yes |
| `drainage size` | Sanitary or storm flows, pipe and stack sizes and slope checks for a drainage system. |  |
| `electrical apply-schedule` | Write the board's chosen breakers, cables and balanced phases to its circuits (one undo step). | Yes |
| `electrical circuits` | List the distribution boards and circuits. |  |
| `electrical create-circuit` | Create a circuit from a board to devices. | Yes |
| `electrical panel-schedule` | A board's circuits with breakers, cables, voltage drop, phase loads and the main breaker. |  |
| `fire connect` | Connect sprinkler heads with pipe rows, a fire system and a zone. | Yes |
| `fire demand` | Heads, design area, flow and pressure for the sprinkler system. |  |
| `fire sprinkler` | A sprinkler head on a level. | Yes |
| `engineering set-settings` | Change some of a discipline's engineering settings (codes, limits, tables). | Yes |
| `engineering settings` | Read a discipline's engineering settings and their defaults. |  |

## Structural analysis

| Command | What it does | Changes the model |
|---|---|---|
| `structure analyse` | Analyse the structure after the project's design code: loads, wind, earthquake, second-order effects; checks of members, load-bearing walls, slabs and footings, with the concrete's reinforcement. |  |
| `structure diagrams` | Each member's peak force, moment or deflection, with where it is (envelope of the ULS combinations; SLS for deflection). |  |
| `structure results` | The stored structural results on the members (from the last applied analysis). |  |
| `structure save-results` | Analyse and store the results on the elements and the IFC analysis model (one undo step). | Yes |
| `results import` | Store member analysis results from a JSON file. | Yes |
| `results list` | Every element with stored analysis results. |  |

## Scripts and plugins

| Command | What it does | Changes the model |
|---|---|---|
| `script run` | Run a Python script in the project's console (the model is `ifc`, NicBim commands are in `bridge`). | Yes |
| `visual custom-delete` | Remove a custom node. | Yes |
| `visual custom-list` | Every custom node with its version, description and graph. |  |
| `visual custom-run` | Run a custom node's graph as one undo step. | Yes |
| `visual custom-save` | Save a node graph as a reusable custom node. | Yes |
| `visual graph-save` | Save a node graph as a visual script. | Yes |
| `visual graph-steps` | The steps a node graph runs, in dependency order. |  |
| `visual ops` | The operations a node graph can use, with their argument names. |  |
| `visual package-export` | Write custom nodes as a versioned package file. |  |
| `visual package-import` | Load custom nodes from a package file. | Yes |
| `visual run` | Run a saved visual script as one undo step. | Yes |
| `visual save` | Save a linear visual script. | Yes |
| `visual scripts` | Every saved visual script. |  |
| `plugins enable` | Enable or disable an installed plugin (disabled plugins do not load). | Yes |
| `plugins install` | Copy a plugin into the plugins folder and record its hash. | Yes |
| `plugins list` | Installed plugins with version, permissions, enabled state and a hash check. |  |
| `plugins uninstall` | Remove an installed plugin's file and registry entry. | Yes |
