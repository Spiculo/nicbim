---
description: Run Python on the open model, install plugins, and build visual scripts without code.
section: Automate
order: 610
---

# Python, plugins and visual scripts

## Python console

Open *View › Panels › Python console* (**Ctrl+Alt+P**). The open model is an
[IfcOpenShell](https://ifcopenshell.org) file.

**Enter** runs the input. **Shift+Enter** adds a line. **Up** and **Down** bring back earlier input.

| Name | What it is |
|---|---|
| `ifc` | The open model |
| `ifcopenshell` | IfcOpenShell |
| `bridge` | NicBim's own commands |
| `selection()` | The selected elements |
| `select(items)` | Selects elements or GlobalIds |
| `edit()` | Groups changes into one undo step |
| `refresh()` | Draws every element again |
| `help_kimbim()` | Prints this list |

```python
len(ifc.by_type("IfcWall"))

with edit():
    for wall in selection():
        wall.Name = wall.Name.upper()

select([w for w in ifc.by_type("IfcWall") if "Exterior" in (w.Name or "")])
```

Always change the model inside `with edit():`. You cannot undo changes that you make outside it. If the
block has an error, its changes are cancelled.

A long script shows a *Stop* button.

## Run a script

*File › Run Python script…* runs a `.py` file in the console. To run it on an IFC file without the window:

```bash
pixi run kimbim script run rename.py model.ifc --out renamed.ifc
```

Without `--out`, the command changes the file itself. If the script changes nothing, it writes no file.

## Plugins

A plugin is a Python file in the plugins folder. NicBim runs it at the start. *Help › Plugins…* lists the
plugins, reloads them and opens the folder.

```python
def register(api):
    """Called once when the plugin loads. `api` has NicBim's own commands."""
```

Plugins run with your permissions. Install only plugins that you trust.

## Visual scripts

A visual script builds geometry from steps, without Python.

- *Model › Massing and form › Visual script graph…* connects nodes. The result of one node goes into the
  next.
- *Visual scripts…* in the same menu has saved scripts that run from top to bottom.

The nodes include numbers and arithmetic, massing boxes, rooms, walls, slabs, columns, push/pull, move, set
a property, count elements and export. A script is saved in the project, and each run is one undo step.
