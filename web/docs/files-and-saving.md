---
description: The NicBim file types, opening IFC files, saving, templates and recovery copies.
section: Start
order: 40
---

# Files and saving

## File types

| Type | What it is | History |
|---|---|---|
| `.nic` | A NicBim project in one file: the model, its settings and its versions | Yes |
| Project folder | The same project as a normal folder with a Git repository | Yes |
| `.ifc` | An IFC model without NicBim's project settings | No |

Use a `.nic` file to keep one file per project. Use a project folder to work with other Git tools.
*File › Save as project folder…* converts to a folder. *File › Save As…* writes a `.nic` or an `.ifc`
file.

A plain IFC file cannot keep project settings such as pens, purposes, schedules or saved views. Save as
`.nic` to keep them.

## Start a project

*File › New project…* (**Ctrl+N**) starts from the NicBim default or from one of your templates. New
projects use IFC4. You can choose IFC4X3 in *Preferences › Files and folders*.

*File › Save as template…* saves the open project as a starting point for other projects. Templates are
kept in the templates folder, which you can change in the preferences.

## Open an IFC file

NicBim opens IFC2X3, IFC4 and IFC4X3 files, and saves each one in its own schema.

*Preferences › Files and folders › Opening an IFC file* sets what happens:

- **Make a .nic beside it** (default). The IFC file stays unchanged. NicBim asks first when the file is
  larger than a set size.
- **Edit the IFC directly**. Saving writes to the IFC file. There is no history.

*File › Change IFC schema…* converts a model to IFC4 or IFC4X3. NicBim lists the data that the new
schema cannot hold before it converts. In a project, the converted model is a new version. For a plain
IFC file, it is a new file.

## Save

**Ctrl+S** saves the file. It does not add a version to the history. To record a version, use
*Versions › Save version…* (**Ctrl+Alt+S**). See [Projects and versions](projects-and-versions.md).

*Preferences › Advanced › Automatic versions* can save a version every few saves or minutes. It is off
by default.

## Recovery

NicBim writes a recovery copy every 5 minutes while there are unsaved changes. If the app closes
unexpectedly, it offers that copy at the next start. You can change the interval and the folder in the
preferences.

## Drag and drop

Drop files on the window:

| File | Result |
|---|---|
| `.nic`, `.ifc` or a project folder | Opens |
| DXF, DWG, PDF, PNG, JPEG | Placed as an [underlay](links-and-underlays.md#underlays) |
| OBJ, STL, PLY, DAE, glTF, GLB, FBX | Imported as a mesh |
| XYZ, PTS, LAS, LAZ, E57 | Imported as a point cloud |
