# 34 — Pending work

What is not done, and who it waits for. Remove a row when it is done. Undecided design questions are in
[open-questions](open-questions.md); the Revit gap programme is in [25](25-revit-gap-closure-programme.md).

## Waiting for the owner

| Item | What is needed |
|------|----------------|
| Merge the feature branches | Commit the open files of the main checkout first. Then merge in this order: `feat/4d-simulation`, `feat/5d-cost`, `feat/rules-and-clashes`, `feat/ifc-round-trip`, `feat/montevideo-rules`, `feat/building-generator`. Conflicts are likely in `MainWindow.cpp`, the translations and the docs |
| IFC round trip with current programs (D414) | One recent IFC export from Revit and one from Archicad. Best: a NicBim file that was opened, changed and exported again in each program |
| Montevideo values (D413) | Compare [the rules file](rules/README.md) with the official site, from Uruguay. Decide if the national minimum areas (Ley 13.728, art. 18) apply to private permits |
| Decision gates G1, G2 and G3 ([25](25-revit-gap-closure-programme.md)) | RVT/RFA exchange, permissions for worksharing, and the 2D constraint solver |
| Signed installer | A code signing certificate |
| VR | A headset for tests |

## Ready to build

No answer from the owner is needed to start these.

| # | Item | Now | Missing |
|---|------|-----|---------|
| 1 | Structural analysis | Frame solver with dead, use and snow loads, and member checks for steel and timber (D247) | Wind and earthquake loads; reinforcement design for concrete; bending of slabs and walls. National values come from the user or an approved text |
| 2 | Rules (D413) | A rule asks the same of every element it picks | Rules that count, for example "at least one room of 10 m² in each dwelling"; the gaps in a railing |
| 3 | Building generator (D415) | Rectangular plans | L-shaped plans, orientation to the sun, lifts, parking, a first structure of columns and beams |
| 4 | Schedules | The cost estimate uses the face area of wall tiles (D412) | Normal schedules still show their floor footprint |
| 5 | IFC round trip (D414) | Single elements, types and properties | Elements made of parts, grids and annotations |
| 6 | Work planes (D219, D262) | The cursor and sketches use a free plane | Normal drawing commands on that plane; named planes |
| 7 | 3DM import (W0.7) | OBJ, STL, PLY, COLLADA, glTF and FBX | Rhino files, with OpenNURBS |
