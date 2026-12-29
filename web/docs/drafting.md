---
description: Draw 2D lines, arcs, rectangles and fills, sketch on any plane and convert the sketch to walls, slabs or roofs.
section: Document
order: 300
---

# 2D drawing, sketches and worksheets

## 2D tools

| Tool | Shortcut | How |
|---|---|---|
| Line | **Shift+L** | Click two ends, or type a length |
| Polyline | **Shift+Y** | Click points. Click the first point to close it. It can also be a smooth spline |
| Arc/circle | **Shift+C** | Centre and radius, three points, or centre, start and end |
| Rectangle | **Shift+E** | Click two corners, or type width and height as `4;3` |
| Fill | **Shift+F** | Click the outline. **Alt**+click inside a closed shape fills it |

The options bar sets the line type, the fill pattern and the pens. A fill can show its area. A *paper
pattern* keeps its printed spacing at every scale. A *model pattern* keeps its real size.

To edit a shape, use **E**. Click a point and then its new position. Click the middle of an edge to add
a point. **Alt**+click the middle of an edge to curve it or make it straight.

*Model › Annotation and 2D* also has:

- *Fill from selected shape*
- *Create 2D block…* and *Insert 2D block…*, to reuse a drawing
- *Show only on a detail…*, to keep 2D elements out of the level's plan

## Draw on an elevation or section

Open the elevation, section or 3D document in its tab, then choose a tool. *Line*, *Polyline*, *Arc/circle*,
*Rectangle*, *Fill*, *Text*, *Dimension* and *Leader* draw on it. Use this to finish a facade: materials,
joints, notes and heights.

- The tools snap to the ends and the middles of the drawn lines.
- **Esc** leaves the tool. Then click an element to select it, drag it to move it, or press **Delete**.
- Drag a handle of the selected element to move that point. Drag the middle of an edge to add a point.
- *Trim/extend* cuts or extends lines. *Offset…* in the right-click menu makes a parallel copy.
- With *Fill*, **Alt**+click an enclosed area to fill it. A fill of a wall leaves the windows open.
- *Tag* shows the data of the element that you click, and follows its changes.
- Double-click a text to change it.
- With a tool active, the middle button moves the page.

These elements belong to that drawing only. They stay in place when the building changes. Fills are under
the lines of the model.

A fill does not change the wall. To put the material on the wall, right-click the fill and choose *Apply to
wall…*. This adds a thin finish to the model, without the windows, and it shows in 3D. If you move the wall or
change the fill, apply it again.

## Worksheets

A worksheet is a 2D drawing space for details, sketches and pictures. It is not cut from the model. In
the menu next to the level list, choose *New worksheet…*. All the 2D and annotation tools work in it, and
you can place it on a sheet.

## Sketches

A sketch is a worksheet on a plane of the building. You draw freely, then you turn the lines into
elements.

1. Choose *Model › New sketch…*.
2. Choose the plane: a level, a face that you click (horizontal, tilted or vertical) or a saved work
   plane. The view turns to it.
3. Draw with the 2D tools. *Pick lines from selection* traces selected walls, slabs and roofs.
4. Choose *Model › Convert sketch…* and what to create.

| From | You can create |
|---|---|
| Lines and arcs | Joined walls. Arcs make curved walls |
| Closed loops | A slab, a flat roof, a ceiling, or an opening in an element |

The conversion is one undo step. After you change the lines, *Model › Update sketch* builds the elements
again.

To convert 2D elements that are already on a level or worksheet, select them and use *Model › Convert
selected 2D…*.

## Lines in the model

- *Convert to model line* turns a 2D line into a 3D line in the model.
- *Symbolic line from shape…* attaches a line to an element. It shows only in plans and details.
- *Matchline from selection* marks a line where a drawing continues on another sheet.
