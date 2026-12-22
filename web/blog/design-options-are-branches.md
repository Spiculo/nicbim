---
description: A copy is easy to make and hard to combine. Why NicBim treats a design option as a real Git branch, and what that changes for review.
date: 2026-12-04
section: Versioning
lede: A copy is easy to make and hard to combine. That is the quiet problem behind most design-option workflows.
more: Read the versioning design | https://github.com/Spiculo/nicbim/blob/main/docs/03-versioning.md
---

# Design options should be branches

Most BIM tools treat a design option as a copy. You duplicate the model, rename the file, change
the façade, and send it to the client. The copy is simple to make. The problem comes later: which
copy is current, what actually changed, and how do you bring the good parts back together?

NicBim takes a different position. A design option is a branch in the project's Git history. Not a
zip file. Not a copy with a different name. A real branch with its own commits, its own review, and
a defined relationship to the option it came from.

## The model is the document. Git is the history.

Every NicBim project is a standard Git repository. A version stores the model as canonical object
records, not as a new IFC file. Unchanged records are reused by hash. A one-property edit on a
10,000-object model is stored as one changed record.

That gives you the history model software developers already understand:

- A version is a commit.
- A design option is a branch.
- A milestone is a tag.
- A remote is any Git host: NicGit, GitHub, GitLab, or a bare repository on your own machine.

You can inspect the project with ordinary Git tools. The records are readable JSON. The state hash
is the root tree hash. There is no private history format that only NicBim can open.

## Compare objects, not drawings

When two options diverge, NicBim compares the records. The result is not a visual diff of two IFC
files. It is a list of objects that were added, modified or removed, with field-level detail.

For each modified element, you see the attributes that changed. An `ObjectPlacement` is shown as
**Placement**. A `Representation` is shown as **Geometry**. Property sets are compared per property,
not per set. The 3D view can colour added elements green and modified elements orange.

That is what makes a design review useful. "The south wall moved" is a sentence. "Wall W-12 moved
1.2 m, its fire rating changed, and the window in it was replaced" is a decision.

## Combine is a merge, not a winner

Combining two options is a three-way record merge: base, ours, theirs. If one side did not change a
record, the other side wins. If both changed different attributes, both changes survive. If both
changed the same attribute to different values, you get a conflict with both values and the base
value.

> Nothing is resolved silently. A merge that hides a choice is not a merge. It is a guess.

After the merge, NicBim runs an integrity pass. Dangling references, duplicate containment and IFC
schema rules are checked before the result is accepted. The merge is deterministic: the same three
commits produce the same tree hash on any machine.

This is also why the merge is not left to Git. Git merges text. A building is a graph of objects,
relationships and shared values. Merging the text of two IFC files would produce a file that parses
but does not mean anything.

## What this changes for agents

An agent should not edit the model you are looking at without a way back. In NicBim, an agent works
in its own branch and its own worktree. The architect keeps the live model. The agent's task becomes
a design option you review, accept or reject.

That is the same model as a human colleague working on an option. The difference is speed and
scale. An agent can open many options, evaluate them, and leave a shortlist. The review is still
yours.

## What this does not mean yet

NicBim is pre-1.0. The branch, compare and merge workflow works. Live co-editing of one model does
not. Teamwork goes through Git branches and merge today. If two people edit the same option at the
same time, they still need to combine their work.

Packaged releases are also not published yet. The source build is the supported path today. That
will change, but the history model will not: the durable record stays a standard Git repository.

## Try it

If you want to see the shape of the workflow, these are the commands:

```bash
pixi run kimbim versions branch option-b
pixi run kimbim versions diff --from main --to option-b
pixi run kimbim versions merge option-b
```

The first command creates the option. The second shows what changed. The third combines it. The
same operations are in the app under the Option toolbar and the History panel.

The point is not to make architects learn Git. The point is to give a building the same thing
software has had for decades: a history you can branch, review and combine without losing the
reason behind a change.
