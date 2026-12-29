# 03 — Versioning

## Key decision: the NicBim repository *is* a Git repository

**Decided.** The owner said: "reduce all work as much as possible" and "the git style is for storing". So NicBim does not build its own object store, pack format, refs and transfer protocol. It stores its canonical records **as Git objects**:

| NicBim concept | Git object |
|----------------|-----------|
| Canonical record (object / shared value / geometry) | blob |
| Model state (all records) | tree, sharded by ID prefix |
| Version ("commit") | commit |
| Design option ("branch") | branch ref |
| Milestone ("tag") | annotated tag |

What this gives us for free:

- Content addressing, a Merkle structure, deterministic state hashes (the root tree hash), packfiles, delta compression and garbage collection.
- **Remotes and sync today**: push/pull to any Git host (Gitea, GitLab, GitHub, a bare repo on a NAS) with no NicBim server. That covers most of "future sync" with zero code. See [08](08-future.md).
- **Push-time checks**: server-side hooks on a Git host can enforce permissions and validation (owner answer 5).
- Inspectability: `git log` works, and records can be read as JSON.

What it costs:

- Git uses SHA-1 (or SHA-256) for storage. NicBim still uses BLAKE3 for its own content keys (loose and geometry records, and the initial IDs of shared nodes), so the two hash spaces are independent.
- We must use a custom **merge** (Git's text merge is never used on records) and keep Git from checking out 1M files (see below).

**Library:** `gitoxide` (`gix`, pure Rust, MIT/Apache-2.0) for object and ref access. For network operations where `gix` is still incomplete, call the `git` CLI as a fallback. Bonsai's IfcGit does exactly this.

### Repository layout

```text
my-project/
├── .git/                     # standard Git object database (no working-tree checkout of records)
├── kimbim.toml               # project manifest: format version, IFC schema, units, model resolution
├── .kimbim/                  # local only, never committed
│   ├── cache/                # model snapshot per tree hash, meshes, spatial indexes
│   ├── oplog/                # crash-recovery log of uncommitted operations
│   └── index.db              # search index (SQLite)
└── exports/                  # optional: IFC exports for people without NicBim
```

Tree structure inside each commit:

```text
kimbim.toml
objects/<aa>/<bb>/<kimbim-id>.json      # rooted entity records          (o/)
nodes/<aa>/<bb>/<node-id>.json           # shared nodes, stable ids       (n/)
loose/<aa>/<hash>.json                   # unreferenced entities + count  (l/)
geometry/<aa>/<hash>.json                # heavy geometry records
```

**Adaptive sharding** (spike S5): use one 256-way level below about 64k records and two levels above. With two fixed levels, a 10k-record model produced 9,505 tree objects, almost one per record. At 1M records, two levels give about 15 records per leaf tree, so a one-record commit rewrites only a handful of small trees.

**Storage rules** (spike S5, see [11](11-spike-results.md#s5--git-object-database-at-scale)):

- **Records are written into the object database as packs, never as loose objects.** On Windows each loose object costs about 7.6 ms, so a 10k-record import took 140 s loose versus 2.9 s as a pack. A 1M-record import as one pack takes about 6.5 minutes. MVP uses `git fast-import`; a native `gix-pack` writer with parallel compression comes later.
- **Record blobs are packed without deltas** (`repack --window=0`). Deep delta chains made random reads about 30× slower and saved under 2% of space for small records. Without deltas, 100k records read back in 1.7 s sequentially and 0.2 s on 16 threads.
- **Commit cost does not depend on model size.** A one-record commit takes about 90 ms at 1M records.
- Records are never checked out as files, so Windows/Linux filesystems never see a million JSON files. `kimbim export-tree <dir>` materializes them for debugging. Opening a project normally reads the local model cache (`.kimbim/cache`, keyed by tree hash), not every record.
- The working **decomposition** is also cached on disk under `.kimbim/cache/decompose`, keyed by the IFC file bytes and HEAD (the three newest files per project). A repeated `status`/`commit`/compare of the same file loads the records instead of running the Python decomposer again: on the 100k-object benchmark, 3.5 s warm vs 244 s cold (`pixi run bench-100k`). `.nic` packing skips this cache; bump `DECOMPOSE_CACHE_VERSION` when the record format changes.

## Project modes: versioning is optional

**Decided (owner answer 1):** versioning can be enabled or disabled per project.

| Mode | Storage | What you get |
|------|---------|--------------|
| **Plain** | A single `.ifc` file | Open → edit → save IFC. Undo/redo only. Works like any IFC editor. |
| **Versioned** | A project folder (Git repo + `kimbim.toml`) | Full history, design options, compare, combine, object history. |
| **`.nic` file** (D72) | One zip of the versioned project folder (plus `kimbim-file.json`) | The same as a project folder, as one file to email or archive. Unpacked to a local working folder while open, packed back on Ctrl+S. |

**Since D72:** every `.nic` is versioned. Ctrl+S saves the file (the working copy and the project settings) without making a version; *Save version* adds one. Opening an `.ifc` makes a `.nic` beside it with a first version "Imported from …" (a preference keeps the old Plain mode). Building that first version with the Python decomposer takes minutes on large files (the Clinic, 13 MB: about 6 min), so an IFC over the `large_ifc_mb` preference (default 5 MB) asks first, offering to edit the IFC directly instead; the conversion runs on a worker thread behind a progress window. Project settings are `settings.json` in each version's tree. A `.nic` or project folder is locked (`<file>.nic.lock`, or `.kimbim/lock`) while someone edits it; others open it read-only.

- **Pre-commit checks (M6, D103):** the project setting `precommit_checks` picks the schema, IDS, clash or model checks that run on *Save version*, each `warn` or `block`. A `block` check with any issue stops the save and lists its elements; a `warn` check lets the save through and its result is stored as `checks.json` in that version's tree (never in the model, never part of a diff).
- **Enable versioning:** creates the repository from the current model. The first commit is "Initial import".
- **Working copy (Slice 8):** the open model is the working state. *Save version* writes it to `<project>/.kimbim/working.ifc` (local, never committed) and commits it. Opening a project or switching option exports that option's latest version to the same file. Unsaved work is guarded on close, open and option switches (save a version / discard / cancel).
- **Disable versioning:** exports the current state to `.ifc` and reverts to Plain mode. History stays in the folder unless the user deletes it.

## Working state, operations and commits

```text
user command ──► transaction ──► IFC model updated ──► change set
                      │                                     │
                      ▼                                     ▼
               undo stack + oplog                 dirty object set
                                                          │
                                         "Save version" ──┘
                                                          ▼
                                 records for dirty objects → blobs → trees → commit
```

- Every edit goes through a **command/transaction** that produces a change set (spec §14 operation vocabulary: create/delete object, set attribute/property/placement/geometry, add/remove relationship, change type).
- The **oplog** is a local, append-only journal of uncommitted transactions. It is used for crash recovery and undo. It is not history (spec §15 coalescing): dragging a wall 300 times produces one dirty object and one record change at commit time.
- A **commit** serializes only dirty objects. Unchanged records are reused by hash, which is structural sharing.
- **Snapshots** (spec §34) come with this design for free. Each commit tree is a complete state, so no replay is ever needed.

## Diff ("Compare")

A diff compares two root trees. Unchanged subtrees are skipped by hash, so the cost depends on the size of the change, not the size of the model.

**Property-level detail (R3, D105).** `Project.diff_details` (the CLI's `kimbim versions diff --from REV [--to REV]`, and the agent tool `versions.diff` with `detail: true`) adds, for each modified element, the attributes that changed (an `ObjectPlacement` is shown as **Placement**, a `Representation` as **Geometry**) and every property set's properties with their old and new values; added and removed elements are listed too. It groups the change by IFC class and by level (the tree) and returns JSON or prints it as text. A changed property set is attributed to the elements that use it. The tree walk follows Git tree ids and stops at identical subtrees; a property or name edit reads only the changed records, while a change to a shared node or an anchor value falls back to the full content pass. The app keeps the decomposed working model across `version_changes`, Compare with WORKING and Save version, so a large model is decomposed once per state instead of once per operation.

Diff categories (spec §16), all derived from record changes:

| Category | Derived from |
|----------|--------------|
| Semantic | Rooted records added / removed / IFC class changed |
| Property | `IfcPropertySet` / `IfcElementQuantity` records changed, at the property level |
| Relationship | `IfcRel*` records added / removed / changed |
| Spatial / placement | `ObjectPlacement` value changed |
| Geometry | `Representation` reference changed (hash differs). The visual overlay is computed from meshes on demand |
| Requirement | Future (IDS); see [08](08-future.md) |

In the UI, Compare colors the viewport (added / modified / removed) and shows a per-object before/after panel (spec §8.5).

**Changes are judged on content (2026-10-26).** A record stores a shared value inline, anchored or as its own node depending on how many places use it, so editing one element can re-encode others that did not change (widening the Level 1 windows turned their shared placement into a node, and the untouched Level 2 windows were listed as modified; on the Clinic a new IFC2X3 owner history re-encoded all 41,068 rooted records). Compare now works on content digests (`kimbim.content`): node and anchor references are expanded, SET members are re-sorted by digest, and the owner history is left out as bookkeeping. A re-encoded record is not *modified*; a record whose shared value was edited in place is. Combine uses the same digests, so a re-encoding never conflicts with a real change, and a value edited in place on one side wins over the other side's mere re-encoding. The stored records and the golden hashes are unchanged. This is what lets an agent's proposal show exactly the elements it changed ([17](17-agent-tools.md)).

## Merge ("Combine options")

**Decided (owner answer 2):** in Git-style collaboration, conflicts are resolved **at merge time** by the user. Real-time auto-merge is a separate, future mode (see [08](08-future.md#collaboration-modes)).

The merge is a three-way merge on records (base, ours, theirs):

1. **Per record:**
   - Unchanged on one side: take the other side.
   - Identical change on both sides: take it.
   - Created on both sides with the same ID: this cannot happen unless the IDs collided, so it is reported as an error.
   - **Deleted on one side, modified on the other: conflict.**
2. **Inside a record changed on both sides, per attribute:**
   - Different attributes changed: combine them automatically.
   - The same attribute changed to different values: **conflict**.
   - Property sets merge **per property**, not per set.
   - Placement merges as one value. Both sides moving the same object is a conflict.
3. **Integrity pass after the merge:**
   - Dangling references (to a deleted object) cause a **semantic conflict**.
   - Duplicate containment (an element contained in two storeys) causes a **semantic conflict**.
   - IFC schema rules (WHERE rules) are checked through IfcOpenShell validation.
4. **Coordination warnings (non-blocking):** a quick clash check on the changed objects only (spec §17: "a successful data merge does not imply successful coordination").

Conflicts are presented in the UI with both values and the base value, and the user picks ours, theirs or a manual edit. Nothing is resolved silently.

**Changed from spec §17:** the spec said "MOVE +100 and MOVE +200 may compose". With state-based records, placements are absolute, so both sides moving the same wall is a conflict. This is deliberate. Silently combining moves is rarely what an architect wants.

Merging is pure data comparison, so it is deterministic: any machine merging the same three commits gets the same tree hash.

**Prior art:** `ifcmerge` (Bruno Postle, GPL-3, Rust) implements three-way IFC merge on step IDs. Its conflict rules and test cases should be studied and, where they apply, ported.

## Import reconciliation

**Decided (owner answer 1):** re-importing an IFC exported from another tool (Revit, ArchiCAD…) into a versioned project tries to reconcile identities. Objects that cannot be matched lose their history link.

Matching cascade, from strongest to weakest:

1. **GlobalId** equals the GlobalId of an existing object.
2. **Authoring-tool ID**, for example `IfcElement.Tag` (Revit element ID) or an application-specific property, together with the same IFC class.
3. **Heuristic:** same class and type, same storey, similar name, nearby placement or centroid. The match gets a confidence score.

Since D104 the engine does this in `kimbim.reconcile` and on the command line:

```bash
kimbim versions import revised.ifc -m "Re-import the consultant's model" [--accept-heuristic] [--dry-run] [--report report.json]
```

The report counts the matches by **GlobalId**, by **Tag** and by **heuristic** (score in the JSON report) and lists the unmatched (new) and missing (deleted) products. Matched imported objects are given the existing GlobalIds before the normal commit, so their records, Compare and history stay; heuristic matches are only applied with `--accept-heuristic` (the CLI shows them for review first). If a target GlobalId still belongs to an unmatched imported object, that match is skipped and reported.

The result is a **reconciliation report** that the user reviews before committing:

```text
Matched by GlobalId     12,840
Matched by Tag             312   (GlobalId changed → updated)
Heuristic (review)          41
Unmatched → new            105
Missing → deleted           88
```

Heuristic matches require confirmation. The import then becomes an ordinary commit, and its diff is a normal Compare.

This import **replaces** the model with the returned file. Drawings, sheets and other NicBim data that the other program
did not keep are lost in the new version. To keep them, merge the file in the app.

### A returned IFC file in the app

*File › Merge a returned IFC...* (D414, `kimbim.exchange`) merges the changes of the file into the open model:

1. Export the whole model with *File › Export IFC...* and give the file to the other person. The app remembers this file.
2. Later, choose the file that came back. The app compares it with the sent file and with the open model.
3. Tick the changes to accept and choose *Apply*. They are one undo step.

**How elements are recognised.** First by GlobalId. Then by the same shape in the same place, by `Tag`, by a near element
with the same name or size, and by a name and size that only one element has. A file with another origin, rotation, unit
or IFC version is converted first.

**Changes:** moved, other shape, other level, properties, renamed, new properties, new elements, missing in the file.

| Not ticked at the start | Reason |
|---|---|
| *Changed here too* | Both sides changed it since the file was sent. Applying it replaces your change |
| Missing in the file, without the sent file or when a third of the elements is missing | The file can be a part of the model |
| New properties | Other programs write many of their own |
| Renamed, without the sent file | The program can have its own names. Names such as `Basic Wall:Generic 200:345678` are ignored |

**Not a change:** corners of joined walls that the other program cuts in another way, and differences under 2 mm.

**Straight walls of NicBim** are redrawn with the new ends and height. They keep their layers, joins, doors and windows.
Other elements take the shape from the file, so they can lose their parameters. Elements made of parts, such as stairs
and curtain walls, are listed but cannot be applied: change them by hand.

If the other program can keep the original GlobalIds, ask for that. If the file comes back with other ids, elements are
found by their shape and place.

## Object history ("blame")

For any object or property, walk the commits that changed its record. Each step is cheap because the path is known (`objects/<aa>/<bb>/<id>.json`). The index (`.kimbim/index.db`) caches object → commits for speed.

## CLI

The engine is fully usable without the GUI. Since D102 the versioning commands are under `versions`, next to the
agent tools ([17](17-agent-tools.md)); every command takes `--project P` (a folder, `.nic` or `.ifc`):

```bash
kimbim project init [DIR]                       # make a folder a project
kimbim versions save [FILE.ifc] -m "message"    # a version of that IFC file, or of the working model
kimbim versions status FILE.ifc                 # what saving that file would change
kimbim versions log                             # the current option's versions
kimbim versions diff --from REV [--to REV]      # Compare (--to defaults to WORKING)
kimbim versions export --out model.ifc [--version REV]
kimbim versions export-dxf OUT [--rev REV]      # drawings and sheets as DXF
kimbim versions options                         # design options
kimbim versions branch [NAME] / switch NAME     # list or create an option, switch to one
kimbim versions tag [NAME] [-m NOTE]            # milestones
kimbim versions merge OPTION [--resolve ID=CHOICE]
kimbim versions import FILE.ifc -m MESSAGE [--accept-heuristic] [--dry-run]
kimbim versions element-history --element GLOBALID   # object history ("blame")
kimbim versions show KEY [--rev REV]            # canonical JSON
kimbim versions remotes [--add NAME=URL] [--remove NAME]
kimbim versions push [REMOTE] [--branch NAME]   # the current option by default
kimbim versions pull [REMOTE] [--branch NAME]   # fetch + fast-forward; a diverged branch is refused
```

`push` and `pull` are thin wrappers over git with `GIT_TERMINAL_PROMPT=0`. **Versions › Git…** manages remotes, fetches, shows ahead/behind, pushes (with milestones), pulls, force-pushes with `--force-with-lease`, pushes tags and deletes a remote option. **File › Clone project from remote…** clones with `--no-checkout` and opens the folder.

HTTPS remotes authenticate with a **NicGit personal access token kept in the operating system credential store**. The token reaches git through a credential helper that reads environment variables, so it never appears on a command line or in `.git/config`; SSH remotes use the user's SSH agent. Tokens are stored per server host. A missing token is reported; `GIT_TERMINAL_PROMPT=0` means git never waits for a terminal the desktop app cannot show.

`pull` fast-forwards when it can. A diverged option is handled by the preference *When an option and the remote diverged*: **refuse** (default, with the reason), **merge** (NicBim's record merge, never Git's text merge), **force_remote** (reset the local option to the remote) or **force_local** (push the local option with `--force-with-lease`). The dialog offers the same four choices when the user pulls interactively.

Not yet: `export-tree`, partial clone and a linked `.nic` that keeps only a URL and an option.
The old top-level commands (`kimbim commit`, `kimbim log`...) are gone.
