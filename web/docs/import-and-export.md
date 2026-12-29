---
description: Exchange IFC, DXF, DWG, gbXML, COBie, SAF, meshes and point clouds.
section: Coordinate
order: 400
---

# Import and export

## Formats

| Format | Open or import | Export |
|---|---|---|
| IFC2X3, IFC4, IFC4X3 | Yes | Yes |
| DXF | As an underlay | Yes |
| DWG, with a converter | As an underlay | Yes |
| PDF | As an underlay | Yes |
| SVG | | Yes |
| PNG, JPEG | As an underlay or picture | Yes |
| OBJ, STL, PLY, COLLADA, glTF, GLB, FBX | Yes | |
| XYZ, PTS, CSV, TXT, LAS, LAZ, E57 | Yes | |
| gbXML | Rooms | Yes |
| COBie | Validation only | Yes |
| SAF | Columns and beams | Yes |
| BCF | Issues | Yes |
| Excel, CSV | | Schedules |

## IFC

*File › Export IFC…* writes the whole model, the selection, some levels or some classes. You can leave out
annotations, spaces and openings. You can also rename properties, one per line:

```text
Pset_WallCommon.FireRating=FireResistance
```

### Merge a file that comes back

*File › Merge a returned IFC…* compares a file from Revit, Archicad or another program with the open model.

1. Choose the file that came back. Choose the file that you sent too, if you have it. Then NicBim lists only what the
   other program changed.
2. Tick the changes to accept. NicBim marks an element that changed on both sides.
3. Press *Apply*. The changes are one undo step. Your drawings and sheets stay.

### Import a newer export as a version

To bring a newer export from another program into a project, use the command line. NicBim matches the
objects to the ones it already has, so their history continues:

```bash
pixi run kimbim --project my-house versions import model.ifc -m "Update from consultant" --dry-run
```

`--dry-run` prints the matches and saves nothing. Remove it to save the version. NicBim matches by
GlobalId, then by class and tag. `--accept-heuristic` also accepts matches by similarity. Read the report
before you use it.

## DXF and DWG

*File › Export DXF…* writes the drawings and sheets that you choose to one folder. A drawing goes to model
space at real size. A sheet goes to a paper-space layout.

| Option | Choices |
|---|---|
| Format | DXF or DWG |
| Layers | By NicBim layer, by kind of element, US NCS names, or one layer per pen |
| Colours | Exact colours, the nearest AutoCAD index, or grey by line weight |
| Dimensions | Real dimension entities, or lines and text |

DWG needs a converter. On Windows and Linux, `pixi install -e dwg` installs LibreDWG. NicBim also finds the
ODA File Converter if it is on the `PATH`. LibreDWG is not available for macOS in this way, so use DXF
there.

## Energy, handover and structure

| Command in the File menu | Use |
|---|---|
| Export gbXML…, Import gbXML… | Rooms for energy analysis |
| Export COBie…, Validate COBie… | The handover workbook, and a check of its sheets, columns and keys |
| Export SAF…, Import SAF… | Columns, beams and members for structural analysis |
| Import analysis results… | Read member results from a JSON file onto the elements |

## Meshes

*File › Import mesh…* brings a mesh as an object on a level. Set the scale, rotation and position. To keep
a mesh in step with its file, use a [mesh link](links-and-underlays.md#mesh-links).

## Point clouds

*File › Import point cloud…* brings a scan as an object on a level. NicBim reduces it to the maximum
number of points that you set.
