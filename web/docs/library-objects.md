---
description: Place and customise furniture, sanitary, kitchen, lighting and site objects, and make your own in the Object Editor.
section: Model
order: 180
---

# Library objects

![The Library panel](img/library-panel.webp)

## Place an object

1. Press **Shift+O**, or open *View › Panels › Library*.
2. Click an object.
3. Click where it goes. **Tab** turns it 90 degrees.

| Option | Effect |
|---|---|
| Gravity | The object stands on the slab under it |
| Fit to walls | Near a wall, the object turns its back to the wall and stands against it |
| Version | Which saved version of the object you place |

## Included objects

| Category | Objects |
|---|---|
| Furniture | Double bed, single bed, chair, desk, shelf, sofa, table, wardrobe |
| Lighting | Floor lamp, table lamp |
| Sanitary | Bathtub, bidet, shower tray, washbasin, WC |
| Kitchen | Base cabinets, cooktop and oven, fridge, sink unit, wall cabinets |
| Site | Car, hedge, parking space, path, paving, person, shrub, tree |

## Change an object

Right-click an object in the panel, or select a placed one, to open its settings. You can change its
sizes, options and materials.

*Save as…* keeps the values as a named version in this project. *Move to library* shares a version with
every project through the office library. Placed objects can be moved to another saved version.

## Object Editor

Press *New object…* in the Library panel to make an object. To start from an existing object, use
*Customise a copy…*. The included objects do not change.

| Tab | What you define |
|---|---|
| Object | Id, name, category and IFC class |
| Parameters | The values that people can change: length, angle, count, yes/no, choice or material, with limits |
| Materials | The material slots and their defaults |
| Parts | The 3D shapes: box, cylinder, cone, prism, revolve and sweep |

*Try values* previews the object with other values in 3D and plan. Numbers can be formulas that use the
parameters, for example `width/2`.

Save the object to the project or to the office library.

## Office library

The office library is a folder that you share between projects. Set it with *Office library…* in the
panel. It holds object files (`.nicobj`) and IFC files with types.

- *Load IFC types…* adds the types of an IFC file, such as furniture from a manufacturer.
- *Download…* adds an object from a web link.

An object file is data. NicBim reads it and never runs it. Each project keeps the definition of the
objects it uses, so it opens without the library.

When a library object changes, *Model › Types, models and library › Update library objects* updates the
placed ones.
