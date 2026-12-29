---
description: Pan, orbit and zoom, use the view cube, select elements, hide and isolate them, and cut through the model.
section: Start
order: 30
---

# Navigate and select

## Move the view

| Action | Mouse | Touchpad |
|---|---|---|
| Pan | Middle-drag | Two-finger scroll |
| Orbit | **Shift**+middle-drag | **Shift**+two-finger scroll |
| Zoom | Wheel | **Ctrl**+scroll |

Orbit turns around the point under the pointer. Zoom goes toward the pointer. NicBim detects a
touchpad automatically. To force mouse or touchpad behaviour, use *Preferences › Editing and
navigation › Scroll and touchpad*.

| Command | Shortcut |
|---|---|
| Plan view, 3D view | **P**, **3** |
| Fit all | **F** |
| Zoom to selection | **Ctrl+Shift+F** |
| Home view | **Home** |
| Top, Bottom, Front, Back, Left, Right | **Alt+1** to **Alt+6** |
| South-west, south-east, north-east, north-west isometric | **Alt+7**, **Alt+8**, **Alt+9**, **Alt+0** |
| Perspective | **Shift+P** |
| Walk mode | **Shift+W** |

Click a face, edge or corner of the view cube to turn the view. *Set current view as home* changes
what the home button does.

In walk mode, **W**, **A**, **S** and **D** move, **Q** and **E** go down and up, and dragging looks
around. **Esc** ends it.

## Select

| Action | How |
|---|---|
| Select one element | Click it |
| Add to the selection | **Ctrl**+click |
| Toggle | **Shift**+click |
| Select elements under each other | Put the pointer on them and press **Tab** until the right one is highlighted, then click |
| Select with a box | Drag |
| Include hidden elements in the box | **Alt**+drag |
| Everything of the active tool's kind, or everything | **Ctrl+A** |
| Elements like this one | **Ctrl+Shift+A** |

Drag a box from left to right to take only the elements that are completely inside. Drag from right to
left to take every element the box touches. The preferences can fix one of the two behaviours.

*Edit › Marquee selection* keeps a mode where a drag takes everything the rectangle touches, including
hidden elements.

## Find & Select

*Edit › Find & Select…* (**Ctrl+F**) selects by criteria.

1. Add one or more criteria: kind, IFC class, type, name, level, layer, renovation status, material, or a
   property such as `Pset_WallCommon.FireRating`.
2. Choose *All of these* or *Any of these*.
3. Choose where to search: the whole model, the active level or the current selection.
4. Press *Select*, *Add* or *Remove*.

You can save the criteria under a name. You can also save the selected elements as a selection set.
Both are stored in the project, and the clash checks can use them.

## Hide and isolate

| Command | Shortcut |
|---|---|
| Hide selected | **H** |
| Isolate selected | **I** |
| Show all | **Shift+H** |

These change only the display. To hide elements in one drawing, use *View › Hide in view*. See
[Drawings and views](drawings.md).

## Cut the model

![The sample house cut 1.2 m above the ground floor](img/house-cut.webp)

- **Plan cut** (**C**) removes everything above a height. Type the height in the title bar, or drag the
  slider beside the view. It is measured from the active level.
- **Section box** (**B**) shows only what is inside a box. Drag the handles to change it.
- **Cut planes** (*View › Cut planes*) add vertical, horizontal or oblique planes, or a plane from a
  face. The *Cut planes* panel turns each plane on or off, moves it, flips it and makes a section
  drawing from it.
- **Crop region** (*View › Crop region…*) keeps only what is inside a rectangle in the active view.

## Display styles

| Style | Shows |
|---|---|
| Lines only (**L**) | A line drawing with hidden lines removed |
| White model | Every surface in white, with contours and glass |
| Sketch style | Paper surfaces with dark contours |
| X-ray | Transparent surfaces, so every edge is visible |
| Sun shadows | Shadows from the [sun position](visualisation.md#sun) |
| True line weights | Lines as thick as their pens |

| White model | Lines only |
|---|---|
| ![White model](img/style-white.webp) | ![Lines only](img/style-lines.webp) |
