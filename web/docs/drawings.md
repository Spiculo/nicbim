---
description: Create floor plans, sections, elevations, details and 3D documents, and control what each drawing shows.
section: Document
order: 320
---

# Drawings and views

Drawings are generated from the model. Text, dimensions and tags that you add on a level appear in its
plan. The *Drawings* panel lists every drawing. Double-click one to open it in a tab.

When the model changes, an open drawing shows *Regenerate*. NicBim generates drawings in the background.

## Create

| Drawing | How |
|---|---|
| Floor plans and elevations | *View › Create floor plans and elevations* adds the missing ones: a plan for each level and four elevations |
| Section | **V**, click the two ends of the line, then the side it looks at |
| Elevation | **Shift+V**, the same way |
| Detail | The *Detail* tool. Click the corners of the area and press **Enter**. Set the scale in the options bar |
| 3D document | *View › 3D document…* keeps the direction of the active 3D view |
| Interior elevations | *Model › Annotation and 2D › Interior elevations*, with a room selected |

A new project already has a floor plan and the north, south, east and west elevations.

![A section through the sample house](img/section.webp)

## Section and elevation lines

The line can be straight, a polyline or a curve. Choose the shape in the options bar. For a polyline,
click the corners, press **Enter**, then click the side it looks at. To change it later, use **E** on its
points.

You can [draw on a section or an elevation](drafting.md#draw-on-an-elevation-or-section) in its tab.

The depth can be infinite, the cut only, or limited to a distance. You can tilt a section in
*Properties*.

![South elevation of the sample house](img/south-elevation.webp)

## Control what a drawing shows

| Command in the View menu | Use |
|---|---|
| Drawing scale… | The scale. It also sets the level of detail |
| Detail level | Coarse, medium or fine |
| Crop drawing… | Keep a rectangle of the page |
| Annotation crop… | Crop only the tags and symbols |
| Hide in view, Show all in view | Hide the selected elements in this drawing only |
| View filters… | Named rules that hide matching elements in a drawing |
| Scope boxes… | Named 3D boxes. A drawing shows only the elements inside its box |
| New dependent view… | A cropped copy that follows its parent |

Generated floor plans are cut 1.10 m above the level.

The plan view of the model has its own cut. It starts at 1.20 m. *View › View range…* changes it for the
active view, with the depth to show below the level. *File › Project settings…* sets the default.

## Saved views and templates

The *Layers* panel saves the current level, plan or 3D mode, cuts and layers as a view. *View › Save
view template…* saves the layer state, drawing scale and purpose under a name. *View › View templates*
applies it to other views.

## Export a drawing

*File › Export DXF…* writes several drawings and sheets at once. See
[Import and export](import-and-export.md#dxf-and-dwg).
