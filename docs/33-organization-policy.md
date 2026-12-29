# 33 — Organization policy and protected areas

Status: **Built** (D399, 2026-12-23 and 2026-12-24, owner): steps 1 to 3 of section 7. The NicGit part is on its branch
`feat/protected-areas` and is not released.

An organization can protect parts of its projects, such as levels or pen sets. NicGit stores the rules and
enforces them. The app reads the rules and warns the user early. A project without a policy has no limits, so a
person who works without an organization uses the whole app.

## 1. Decisions

| # | Question | Answer |
|---|---|---|
| 1 | Can a member edit protected items? | Yes, in a design option that is not protected. The app warns and does not block |
| 2 | Do the rules apply to leads? | Yes. Each organization has a switch, on by default |
| 3 | Who approves? | Leads and admins. Approval by team can come later |
| 4 | Is security a goal? | Only for what enters a protected option on the server. This amends D21 |
| 5 | Who sets the approval rules? | The organization: number of approvals, roles that can approve, protected options, and the override |
| 6 | Can a lead approve a proposal that contains their own versions? | A setting of each project. The default is no |
| 7 | Do existing servers need a migration? | No. Nothing is deployed, so the new policy replaces the present rules |
| 8 | Who can change the default option of a project under a policy? | Organization admins and project admins |

## 2. What is protected, and from what

**The guarantee:** a change to a protected area enters a protected option only after an allowed person approves it.

| Case | Covered | How |
|---|---|---|
| A member changes a level by mistake | Yes | Warning in the app, then approval |
| A script, an agent or a modified app changes it | Yes | The server compares versions. It does not trust the client |
| A member pushes directly to `main` | Yes | The push hook refuses it (built) |
| A lead pushes directly to `main` | Yes, with the switch on | The push hook refuses it (built) |
| A person edits their own copy, or removes the remote | No | They have all the files. Their copy is not the official one |
| A member reads a part of the project | No | A member has the full history. Use separate projects for private data |
| A stolen token | No | NicGit's token expiry and scopes are separate work |

Live sessions are not covered. They stay behind gate G2 ([25](25-revit-gap-closure-programme.md)).

## 3. Protected areas

An admin chooses areas, not settings keys or IFC classes. The engine defines the areas in one module,
`python/kimbim/policyareas.py`. The app, the command line and the NicGit worker use the same module.

Each area has a mode:

- **changes**: modify and delete need approval. Additions do not.
- **all**: additions also need approval.

| Area (`id`) | Model data | Project settings | Default mode |
|---|---|---|---|
| Levels and grids (`levels`) | `IfcBuildingStorey`: name, elevation, placement. `IfcGrid`: axis tags and lines | — | all |
| Project info and location (`project`) | Project, site and building: names, address, placement. Client. Map conversion, coordinate system, true north | `sea_level`, `length_unit`, `area_unit` | all |
| Graphic standards (`graphics`) | — | `pen_sets`, `line_types`, `fill_patterns`, `element_styles`, `visibility_sets`, `override_sets`, `layer_combinations`, `purposes`, `renovation_filters`, `renovation_styles`, `tag_styles` | changes |
| Title blocks (`sheets`) | — | `title_block_templates` | all |
| Types and materials (`types`) | Element types and their properties, materials, composites, surfaces, layer names | `wall_profiles`, `mep_families` | changes |
| Rules (`rules`) | — | `precommit_checks`, `ids_files`, `clash_sets`, `check_tolerance`, `check_clearance`, `check_ignore_joined`, `check_partial_duplicates`, `stair_rules`, `agent_changes`, `agent_scripts` | all |

- **Types and materials** uses *changes* because the placement of a library object can create a type.
- **Sheets** are not protected. To add and fill sheets is daily work.
- View state is not protected: `current_pen`, `purpose`, `hidden_layers`, `locked_layers`.
- The **Rules** area closes a present gap: today, a person who edits the project can remove its blocking checks.

### How the check compares

The check compares meaning, not files. A comparison of whole records gives false results:

| Daily action | What it also changes | What the check must do |
|---|---|---|
| Add a wall | The level's list of elements (`IfcRelContainedInSpatialStructure`) | Ignore relations |
| Assign a type, a material or a layer | The list of users of that type, material or layer | Ignore the users |
| Move the building | The world position of each level | Compare the level's position relative to its building. Report `project`, not `levels` |
| Raise a level that has no `Elevation` | Only its placement | Compare the calculated position, not only the attribute |
| Hide a level in the level list | A display property | Ignore it |
| Customize a built-in pen set | Adds an entry to a settings table | Report a change, not an addition |

Settings tables are compared entry by entry. Map conversion, materials and grid axes are not rooted IFC entities,
so the check compares their values, not their record keys.

- Lengths are compared in metres, within 0.001 mm. A change of the file's unit does not move the levels.
- The two versions can come from any program. Each changed record is written again in the engine's form before the
  comparison. A record with an unknown class, or a reference to itself, is an error. An error blocks *Combine*.

The comparison is **common version → proposed version**. The result is:

```json
{"areas": [{"id": "levels", "added": 0, "modified": 1, "removed": 0, "items": [
  {"kind": "modified", "name": "Level 2", "guid": "...", "field": "elevation", "old": "3.00", "new": "3.20"}]}]}
```

The counts are complete. The list holds up to 200 items for each area, changes and deletions first.

## 4. Where the policy lives

NicGit's database stores the policy. The project files do not.

- A person who edits the project can edit its files.
- One organization needs one policy for many projects.

The cost: a project on GitHub or GitLab has no policy. `kimbim policy check` (section 5) can run in CI on those
hosts later.

**Settings.**

| Setting | Set by | Default |
|---|---|---|
| Protected areas, and the mode of each | Organization. A project can add more | All areas, with the modes of section 3 |
| Protected options | Organization. A project can add more | The project's default option |
| Number of approvals | Organization. A project can ask for more | 1 |
| Role that can approve: lead or admin | Organization | Lead (an admin also counts) |
| Leads cannot push to a protected option | Organization | Yes |
| A new version cancels earlier approvals | Organization | Yes |
| Override without approval: nobody, organization admins, or leads | Organization | Organization admins, with a written reason |
| A person who pushed versions to the proposal can approve it | Project | No |

The policy is off until an organization admin turns it on. The defaults are the values that it starts with.

A project cannot weaken a setting of the organization. The policy also holds for an option that only the project
protects. The last row belongs to the project alone, and it holds in every project, with or without an organization.

**Who edits it.** Organization admins edit the organization's settings. Project admins edit the project's.

**A new default option.** Organization admins and project admins can change it. The new default option is protected
at once. The old one keeps its protection until an organization admin removes it. Otherwise a project admin could
avoid the policy.

**The first version.** Nobody can review the first version of a new project. A lead can therefore push it to the
protected option. After that, a lead can create another protected option only from a version that is already in one.

## 5. In NicBim

### Get the policy

- Read it when a project opens and after a fetch. The request runs on its own thread. Opening a project never waits
  for the network.
- Ask only a server that has a stored token. The token does not follow a redirect to another server.
- Keep the answer in the app data folder (`policies/`), by project address, without the token. It is not in the
  project: a `.nic` opens in a temporary folder, and people send it by email.

| Situation | Result in the app |
|---|---|
| No remote, or the server is not NicGit | No policy. No limits, no messages |
| NicGit project without a policy | The same |
| Offline, with a stored policy | Use the stored policy |
| Offline, without a stored policy | No warnings. The server still checks |
| No answer, or access was removed (401, 403, 404) | Keep the stored policy. No message |
| An area that this version of the app does not know | Ignore it. The server still checks |

### Warn

- The first change to an area shows one status message: **"Needs approval from a lead: Graphic standards"**.
- *Save version* lists the protected areas that changed. It does not block.
- Both compare the open model with the common version. They therefore also find changes from scripts, plugins,
  agents and imports.
- After an edit, the app compares the settings, the levels and grids, and the project data. This takes
  milliseconds. **Types and materials** needs the records of the whole model, so it is compared in *Save version*.
- The common version of a large project takes seconds to read. A separate thread reads it. An edit does not wait.
- The app warns members. It also warns leads and admins when the policy applies to them, because another person must
  approve their changes. A viewer or reviewer cannot push, so the app does not warn them.
- All text is in English and Spanish.
- A lock shows what is protected: on each level in the level list, beside the fields in *Project settings*, and in
  the dialogs for levels, georeferencing, project info, graphics, materials and types. The dialogs work as usual.

### Work on a protected option

A person who cannot push to `main` can still save versions on it locally. The push then fails, and the work is in
the wrong place. *Save version* therefore asks for a design option when the current one is protected for that person.
It suggests a free name, such as "main 2". The new option starts from the current version and receives the save. The
person can type the current name to save there anyway.

### Commands and agents

| Command | Result |
|---|---|
| `kimbim nicgit policy [--json]` (built) | The protected options and areas, the user's role, and when they were read |
| `kimbim policy check [--from REV] [--to REV] [--option NAME] [--json]` (built) | The protected changes from the common version. Exit code 0 for none, 1 for some, 2 for an error. A project without a policy uses all areas with their default modes |

*Save version* returns `needs_approval` (the areas) and `push_refused`, so an agent sees them too. The two settings
that agents cannot change (`agent_changes`, `agent_scripts`) stay refused.

## 6. In NicGit

This work belongs to the NicGit repository. Each item below is needed for the guarantee in section 2. All are built
(NicGit N71, N72 and N73).

1. **Policy storage and API.** One policy per organization, and
   `GET /api/projects/{owner}/{slug}/policy` for the combined result. It returns the caller's role, the default option,
   the protected options with their areas and approvals, the role that approves, and whether the rules apply to
   leads. The app reads this address only.
2. **Policy check job.** The engine worker runs the section 3 comparison for each proposal, and again when its source
   or target moves.
3. **The check is not an Action.** NicGit skips required checks when the Actions budget is spent. *Combine* then waits
   for a check that does not run. The policy check must not use that budget.
4. **No result means no Combine.** A missing, failed or old result blocks *Combine*.
5. **Combine uses the checked versions.** *Combine* evaluated the approvals for the proposal's stored
   `source_head` and then read the option's current head again. A push between the two steps could be
   combined without review. *Combine* now uses the evaluated commit, and stops if the source option moved. An approval
   covers a protected change only if it was given on the version that holds the change.
6. **Leads.** With the switch on, the hook refuses a lead's direct push to a protected option. *Combine* jobs also run
   as a lead. The hook recognizes them by their job rule (`NICGIT_JOB_REFS`). The web app has the same limits when it
   creates or deletes an option.
7. **Self-approval.** An author cannot approve their own proposal. A person who pushed its versions cannot either,
   unless the project allows it. NicGit records who pushed each version, to any option.
8. **Override.** A person with the role that the organization chose can combine without the approval, with a written
   reason. Without it, an organization with one lead cannot approve that lead's changes. An override replaces the
   approvals only. The comparison and the required checks must still finish.
9. **Audit.** The log records policy changes, approvals of protected areas, overrides and changes of the default option.
   Organization admins read it on the organization's page, and project admins in the project's settings.

Projects of personal accounts have no organization policy. Their owner can still protect options and areas.

## 7. Order of work

| Step | Repository | Result | Done when |
|---|---|---|---|
| 1. Read and warn (**built**) | NicBim | The app reads the role and the present rules (`GET …/rules`), warns about protected settings, and offers a new option on a protected one | A member changes a protected pen set, sees the warning, and saves to a new option. A project without a remote shows no change and makes no request |
| 2. Areas (**built**) | NicBim, then NicGit | Model data in `policy.py`, `kimbim policy check`, the lock icons, the policy check job, and *Combine* on fixed commits | The section 8 tests pass. A proposal that moves a level needs a lead. A proposal that adds 100 walls does not |
| 3. Organizations (**built**) | NicGit, then NicBim | One policy for all projects, its settings, the override and the audit entries | A new project of the organization is protected without setup. A lead cannot push to `main` |
| 4. Later | Both | Approval by team, `policy check` for other Git hosts, element reservation | — |

Before the release, NicGit's `engine.rev` must name a NicBim commit that has `policyareas.py`. An older engine
does not know the job, and then nothing can enter a protected option.

## 8. Tests

NicBim: `tests/python/test_policy.py` and `test_policyareas.py`, and `protectedAreasWarnAndOfferAnOption` in
`test_main_window.cpp`. NicGit: `crates/nicgit-server/tests/proposals.rs` and `org_policy.rs`, and
`workers/engine/tests/test_handlers.py`.

- **No policy:** a project with no remote, a GitHub remote, and a NicGit project without rules. No warning, no lock, no
  difference in *Save version*.
- **No false results:** each row of the "daily action" table in section 3, in IFC4 and IFC4X3.
- **Real changes:** rename, raise, add and delete a level; move a grid axis; change the georeference; change a pen;
  change a composite; remove a blocking check.
- **Same result:** the app, the command line and the worker give the same areas for the same two versions.
- **Speed:** measured on 2026-12-24, in memory: 0.2 to 0.6 s for 80,000 to 120,000 records, and 3 ms for the quick
  comparison after an edit. Not a test yet.
- **Offline:** each row of the table in section 5.
- **Server:** a missing result blocks *Combine*; a push during *Combine* is not combined; a spent budget does not block
  the policy check; a lead's direct push is refused with the switch on, and *Combine* still works.

## 9. Files

`python/kimbim/policy.py`, `python/kimbim/policyareas.py`, `python/kimbim/nicgit.py`, `python/kimbim/versioning.py`, `app/src/MainWindow.cpp`, and the
user pages `web/docs/remotes.md`, `projects-and-versions.md` and `platforms-and-limits.md`.
