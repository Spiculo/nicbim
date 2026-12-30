# 34 — Pending work

What is not done, and who it waits for. Remove a row when it is done. Undecided design questions are in
[open-questions](open-questions.md); the Revit gap programme is in [25](25-revit-gap-closure-programme.md).

## Waiting for the owner

| Item | What is needed |
|------|----------------|
| Continuous integration | The owner turned the *CI* workflow off to save quota. The tests run on the computer of the developer, on macOS. Windows can be tested on the owner's Windows computer; Linux is not tested |
| Studios that use Archicad | Archived. The decisions and the files that are needed are in [37](37-archicad-studios.md) |
| Website | Set the AWS variables of the *Site* workflow (`web/README.md`). Without them it fails on each push to `main` that changes `web/` |
| Studio agents (D423) | A long session with a real provider key. The tests use a scripted provider |
| Live sessions (D428 to D431) | A session between two computers with the merged version |
| IFC round trip with current programs (D414) | One recent IFC export from Revit and one from Archicad. Best: a NicBim file that was opened, changed and exported again in each program |
| Montevideo values (D413) | Compare [the rules file](rules/README.md) with the official site, from Uruguay. Decide if the national minimum areas (Ley 13.728, art. 18) apply to private permits |
| Decision gates G1, G2 and G3 ([25](25-revit-gap-closure-programme.md)) | RVT/RFA exchange, permissions for worksharing, and the 2D constraint solver |
| Signed installer | A code signing certificate |
| VR | A headset for tests |

## Ready to build

No answer from the owner is needed to start these.

| # | Item | Now | Missing |
|---|------|-----|---------|
| 1 | Building generator (D415) | Rectangular plans | L-shaped plans, orientation to the sun, lifts, parking, a first structure of columns and beams |
| 2 | Structural analysis (D402 to D405) | Frame, bracing walls, wind, earthquake, concrete design and foundations | Reinforcement bars as elements in the model, crack width, bars of rafts, modal analysis for earthquakes |
| 3 | Pipe and duct routing | The user clicks the points of a run | A route between two ports that avoids the structure, as a proposal |
| 4 | IFC round trip (D414) | Single elements, types and properties | Elements made of parts, grids and annotations |
| 5 | Schedules | The cost estimate uses the face area of wall tiles (D412) | Normal schedules still show their floor footprint |
| 6 | Work planes (D219, D268) | The cursor and sketches use a free or a named plane | Normal drawing commands on that plane |
| 7 | 3DM import (W0.7) | OBJ, STL, PLY, COLLADA, glTF and FBX | Rhino files, with OpenNURBS |
| 8 | AI model names | The Assistant starts with `claude-sonnet-4-5` and a studio agent with `claude-opus-5-5` | One default for both, with a current model |
| 9 | Height of an imported wall | A wall that arrives as a fixed solid (Brep or mapped shape) reports a changed height, but its shape stays the same | Refuse the edit, or rebuild the wall |
