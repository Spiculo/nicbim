---
description: Install NicBim with pixi, open the desktop app and model the first wall.
order: 10
---

# Getting started

NicBim runs on Windows, Linux and macOS 15 or later on Apple Silicon. The source build is the
supported path today. Published installers are not available yet.

## Before you start

- [pixi](https://pixi.sh) and Git.
- A working OpenGL driver. Software OpenGL works, but the 3D view is slow.

## Install from source

```bash
git clone https://github.com/Spiculo/nicbim
cd nicbim
pixi install
pixi run app
```

`pixi install` creates the environment from conda-forge. The first `pixi run app` builds the Rust
engine and the desktop app, so it takes a few minutes. Later starts are immediate.

After the first build, the app also starts without pixi:

- Windows: `build/app/kimbim-app.cmd`
- Linux and macOS: `build/app/kimbim-app.sh`

The launcher carries the pixi environment with it. Set `KIMBIM_ENV` to point at a different one.

## Open a model

```bash
pixi run app -- model.ifc
pixi run app -- model.ifc --lang es
```

Without a file, the app opens its start screen. It opens IFC files and NicBim project folders. The
interface is in English or Spanish; it follows your system language unless `--lang` says otherwise.

## The sample house

```bash
pixi run house
pixi run app -- build/house.ifc
```

`pixi run house` builds a two-storey house through the same modeling commands the app uses. It
writes `build/house.ifc` with floor plans, a section, elevations and sheet A01.

## Model the first wall

1. Pick the active level in the Levels toolbar. Drawing happens at that level.
2. Press **W**, then click two points. Walls snap to ends, midpoints, perpendiculars and 15° angles;
   hold **Shift** for right angles. Press **Esc** to finish.
3. Press **P** for the plan view, **3** for the 3D view and **F** to fit the model.
4. Press **Ctrl+S** to save.

**F1** lists every menu command and tool with its shortcut.

## Next

- [Projects and versions](projects-and-versions.md): save versions, compare them and branch a design
  option.
