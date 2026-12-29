# Contributing to NicBim

Thank you for helping. NicBim is GPL-3.0-or-later. By contributing you agree your work is released under that license.

## Setup

NicBim uses [pixi](https://pixi.sh) and conda-forge for every dependency, on Windows, Linux and macOS (Apple Silicon). The conda-forge build of IfcOpenShell is required, because it is the one that ships shared libraries ([docs/11](docs/11-spike-results.md#s1--shared-in-memory-model-c--python)).

```bash
pixi install            # create the environment
pixi run build          # build the Rust extension (kimbim._core)
pixi run test           # SPDX check + Rust tests + Python tests
pixi run fetch-corpus   # download the IFC test corpus (~95 MB, not committed)
pixi run golden         # golden-hash tests against the corpus
pixi run kimbim --help  # the CLI (agent tools and versions, docs/17)
pixi run agent          # agent tools exit check (MCP, on the sample house)
pixi run app-build      # the Qt desktop app
pixi run app-test       # desktop tests (the live-agent test runs separately)
pixi run app-test-agent # the live host + kimbim CLI test, in its own process
pixi run house          # write the sample two-storey house (build/house.ifc)
pixi install -e pack    # conda-pack, for the portable build
pixi run -e pack package   # portable build in dist/NicBim (app + Python + relocatable runtime)
pixi run check-package     # start it with CONDA/PIXI/PYTHON removed and export the sample sheet
pixi run interop-xbim      # independent .NET (xBIM) interop check on the sample house
pixi run ifcdump-check     # stage 1 of the Rust decomposer: C++ IfcParse bridge vs IfcOpenShell
pixi run pytest tests/python/test_rust_canon.py -q   # stage 2: Rust canonical JSON vs records.canon
pixi run bench-model       # generate the 100k-object benchmark model
pixi run bench-100k        # release gate: first frame < 15 s, warm decomposition < 15 s
pixi run site              # render the Markdown site into build/site and preview it at localhost:8090
                           # (a push to main that touches web/ publishes it: .github/workflows/site.yml)
LIVE_DEV_TOKEN=dev pixi run live   # live protocol v0 relay at localhost:8095
pixi run live-test                 # build the relay and run the Python/WebSocket e2e test
pixi run tool-docs                 # after a change to an agent tool: update its tables in docs/ and web/
pixi run archicad-probe            # facts about an open Archicad, read only (docs/36)
```

On Windows, install Git and the Visual Studio 2022 C++ build tools first: [docs/36](docs/36-windows-and-archicad.md).

## Rules

- **Tests first.** Write the failing test, watch it fail, then implement. Every bug fix adds a test.
- **SPDX header** on every source file: `SPDX-License-Identifier: GPL-3.0-or-later` within the first 5 lines (`pixi run check-spdx`).
- **DCO sign-off.** Every commit carries `Signed-off-by: Your Name <email>` (use `git commit -s`). It certifies the [Developer Certificate of Origin](https://developercertificate.org/): you have the right to submit the work under the project license. There is no CLA.
- **Decisions** that change the architecture are recorded in [docs/decisions.md](docs/decisions.md) before they are implemented.
- **Backwards compatibility is not a goal before the first release** (D432). Change formats, settings, commands, tool names and APIs
  directly. Do not add migrations, aliases, fallbacks for old files or deprecated options. Update every caller, test and document in
  the same change. This is about NicBim's own data: IFC files of other programs must still open and save correctly.
- **Windows text**: give `encoding="utf-8"` to each text read, write and `subprocess` call. The default on Windows is a code page.
- **New dependencies** must have a compatible license ([docs/06](docs/06-reuse-and-licensing.md#compatibility-rules-for-new-dependencies)) and be added to [THIRD_PARTY.md](THIRD_PARTY.md).

## Layout

| Path | What |
|------|------|
| `python/kimbim/` | Python package: IFC ↔ canonical records, project API, CLI |
| `crates/kimbim-repo/` | Rust: Git-backed record store |
| `crates/kimbim-py/` | Rust: PyO3 module `kimbim._core` |
| `tests/` | Python tests, corpus fetcher, golden hashes |
| `docs/` | Design documents and plans |
| `web/` | Source of `nicbim.com`: Markdown for the docs and the blog, plain HTML for the rest. Built into `build/site` (not committed) |
| `spikes/` | Throwaway experiments (not production code) |
