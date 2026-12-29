<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Archicad connection: NicBim inside an Archicad studio

Status: draft, for the owner's review. Nothing is built. Facts about Tapir come from its documentation (version 3.2.0,
2026-12-28). Nothing was tested with a real Archicad yet: the points marked **[test]** are checked in phase 0.

## Intent

A studio with 10 Archicad licenses and a BIMcloud wants to try NicBim. Its people must be able to use NicBim on the
project they already have, with their accounts and their reservations. The colleagues who stay in Archicad must not have to
change how they work, and nobody may lose work.

## How it connects

```text
NicBim ──JSON, same computer──► Tapir add-on ──► Archicad ──Teamwork──► BIMcloud ◄── the other 9 people
```

- **Tapir** is a free add-on for Archicad (MIT license, by ENZYME-APD and its community). It adds commands that other
  programs can call. It has builds for Archicad 25 to 30, on Windows and macOS.
- NicBim works through the Archicad that the person has open. That Archicad has the account, the license, the rights and
  the connection to BIMcloud.
- NicBim does not connect to Teamwork by itself. Graphisoft says that project data goes through private interfaces for
  Archicad only, and its license does not allow reverse engineering.

## Goals

1. Open the current Archicad project in NicBim and see who has reserved what.
2. Edit in NicBim with the same reservation rules as in Archicad.
3. Return the changes as native Archicad elements that keep their identity, properties and classifications.
4. *Send* and *Receive* from NicBim.
5. Every write is one undo step in Archicad, and can be seen before it is made.

## Non-goals

- A NicBim user without an open Archicad in the Teamwork project. That person can work on an exported IFC file, and an
  Archicad user merges the result.
- One Archicad license shared by several people.
- Layouts, views and sheets of Archicad. NicBim makes its own drawings.
- PLN files without Archicad.

## Behaviour

### Connect

*File › Connect to Archicad…* lists the Archicad projects open on this computer (ports 19723 and up), with project, user and
server. If Tapir is missing or too old, the dialog says so and links to its installer. NicBim asks for no password.

The first connection makes a NicBim project from an IFC export of the Archicad project. NicBim keeps that export as the
**base**: the last state that both programs had in common.

### See reservations

| State in Archicad | In NicBim |
|---|---|
| Free | Normal |
| Reserved by me | Marked as mine |
| Reserved by another person | Amber, with the name. It cannot be edited |
| Offline | Read-only. Changes that were already made stay |

### Edit

1. The first change to a free element reserves it in Archicad.
2. If someone else has it, NicBim undoes the change and names the person.
3. New elements stay in NicBim until they are applied.

### Apply to Archicad

1. NicBim reads the elements again and compares three states: base, NicBim and Archicad now.
2. A list shows what will change. Conflicts are shown value by value, and the user chooses.
3. The changes are written as one batch: all of them, or none. It is one undo step in Archicad.
4. NicBim reads the result back. What Archicad stored becomes the new base.

*Send* and *Receive* are separate commands. **NicBim never sends to BIMcloud by itself.**

### Changes made in Archicad

Tapir can report new, changed and deleted elements. NicBim updates them if they have no pending change in NicBim. If they
do, they are a conflict in the next *Apply*. A message can be lost, so *Refresh* compares the whole project.

## What can be edited

| Element | First version | Limit in Tapir or Archicad |
|---|---|---|
| Room | Name, number, category; the outline of manual zones | The outline of an automatic zone follows its walls |
| Wall | Position, height, thickness, straight and curved | Walls with a free outline are read-only |
| Slab, roof | Outline, level, thickness | Edge angles and custom surfaces **[test]** |
| Column, beam | Position, size, height | |
| Door, window | Size and position in its wall; new ones | Moving to another wall makes a new element |
| Properties, classifications | Yes | |
| GDL objects, profiles, curtain walls, stairs, railings, morphs | Read-only | Later, one kind at a time |

An element is read-only when NicBim cannot write it back exactly. The reason is shown.

## Safety

- The first version works only on projects that the user has marked as a test. This switch goes away after phase 3 passes.
- Before the first write of a session, NicBim saves an archive (.pla) of the project **[test: time and size]**.
- A batch is tried first without keeping the result (Tapir's `dryRun`).
- After each write, a read-back that differs from what was asked is reported as an error.
- The connection is only to `127.0.0.1`. No project data goes to another service.
- No password, token or license data is read or stored.

## Commands of Tapir that we need

| For | Commands |
|---|---|
| Find projects and people | `GetTeamworkProjectInfo`, `GetTeamworkStatus`, `GetTeamworkAccessRights` |
| Read | `IFCFileOperation` (save), `GetElementsByIFCIds`, `GetIFCIdsOfElements`, `GetDetailsOfElements` |
| Reserve | `GetReservationStatusOfElements`, `ReserveElements`, `ReleaseElements` |
| Write | `ExecuteCommands` with the `Create…`, `Modify…` and `Delete…` commands |
| Follow changes | `SetElementNotificationClient` |
| Synchronise | `TeamworkReceive`, `TeamworkSend` |

The minimum is Tapir 2.2.0, because of `ExecuteCommands`. The proposed minimum Archicad is 27: Tapir documents tests of the
batch rollback in 27 and 29.

## What we reuse

- `exchange.py` (D414): comparison of three states and matching of elements.
- The lock check in `app_bridge.py` and the colours of live sessions (D417, D428, D429).
- New: `python/kimbim/archicad/` with the client, the reservations, and one mapper for each kind of element; and a simulated
  Archicad for the automatic tests, made from answers recorded in phase 0.

## Phases

Each phase can be used by itself, and ends with its test on the Windows computer.

| Phase | What | It passes when |
|---|---|---|
| 0. Facts | A read-only script (`tools/archicad_probe.py`) reports versions, times and answers. Separate write tests run on a copy | All **[test]** points and the list below have an answer |
| 1. See | Connect, open, reservations, *Refresh*. Writes nothing | A real project opens. Reservations match Archicad for 50 elements |
| 2. Data | Reserve, release, room names, properties, *Apply*, *Send*, *Receive* | Two people change the same project, and no value is lost |
| 3. Geometry | Walls, slabs, roofs, columns, beams, doors, windows, rooms | 100 mixed changes arrive exact, and one undo in Archicad takes a batch back |
| 4. Live | Changes from Archicad appear without *Refresh* | A change is visible in NicBim while both programs stay usable |
| 5. Files | PDF and IFC to a BIMcloud folder, through Graphisoft's public file interface | A sheet set arrives in the chosen folder |

## Phase 0: what to find out

1. Does the IFC export run without a dialog in a Teamwork project, and how long does it take on a real project?
2. Are the IFC GlobalIds the same in two exports, on two computers, and after *Receive*?
3. Does reserving an element also bring its newest state from the server?
4. How long do reserving 1, 100 and 1000 elements and reading their status take?
5. What does Archicad answer while it has a dialog open?
6. Does a batch with a locked element fail as a whole?
7. Do properties, classifications and labels stay after each `Modify…` command?
8. How does Archicad show the changes to a colleague after *Send*?

## The test computer

- Windows, with Archicad and Tapir.
- A **copy** of a real project, shared as a Teamwork project with a test name. Never a live project.
- A second Teamwork user, for locks and conflicts.
- NicBim from its source code. The steps are in [36](../../36-windows-and-archicad.md). The same computer can run the Windows tests of NicBim, so no GitHub
  Actions are needed for them.

## Risks

| Risk | What we do |
|---|---|
| Tapir changes or stops | Require a tested version. It is MIT, so a copy can be maintained |
| Graphisoft limits the interface | Use only documented commands. Files stay usable as IFC |
| A large project exports slowly | Measure in phase 0. If needed, open by story |
| NicBim simplifies an element | Such elements are read-only |
| The trial fails for another reason, such as installation | Windows package and tests before a studio gets it |

## Decisions for the owner

| # | Question | Proposal |
|---|---|---|
| 1 | Is Tapir a required add-on? | Yes. Our own add-on needs Graphisoft's developer agreement |
| 2 | Which Archicad versions? | 27 and newer, and first the one on the test computer |
| 3 | When is an element reserved? | At the first change. Alternative: only by hand |
| 4 | When do changes go to Archicad? | With *Apply*, after a preview. Not at each edit |
| 5 | What does the first trial need? | Phases 1 and 2. Geometry comes after the studio trusts it |
| 6 | Who releases the elements? | The user, with *Send and release*, as in Archicad |
