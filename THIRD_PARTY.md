# Third-party components

NicBim is GPL-3.0-or-later. These are the components it uses, how each is linked, and its license. See [docs/06](docs/06-reuse-and-licensing.md) for the compatibility rules.

| Component | License | Use | Linking |
|-----------|---------|-----|---------|
| IfcOpenShell 0.9 (conda-forge) | LGPL-3.0-or-later | IFC parsing, writing, validation, geometry | Dynamic (Python module and shared libraries) |
| Python | PSF-2.0 | Runtime | Separate interpreter |
| blake3 (Python) | Apache-2.0 / CC0-1.0 | Content hashes | Dynamic |
| NumPy | BSD-3-Clause | Required by `ifcopenshell.api` | Dynamic |
| lark | MIT | Parser used by IfcOpenShell utilities | Dynamic |
| openpyxl (and et_xmlfile) | MIT | Schedules exported to XLSX (D77) | Dynamic |
| IfcTester 0.9 (PyPI) | LGPL-3.0-or-later | IDS checks and their HTML/JSON report (D81) | Dynamic (Python module) |
| xmlschema, elementpath | MIT | IfcTester: reading .ids files | Dynamic |
| python-dateutil | Apache-2.0 / BSD-3-Clause | IfcTester | Dynamic |
| pystache | MIT | IfcTester's HTML report | Dynamic |
| odfpy | Apache-2.0 | IfcTester's ODS report (installed, not offered) | Dynamic |
| bcf-client | LGPL-3.0-or-later | IfcTester's BCF report (installed, not offered yet) | Dynamic |
| Flask | BSD-3-Clause | IfcTester's web app (installed as its dependency, never started) | Dynamic |
| ezdxf (and pyparsing, fonttools) | MIT | Drawings and sheets exported to DXF (D83); fontTools also reads the family name of a project's font files (D419) | Dynamic |
| pypdfium2 (and PDFium) | Apache-2.0 / BSD-3-Clause (PDFium: BSD-3-Clause, Apache-2.0) | PDF underlay pages rendered to images (D85) | Dynamic |
| PyMuPDF (and MuPDF) | AGPL-3.0-or-later (combines with GPL-3.0-or-later under GPLv3 §13) | PDF vector linework for vector underlays (D132) | Dynamic |
| lazrs-python (and lazrs) | MIT / Apache-2.0 | LAZ (compressed LAS) point-cloud import (D132) | Dynamic |
| libe57format | BSD-3-Clause | E57 point-cloud import through the `e57dump` C++ bridge (D148) | Dynamic (helper executable) |
| pyassimp (and Assimp) | BSD-3-Clause | Binary FBX mesh import (D133) | Dynamic |
| Anthropic Python SDK (`anthropic`) 2.12 (macOS: 2.25) and its dependencies `docstring_parser`, `jiter`, `sniffio`, `distro` | MIT (`distro` and later versions of the SDK: Apache-2.0) | Studio agents with an Anthropic model (D423); loaded only when that provider is used | Dynamic (Python module) |
| MCP Python SDK (`mcp`, `mcp-types`) 2.3 | MIT | `kimbim mcp`: the agent tools as an MCP server for AI clients (D102) | Dynamic (Python module) |
| anyio, httpx, pydantic, starlette, sse-starlette, uvicorn, jsonschema, PyJWT, rich, typer, opentelemetry-api, cryptography, pywin32 (and their dependencies) | MIT / BSD-3-Clause / Apache-2.0 / PSF-2.0 | Dependencies of the MCP SDK (only its stdio server is used) | Dynamic |
| Git | GPL-2.0-only (program) | `git fast-import`, repack, branch | Separate program |
| gix (gitoxide) | MIT OR Apache-2.0 | Reading the Git object database | Static (Rust) |
| rayon | MIT OR Apache-2.0 | Parallel reads | Static (Rust) |
| serde_json | MIT OR Apache-2.0 | Parsing the IfcParse dump in the Rust decomposer | Static (Rust) |
| blake3 (Rust) | Apache-2.0 / CC0-1.0 | Content hashes in the Rust decomposer | Static (Rust) |
| thiserror | MIT OR Apache-2.0 | Error types | Static (Rust) |
| axum (with hyper, tower, http) | MIT | Live protocol v0 HTTP and WebSocket relay | Static (Rust) |
| tokio | MIT | Live relay runtime | Static (Rust) |
| uuid | Apache-2.0 OR MIT | Session and join-token ids | Static (Rust) |
| websockets | BSD-3-Clause | Python live client transport | Dynamic (Python module) |
| tokio-tungstenite (with tungstenite) | MIT | Live relay end-to-end test | Development only |
| futures-util | MIT OR Apache-2.0 | Live relay test WebSocket helpers | Development only |
| PyO3 | MIT OR Apache-2.0 | Python ↔ Rust bindings | Static (Rust) |
| maturin | MIT OR Apache-2.0 | Build tool | Build only |
| conda-pack | BSD-3-Clause | Relocatable runtime for the portable build (`tools/package_app.py`) | Build only |
| markdown-it-py, mdit-py-plugins, linkify-it-py | MIT | Rendering the Markdown docs and blog for nicbim.com (`tools/build_site.py`) | Build only |
| xBIM Essentials 6.1.605 | CDDL-1.0 | Independent IFC interop check (`tools/interop-xbim`) | Test only, separate .NET process |
| pytest | MIT | Tests | Development only |
| tempfile | MIT OR Apache-2.0 | Rust tests | Development only |
| pixi | BSD-3-Clause | Environment manager | Development only |
| Qt Advanced Docking System 4.5.0 (commit 87cffe5) | LGPL-2.1-or-later | Dockable, floating and auto-hide panels and tabs in the app (D71) | Static (C++), built from source with CMake FetchContent |
