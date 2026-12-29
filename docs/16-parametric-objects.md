<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# 16 — Parametric objects: customisable library objects as data

**Status: Decided (D99, 2026-10-22); part A built; part B, the Object Editor (§6), built (D101, 2026-10-25).**

## Why

Before D99 the library (D86) was 21 Python functions in `python/kimbim/library.py`, each with a short, fixed list of
parameters. The chair had width, depth, height and seat height, and always four square legs at the corners
(`_legs()`). Offices added objects by writing Python files that called `define()`, which NicBim ran in-process.

Two problems:

1. **Too little to customise.** An architect cannot change how many legs a chair has, their angle, where they meet
   the seat or what the backrest is. Archicad's GDL objects and Revit's families can.
2. **Objects are code.** A shared object file can read, delete or send the user's files. Once objects are
   customised and passed around (sent by a consultant, downloaded, kept inside a project someone else opens),
   running them is not acceptable.

The fix for both: **an object is a data file that the app reads, never runs**, with enough parameters, formulas,
parts and patterns to describe furniture, fixtures and equipment, and an Object Editor in the app to make one
without code.

## Success

The owner opens the bundled chair, gives it three splayed legs at 8° set on a circle under a round seat, swaps the
back for slats, saves it to the office library, places it, and sees it right in 3D, in plan, in a schedule and in
the exported IFC (valid against the schema, opening in Bonsai). Nothing in the object file can execute.

## References

Archicad's library parts (GDL: parameters, macros, 2D and 3D scripts, hotspots) are the default model; Revit's
families (type and instance parameters, nested families, formulas) are the fallback where Archicad has nothing
(D61, D92). GDL is a language of its own with no file access; NicBim goes further and has no language at all,
only formulas.

## 1. The format

One JSON file per object, extension `.nicobj`, format id `kimbim-object/1` (no older format is kept: NicBim is
unreleased, so formats change outright). JSON because the store diffs and hashes it like settings, and the
Object Editor writes it, so nobody needs to type it by hand.

```json
{
  "format": "kimbim-object/1",
  "id": "chair",
  "name": "Chair",
  "category": "furniture",
  "ifc": {"IFC4": ["IfcFurnitureType", "CHAIR", null], "IFC2X3": ["IfcFurnitureType", null, "CHAIR"]},
  "origin": [0, 0],
  "params": [ ... ],
  "parts":  [ ... ],
  "symbol": [ ... ]
}
```

- `id` is unique within its source (bundled, office or project, §5). `name` and labels have an `es` entry for
  the Spanish UI (`{"en": "Chair", "es": "Silla"}`); a plain string is used for both.
- `ifc` maps schema families to (type class, predefined type, element type), as `Obj.ifc` does today.
- `origin` is the insertion point in object metres from the left front corner (D92). Front at y = 0 (Archicad).
- Lengths are metres, angles degrees, everywhere in the file.
- `meta` is optional: an object of text values such as `licence`, `manufacturer`, `version`, `source` and
  `thumbnail`. The library lists it and the QA report warns when a licence or version is missing. It is data
  only; the app never fetches or runs it.

### Parameters

| Kind | Value | UI in Properties and the editor |
|------|-------|----------------------------------|
| `length` | metres, `min`/`max` | length field in the project's unit |
| `angle` | degrees, `min`/`max` | number with ° |
| `count` | whole number, `min`/`max` | spin box |
| `bool` | true/false | check box |
| `choice` | one of `options` (ids with labels) | drop-down |
| `material` | a building material's name (D96) | drop-down of the model's materials |

```json
{"key": "legs",   "kind": "count",  "label": {"en": "Legs", "es": "Patas"}, "default": 4, "min": 1, "max": 8},
{"key": "layout", "kind": "choice", "label": "Leg layout", "default": "corners",
 "options": [{"id": "corners", "label": "At the corners"}, {"id": "circle", "label": "On a circle"}]},
{"key": "radius", "kind": "length", "label": "Leg circle radius", "default": 0.18, "min": 0.05, "max": 1,
 "show_when": "layout == 'circle'"},
{"key": "splay",  "kind": "angle",  "label": "Leg splay", "default": 0, "min": 0, "max": 20}
```

- `default`, `min` and `max` may be formulas over other parameters (`"max": "seat_h - 0.1"`); values are clamped
  as `Param.clean` does today, `count` rounded first.
- `show_when` hides a parameter whose condition is false (the backrest's settings when the back is *none*). Hidden
  parameters keep their values.
- `group` (optional) puts parameters under a heading in the Object settings dialog (*Legs*, *Back*, D100). Like a
  label it is text or `{"en": ..., "es": ...}`; plain text is translated by the app when it knows the word (the bundled objects' headings).
- Parameter labels are unique within an object. An unreadable `choice` or `bool` value in an edit fails the edit;
  it never silently takes the default.
- `width`, `depth` and `height` keep their meaning: the type name (`Chair 450x520x850`) and the placement preview
  box use them, as today.

### Formulas

Any number in a part, and a parameter's `default`/`min`/`max`/`show_when`, may be a formula string. The evaluator
is written for NicBim (a small recursive-descent parser in `kimbim/objexpr.py`); **Python's `eval` is never used**.

- Literals: numbers, `'text'` (for comparing choices), `true`, `false`.
- Names: parameters; `pi`; inside a repeat, `i` (0-based index) and `n` (the count); anchor fields
  (`seat.top`, `seat.anchors.back_edge.x`).
- Operators: `+ - * / ^ %`, comparisons, `and or not`, unary minus.
- Functions: `if(c, a, b)`, `min`, `max`, `abs`, `sqrt`, `round`, `floor`, `ceil`, `clamp(x, lo, hi)`,
  `sin cos tan asin acos atan atan2` (degrees).
- No assignment, no loops, no attribute access beyond the names above, no strings other than literals.
- Limits: 500 characters per formula, nesting depth 32, **5,000 solids per object** after repeats, 50 parts deep
  through `use`. Going over is an error for that object (§7), never a hang.
- Work budget: every part copy evaluated counts against 4 × 5,000 = 20,000, including copies that end up
  skipped (`when` false, too thin), so a hostile file cannot burn time inside the solid limit. Every symbol
  copy counts too, and one build evaluates at most 200,000 points (solids' point lists, profiles and paths,
  and the symbol's curves together).
- Every number a field takes must be finite (a string such as `'1e400'` is not a number); a zero direction
  or a profile sweep's path with two points in one place is an error naming the field, at load or for the
  edit that makes it, never inside the model.
- Errors name the field: `parts.leg.cylinder.h: unknown name "seat_hh"`.

## 2. Parts

`parts` is a list; each part has a unique `id` (matching `^[a-z][a-z0-9_]*$`) and one shape, or a `use` (below).

### Shapes

| Shape | Fields | IFC (§4) |
|-------|--------|----------|
| `box` | x, y, z, dx, dy, dz | IfcExtrudedAreaSolid, rectangle profile |
| `cylinder` | r, h (axis +z from the part origin) | IfcExtrudedAreaSolid, circle profile |
| `cone` | r1 (at the part's origin), r2 (at the far end), h | IfcRevolvedAreaSolid |
| `box` with `taper` | the far end's size as a fraction (0–1) | IfcExtrudedAreaSolidTapered |
| `prism` | points (polygon in x, y), z, h | IfcExtrudedAreaSolid, arbitrary closed profile |
| `revolve` | profile (points in x, z), angle (360 default) | IfcRevolvedAreaSolid |
| `sweep` | `r` (a tube) or profile (points), path (3D points) | IfcSweptDiskSolid for tubes; a profile becomes one extrusion per path segment |
| `ellipsoid` | r (around z), rz (up/down, default r), cx, cy, cz | IfcRevolvedAreaSolid of a trimmed IfcEllipse half-arc: smooth, drawings show the outline (D426) |
| `rounded_box` | x, y, z, dx, dy, dz, r (vertical edges) | IfcExtrudedAreaSolid, IfcRoundedRectangleProfileDef (D426) |

Points are lists of numbers or formulas, or generators: `{"ellipse": [cx, cy, rx, ry], "n": 12}`,
`{"rounded_rect": [x, y, dx, dy, r], "n": 4}` (`rounded_rect` needs n ≥ 1, `ellipse` n ≥ 3). Box, cylinder, cone and prism take positions in the part's
frame (`cylinder: {cx, cy, z, r, h}`). A shape too thin to exist (a size ≤ 0.1 mm) is skipped, as
`Shape.box` does today.

### Placement

```json
{"id": "leg", "material": "frame",
 "repeat": {"count": "legs", "on": "seat.anchors.{layout}"},
 "cone": {"r1": 0.015, "r2": 0.02, "h": "seat_h - 0.04"},
 "rotate": {"axis": "away_from_centre", "angle": "splay"}}
```

- `axes: ["y", "z", "x"]` names the world axes the part's local x, y and z run along (signed: `"-x"`),
  for profiles drawn in an upright plane (a car's side, its wheels). The three axes must be distinct and form a
  right-handed set; a left-handed one is an error.
- `at: [x, y, z]` moves the part; `rotate: {axis, angle}` turns it about its own origin. `axis` is `x`, `y`,
  `z`, a vector, or `away_from_centre` (each copy of a repeat tilts its far end away from the copies' centroid: splayed legs;
  a single copy does not tilt).
- `attach: "seat.anchors.back_edge"` sets the part's origin and orientation on an anchor; `at` and `rotate` then
  apply in the anchor's frame.
- `when: "back != 'none'"` leaves the part out when false.
- `material: "frame"` is its material slot. Slots are declared in `materials` (`{"frame": {"label": "Frame",
  "default": "Timber - finish"}}`) and become `material` parameters, as D97's `mat_<part>` do today.

### Anchors

A part may have only anchors and no shape (a frame other parts hang from). A part may declare named anchors: a point, an x direction and a z direction, in formulas.

```json
{"id": "seat", "box": {"x": 0, "y": 0, "z": "seat_h - 0.04", "dx": "width", "dy": "depth", "dz": 0.04},
 "anchors": {
   "corners": {"pattern": "rect_corners", "inset": 0.03, "z": "seat_h - 0.04", "dir": "down"},
   "circle":  {"pattern": "circle", "cx": "width/2", "cy": "depth/2", "r": "radius", "z": "seat_h - 0.04", "dir": "down"},
   "back_edge": {"x": "width/2", "y": "depth - 0.02", "z": "seat_h"}
 }}
```

- Every shape has built-in anchors: `centre`, `top`, `bottom`, and for boxes `front`, `back`, `left`, `right`
  (face centres, facing out).
- `pattern` anchors are a set of frames: `rect_corners` (always the four corners, inset; a repeat on it ignores `count`), `circle` (`count` spread
  evenly, from the repeat), `line` (from, to, count), `grid` (nx, ny, dx, dy). A repeat `on` a pattern anchor
  gets one copy per frame; `count` asks the pattern for that many.

### Repeats

`repeat` makes `count` copies (at most the 5,000-solid limit): `on` a pattern anchor, or `step: [dx, dy, dz]`
and `turn` (degrees about z per copy) for linear and polar arrays. Inside a repeated part, `i` and `n` are the
copy's index and the count (slat `k` at `x: "0.05 + i * (width - 0.1) / (n - 1)"`).

### Variants and nested objects (`use`)

```json
{"id": "back", "when": "back != 'none'", "attach": "seat.anchors.back_edge",
 "use": "back_{back}", "with": {"width": "width", "height": "height - seat_h"}}
```

- `use` names a **component** in the same file (`components: {"back_slats": {params, parts}, ...}`) or another
  library object (`"office:stool"`). `{name}` inside it is replaced by that choice parameter's value, so a
  choice picks a variant. `with` passes values (formulas over the caller's parameters); the rest keep the
  component's defaults.
- A component is an object without IFC class or origin of its own: Archicad's macros, Revit's nested families.
  Cycles (`a` uses `b` uses `a`) are an error.

## 3. The plan symbol

- `symbol` (optional) is 2D in object metres: kinds `line`, `rect`, `circle`, `arc`, `polygon`, with formulas,
  `when` and `repeat` as parts have. The bundled objects keep their drawn symbols (the WC's bowl, the bed's
  pillows).
- Without `symbol`, the symbol is the **outline of the parts seen from above**: each solid's plan footprint,
  unioned (the chair's seat rectangle and the splayed feet sticking out past it), drawn as the projection lines.
- Floor plans, the Library panel's thumbnails and DXF use it exactly as D86's symbols today.

### Views for sections and elevations (D426)

- `views` (optional) holds hand-drawn 2D views, items like `symbol`'s: `front` in object (x, z), the object seen
  from -y; `side` in object (y, z), seen from +x. Sections and elevations draw an object with views from the view
  facing the viewer (the front when the view looks along the object's y, else the side; one view serves both
  when only one is given) instead of its 3D body, like Archicad's 2D symbols. They are stored on the type as
  `FrontView` / `SideView` Annotation2D representation maps.
- Use them for entourage (trees, people, cars) and large equipment, whose 3D body can then stay low-poly for the
  viewer. `ellipsoid` shapes are smooth on paper but tessellate heavily (tens of thousands of triangles at the
  default 1 mm tolerance), so bundled objects use prisms in 3D and views on paper.

## 4. IFC

Unchanged from D86 except the geometry:

- One **IFC type per object and parameter set** (D50), with the Body and Plan representation maps; placements are
  occurrences with mapped items, so repeats share geometry and schedules count by type.
- Each shape is a native solid (table in §2), placed by an `IfcAxis2Placement3D` per copy; Body's
  representation type is `SweptSolid`, or `AdvancedSweptSolid` when it has tapered extrusions or sweeps. In
  IFC2X3 a body containing a disk sweep uses `SolidModel` instead (IFC2X3's `AdvancedSweptSolid` rejects area
  sweeps beside a disk sweep).
  Cones are revolves in both schemas. IFC2X3 has no `IfcExtrudedAreaSolidTapered`: a tapered box is written
  untapered at its mean size there.
- `KIMBIM_LibraryObject` on the type: `Object` (source and id, `office:chair`), `Parameters` (JSON, metres and
  degrees), `Library`, **`DefinitionHash`** (BLAKE3 of the definition's canonical JSON) and **`Definition`**
  (the full JSON as IfcText). So a plain IFC or a shared `.nic` holds everything needed to edit its objects
  again; the store keeps identical text once (records are content-addressed).
- Each type also stores **`Uses`**: every library definition reached through `use`, transitively. The
  `DefinitionHash` covers the definition plus its Uses. A project definition resolves `use` only from its own
  stored Uses, never from the library, so a project stays self-contained. A templated `use` (`leg_{foot}`)
  reaches the names its choice parameters' options give; only when a name in it is not a choice does it take
  every library object its name can match. Names of the file's own components are never library objects.
  `Parameters`, `Definition` and `Uses` are IfcText (IfcLabel holds at most 255 characters).
- Materials per part as D97 (the constituent set and styled items by slot).

## 5. Where definitions come from

| Source | Where | Notes |
|--------|-------|-------|
| **bundled** | `python/kimbim/bundled_objects/*.nicobj`, shipped | the 21 objects of D86, ported (§8) |
| **office** | the office library folder (preference, D86) | `.nicobj` files and IFC type files; **`.py` files are no longer read** |
| **project** | the definitions carried by the model's types (§4) | what placed objects were made from |

- A placed object's parameters always regenerate from **its own definition** (the one on its type), so
  changing a library file never changes a project silently.
- When the library has the same `source:id` with another hash (the hash of the definition plus its Uses),
  Properties shows *Update from library* for the selection, and *Model › Update library objects* updates every
  placed object. It regenerates the selected objects' types from the library's definition, keeping
  parameter values whose key and kind still exist (one undo step). Archicad reloads library parts on open; NicBim
  asks, because a project is versioned and a silent change would show up as an unexplained diff.
- Library files that fail to load (bad JSON, unknown kind, formula error at the defaults) are listed in the Library
  panel with the error and left out; the rest load.

## 6. Editing

### Object settings dialog (D100)

One modal dialog places and edits library objects: saved versions on the left, a live 3D preview (with a *Plan*
toggle) in the middle, the controls on the right, grouped under the `group` headings and hidden by `show_when`.
A value that breaks the object turns its field red, the preview keeps the last good shape, and *Place* / *Apply*
stays disabled until it is fixed.

- **Saved versions** are named types in the project that stay when unused, each with a stable id. *Save as...*
  names the current values (replacing a version keeps the definition stored on it); right click a version for
  Rename, Delete (disabled while objects use it, the tooltip says how many) and *Move to library*, which copies
  it into `<office folder>/kimbim-versions.ifc`. Office versions appear in an *Office* section; placing one
  copies it into the project once, and the list marks that copy (tooltip). The copy follows only the office
  version for updates, and only when the office version changed since the copy was made, moved to the office
  or last updated: the project type keeps that office state as `OfficeHash` in `KIMBIM_LibraryObject` (a hash
  of the office values and `DefinitionHash`), so a local edit of the copy is not outdated. *Update from
  library* (§5) covers saved versions too.
- **Placing**: a click in the Library panel or the viewport places the last version used (project setting
  `object_last_used`; a stale entry means *Default*). In the Object tool a right click opens the quick switcher
  (versions and *Settings...*), the tool options bar has a *Version* dropdown, and Esc ends the tool.
- **Editing placed objects**: Properties shows a read-only summary of the *Parameters* group with **Edit...**.
  The dialog opens on the type's values and the definition stored on the type (`object_settings_of` gives it as
  the source `type:<GlobalId>`), so an outdated placement edits and previews as the model has it. Saving
  changed values asks *modify all N objects of this type* (the type regenerates in place) or *create a new
  type*. Picking another version moves the selection to it; picking *Default* (its own id, `#default`, in
  `assign_version`) moves the selection to the unnamed type of the default values, found or made as placing
  finds it, and leaves a saved version it came from untouched. Undo and redo refresh the versions a click
  places and the switcher lists.

### In Properties (every placed object)

The *Parameters* group is a summary (type and up to six parameters, read-only) with **Edit...**, which opens the
dialog above, and **Customise a copy...** beside it, which opens the Object Editor below on a copy of the type
(D101). D92's edit-scope preference is gone; the save choice replaces it.

### Object Editor (D101)

One modal dialog makes and edits a library object's definition, the `.nicobj` JSON (a *draft*). It opens from:

- the Library panel: **New object...** (an empty draft), or the right-click menu on an object, which holds
  *Settings...* and then **Edit object...** for office and project objects or **Customise a copy...** for bundled
  ones. Bundled objects always open as a copy (`chair_copy`); office IFC types are fixed geometry and offer
  neither;
- Properties: **Customise a copy...** beside *Edit...* in the *Parameters* summary, enabled when *Edit...* is;
- *Model › Customise a copy of the object...*. Both start from the selection's type, the source `type:<GlobalId>`
  of `object_settings_of`: the definition stored on the type, with the type's values as the copy's defaults
  (Archicad's *Save selection as...*). The viewport has no right-click menu outside drawing, so the command
  lives in Properties and the menu.

The dialog:

- **Object**: id, name (EN/ES), category, IFC class and predefined type. Changing the IFC4 class carries to the
  IFC2X3 class; IFC2X3 has no geographic elements, so `IfcGeographicElementType` becomes
  `IfcBuildingElementProxyType` there.
- **Parameters** table: key, label (EN/ES), kind, default, min, max, group, show when, options; add, remove,
  reorder. A choice's options are typed as `id: Label, id2: Label 2`. Spanish option labels are not editable yet;
  they survive a round trip when the file has them. **Materials** table: slot, label, default material.
- **Parts** tab: the parts, components and symbol in one generic JSON tree with three columns, key, value and
  error (a per-shape form would be more work for no gain: every field takes a number or a formula). *Add part*
  (from a template per shape), *Add component*, *Add field*, remove, reorder. An empty symbol means the parts'
  outline (§3): the draft then has no `symbol` at all, so removing a drawn symbol's items gives the outline. What
  no tab shows is kept as it came.
- **Preview**: the app's own 3D view in a scratch scene (orbit) or the plan symbol, redrawn 0.3 s after a change
  from the current *Try values*, a parameter form that never changes the defaults. A broken formula keeps the
  last good shape, marks its field red (the message as its tooltip, and in the tree's error column) and
  disables both saves.
- **Save to project**: one undo step. The draft is stored on a saved version (D100) named after the object, so
  the project keeps it while nothing is placed; the Library panel lists it under **Project** as `project:<id>`,
  and placing it builds only from what its types store. Saving a project object again regenerates every type
  of that ref from the new definition, keeping values whose key and kind still exist. Undo takes the object
  away again, listing included.
- **Save to office library**: writes `<office folder>/<id>.nicobj` (disabled without an office folder). An
  office object opened for editing saves over its own file without asking; another id that the office has asks
  before replacing it. When placements of this object now use an older version, the app asks *N placed objects
  use an older version of this object. Update them now?*; yes updates just those placements (`save_draft` gives
  their GUIDs), one undo step. Other outdated objects wait for *Update library objects*.
- After a save the Library panel's listing, its thumbnails, the object's versions and the Object tool's form
  follow. Cancel asks before discarding changes.
- Placing by key falls back to the definition stored on a type (`objversions._definition`): project objects are
  placeable, and so are objects gone from the library (this reverses D100 ruling 8). Office versions are read
  only from `kimbim-versions.ifc`; other IFC files in the office folder give fixed IFC types (D86), never
  versions.
- The editor edits the JSON through `kimbim.objects` and `kimbim.objedit` (`object_draft`, `check_draft`,
  `draft_form`, `draft_symbol`, `draft_preview`, `object_part_template`, `save_draft`); nothing in it is
  C++-only, so the console and tests can do the same.

## 7. Errors and limits

- Loading validates the file against the format (kinds, required fields, ids unique, names known, no `use`
  cycles) and evaluates it once at its defaults. Any error leaves that object out with a message naming the field.
- Evaluating with given values that break a formula (division by zero, `sqrt` of a negative) fails that edit with
  the message; the model keeps the last good type. A placed object never loses its geometry because a value is bad.
- The limits of §1 stop a hostile file from freezing or exhausting the app. There is nothing to sandbox: no code
  runs.

## 8. Removing the Python path, and proving the format

- `define()`, `Obj.build`, the build functions and loading `.py` files from the office folder are **removed**
  (no compatibility kept). `library.py` keeps the type, placement and parameter-editing code; the format and
  evaluator go to `kimbim/objects.py` and `kimbim/objexpr.py`.
- All 21 bundled objects are ported to `.nicobj` first. A test builds each one both ways at its defaults and at
  two other value sets, and compares bounding box, volume (±0.5 %) and plan symbol; the Python builders are
  deleted only when every object matches.
- The **chair** is then extended as the showcase: 1–8 legs, corners or a circle, splay 0–20°, straight, tapered
  or sled legs, a slat, panel or upholstered back or none, arms on or off, round or square seat.
- The Python console (doc [15](15-scripting.md)) still automates everything, including writing `.nicobj` files,
  but cannot define a live object any other way.

## 9. Testing

- `objexpr`: every operator and function; precedence; errors with positions; hostile inputs (deep nesting, huge
  repeats, long formulas) fail fast.
- `objects`: loading, validation messages, anchors and patterns, repeats, `use` with `with`, cycles,
  `show_when`, clamping, the 5,000-solid limit.
- Geometry: the port comparison (§8); generated types validate against the IFC4 and IFC2X3 schemas with 0
  issues; a model with the showcase chair round-trips (save, reopen, edit a parameter, same GlobalIds).
- App self-tests: the Object Editor makes a 3-leg chair, saves it to the office library, places it, and the plan
  and 3D dumps show three legs; *Update from library* after editing the file.

## 10. Delivery

One spec, two implementation plans:

- **A. Engine:** format, evaluator, shapes and IFC, anchors, repeats, `use`, sources and *Update from library*,
  the new Properties kinds, the port of the 21 objects, removal of the Python path, the showcase chair.
- **B. Object Editor:** the dialog, preview, save to project or office, *Customise a copy*.

A is useful on its own (richer bundled objects, safe office files written by hand or by script); B makes them
authorable by architects.

## Not now

- Editable hotspots/grips on placed objects (Archicad's graphical hotspots, Revit's shape handles).
- Mesh import (OBJ, glTF) as a shape; free-form objects wait for it.
- A node editor (Grasshopper, Dynamo, Marionette).
- Doors and windows as `.nicobj` (they stay D97's parametric types for now).
- Online catalogues (🔮, doc [14](14-tool-inventory.md)).
