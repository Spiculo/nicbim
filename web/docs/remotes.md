---
description: "Share a NicBim project through NicGit or any Git host: clone, push, pull, pull requests and releases."
section: Versions
order: 510
---

# Remotes and NicGit

You share a project through a Git remote. Any Git host works: NicGit, GitHub, GitLab or a bare repository
on your own machine. Each person works on their own copy and sends versions to the others.

## In the app

*Versions › Git…* has four tabs.

| Tab | Use |
|---|---|
| Remote | Add, change, remove and test remotes, and save an access token |
| Sync | Fetch, pull, push, push milestones, and force push |
| Options | Create, switch and delete options, on this computer and on the remote |
| Clone | Copy a remote project into a new folder |

*Versions › Push to remote…* and *Pull from remote…* are shortcuts. *File › Clone project from remote…*
opens the *Clone* tab.

Access tokens are stored in the credential store of the operating system, one per server. They are never
written to the project.

## Pull when both sides changed

By default, a pull stops when your option and the remote both have new versions. You can then choose:

- **Merge with NicBim** combines the elements, as in
  [Combine options](projects-and-versions.md#combine-options).
- **Use the remote** takes the remote option.
- **Use this option** replaces the remote option with yours. Others can lose work, so agree with them
  first.

*Preferences › Git and sync* sets the default behaviour. It can also fetch when a project opens or every
few minutes, and push after each saved version.

## Work together at the same time

A live session shows the changes of each person to the others while they work. All of you need the same project, the
same design option and the same last version. One computer runs the relay program, `kimbim-live`, which is in the source
code of NicBim.

1. Choose *View › Live session › Start live session…*. Type the address and the token of the relay.
2. Choose the mode. *Automatic* sends each change at once. *Manual* keeps your changes until you choose *Push my
   changes*, and locks the objects that you edited for the others.
3. Send the session id and the join token to the other person, who chooses *Join live session…*.
4. Choose *Live checkpoint…* to save the work of the session as a version in a branch.

The selection of each person has a colour. Objects that another person locked are amber, and you cannot edit them. If
the connection stops, your model stays as it is.

Use an `https` address when the relay is not on your own network.

## On the command line

```bash
pixi run kimbim --project my-house versions remotes --add origin=git@example.com:studio/my-house.git
pixi run kimbim --project my-house versions push
pixi run kimbim --project my-house versions pull
pixi run kimbim --project my-house versions pull --merge
```

Without `--merge`, `pull` stops if both sides changed.

## NicGit

NicGit is a Git host for building projects. Create an access token in NicGit under *Settings › Access*,
then:

```bash
pixi run kimbim nicgit login --url https://nicgit.example.com
pixi run kimbim --project my-house nicgit create studio/my-house
```

`create` makes the project on the server, adds the remote and pushes.

| Command | Use |
|---|---|
| `nicgit push` | Push every option and milestone |
| `nicgit pr-create --source option-b --title "Glazed south wall"` | Open a pull request from an option |
| `nicgit pr-list`, `pr-show`, `pr-review`, `pr-combine` | Read, review and combine pull requests |
| `nicgit checks` | Run the project's checks on a version |
| `nicgit release-create concept-v1 --title "Concept design"` | Tag a version and make a release |
| `nicgit render` | Render on this computer and upload the picture |
| `nicgit policy` | Show the protected options and areas, and your role |
| `nicgit open` | Show the address of the project page |

### Protected options

A lead can protect a design option in NicGit, and choose the areas that need approval. Members cannot push to a
protected option. They work in another option and open a pull request.

| Area | What it protects |
|---|---|
| Levels and grids | Names, elevations and positions of levels, and the grid lines |
| Project info and location | Names, addresses, client, units, georeference and true north |
| Graphic standards | Pen sets, line types, fills, element styles, visibility sets, overrides, layer combinations |
| Title blocks | Title block templates |
| Types and materials | Element types and their properties, materials, composites, surfaces, layer names |
| Rules | The checks that run on *Save version*, IDS files, clash sets, stair rules |

For each area, every change needs approval, or only changes and deletions. To draw walls, doors or slabs is not a
change to an area.

An organization can have one policy for all its projects. An organization admin turns it on, on the organization's
page in NicGit. It protects the default option of each project. A project can add rules, but it cannot weaken the
policy. The policy can also stop leads from pushing to a protected option.

You cannot approve a pull request that you opened, or one with versions that you pushed. A project admin can allow
the second. The policy says who can combine without approval, with a written reason.

NicBim reads these rules when you open the project and when you fetch. If your changes need approval:

- A lock marks the levels, settings and dialogs of a protected area.
- The first change to a protected area shows *Needs approval from a lead*. A change to types or materials shows in
  *Save version*.
- *Save version* lists the protected changes. If the current option is protected, it asks for another option.

NicBim does not block the change. NicGit decides what enters the protected option. Without a connection,
NicBim uses the last rules that it read. A project that is not on NicGit has no such rules.

`kimbim policy check` lists the protected changes of the latest version. The exit code is 0 for none, 1 for some and
2 for an error.
