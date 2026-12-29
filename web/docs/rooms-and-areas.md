---
description: Place rooms, colour them, calculate gross and rentable areas, and add floor, wall and skirting finishes.
section: Model
order: 170
---

# Rooms, areas and finishes

## Rooms

Press **Z** and click inside the walls. The room takes the shape that the walls enclose, and shows its
name, number and area. Edit the name and number in *Properties*. When the walls move, the room follows.

Where there is no wall, use the *Room separator* tool. Click the points of the line and press **Enter**. The
separator limits the room, and the drawings do not print it.

- *File › Room schedule…* lists the rooms.
- *File › Room colours…* fills each room on the plans by its name or number, with an optional legend.
- *Model › Annotation and 2D › Interior elevations* makes an elevation of each wall of the selected room.

## Areas

*File › Area plan…* shows the gross and rentable area of the active level, with each room.

For areas that do not follow rooms, use the *Area* tool. Choose the scheme in the options bar: *Rentable* or
*Gross*. Click the outline, or **Alt**+click inside the walls. The tool also places a tag with the name and the
area.

To use a shape that you already have:

1. Draw a closed polyline or a fill.
2. Select it and choose *File › Area boundaries… › Mark selection…*.
3. Give it a name and a scheme: *Rentable* or *Gross*.

The dialog shows the totals, tags the boundaries and fills them with colours.

*Model › Annotation and 2D › Area label…* writes the area of an outline that you click.

## Dwellings

Select the rooms of an apartment or a house and choose *Model › Rooms and finishes › Dwelling…*. Type its name, for example
101. A room is in one dwelling only. With an empty name, the rooms leave their dwelling.

The [rules](checks-and-issues.md#rules) can count the rooms of each dwelling. The building generator makes the dwellings of
its apartments.

## Finishes

Select one or more rooms, then use *Model › Rooms and finishes*.

| Command | Adds |
|---|---|
| Floor finish… | A finish over the floor of each room |
| Skirting… | A skirting just inside the walls |
| Wall finish… | Plaster or tiles on the walls |
