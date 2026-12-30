<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# 37 — NicBim in a studio that uses Archicad

Status: **archived** on 2026-12-30. Research only: nothing is built, and nothing was tested with a running Archicad. The
owner has not decided yet. Section 7 says how to continue.

## 1. The question

A studio with Archicad licenses and a BIMcloud wants to try NicBim. The people who use NicBim must not need Archicad or a
license.

## 2. The proposal: linked files

The two programs exchange IFC files. They are not connected. The project is divided into parts, and each part is edited in one
program only. The other program shows it as a reference.

Example: Archicad has the structure and facade. NicBim has the interiors of floor 2.

1. The Archicad user publishes `structure.ifc` in a shared folder.
2. NicBim shows it as a locked reference. The NicBim user designs the interiors.
3. NicBim saves `interiors.ifc` in the same folder.
4. The Archicad user places that file once as a
   [hotlink](https://help.graphisoft.com/AC/29/INT/_AC29_Help/121_IFC/121_IFC-8.htm), and updates it after later changes.

Limits:

- There are no shared locks and no live view. Changes arrive when one side publishes and the other side updates.
- To move an element to the other part, the two teams have to agree.
- In Archicad, the NicBim part is a protected reference and not editable elements.
- Each program must leave the other program's part out of its export.
- Dimensions and labels on a linked part can need repair after an update. This is not tested.

The simplest first trial is a small new project, only in NicBim.

## 3. Other options

| Option | Archicad for NicBim users | Result |
|---|---|---|
| New project only in NicBim | No | Recommended as the first trial |
| Move a project once, from IFC and exported settings | No | Possible. Uses the same importer as linked files |
| Read PLN files directly | No | Open-source readers exist, but they are not complete. Not tested. Needs a legal check |
| Agreement with Graphisoft | Depends on it | Could allow live work and locks |
| Control an open Archicad through the [Tapir](https://github.com/ENZYME-APD/tapir-archicad-automation) add-on | Yes, each user | On hold. Needs Archicad for each user, and a check of the license terms |
| One shared Archicad for all, or a copy of the private BIMcloud connection | — | Rejected |

## 4. What arrives in NicBim today

Two public Archicad exports were opened in NicBim: *Esplanades* (Archicad 22, 1,964 elements) and *Schependomlaan*
(Archicad 18, 3,635 elements). Both are IFC2X3. A file from a current Archicad is not tested.

| Data | State |
|---|---|
| Levels, layers, building materials, composites, surface colors | Arrive |
| Properties, rooms, renovation status | Arrive. All test edits passed |
| Classifications | Arrive when the export includes them |
| Walls | Editable when Archicad exports them as extrusions: 92% in one file, 30% in the other |
| Doors and windows | The size could be changed in 38 of 40 in one file, and in 1 of 40 in the other |
| Location | NicBim cannot show or edit it in IFC2X3 files |
| GDL objects | Shape only |
| Pen sets, line types, fills, layer combinations, graphic overrides, favorites, schedules | Not in IFC. NicBim has these functions, but no importer for Archicad's export files |
| Views, layouts, title blocks | Not in IFC |
| Dimensions, labels and notes | Not in these two files |

When a project moves to NicBim, plans, sections and elevations come from the model. The arrangement of sheets, dimensions,
labels and notes are made again. A title block is made once for each studio and used as a template. With linked files, the
sheets of Archicad stay in Archicad.

## 5. What to build, in order

1. **Correct imports.** Fix the wall height error in [34](34-pending.md), rebuild simple walls that arrive as fixed solids,
   and support the location in IFC2X3.
2. **Linked project.** Follow a shared folder, show what changed, and update the reference. Comparison and merge (D414) and
   the detection of changed links (D127) exist. A link is one single object today; it has to keep its elements, layers and
   properties.
3. **Parts.** Mark which program edits which part. Publish only the NicBim part, and prevent edits in the other one.
4. **Studio standards.** Import them once from Archicad's export files, and again when they change: attributes, then
   properties and classifications, then favorites and schedules. NicBim does not write settings into Archicad.
5. **A guide** with the correct export and import settings for Archicad.

## 6. What a studio has to provide

From a project that may be shared:

1. An IFC4 export with editable geometry, properties and classifications.
2. The same project as a BREP export.
3. The exported attributes, favorites, properties and classifications.
4. A PDF of the layouts.
5. A NicBim IFC file placed as a hotlink, updated, and exported again with the project.

Do not add these files to the repository, because it is public.

## 7. To continue

1. Decide if linked files are the way, and if separate parts are acceptable instead of shared locks.
2. Confirm the license terms with Graphisoft or a lawyer, also for tests of NicBim beside Archicad.
3. Get the files of section 6, and repeat the test of section 4.
4. Build section 5.
