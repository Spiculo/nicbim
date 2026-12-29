# NicBim

**Open-source native BIM for architects, with version control built in.**

NicBim is a desktop BIM application for Windows, Linux and macOS (Apple Silicon) built on open standards (IFC). Model your building, cut through it, manage object data, reuse libraries and produce drawings. Then save versions, explore design options, compare them and combine them, the way software developers use Git, but for buildings.

## Try the desktop app

```bash
pixi install
pixi run app                      # opens NicBim (English or Spanish, following your system)
pixi run app -- model.ifc --lang es
pixi run app -- --self-test model.ifc --screenshot shot.png   # load, measure fps/picking, print JSON
pixi run app -- --self-test model.ifc --create-drawings --open-drawing "South Elevation"   # time a drawing
pixi run m4                       # M4 exit test: the sample house's sheet exported to build/m4/house-A01.pdf and checked
```

After the first build, the app can also be started without `pixi run`: `build/app/kimbim-app.cmd` on Windows or `build/app/kimbim-app.sh` on Linux. The generated launcher carries the pixi environment with it (and accepts `KIMBIM_ENV` to point at another one), so the 3D view, embedded Python and the CLI-backed tools all start as they do under pixi.

To build the portable package instead — the app, its Python sources and a relocatable runtime in one folder — run `pixi run app-build`, then `pixi run house`, then `pixi run -e pack package`. It writes `dist/NicBim` and `pixi run check-package` starts it with `CONDA_PREFIX`, `PIXI_*` and `PYTHON*` removed, then exports the sample house's A01 sheet. `kimbim install` copies that folder to your per-user programs folder without administrator rights and associates `.nic` and `.ifc` files with it (`kimbim uninstall` removes both); `kimbim sign` code-signs the build with your own certificate.

| Action | How |
|---|---|
| Pan / orbit / zoom | Middle-drag / **Shift**+middle-drag (around the point under the mouse) / wheel (toward the cursor) |
| Select / add / toggle | Click / **Ctrl**+click / **Shift**+click; left-drag draws a selection box (only visible elements; **Alt**+drag also takes hidden ones) |
| Edit | Double-click a value in Properties (applies to every selected element); right-click to add or remove properties, edit a value on the type, or reset to the type value (dimmed values come from the type) |
| Undo / redo / save | **Ctrl+Z** / **Ctrl+Y** / **Ctrl+S** (**Ctrl+Shift+S** to save as) |
| Git / NicGit | *Versions › Git…*: remotes, token, fetch/push/pull, tags and options; *File › Clone project from remote…* |
| Find a command by key | **F1** (Help › *Keyboard shortcuts*) lists every menu command and tool with its shortcut |
| Hide / isolate / show all | **H** / **I** / **Shift+H** |
| Plan cut / section box / fit | **C** (height above the active level, in the Cuts toolbar) / **B** / **F** |
| New project / add a level | **Ctrl+N** / *Add level…* in the Levels toolbar (the active level is where you draw) |
| Plan view / 3D view / lines only | **P** / **3** / **L** (line drawing, hidden lines removed) |
| Draw walls | **W**, then click points (snaps to wall ends, midpoints, perpendiculars, 15° angles; **Shift** for right angles), type a length + **Enter**, **Esc** to finish. Walls join at corners and T's |
| Draw slabs | **S**, click the outline's points, click the first point or **Enter** to close; or select a closed loop of walls and use *Model › Slab from selected walls* |
| Sketch / worksheets | *Model › New sketch...*: a worksheet on a building level, any picked face (horizontal, tilted or vertical) or a saved work plane; the view aligns to the plane and you draw freely with lines, arcs, rectangles and fills. *Model › Pick lines from selection* traces selected walls, slabs and roofs onto the sketch. *Model › Convert sketch...* makes joined walls (curved from arcs), a slab, a flat roof, a panel on the face, an opening through the picked host or a ceiling, in one undo step. *Model › Update sketch* rebuilds those elements after the lines change. *Model › Work planes...* saves a plane from a face for reuse. *New worksheet...* in the Levels menu is the same free 2D space without conversion |
| Convert selected 2D | Select lines, polylines, arcs, circles or fills on a level or worksheet, then *Model › Convert selected 2D…* makes walls (curved from arcs), a slab or a flat roof, in one undo step |
| Place doors / windows | **D** / **N**, then click on a wall (the type sets the size and sill) |
| Columns / beams / grid lines | **K** (click; **Shift** turns it 90°) / **J** (two clicks; top = level + height field) / **G** (two clicks; tags A, B… and 1, 2… are automatic; points snap to grid crossings) |
| Move / rotate | Select, then **M** (base point, target) or **R** (centre, reference, new direction; or type degrees). Walls joined to what you move stretch along their own line to stay joined (they stay straight); hold **Ctrl** on the last click to detach them. Doors/windows alone slide along their wall |
| Stretch a wall | **E**, click near a wall end, click its new position (or type the length) |
| Curve a wall | *Model › Curve wall…* on one straight wall: radius and side. *Model › Straighten wall* returns it to the straight line between its ends. Doors/windows must be removed first |
| Wall height / door size | *Model › Wall height…* / *Model › Door/window size…* for the selection |
| Upper floors | *Model › Copy to level…* (walls bring their doors, windows and corner joins), **T** stair to the next level (two clicks), **O** hole in the selected slab |
| Copy, mirror, multiply | **Ctrl+C**/**Ctrl+V** (paste onto the active level), **Ctrl+D** duplicate, **Ctrl**+drag copies (**Alt**+drag detaches joined walls), **Ctrl+M** mirror (two clicks; **Ctrl** on the second mirrors a copy), **Ctrl+U** multiply (linear or polar), *Edit › Offset…* (parallel wall copy; grow/shrink a slab) |
| Delete | **Del** (deleting a wall also deletes its doors and windows) |
| Sections / elevations | **V** section, **Shift+V** elevation: choose a **Line**, **Polyline** (corners, **Enter**, then the look side) or **Curve** shape in the options bar, then click its points and the side it looks at (as in Archicad; **Shift**+click adds a corner in Line shape). Bend or curve a marker later with the **Stretch** tool on its vertices. A section can be tilted (Properties › *Section › Tilt*), and *Cut planes › Section...* makes one from a 3D cut plane. New projects come with North/South/East/West elevations; *View › Create elevations* adds them to an opened IFC. Markers show in plan view; select, move, rotate or delete them like elements |
| Floor plans | Every level has a floor plan drawing (cut at 1.10 m, as in Archicad): walls cut, door swings, window glass, your labels, dimensions and marks, and the section/elevation markers. *View › Create floor plans and elevations* adds them to an opened IFC |
| Annotation | **A** text, **Q** dimension (Shift+click adds points to a chain; snaps to wall faces), **X** mark, **Shift+A** leader. Text size is in millimetres on paper (*Properties › KIMBIM_Annotation › Size*) |
| Renders | *File › Export image…* writes the shaded, ray-traced or path-traced view. On macOS, where the driver has no bindless textures, the ray-traced styles use the GPU studio profile instead: shadows, a sky gradient, no annotations, 2x supersampling. `kimbim snapshot take --style render` and `kimbim nicgit render` use the same path |
| Sheets and PDF | *Sheets* tab: *New* (A1/A3, numbered A01, A02…), select a drawing in *Drawings* and *Place drawing*; open the sheet and drag drawings into place. Right-click a sheet to *Place schedule…*, *Place drawing list* or *Place sheet list*; the tables print with the sheet. *File › Project info…* fills the title block; *File › Export sheet as PDF…/SVG…*. Without a window: `kimbim-app --export-sheet A01 model.ifc A01.pdf` |
| Generated buildings | *Model › Massing and form › Generate building…* makes options for a house or a small apartment building from a room list, the plot and its limits, and the project's rules. Pick one by its plan, area, cost and issues, and *Create* builds it from normal elements as one undo step |
| Site and issues | *Model › Terrain…* makes a triangulated site mesh from survey points or contour polylines (paste `x, y, z` lines, choose the level and spacing); *Model › Building pad…* flattens a polygon to an elevation and can clear the pads. *Model › Issues…* manages BCF issues with viewpoints, comments and import/export; *Show viewpoint* restores the camera and selection |
| Interop | *File › Export IFC…* exports all, the selection, chosen levels or classes, with optional annotations/spaces/openings and property renames. *File › Merge a returned IFC…* reviews and merges the changes that Revit, Archicad or another program made in an exported file. *File › Link model…* adds another IFC as a read-only reference; *Model › Links…* updates, transforms or unlinks it |
| Details and curtain walls | *Model › Detail* draws a region and makes a cropped 1:n drawing with a plan marker. *Model › Curtain wall settings…* edits height, mullion spacing and panel thickness |
| Meshes and standards | *File › Import mesh…* brings OBJ, STL or PLY as an object (level, scale, rotation, position). *Graphics › Attribute manager…* exports/imports pens, styles, layers, materials and surfaces between projects. *Model › Keynotes…* edits the keynote table used by keynote annotations |
| Fonts | *Graphics › Fonts…* adds .ttf/.otf files to the project and picks the body and heading fonts; drawings, sheets and their PDFs print with them, and each annotation can use its own (`kimbim fonts …` for agents) |
| Georeferencing | *File › Georeferencing…* sets the survey point (easting, northing, height), project rotation and scale, the projected CRS and true north; *Clear* removes the map conversion |
| Drawings | The *Drawings* tab (left) lists them; double-click opens one in a tab next to *Model* (wheel zoom, drag to pan). It is generated in the background and shows *Regenerate* when the model has changed |

## Try it (command line)

Requires [pixi](https://pixi.sh). Works on Windows, Linux and macOS 15+ on Apple Silicon. DWG import/export needs LibreDWG, which conda-forge does not build for macOS.

```bash
pixi install                      # environment from conda-forge (IfcOpenShell, Rust, Git, ...)
pixi run build                    # build the Rust engine (kimbim._core)

pixi run kimbim project new my-house                                  # a new project with its first version
pixi run kimbim project init my-house                                 # or make an existing folder a project
pixi run kimbim --project my-house versions save model.ifc -m "Import from Revit"
pixi run kimbim --project my-house versions status edited.ifc         # what would change
pixi run kimbim --project my-house versions save edited.ifc -m "Fire ratings"
pixi run kimbim --project my-house versions log
pixi run kimbim --project my-house versions diff --from HEAD~1 --to HEAD
pixi run kimbim --project my-house versions export --out v1.ifc --version HEAD~1
pixi run kimbim --project my-house versions branch option-b           # a design option

pixi run kimbim nicgit login --url https://nicgit.example              # once, with a personal access token
pixi run kimbim --project my-house nicgit create studio/my-house       # create it on NicGit and push every option
pixi run kimbim --project my-house nicgit pr-create --source option-b --title "Glazed south wall"
pixi run kimbim --project my-house nicgit checks --rev option-b --wait  # the project's checks
pixi run kimbim --project my-house nicgit policy                       # protected options and areas, and your role
pixi run kimbim --project my-house policy check                        # the protected changes; exit code 1 when there are some
pixi run kimbim --project my-house nicgit release-create concept-v1 --title "Concept design"
pixi run kimbim --project my-house nicgit render --style render         # on this machine's GPU, uploaded to NicGit
```

The same `kimbim` command gives AI agents (Claude, opencode...) tools to read, picture and change a project, with
every change going into a design option you review, live while the app is open or offline with the app closed.
The in-app **Assistant** panel uses your own provider and key. Connect a client with
`pixi run kimbim setup claude-desktop`; see [docs/17](docs/17-agent-tools.md).

Each version stores the model as canonical, object-level records in a standard Git repository (`my-house/.git`). A one-property edit on a 10,000-object Revit model is stored as **one changed record**. Exports are lossless and byte-identical on Windows and Linux. See [docs/11](docs/11-spike-results.md) for how that was validated.

Development: see [CONTRIBUTING.md](CONTRIBUTING.md).

Live collaboration v0: `LIVE_TOKEN=dev pixi run live` starts the relay on `127.0.0.1:8095` (`LIVE_DEV_TOKEN` still works); set `LIVE_TLS_CERT` and `LIVE_TLS_KEY` for HTTPS/WSS, and `LIVE_CA_FILE` on a client that trusts a self-hosted certificate. `pixi run live-test` builds it and runs the WebSocket/client/project tests. Plan: [docs/23](docs/23-live-collab.md); wire format: [protocol/live-v0.md](protocol/live-v0.md).

## Status and known limitations

NicBim is pre-1.0. Before the first release, a new version can change the project format, the settings, the commands and the tools without a migration: keep an IFC export of work that matters. The modeling, drawing, versioning and agent-tool workflows described on this page work and are covered by tests, but these limits matter before using it on a real project:

- **Distribution:** `pixi run app-build`, `pixi run house`, then `pixi run -e pack package` builds a portable `dist/NicBim` folder (about 1.7 GB) that starts without pixi, and `kimbim install` installs it per user with file associations. Released builds are not signed yet: `kimbim sign` works, but it needs a certificate. Run from a pixi environment (`pixi run app`) during development.
- **Platforms:** Windows, Linux, and macOS 15+ on Apple Silicon. The 3D view needs OpenGL 3.3. On macOS, Qt 6's layer-backed view cannot host OCCT's NSOpenGLContext directly, so the view renders offscreen with OCCT and is painted into the widget; macOS uses the Python decomposer because the optional C++ `ifcdump` bridge does not load with the current conda-forge IfcOpenShell build. DWG import/export is Windows/Linux only (no LibreDWG on macOS). File associations, a signed `.app` and notarization are future work.
- **Interchange:** new projects are IFC4 by default or IFC4X3 (Preferences › *New projects use*); IFC2X3, IFC4 and IFC4X3 files open, edit and save in their own schema. *File › Change IFC schema…* converts a model explicitly (in a project, as a version of its own). IFC4X3 infrastructure entities (alignments, roads, bridges) are kept but have no authoring tools. A `.nic` file is NicBim's own project container (model, settings and history); IFC is the way out.
- **Scale:** a 100k-object model reaches its first frame in about 11 s; all geometry takes about 2.5 minutes and a cold working decomposition about 110 s (the Rust decomposer; the Python fallback, and therefore macOS today, is slower). The 1M-object target is future work (see [docs/07](docs/07-roadmap.md)). `pixi run bench-100k` is the release gate.
- **Collaboration:** teamwork goes through Git. *Versions › Git…* manages remotes, the NicGit token, fetch/push/pull, tags, force push and clone; a divergent pull merges object by object, or keeps one side. Two or more people can also edit one design option at the same time through a relay (*View › Live session*, [docs/23](docs/23-live-collab.md)). It is new and was tested in small sessions only.
- **Feature gaps:** every row of the tool inventory is built ([docs/21](docs/21-gap-checklist.md)) except three that need something only the owner can provide: a signing certificate, the SketchUp SDK for `.skp` import, and a headset for VR. Some rows are narrower than their name.
- **Large-model cap:** above 20,000 visible elements the plan cut still clips the model but omits the filled cut outlines (poché), which keeps the first plan paint responsive. This is a performance guard, not a modelling rule.
- **AI:** the Assistant and agent tools write through reviewable design options, but they are optional and use your own provider and key.
- **Names in the code:** the product is NicBim and its files are `.nic`, but the Python package, the Rust crates and the `KIMBIM_*` property sets still use `kimbim`. The code rename is H1 item 8 in [docs/22](docs/22-moonshot-roadmap.md); it is a format-affecting change and has not run yet.

- Built on [IfcOpenShell](https://ifcopenshell.org), [OpenCASCADE](https://dev.opencascade.org), [Qt](https://www.qt.io) and Rust.
- Local-first: no server, no account, no network required.
- License: GPL-3.0-or-later.
- Languages: English and Spanish.

The original specification (v0.1) is kept in [doc.md](doc.md). The `docs/` folder supersedes it.

**Sample two-storey house:** `pixi run house` writes `build/house.ifc`; `pixi run interop` validates it (IFC4 schema + EXPRESS rules) and opens it with web-ifc. See [docs/12-m3-exit.md](docs/12-m3-exit.md).

**Versioned projects:** *File › Enable versioning…* turns a model into a project folder with history. *Save version* (**Ctrl+Alt+S**) asks for a message and shows what changed. The **History** panel lists versions; *Compare with current* or *Compare the two selected* colours the 3D view (added green, modified orange) and lists the changes. Design options are in the **Option** toolbar (*New option…*, switch with the list). *File › Open project…* reopens a project folder.
