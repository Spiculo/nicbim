# 34 — Pending work

What is not done, and who it waits for. Remove a row when it is done. Undecided design questions are in
[open-questions](open-questions.md); the Revit gap programme is in [25](25-revit-gap-closure-programme.md).

## Waiting for the owner

| Item | What is needed |
|------|----------------|
| Merge the feature branches | Commit the open files of the main checkout first. Then merge in this order: `feat/4d-simulation`, `feat/5d-cost`, `feat/rules-and-clashes`, `feat/ifc-round-trip`, `feat/montevideo-rules`, `feat/building-generator`. Conflicts are certain: see the merge rehearsal below |
| IFC round trip with current programs (D414) | One recent IFC export from Revit and one from Archicad. Best: a NicBim file that was opened, changed and exported again in each program |
| Montevideo values (D413) | Compare [the rules file](rules/README.md) with the official site, from Uruguay. Decide if the national minimum areas (Ley 13.728, art. 18) apply to private permits |
| Decision gates G1, G2 and G3 ([25](25-revit-gap-closure-programme.md)) | RVT/RFA exchange, permissions for worksharing, and the 2D constraint solver |
| Signed installer | A code signing certificate |
| VR | A headset for tests |

## Ready to build

No answer from the owner is needed to start these.

| # | Item | Now | Missing |
|---|------|-----|---------|
| 1 | Merge rehearsal | The open files of the main checkout (D388 to D409) and the feature branches (D411 to D415) changed 25 of the same files. D400 and D412 both rewrote `costing.py` | One combined copy, in its own worktree, with one cost model and all tests passing. The open files stay as they are |
| 2 | Rules (D413) | A rule asks the same of every element it picks | Rules that count, for example "at least one room of 10 m² in each dwelling"; the gaps in a railing |
| 3 | Building generator (D415) | Rectangular plans | L-shaped plans, orientation to the sun, lifts, parking, a first structure of columns and beams |
| 4 | Structural analysis (D402 to D405, in the open files) | Frame, bracing walls, wind, earthquake, concrete design and foundations | Reinforcement bars as elements in the model, crack width, bars of rafts, modal analysis for earthquakes |
| 5 | Pipe and duct routing | The user clicks the points of a run | A route between two ports that avoids the structure, as a proposal |
| 6 | IFC round trip (D414) | Single elements, types and properties | Elements made of parts, grids and annotations |
| 7 | Schedules | The cost estimate uses the face area of wall tiles (D412) | Normal schedules still show their floor footprint |
| 8 | Work planes (D219, D262) | The cursor and sketches use a free plane | Normal drawing commands on that plane; named planes |
| 9 | 3DM import (W0.7) | OBJ, STL, PLY, COLLADA, glTF and FBX | Rhino files, with OpenNURBS |
