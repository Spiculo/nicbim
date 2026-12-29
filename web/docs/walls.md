---
description: Draw straight and curved walls, choose reference lines, join, split and trim them, and fit them to roofs.
section: Model
order: 120
---

# Walls

## Draw

Press **W** and click points. Each click after the first adds a wall. **Esc** finishes.

The options bar has:

| Field | Use |
|---|---|
| Type | The wall type. It sets the layers and the thickness |
| Wall height | The height above the active level |
| Reference line | Where the line you draw is in the wall: outside face, centre, inside face, or the outside, centre or inside of the core |
| Straight, Curved | A curved wall takes a start, an end and a point on the arc |

Walls join automatically at corners and T-junctions.

## Change

| To | Do this |
|---|---|
| Move one end | **E**, click near the end, then click the new position or type the length |
| Change the height | *Model › Walls, slabs and openings › Wall height…* |
| Swap inside and outside | *Flip walls* in the same menu |
| Split in two | **Shift+S**, then click the wall. Doors and windows stay in place |
| Trim or extend | **Shift+T**, click the boundary, then the side to keep |
| Join, merge or unjoin | **Shift+J**. Two walls that meet join. Two walls in line with the same type become one |
| Curve a straight wall | *Model › Curve wall…*, then the radius and side |
| Make a curved wall straight | *Model › Straighten wall* |

Hold **Ctrl** while you split to leave the pieces unjoined.

Curved walls do not join other walls, and they cannot hold doors or windows. Remove the doors and
windows of a straight wall before you curve it.

## Junctions

Where walls meet, the intersection priority of their building materials decides which layers continue.
*Model › Wall junctions* overrides this for the selected walls:

- **Run through at their joins**
- **Stop at their joins**
- **By building materials**

## Profiles

You can use any closed shape as a wall section.

1. Draw the section as a closed polyline, a rectangle or a fill.
2. Select it and choose *Model › Walls, slabs and openings › Save shape as wall profile…*.
3. Select a wall and choose the profile in *Properties*.

A wall can also be slanted, and its top can follow the level above, two levels above, or the slab or
roof above. These settings are in *Properties*.

## Fit walls to a roof

Select a roof and the walls under it, then choose *Trim walls to roof*. The walls rise to the roof and
stop at its underside. They follow the roof when it moves. *Release walls from roof* ends the link.

## From other geometry

- *Model › Wall from face…* makes a wall along the base of a vertical face, for example of a massing box
  or an imported mesh.
- *Model › Convert selected 2D…* turns lines into walls and arcs into curved walls.

## Openings and additions

Select a wall and use *Model › Walls, slabs and openings*:

- *Wall opening…* cuts a rectangular hole without a door or window.
- *Lintels*, *Sills* and *Reveals* add those parts to the selected doors, windows and openings.
- *Handrail on wall…* fixes a handrail to one face.

*Model › Paint face…* gives a face its own material. *Split face…* divides a face into two painted
regions.
