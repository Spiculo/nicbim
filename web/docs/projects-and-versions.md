---
description: Create a NicBim project, save versions, compare them, branch design options and combine them.
section: Versions
order: 500
---

# Projects and versions

A NicBim project is a standard Git repository. A version is a commit, a design option is a branch, and a
milestone is a tag. The records are readable JSON, so ordinary Git tools work on the repository.

You can do everything on this page in the app or on the command line.

## Start a history

- In the app, a new project has a history when you save it as `.nic` or as a project folder. For an open
  IFC file, choose *Versions › Enable versioning…*.
- On the command line:

```bash
pixi run kimbim project new my-house
```

`project new` creates the folder with one level, plans and elevations, and saves the first version.
Without a path it uses the current folder. A path that ends in `.nic` makes one file. You can also give the levels and
the place on the map:

```bash
pixi run kimbim project new my-house.nic --level "Ground floor=0" --level "First floor=3" --lat -34.9145 --lon -56.164
```

To make an existing folder a project:

```bash
pixi run kimbim project init my-house
```

## Save a version

Choose *Versions › Save version…* (**Ctrl+Alt+S**). NicBim shows how many elements you added, modified and
removed. Describe the change and save. If [checks](checks-and-issues.md#before-you-save-a-version) are on,
they run first. If the option is [protected](remotes.md#protected-options), NicBim asks for another one.

**Ctrl+S** saves the file and does not add a version.

```bash
pixi run kimbim --project my-house versions save model.ifc -m "First import"
pixi run kimbim --project my-house versions status edited.ifc
pixi run kimbim --project my-house versions log
```

- `save` stores the IFC file as a new version. Close the project in the app first: a project that is already
  open continues to show the model that it opened. Without a file, `save` stores the project's working
  model.
- `status` shows what saving the file would change, and saves nothing.
- `log` lists the versions of the current option, newest first.

`--project` names the project. Every command accepts it, so you can run these from any folder.

## Compare versions

*Versions › History and compare* opens the *History* panel.

- *Compare with current* compares the selected version with the open model.
- *Compare the two selected* compares two versions.

The 3D view shows added elements in green and modified elements in orange, and the panel lists every
change. *Before/after…* shows one element in both versions, field by field. *End compare* removes the
colours.

*Versions › Object history…* lists the versions that changed the selected element.

```bash
pixi run kimbim --project my-house versions diff --from HEAD~1 --to HEAD
pixi run kimbim --project my-house versions diff --from HEAD~1 --detail
pixi run kimbim --project my-house versions export --out v1.ifc --version HEAD~1
```

`--detail` shows the changed attributes and properties of each element. `HEAD` is the latest version, and
`WORKING` is the open model with its unsaved changes. `export` writes a version back to IFC.

## Design options

Use a design option to try an idea without changing the main design.

| To | In the app |
|---|---|
| Create one | *Versions › New option…*. You continue in the new option |
| Change to another | Choose it in the *Versions* menu |
| Combine another option into this one | *Versions › Combine options…* |
| Delete one | *Versions › Delete option…* |

```bash
pixi run kimbim --project my-house versions branch option-b
pixi run kimbim --project my-house versions switch option-b
pixi run kimbim --project my-house versions options
```

On the command line, `branch` creates the option and leaves you on the current one.

## Combine options

NicBim compares the elements, not lines of text. Two people can change different elements, or different
properties of one element, without a conflict.

If both options changed the same value, NicBim lists each conflict with the common version, this option
and the other option. Choose what to keep. The result opens as unsaved work: review it, then save a
version.

On the command line, a merge with conflicts stops. Print them with `--json`, then choose:

```bash
pixi run kimbim --project my-house versions merge option-b
pixi run kimbim --project my-house versions merge option-b --resolve CONFLICT=ours
```

## Milestones and revisions

*Versions › Milestone…* names the latest version, for example *Permit* or *Tender*. A milestone is an
annotated tag, so `git tag` also shows it.

```bash
pixi run kimbim --project my-house versions tag concept-v1 -m "Concept design"
pixi run kimbim --project my-house versions tag
```

*Versions › New revision…* records a drawing revision with a code, date and description. See
[Sheets and publishing](sheets.md#revisions).
