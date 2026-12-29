---
description: Move, rotate, copy, mirror, multiply, align, resize, group and lock elements, and combine solids.
section: Model
order: 210
---

# Edit elements

## Move and rotate

| Action | How |
|---|---|
| Move | **M**, click a base point, then the target |
| Move by dragging | Drag a selected element |
| Nudge by 10 mm | Arrow keys |
| Nudge by 100 mm | **Shift**+arrow keys |
| Rotate | **R**, click the centre, a reference direction, then the new direction. You can type the degrees |
| Move up or down | *Edit › Elevate…* |

When you move a wall, the walls joined to it stretch to stay joined. Hold **Ctrl** on the last click to
detach them.

## Copy

| Action | How |
|---|---|
| Copy and paste | **Ctrl+C**, **Ctrl+V**. Paste goes on the active level |
| Duplicate | **Ctrl+D** |
| Drag a copy | **Ctrl**+drag |
| Copy to other levels | *Model › Copy to level…*. Walls bring their doors, windows and joins |
| Mirror | **Ctrl+M**, then two points of the mirror line. **Ctrl** on the second click mirrors a copy |
| Multiply | **Ctrl+U**. Repeat along a line or around a point |
| Offset | *Edit › Offset…*. A parallel copy of a wall, or a larger or smaller slab |

## Change shape

| Command | Use |
|---|---|
| Stretch wall (**E**) | Move the end of a wall, or the points of a shape |
| Split (**Shift+S**) | Cut a wall or beam in two |
| Trim/extend (**Shift+T**) | Cut or extend walls and beams to a boundary or a corner |
| Edit › Resize… | Scale the selection. Thicknesses and door sizes do not change |
| Edit › Fillet/Chamfer… | Round or cut the corners of slabs, polylines, fills or two walls |
| Edit › Align… | Align elements on an axis |

## Group and lock

*Edit › Group* makes the selection move and delete as one. *Ungroup* ends it. *Edit › Lock selection*
prevents moves, deletes and size changes until you unlock.

You can also lock a layer in the *Layers* panel.

## Layers

New elements go on the active layer. Double-click a layer in the *Layers* panel to make it active.
*Move selection here* puts the selected elements on a layer.

## Solid operations

Select two or more elements. The first one is the target.

| Command in the Edit menu | Result |
|---|---|
| Solid cut | The others are cut from the first |
| Solid intersection | Only the common volume stays |
| Solid union | The others join the first |
| Solid operation on selection sets… | The same, for all members of a saved selection set |

## Massing

*Model › Massing and form › Massing box…* makes a simple volume with floor-area totals. *Push/pull…*
moves a face of a massing box or a mesh. You can then make walls, slabs and roofs from its faces.

## Generate a building

*Model › Massing and form › Generate building…* makes options for a house or a small apartment building.

1. Enter the rooms with their areas, the plot, the setbacks and the limits. If the site has a boundary, NicBim uses it.
2. Press *Generate*. Each option shows its plan, area, height, cost and issues with the
   [rules](checks-and-issues.md#rules) of the project.
3. Choose an option and press *Create*.

The building has normal walls, slabs, stairs, rooms, doors, windows and a roof. You can edit them or undo them in one
step. The plans are rectangles.

## Undo

**Ctrl+Z** undoes and **Ctrl+Y** or **Ctrl+Shift+Z** repeats. The *Undo history* panel lists the steps.
