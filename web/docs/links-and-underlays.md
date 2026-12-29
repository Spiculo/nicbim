---
description: Show other IFC models as references, keep mesh files in step, and trace over DXF, DWG, PDF and images.
section: Coordinate
order: 410
---

# Links and underlays

## Linked models

*File › Link model…* shows another IFC file in this project as a read-only reference. *Model › Links ›
Links…* manages the links.

| Command | Use |
|---|---|
| Update, Update changed | Read the file again |
| Open source | Open the linked file in a second window |
| Make editable… | Replace the link with normal elements that remember their source |
| Monitor changes… | List what changed in the source since then |
| Sync monitored… | Apply source changes to the copies that you did not edit |
| Push edits to source… | Write your edits back to the linked file |
| Unlink | Remove the link. The file does not change |

The status shows when a source file is changed, missing or unreadable.

## Mesh links

*Model › Links › Rhino/Grasshopper link…* links a mesh file that you export from Rhino, Grasshopper or
another program. When you save the export again, press *Update*. Changes go in one direction only: from
the file to NicBim.

## Underlays

An underlay is a drawing under the model that you trace over. The file is copied into the project.

*File › Place underlay…* takes a DXF, DWG, PDF, PNG or JPEG file. It goes on the active level.

| Option | Use |
|---|---|
| Drawing unit | The unit of a DXF or DWG |
| Page, Vector linework, Resolution | How to read a PDF |
| Drawing scale | The scale of a PDF or image |
| Placement | Centre it on the origin, or keep the survey coordinates |

If you do not know the scale, place the file and then calibrate it:

1. Choose *File › Underlays…* and select the underlay.
2. Press *Calibrate…*.
3. Click two points and type the real distance between them.

The same dialog shows, hides, locks, fades, tints, moves and removes underlays.

- Drawing tools snap to the lines of DXF, DWG and vector PDF underlays.
- *Clip underlay…* keeps only the part inside a rectangle.
- *Convert underlay to 2D lines…* turns the lines into editable 2D elements.

## Pictures

*File › Place picture…* puts a photo, render or logo on the level or worksheet at the width you type.
*Place picture in 3D…* makes a picture that stands in the model.
