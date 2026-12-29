---
description: Columns, beams, beam systems, foundations, steel connections, trusses, reinforcement and precast elements.
section: Model
order: 160
---

# Structure

## Columns

Press **K** and click a point. Columns snap to grid crossings. **Shift** turns the column 90 degrees. The
options bar can lean the top along X and Y, make the top smaller than the base, or divide the column
into precast segments.

## Beams

Press **J** and click the two ends. The top of the beam is at the active level plus the height in the
options bar. The options bar can also raise one end.

*Model › Walls, slabs and openings › Beam system…* fills an area with joists or rafters at a spacing.
Click two corners.

## Foundations, steel, trusses and reinforcement

You create these elements from the [command line](command-line.md), or you ask the
[Assistant](ai-agents.md) for them. They have no tool in the app. After you create them, they are
normal elements in the views, drawings and schedules.

| Group | What it makes |
|---|---|
| [Foundations](command-reference.md#foundations) | Pad, strip and raft footings, their reinforcement and a footing schedule |
| [Steel connections](command-reference.md#steel-connections) | Bolted or welded plate connections, with a strength check against a force |
| [Trusses](command-reference.md#trusses) | Parallel-chord trusses and point loads at their joints |
| [Reinforcement](command-reference.md#reinforcement) | Bars, bar sets, area and path reinforcement, stirrups, tags, bending schedules and sheets |
| [Precast](command-reference.md#precast) | Segmented columns, joints, lifting points, erection marks and shop drawings |

For example, a pad footing:

```bash
pixi run kimbim foundation pad --help
```

## Analysis

- *Engineering › Structure › Analyse structure…* runs a frame analysis. See
  [MEP and structural engineering](engineering.md#structure).
- *Model › Analytical model…* makes an IFC structural analysis model from the columns, beams, slabs and
  roofs.
- *File › Export SAF…* and *Import SAF…* exchange members with structural software.
