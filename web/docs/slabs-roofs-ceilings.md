---
description: Draw slabs, cut openings and shafts, make flat, shed, gable, hip and custom roofs, and add ceilings.
section: Model
order: 140
---

# Slabs, roofs and ceilings

## Slabs

Press **S** and click the outline. Click the first point or press **Enter** to close it. The options bar
can tilt the slab along X and Y, or add a raised edge around it.

If you have a closed loop of walls, select them and choose *Slab from selected walls*.

| Command in Model › Walls, slabs and openings | Use |
|---|---|
| Add slab edge | A raised edge around the selected slabs |
| Slab slope… | Tilt by a rise over run along X and Y. Zero makes it flat again |
| Shaft… | Cut a rectangle through every slab from this level up to another |

To cut a hole in one slab, select it, press **O** and draw the outline of the hole.

## Roofs

Press **Shift+R** and draw the eaves outline like a slab.

| Kind | Result |
|---|---|
| Flat | No slope |
| Shed | One slope |
| Gable | Two slopes and gable ends |
| Hip | Every edge slopes |
| Custom slopes | You set the slope of each edge. Zero makes a gable end |

Set the pitch and the eaves height in the options bar.

To make walls reach the roof, see [Fit walls to a roof](walls.md#fit-walls-to-a-roof).

From the [command line](command-reference.md#roofs) and the Assistant you can also add fascias, soffits
and gutters, cut a roof opening, and add a valley or ridge member where two roofs meet.

## Ceilings

Select a slab or a closed loop of walls and choose *Model › Walls, slabs and openings › Ceiling…*. Type
the height above the level.

## From faces and shapes

- *Model › Slab from face…* and *Model › Roof from face…* use a horizontal face that you pick.
- *Model › Convert selected 2D…* turns closed shapes into a slab or a flat roof.
