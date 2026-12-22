---
description: Create a NicBim project, save versions, compare them, and branch a design option.
order: 20
---

# Projects and versions

A NicBim project is a standard Git repository. A version is a commit, a design option is a branch,
and a milestone is a tag. The records are readable JSON, so ordinary Git tools work on the
repository.

## Create a project

```bash
pixi run kimbim project new my-house
```

`project new` creates the folder with one level, plans and elevations, and saves the first version.
Without a path it uses the current folder. To turn an existing folder into a project instead:

```bash
pixi run kimbim project init my-house
```

## Save a version

```bash
pixi run kimbim --project my-house versions save model.ifc -m "Import from Revit"
pixi run kimbim --project my-house versions status edited.ifc
pixi run kimbim --project my-house versions log
```

- `save` stores the IFC file as a new version. Without a file it saves the project's working model,
  which requires the project to be closed in the app and in the background worker.
- `status` shows what saving the file would change, without saving anything.
- `log` lists the versions of the current option, newest first.

`--project` names the project folder. Every command accepts it, so you can run these from any
directory.

## Compare versions

```bash
pixi run kimbim --project my-house versions diff --from HEAD~1 --to HEAD
pixi run kimbim --project my-house versions diff --from HEAD~1 --detail
pixi run kimbim --project my-house versions export --out v1.ifc --version HEAD~1
```

`diff` lists the elements added, modified and removed between two versions. With `--detail`, each
modified element shows its changed attributes and properties. `WORKING` is the open model with its
unsaved changes.

`export` writes a version back to IFC. `HEAD` is the latest saved version.

## Design options

```bash
pixi run kimbim --project my-house versions branch option-b
pixi run kimbim --project my-house versions switch option-b
pixi run kimbim --project my-house versions options
```

`branch` creates a design option from `HEAD` and leaves you on the current one. `switch` moves the
working model to another option. `options` lists the options and the current one.

To combine two options:

```bash
pixi run kimbim --project my-house versions merge option-b
```

The merge compares records, not text. If both options changed the same attribute to different
values, the merge stops with a conflict. Print the conflicts with `--json`, then choose a value:

```bash
pixi run kimbim --project my-house versions merge option-b --resolve CONFLICT=ours
```

## Milestones

```bash
pixi run kimbim --project my-house versions tag concept-v1 -m "Concept design"
pixi run kimbim --project my-house versions tag
```

A milestone is an annotated tag, so it is also visible to `git tag`.

## Remotes

```bash
pixi run kimbim nicgit login --url https://nicgit.example
pixi run kimbim --project my-house nicgit create studio/my-house
pixi run kimbim --project my-house versions remotes --add origin=git@example:studio/my-house.git
pixi run kimbim --project my-house versions push
```

Any Git host works: NicGit, GitHub, GitLab or a bare repository on your own machine. `versions pull`
fetches and merges. Add `--merge` to combine a diverged remote through NicBim's record merge instead
of refusing.
