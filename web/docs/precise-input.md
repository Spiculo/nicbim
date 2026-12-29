---
description: Snaps, typed lengths and angles, ortho, temporary guides and units while you draw.
section: Model
order: 110
---

# Draw with precision

## Snaps

While you draw, the pointer snaps to ends, middles, crossings, perpendiculars, wall faces, grid lines
and underlay lines. Without an object under it, it snaps to steps of 15 degrees from the last point.

| Command | Shortcut |
|---|---|
| Object snaps on or off | **F3** |
| Ortho: keep right angles | **F8** |
| Right angles for one segment | Hold **Shift** |
| Grid snap | **Alt+G** |

*View › Special snap points…* adds points at equal divisions of walls and at a distance from their ends.
*Preferences › Editing and navigation* can also add the corners of slabs, roofs and other meshes.

## Type a size

Start a shape, then type. The tracker beside the pointer shows the length, the angle and the x and y
distances from the last point, and it takes what you type.

| Type | Result |
|---|---|
| `3.6` then **Enter** | A segment of that length in the current direction |
| `3.6<45` | Length 3.6 at 45 degrees |
| `2;1.5` | Goes to the next field after the first value |
| **Tab**, **Shift+Tab** | Next or previous field |
| `a` or `#` | x and y become absolute coordinates |
| `@` | x and y are relative to the last point again |

A value that you type holds the pointer: a typed angle keeps the direction while you choose the length
with the mouse.

## Units

A length can have its own unit, and it can be a calculation:

- `3600mm`, `12'6"`, `5'-6 1/2"`
- `2.4+0.15`, `3.6/2`

A plain number in the tracker is in metres. To use the project unit, change *Preferences › Editing and
navigation › Typed lengths in*. *File › Project settings…* sets the project's length unit, area unit
and decimals.

Angles can be absolute from east, relative to the last segment, or a bearing clockwise from north.
Choose this in the same preferences page.

## Temporary guides

Rest the pointer on a snap point for half a second. NicBim draws guide lines through that point, and the
pointer snaps to them and to their crossings. Rest on the point again to remove them.

*View › Temporary guides* (**F11**) turns this on or off. *View › Clear guides* removes the current ones.

## User origin

*View › Set user origin* sets the point that typed absolute coordinates are measured from.
*Reset user origin* goes back to the project origin.

## Measure

Press **Shift+M** and click points. NicBim shows each length, the total, the angles and the area of a
closed outline. **Enter** stops and **Esc** clears. *Copy* puts the result on the clipboard. Measuring
does not change the model.
