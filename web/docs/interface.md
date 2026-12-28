---
description: "The NicBim window: title bar, toolbar, options bar, view tabs, panels, status bar and workspaces."
section: Start
order: 20
---

# The window

![The NicBim window with an elevation open](img/window.webp)

| Area | What it holds |
|---|---|
| Title bar | The menus, the active level, the plan cut, the section box, the file name and the *Versions* menu |
| Toolbar, on the left | The tools you use most: select, draw, annotate and edit |
| Options bar, above the view | The fields of the active tool: type, height, reference line, length |
| View tabs, in the middle | The 3D view, plans, drawings and sheets |
| Panels, on the right | The model tree, properties, layers, history, drawings, sheets and more |
| Status bar, at the bottom | Renovation status, purpose, pen, active layer, snaps, zoom and messages |

## Menus

| Menu | What it holds |
|---|---|
| File | Projects, import and export, sheets, schedules and underlays |
| Edit | Undo, copy, mirror, align, group, lock, selection and preferences |
| View | Plan and 3D views, display styles, cuts, guides, phases, panels and workspaces |
| Model | Every tool, and the commands for walls, finishes, site, types, links and analysis |
| Engineering | MEP, fire protection, HVAC, plumbing, electrical and structure |
| Graphics | Pens, line types, materials, surfaces, visibility and overrides |
| Versions | Save a version, design options, milestones, revisions, Git and history |
| Help | Keyboard shortcuts, plugins and the AI agent connection |

**Ctrl+K** opens *Search commands*. Type part of a name to find any command. **Ctrl+Shift+R** repeats
the last command. Right-click in the view for the commands that apply to the selection.

## Tools

The toolbar starts on the left with the most common tools. The *Model* and *Engineering* menus have every tool.

| To | Do this |
|---|---|
| Move the toolbar | Drag the dots at its top. Drop it on another side, or leave it as a free window |
| Put it back | Right-click it, then *Dock on the left* |
| Change the order | Drag a button to its new place |
| Add or remove tools | Right-click the toolbar, then *Customize tools…*. Check the tools to show |
| Change a shortcut | In *Customize tools…*, click the shortcut and press the new keys |
| Show names | Right-click it, then *Icons and labels* or *List* |
| Show or hide the toolbar | *View › Toolbars › Tools* |

*Reset…* in *Customize tools…* restores the default tools, order and shortcuts.

When a tool is active:

- The options bar shows its fields.
- *Favourites* saves the current fields under a name, or applies saved ones.
- **Enter** finishes a shape and **Esc** cancels it.

## Tabs

Double-click a drawing or a sheet to open it in a tab. *New plan tab* opens the floor plan of the
active level in its own tab. *View › Split view side by side* (**Ctrl+\\**) shows two views together.
New views can open as separate windows instead of tabs: see [Preferences](settings.md).

## Panels

Open a panel from *View › Panels*.

| Panel | Use |
|---|---|
| Model | The tree of levels and elements. Search by name, type or GlobalId |
| Properties | The values of the selection. Double-click a value to edit it |
| Layers | Show, hide and lock layers. Save and apply views |
| Cut planes | The planes that cut the 3D view |
| History | The saved versions, and comparison |
| Drawings, Sheets | The project's drawings and sheets |
| Library | Furniture, sanitary, kitchen, lighting and site objects |
| Find & Select | Select elements by criteria |
| Checks | Schema validation, IDS, clash detection and model checks |
| Console | Python on the open model |
| Assistant | Chat with an AI model that can read and change the project |
| Undo history | The steps you can go back to |

A panel can float or hide automatically. *View › Workspaces* saves a panel layout under a name and
restores it. *View › Toolbars* shows or hides the toolbars.

## Status bar

From left to right: the renovation status for new elements, the [purpose](graphics.md#purposes), the
current pen, the active layer, the layer list, the construction grid, *Object snaps* (**F3**), *Ortho*
(**F8**) and the zoom. The rest of the bar shows the selection and messages. When an AI agent can
connect to the open project, the bar shows *Agent: live* and a *Disconnect* button.
