<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# 36 — Work on Windows

How to prepare a Windows computer to develop and test NicBim. Commands are for PowerShell.

## 1. Programs

| Program | Install | Why |
|---|---|---|
| Git | `winget install Git.Git` | The code. It also signs you in to GitHub at the first push |
| pixi | `winget install prefix-dev.pixi` | Installs everything else: Python, Rust, Qt, OCCT, CMake |
| Visual Studio **2022** Build Tools | The command below | The compiler. pixi cannot install it, and the project uses the 2022 version |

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
pixi run build
pixi run app-build
pixi run app
```

If the build does not find `cl.exe`, the 2022 build tools or their C++ workload are missing.

## 3. Test NicBim on Windows

The automatic Windows tests last passed on 2026-10-25. The code after that date was tested on macOS only, so the first run can
find errors.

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

The rules for code, tests and commits are in [CONTRIBUTING](../CONTRIBUTING.md). The *CI* workflow is off: do not turn it on
without the owner.
