---
description: "The kimbim command line: options, saving versions, exporting sheets and schedules, and working without the window."
section: Automate
order: 620
---

# Command line

`kimbim` works on a project without the window. In a source install, run it through pixi:

```bash
pixi run kimbim --help
pixi run kimbim sheets --help
pixi run kimbim sheets export --help
```

## Common options

| Option | Use |
|---|---|
| `--project P` | The project: a folder, a `.nic` or an `.ifc`. The default is the current folder |
| `--json` | Print the result as JSON |
| `--no-worker` | Do the work in this process. Normally a background process keeps the project open between commands |
| `--dry-run` | On commands that change the model: report the changes and do not make them |

Values that are lists or tables are written as JSON:

```bash
pixi run kimbim --project my-house elements find --elements '{"kind": "window"}'
```

## Examples

```bash
# What is in the project
pixi run kimbim --project my-house project info
pixi run kimbim --project my-house levels list

# Pictures
pixi run kimbim --project my-house snapshot take --view 3d --out house.png

# Drawings, sheets and schedules
pixi run kimbim --project my-house sheets export --sheet A01 --format pdf --out A01.pdf
pixi run kimbim --project my-house schedules export --schedule doors --out doors.csv

# Checks
pixi run kimbim --project my-house checks run --checks '["schema", "model"]' --json
```

PDF files and 3D pictures need the desktop app to be built. If NicBim does not find it, set `KIMBIM_APP` to
its path.

## How changes are saved

Commands in the [Command reference](command-reference.md) that change the model work in a task, as an agent
does. The changes go into a design option, and you review them in the app. See
[Review a proposal](ai-agents.md#review-a-proposal).

## Commands for people

Agents cannot use these commands.

| Command | Use |
|---|---|
| `project new`, `project init` | Start a project |
| `versions save`, `status`, `import` | Save a version, preview it, or import a new export of the same model |
| `versions branch`, `switch`, `merge` | Design options |
| `versions tag` | Milestones |
| `versions remotes`, `push`, `pull` | Git remotes |
| `versions export-dxf`, `export-dwg` | Write the drawings and sheets of a version |
| `nicgit …` | Projects, pull requests, releases and renders on [NicGit](remotes.md#nicgit) |
| `sessions …` | List, rename, fork, archive and delete agent conversations |
| `script run FILE MODEL` | Run a Python script on an IFC file |
| `setup …` | Connect an AI agent, or open `.nic` and `.ifc` files with NicBim |
| `serve`, `mcp` | Keep a project open for commands, or run the MCP server |

## Export sheets from the app

The app can also export sheets and close, without showing a window:

```bash
pixi run app -- --export-sheet A01 model.ifc A01.pdf
pixi run app -- --export-sheets out model.ifc
```
