---
description: Pen sets, line types, building materials, surfaces, composites, visibility sets, graphic overrides and purposes.
section: Document
order: 350
---

# Pens, materials and purposes

## Purposes

A purpose is a complete look for the views, drawings and sheets. It combines a pen set, a visibility
set, graphic overrides, a layer combination and a renovation filter. Choose it in the status bar. The
**…** button beside it changes what the purpose contains.

| Included purpose | Use |
|---|---|
| Working | Everything, in the working colours |
| Highlight | Grey drawing, with elements coloured by fire rating |
| Permit | Black and grey pens, architectural elements only |
| Presentation | Presentation pens, without furniture |
| Demo | Colours that separate external walls |
| Existing, Demolition, New construction | The [renovation](renovation-and-phases.md) plans |
| Structural results | Members coloured by utilisation |

## Pens and lines

Elements use pens by number. When you change the pen set, every element changes its look.

| Command in the Graphics menu | What it edits |
|---|---|
| Pen sets… | The colour and the paper weight of each pen |
| Line types… | Dash and gap lengths in millimetres on paper |
| Element styles… | The cut pen, projection pen and fill pen of each kind of element |

## Materials

| Command in the Graphics menu | What it edits |
|---|---|
| Building materials… | The cut fill, surface, intersection priority, density, thermal conductivity and heat capacity |
| Surfaces… | Colour, transparency, shine and a texture picture |
| Composites… | The layers of walls and slabs, with their thickness. Mark the core |
| Add standard materials | Adds a starting set |
| Purge unused materials | Removes the ones that no element uses |

Where elements meet, the material with the higher intersection priority continues through.

## Rules

- **Visibility sets…** hide kinds of elements, and elements that match a rule.
- **Graphic overrides…** change the pens, line type, fill or 3D surface of the elements that match a rule,
  such as `FireRating is set`. The first rule that matches applies.
- **Layer combinations…** store which layers are hidden and locked.

## Fonts

*Graphics › Fonts…* sets the font of the text and of the titles on drawings and sheets. *Add font file…* puts a `.ttf` or
`.otf` file in the project, so the drawings look the same on another computer. Check that the licence of the font lets you
share it.

## Move standards between projects

*Attribute manager…* exports pens, line types, styles, layers, materials and surfaces to a JSON file, and
imports them into another project.
