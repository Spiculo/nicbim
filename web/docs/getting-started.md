---
description: Install NicBim with pixi, open the desktop app and model the first walls.
section: Start
order: 10
---

# Getting started

NicBim runs on Windows, Linux and macOS 15 or later on Apple Silicon. Install it from source.
Published installers are not available yet.

## Before you start

- [pixi](https://pixi.sh) and Git.
- A graphics driver with OpenGL 3.3. Software OpenGL works, but the 3D view is slow.

## Install from source

```bash
git clone https://github.com/Spiculo/nicbim
cd nicbim
pixi install
pixi run app
```

`pixi install` creates the environment from conda-forge. The first `pixi run app` builds the engine
and the desktop app, so it takes longer than later starts.

After the first build, the app also starts without pixi:

- Windows: `build/app/kimbim-app.cmd`
- Linux and macOS: `build/app/kimbim-app.sh`

Set `KIMBIM_ENV` to make the launcher use a different environment.

## Open a model

```bash
pixi run app -- model.ifc
pixi run app -- model.ifc --lang es
```

You can also use *File › Open…*, or drag a file onto the window. The interface is in English or
Spanish. It follows your system language unless you use `--lang` or change it in the preferences.

By default, NicBim makes a `.nic` project beside an IFC file that you open, and leaves the IFC file
unchanged. See [Files and saving](files-and-saving.md).

## The sample house

```bash
pixi run house
pixi run app -- build/house.ifc
```

`pixi run house` writes `build/house.ifc`: a two-storey house with floor plans, a section, elevations
and sheet A01. The pictures in this manual show that model.

![Floor plan of the sample house](img/floor-plan.webp)

## Model a room

1. Choose *File › New project…* (**Ctrl+N**).
2. Pick the active level in the title bar. You draw on that level.
3. Press **P** for the plan view.
4. Press **W** and click the corners of the room. To set an exact length, type it and press **Enter**.
   Hold **Shift** for right angles. Press **Esc** to finish.
5. Press **D** and click a wall to place a door. Press **N** and click a wall to place a window.
6. Press **Z** and click inside the walls. The room takes the shape that the walls enclose.
7. Press **3** for the 3D view and **F** to fit the model.
8. Press **Ctrl+S** to save.

On macOS, use **Command** where this manual says **Ctrl**.

## Find a command

- **Ctrl+K** searches the commands by name.
- **F1** lists every command and tool with its shortcut.
