---
description: The NicBim manual: install the app, model in IFC, save versions and export drawings.
lede: Install the desktop app, model in IFC, and keep the history in Git.
order: 0
---

# NicBim documentation

NicBim is a desktop BIM application for Windows, Linux and macOS (Apple Silicon). You model the
building, cut through it, manage object data, reuse libraries and produce drawings. The project
history is a standard Git repository.

NicBim is pre-1.0. Features can change between versions, and the source build is the supported
install path today.

## Start here

- [Getting started](getting-started.md): install, open the app, model the first wall.
- [Projects and versions](projects-and-versions.md): save, compare, branch and merge the history.

## More

The manual is growing. The command line has its own help:

```bash
pixi run kimbim --help
```

Internal design notes live in the repository under `docs/`. They describe how NicBim is built, not
how to use it.
