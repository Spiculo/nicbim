# NicBim Documentation

NicBim is an open-source, native desktop BIM application for architects. It is IFC-native and local-first, and it has Git-style version control built in.

These documents guide development. They come from the original spec (`../doc.md`, v0.1), the answers to its review questions, and the review findings.

## Reading order

| # | Document | What it answers |
|---|----------|-----------------|
| 00 | [Vision and Scope](00-vision-and-scope.md) | What NicBim is, who it is for, what is in and out of scope |
| 01 | [Architecture](01-architecture.md) | Components, languages, process model, source layout |
| 02 | [Data Model and Canonical Format](02-data-model-and-format.md) | How BIM data is represented, identified, serialized and hashed |
| 03 | [Versioning](03-versioning.md) | Repository, commits, branches, diff, merge, import reconciliation |
| 04 | [Application Features](04-app-features.md) | The local BIM app: modeling, object data, cloning, libraries, cuts |
| 05 | [Geometry, Rendering and Drawings](05-geometry-rendering-drawings.md) | Geometry pipeline, viewport, sections, 2D drawings |
| 06 | [Reuse and Licensing](06-reuse-and-licensing.md) | What existing projects we build on, and the license rules |
| 07 | [Roadmap](07-roadmap.md) | Milestones and the order of work |
| 08 | [Future: Collaboration and Beyond](08-future.md) | Sync, live collaboration, P2P, host, security, AI (deferred) |
| 09 | [Testing and Quality](09-testing-and-quality.md) | Test corpus, round-trip, determinism, benchmarks |
| 10 | [Forge Feasibility](10-forge-feasibility.md) | An architect-oriented alternative to GitHub (future) |
| 11 | [Spike Results](11-spike-results.md) | What spikes S1–S5 measured and what they changed in the design |
| 12 | [M3 Exit](12-m3-exit.md) | The two-storey sample house, the automatic validity and interop checks, and the manual check in Bonsai + a commercial viewer |
| 13 | [Architect Feedback](13-architect-feedback.md) | The owner's first hands-on notes and what changed |
| 14 | [Tool Inventory](14-tool-inventory.md) | The tools Archicad, Revit, Vectorworks and Bonsai give architects, and which ones NicBim still lacks |
| 15 | [Scripting](15-scripting.md) | The Python console: the open model, selection, undoable edits, running scripts |
| 16 | [Parametric Objects](16-parametric-objects.md) | Customisable library objects as data: parameters, formulas, parts, anchors, the Object Editor |
| 17 | [Agent Tools](17-agent-tools.md) | AI agents on a project: the in-app Assistant (the main path), the `kimbim` command line and the optional MCP server, live and offline sessions, the review bar, snapshots, the tool list |
| 18 | [Agent Tools: Scope, Parity and Sessions](18-agent-tools-and-sessions.md) | The full tool scope, the user-to-agent parity gaps, project-change context, stored sessions with branches/worktrees, and the pending agent integrations |
| 19 | [Rust Decomposer](19-rust-decomposer.md) | The C++ `ifcdump` bridge and the Rust canonical decomposer, and why cold decomposition got faster |
| 20 | [VR Feasibility](20-vr-feasibility.md) | OpenXR availability, what a VR mode needs, cost/risk and the deferral recommendation |
| 21 | [Final Gap Checklist](21-gap-checklist.md) | Every doc-14 item as done, deferred or blocked, with the owner-provided blockers |
| 22 | [Moonshot Roadmap](22-moonshot-roadmap.md) | Proposed: towers, human flow, habitable systems, the agent as a design partner and NicGit as the forge (H1–H4) |
| 23 | [Live Collaboration](23-live-collab.md) | The first live-editing slice: ordered relay, session protocol, replay, checkpoints, client rules and P2P phases |
| 24 | [Revit Parity Gaps](24-revit-parity-gaps.md) | An honest comparison with Revit: missing core features, shallow features, and a recommended sequence |
| 25 | [Revit Gap Closure Programme](25-revit-gap-closure-programme.md) | The plan to close every gap: waves, workstreams, decision gates, acceptance tests and programme size |
| 31 | [Render Quality](31-render-quality.md) | Proposed: why pictures are limited on macOS, a Cycles render path, materials, lamps, export faults, and when a GPU server helps |
| 32 | [Tools that are not built yet](32-deferred-tools.md) | CFD, automatic routing and the limits of the December 2026 tools |
| 33 | [Organization Policy](33-organization-policy.md) | Protected areas, one policy for each organization, approval on NicGit, warnings in the app, and no limits without a policy |
| 34 | [Pending work](34-pending.md) | What is not done, and who it waits for |
| 35 | [Studio Session Playbook](35-studio-session-playbook.md) | How an architect and a studio agent design, build, draw and deliver a project together; the five benchmark briefs in [briefs/](briefs/) |
| 36 | [Work on Windows](36-windows.md) | Prepare a Windows computer, and build and test NicBim on it |
| 37 | [Studios that use Archicad](37-archicad-studios.md) | Archived: work with linked IFC files, what arrives from Archicad today, and what is missing |
| — | [Decision Log](decisions.md) | Every architectural decision and its status |
| — | [Open Questions](open-questions.md) | What is still undecided |
| — | [Rule files](rules/README.md) | Building rules to load in a project: Montevideo dwellings |
| — | [Glossary](glossary.md) | BIM / IFC / VCS terms |

## Status labels used in these docs

- **Decided**: agreed by the project owner. Change it only through a new entry in the decision log.
- **Proposed**: recommended and the default unless someone objects. Confirm or revise it before implementation starts.
- **Spike**: an unknown that needs a small experiment before we commit.
- **Future**: intentionally deferred. It is documented only enough to keep today's design from blocking it.

## Guiding rule

> **Reuse before build.** If an open-source project with a compatible license already does something well, NicBim integrates it, wraps it or ports from it. It does not rewrite it. See [06-reuse-and-licensing.md](06-reuse-and-licensing.md).
