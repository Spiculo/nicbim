---
description: What works on Windows, Linux and macOS, and the current limits of NicBim.
section: Reference
order: 720
---

# Platforms and limits

NicBim is pre-1.0. Keep IFC exports of important work.

## Platforms

| | Windows | Linux | macOS |
|---|---|---|---|
| Version | | | 15 or later, Apple Silicon only |
| Install from source | Yes | Yes | Yes |
| DWG through LibreDWG | Yes | Yes | No |
| Ray-traced images | Yes | Yes | Studio style instead |

The 3D view needs OpenGL 3.3.

## Install

There are no published installers yet. Builds are not signed.

## IFC

- NicBim opens, edits and saves IFC2X3, IFC4 and IFC4X3.
- It keeps the roads, bridges and alignments of IFC4X3 files, but it has no tools to draw them.

## Large models

- Large models open in steps: the first view appears before all the geometry is loaded.
- With more than 20,000 visible elements, the plan cut does not fill the cut areas.

## Teamwork

People share work through versions and Git. Two people cannot edit the same open model at the same time.
Anyone who has the file can change all of it. [NicGit](remotes.md#protected-options) can control which changes
enter the shared project.

## Modelling

- Curved walls do not join other walls and cannot hold doors or windows.
- Foundations, trusses, reinforcement, steel connections and precast details have no tools in the window. Use
  the command line or the Assistant.

## Engineering and energy

Results are for early design. They do not replace the work of a qualified engineer or a compliance
calculation.

- NicBim does not simulate the flow of air (CFD). It sizes ducts and estimates natural ventilation.
- It does not find the route of pipes and ducts. You click their points.
- The earthquake check uses static forces, for regular buildings. There is no modal analysis.
- The concrete design gives the bars. It does not design anchorage, laps, cracks or ductile details.
- Foundations do not include piles, groundwater or settlement in time.

## Language

The interface is in English and Spanish. The tables on sheets can be in either language, for each project.
