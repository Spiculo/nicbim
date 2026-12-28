---
description: Levels, grid lines, the construction grid, guide lines and work planes in NicBim.
section: Model
order: 100
---

# Levels, grids and work planes

## Levels

You draw on the active level. Choose it in the title bar, or use **Ctrl+Up** and **Ctrl+Down**.

The menu next to the level list has *Add level…*, *Levels…*, *New model…* and *New worksheet…*.

![The levels table](img/levels-table.webp)

*Levels…* opens the levels table. There you can rename levels, change an elevation or the height to the
next level, insert a level above or below, and delete a level. A new elevation moves the level and its
elements. All changes apply together when you press *OK*, as one undo step.

When you delete a level that has elements, you choose to delete them or to move them to another level.

*View › Trace reference* shows the level below or above faintly under the active plan.

## Grid lines

Press **G** and click the two ends of a grid line. Tags are automatic: letters for lines close to
vertical, numbers for the others. Other tools snap to the grid lines and their crossings.

*Model › Walls, slabs and openings › Grid system…* makes several lines at once. Type the distances
between the lines in metres, for example `6 6 4.5`.

## Construction grid

The construction grid is a drawing aid. It is not part of the model.

- *View › Construction grid* shows or hides it.
- *View › Grid snap* (**Alt+G**) makes free points jump to it.
- *View › Grid options…* sets the spacing, subdivisions, angle and origin.

## Guide lines

- *View › Add guide line…* adds a permanent guide line that tools snap to. *Clear guide lines* removes
  them all.
- Temporary guides appear when you rest the pointer on a snap point. See
  [Draw with precision](precise-input.md#temporary-guides).

## Work planes

| Command in the View menu | Use |
|---|---|
| Free work plane… | Draw and snap at a height that does not depend on the active level |
| Work plane rotation… | Turn the drawing directions |
| Work plane tilt… | Tilt the plane about a horizontal axis, from 0 to 85 degrees |
| Use level work plane | Go back to the active level |

*Model › Work planes…* saves a named plane from a face or from a grid line. You can start a
[sketch](drafting.md#sketches) on a saved plane.
