---
description: Make sheets, place drawings, schedules and legends, edit the title block, and publish PDF, SVG, DXF and web pages.
section: Document
order: 330
---

# Sheets and publishing

![Sheet A01 of the sample house](img/sheet-a01.webp)

## Make a sheet

1. Open the *Sheets* panel and press *New*. Choose A1, A3 or another paper size. Sheets are numbered A01,
   A02 and so on.
2. Press *Place drawing…*, then choose the drawing and its scale.
3. Double-click the sheet to open it. Drag the drawings to position them.

Paper sizes: A0 to A4, ANSI B, ANSI D, ARCH D, ARCH E1 and ARCH E.

## Add content

Right-click a sheet in the panel:

| Command | Adds |
|---|---|
| Place schedule… | A schedule table that updates with the model |
| Place drawing list, Place sheet list | A list that updates with the project |
| Place revision schedule | The revisions |
| Place legend | The renovation statuses and fills of the sheet's purpose |
| Place north arrow, scale bar, revision cloud, text, picture | A symbol, a note or an image |

*Model › New legend view…* makes a free drawing for your own legend. *Place legend view…* puts it on a
sheet.

## Title block

*File › Project info…* sets the project number, name, client and address for every sheet. *Sheet
settings…* sets the title, number, paper size and background of one sheet, and gives access to its
title block text.

*Save title block as template…* keeps a title block. *Apply title block template…* uses it on other
sheets.

## Purpose of a sheet

A sheet can print with its own [purpose](graphics.md#purposes), for example *Permit*. Right-click the
sheet and choose *Purpose*.

## Revisions

*Versions › New revision…* records a code, a date and a description. Mark changes on a drawing with the
*Revision cloud* tool.

## Publish

| Command in the File menu | Result |
|---|---|
| Print sheet… (**Ctrl+P**) | Prints the sheet, with a preview |
| Export sheet as PDF… | One PDF |
| Export all sheets as PDF… | One PDF per sheet in a folder |
| Publish sheet set… | The sheets you choose. You can save the choice as a named set |
| Export sheet as SVG… | One SVG |
| Export DXF… | Drawings and sheets as DXF or DWG |
| Share as web page… | One HTML file with pan and zoom. It needs no server |

Without opening the window:

```bash
pixi run kimbim --project my-house sheets export --sheet A01 --format pdf --out A01.pdf
```
