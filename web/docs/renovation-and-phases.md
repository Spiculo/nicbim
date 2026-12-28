---
description: Mark elements as existing, demolished or new, make renovation plans, and show the model at a construction phase.
section: Document
order: 360
---

# Renovation and phases

NicBim has two independent tools. Use the renovation status for existing, demolition and new plans. Use
phases when the work has several steps.

## Renovation status

Each element is *Existing*, *To be demolished*, *New*, *Temporary* or *Auxiliary*.

- The first list in the status bar sets the status of new elements.
- To change the status of the selection, use *Model › Renovation status*.
- *Mark unmarked elements as* in the same menu sets the elements that have no status.

When you open an IFC file with unmarked elements, NicBim asks which status they get.

The status is saved in IFC, so other programs can read it. IFC has no value for *Auxiliary*, so NicBim
keeps that one in its own property.

## Renovation plans

Choose the purpose *Existing*, *Demolition* or *New construction* in the status bar.

- *Graphics › Renovation filters…* sets, for each status, if it shows as it is, is hidden or has a
  different look.
- *Graphics › Renovation styles…* sets the pens, fills and colours for each status.

## Phases

Phases are an ordered list. A new project has *Existing* and *New Construction*.

1. *View › Phases › Edit phases…* changes the list. Write one phase per line, oldest first.
2. Select elements and use *Assign selection to a phase…*. Each element is created in one phase, and it
   can be demolished in a later one.
3. In the *Phases* menu, choose the phase and what the views show.

| Filter | Shows |
|---|---|
| Show all | Everything that exists in the phase, with new and demolished elements |
| Show complete | The building at the end of the phase |
| Show new | Only what is built in the phase |
| Show previous and demolished | What was there before the phase |
