---
description: Manage element types and classifications, repeat units with models, and group elements into assemblies and parts.
section: Model
order: 190
---

# Types, models and assemblies

## Types

Elements take their shared values from a type. In *Properties*, values that come from the type are
dimmed.

*Model › Types, models and library › Type manager…*:

- *From selection…* makes a type from the selected element.
- *Assign to selection* gives a type to the selected elements.
- *Apply edits* changes the name, description and tag.
- *Update all occurrences* applies the type to all its elements.

*Purge unused types* removes the types that no element uses.

## Properties

Double-click a value in the *Properties* panel to edit it. The change applies to every selected element.
Right-click for *Add property*, *Remove property*, *Edit type value…* and *Reset to type value*.

*File › Key schedules…* stores named keys that set several properties at once. For example, a door key
can set the fire rating and the hardware.

To copy the settings of one element to others, select it and use *Edit › Pick up settings*
(**Ctrl+Alt+C**). Then select the others and use *Inject settings* (**Ctrl+Alt+V**).

## Classifications

*Model › Types, models and library › Classifications…* assigns codes such as Uniclass or OmniClass, or
codes from your own system. One element can have codes from several systems.

## Models: draw once, place many times

A model is a unit that you draw once and place on many levels, such as an apartment or a core.

1. In the menu next to the level list, choose *New model…*.
2. Draw the unit in it.
3. Go to a building level, press **U** and click where it goes. **Shift** turns it 90 degrees.

A change in the model changes every place it is used.

| Command in Model › Types, models and library | Use |
|---|---|
| Edit model in place | Edit a placed copy. The change goes to the model and to all copies |
| Finish editing in place | Stop sending edits to the model |
| Explode model instance | Make the selected copy independent |
| Save model to library…, Load model from library… | Use the model in other projects |

## Assemblies and parts

- *Model › Create assembly…* groups selected elements of one level. *Assemblies…* lists them, creates
  their views and a sheet, makes a bill of materials and marks the parts.
- *Model › Divide parts…* splits walls by length, or slabs and roofs into strips. *Merge parts* restores
  the original. *Toggle parts display* shows one or the other.
