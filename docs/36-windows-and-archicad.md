<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# 36 — Work on Windows with Archicad

How to prepare a Windows computer to develop and test NicBim beside Archicad, and where the work on the Archicad
connection is. Commands are for PowerShell.

## 1. Programs

| Program | Install | Why |
|---|---|---|
| Git | `winget install Git.Git` | The code. It also signs you in to GitHub at the first push |
| pixi | `winget install prefix-dev.pixi` | Installs everything else: Python, Rust, Qt, OCCT, CMake |
| Visual Studio **2022** Build Tools | The command below | The compiler. pixi cannot install it, and the project uses the 2022 version |
| Archicad 27 or newer | Your license | |
| Tapir, the latest version | `TapirInstaller_Win.exe` from [its releases](https://github.com/ENZYME-APD/tapir-archicad-automation/releases/latest) | Lets NicBim talk to Archicad |

```powershell
winget install Microsoft.VisualStudio.2022.BuildTools --override "--wait --passive --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"
```

Restart the computer if the installer asks for it, then open a new PowerShell. On macOS the environment and the builds use
about 5 GB. Keep 15 GB free, plus the build tools.

## 2. Get the code and build it

Use a short path without spaces, outside OneDrive.

```powershell
git config --global core.longpaths true
git config --global user.name "Your Name"
git config --global user.email "you@example.com"
mkdir C:\dev; cd C:\dev
git clone https://github.com/Spiculo/nicbim.git
cd nicbim
git switch feat/archicad-connection
pixi run build
pixi run app-build
pixi run app
```

If the build does not find `cl.exe`, the 2022 build tools or their C++ workload are missing.

## 3. Test NicBim on Windows

The automatic Windows tests last passed on 2026-10-25. The code after that date was tested on macOS only, so the first run can
find errors. Fix them before the work on the connection.

```powershell
pixi run test              # source headers, Rust and Python
pixi run fetch-corpus      # IFC test files, about 95 MB
pixi run golden
pixi run app-test          # opens windows; do not use the computer during this test
pixi run app-test-agent
pixi run live-test
pixi run m4; pixi run m5; pixi run renovation
```

The portable package, which a studio would receive:

```powershell
pixi run ifcdump-build; pixi run house
pixi install -e pack; pixi run -e pack package; pixi run check-package
```

## 4. Prepare Archicad

1. Install Tapir with Archicad closed. Then check *Options › Add-On Manager*.
2. Make a **copy** of a real project and share it as a new Teamwork project with a test name. Never use a live project.
3. Add a second Teamwork user to it, for the tests of reservations and conflicts.
4. Reserve some elements with each user, and leave some free.

## 5. Run the probe

[`tools/archicad_probe.py`](../tools/archicad_probe.py) asks Archicad for the facts that the connection needs. It does not
change the project, reserves nothing and sends nothing to BIMcloud. It does not need a NicBim build.

```powershell
pixi run archicad-probe                # versions, Teamwork, reservations and times
pixi run archicad-probe --export 2     # also saves two IFC files and compares their GlobalIds
```

The report and the IFC files go to `build\archicad-probe`, which Git ignores. The report has no names of people, projects or
servers. **The IFC files contain the project: do not commit them. The repository is public.**

To check the GlobalIds after *Receive*, or on two computers, compare two of the files:

```powershell
pixi run archicad-probe --compare first.ifc second.ifc
```

## 6. Where the work is

| Item | State |
|---|---|
| [Draft spec](superpowers/specs/2026-12-29-archicad-connection-design.md) | Written. The six decisions at its end wait for the owner |
| Probe | Written and tested with a simulated Archicad. It has not run with a real one |
| Connection | Nothing is built |

Next steps, in this order:

1. Pass section 3 on Windows.
2. Run the probe, and write its results in the spec under *Phase 0*. It answers question 1, question 2 and the status part
   of question 4.
3. Write the tests that reserve and change elements, for the other questions. Run them only on the test project.
4. Confirm the six decisions, and correct the spec where the facts are different.
5. Build phase 1, *See*. It writes nothing to Archicad.

The rules for code, tests and commits are in [CONTRIBUTING](../CONTRIBUTING.md). The *CI* workflow is off: do not turn it on
without the owner. A push to a branch starts no workflow. A pull request or a merge starts *Site* only when it changes
`web/`, `tools/build_site.py` or the workflow.
