---
description: List doors, walls, rooms and other elements with quantities, group and filter them, edit values and export to Excel or CSV.
section: Document
order: 340
---

# Schedules

![The wall schedule of the sample house](img/schedule-walls.webp)

Choose *File › Schedules…* and pick one from the list.

NicBim includes schedules for doors, windows, walls, slabs, columns, beams, building materials, rooms,
parts, ducts, pipes, fixtures and terminals, electrical devices, and structural results.

- Click rows to select their elements in the model.
- Double-click a name, mark or property to edit it.
- *Merge identical items* shows one row per group, with the quantities added together.
- *Refresh* updates the schedule after the model changes.

## Make a schedule

Press *New…* or *Edit…*.

| Tab | What you set |
|---|---|
| Fields | The IFC classes and the columns. *Formula…* adds a calculated column, such as `{quantity:volume} * 2` |
| Filters | Conditions, with *all rules* or *any rule* |
| Sorting/Grouping | The order, group headers, footers and totals |
| Formatting | Fill, text colour and bold |

A column can show IFC attributes, quantities or any property. *Smallest opening to deduct* sets which
openings are taken out of the areas of walls and slabs. *Embedded schedule* adds the related rows of
another schedule.

## Use the result

- *Export…* writes an Excel workbook (`.xlsx`) or a CSV file.
- To print a schedule, [place it on a sheet](sheets.md#add-content).

## Quantity sheets

*File › Quantity sheets…* puts the bill of quantities on sheets. Choose the paper and the tables.

- There is one table for each kind of element, with the count, the lengths, the surfaces and the volumes by type.
- There is a table of building materials and a table of rooms.
- A long table continues in the next column or on the next sheet.
- *Language* sets the headings and totals of the tables: English or Spanish.
- *Prices* adds the unit, the price and the cost of each row, and a cost summary. Set the prices in *Cost estimate…*.

The tables follow the model. When there are many new rows, run the command again: it arranges the same sheets.

## Cost and sequence

- *Model › Analysis and checking › Cost estimate…* takes a rate for each type, by m³, m², m or
  piece, and shows the bill of quantities with the total.
- *Construction sequence…* in the same menu has dated phases and the elements assigned to them.
