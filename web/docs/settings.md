---
description: What each page of the NicBim preferences and the project settings changes.
section: Reference
order: 710
---

# Preferences and project settings

Preferences belong to you and this computer. Project settings are saved in the project, so everyone who
opens it has the same ones.

## Preferences

Open *Edit › Preferences…*. On macOS it is in the application menu.

| Page | Settings |
|---|---|
| General | Language, your name and email for versions, and light or dark appearance |
| Files and folders | Project, template, office library, recovery and temporary folders. What happens when you open an IFC file. The schema of new projects |
| Drawing | The time limit for a drawing, and the method for hidden lines |
| Editing and navigation | Tabs or windows, touchpad behaviour, tracker, angles, typed units, field of view, box selection, *Select similar*, joins, snaps and new underlays |
| Assistant | Provider, model, base URL and API key |
| Git and sync | Default server, remote name, access token, automatic fetch and push, and what a pull does when both sides changed |
| Network | HTTP proxy |
| Plugins and scripting | The plugins folder, and opening the console at the start |
| Updates | Which releases to check for. Off by default |
| Advanced | Automatic versions and the recovery interval |

A new language applies the next time NicBim starts. API keys and access tokens are stored in the credential
store of the operating system.

## Project settings

Open *File › Project settings…*.

| Setting | Default |
|---|---|
| Plan cut height, for the plan view of the model | 1.20 m |
| Plan view depth below the level | 0.50 m |
| Scale of drawings placed on sheets | 1:100 |
| New sheets | A1 |
| Lengths and areas | m with 2 decimals, m² |
| Language and currency of the tables on sheets | English, no currency |
| Level dimensions measured from | Project zero |
| Stair riser target and tread | 0.175 m and 0.28 m |
| Library objects show their plan symbol in plans | On |
| Layers of walls and slabs shown in 3D | On |

The dialog also has the style of north arrows and scale bars, the stair arrow, the sheet legend, the
renovation styles, and what happens to imported walls and unmarked elements.

Other settings have their own dialogs: [pens, materials and purposes](graphics.md),
[engineering settings](engineering.md#settings), and [agent permissions](ai-agents.md#permissions).

A plain IFC file does not keep project settings. Save as `.nic` to keep them.

## Environment variables

| Variable | Use |
|---|---|
| `KIMBIM_APP` | The desktop app that the command line uses for pictures and PDF |
| `KIMBIM_ENV` | The environment that the app launcher uses |
| `KIMBIM_FFMPEG` | The ffmpeg program for videos |
| `KIMBIM_DWG_BIN` | The folder of the DWG converter |
| `KIMBIM_IMAGE_API_KEY`, `KIMBIM_IMAGE_ENDPOINT`, `KIMBIM_IMAGE_MODEL` | The image model |
