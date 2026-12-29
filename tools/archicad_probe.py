# SPDX-License-Identifier: GPL-3.0-or-later
"""Ask an open Archicad what the Archicad connection needs to know (phase 0 of the spec in
docs/superpowers/specs/2026-12-29-archicad-connection-design.md).

    python tools/archicad_probe.py                     # versions, Teamwork state, reservations and times
    python tools/archicad_probe.py --export 2          # also saves the project as IFC, twice, and compares
    python tools/archicad_probe.py --compare a.ifc b.ifc   # GlobalIds of two files, without Archicad

It never changes the project, reserves nothing and sends nothing to BIMcloud. It talks only to this computer. The
report has no names of people, projects or servers; the IFC files do contain the project. Both go to
build/archicad-probe, which Git ignores. Needs only Python: no NicBim build."""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import pathlib
import platform
import re
import sys
import time
import urllib.error
import urllib.request

PORTS = range(19723, 19744)  # Archicad's documented range: one port for each open Archicad
OUT = pathlib.Path(__file__).resolve().parents[1] / "build" / "archicad-probe"
SIZES = (1, 100, 1000)
TYPES = ("Wall", "Slab", "Roof", "Column", "Beam", "Door", "Window", "Zone", "Object", "Stair", "Railing", "CurtainWall",
         "Shell", "Morph", "Mesh")
# No proxy: Windows can have one set for the whole system, and these calls stay on this computer.
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class ProbeError(Exception):
    pass


class Archicad:
    def __init__(self, port: int, host: str = "127.0.0.1"):
        self.port, self.url = port, f"http://{host}:{port}"

    def command(self, name: str, parameters: dict | None = None, timeout: float = 120) -> dict:
        body = json.dumps({"command": name, "parameters": parameters or {}}).encode("utf-8")
        request = urllib.request.Request(self.url, data=body, headers={"Content-Type": "application/json"})
        try:
            with _opener.open(request, timeout=timeout) as answer:
                data = json.loads(answer.read().decode("utf-8"))
        except (OSError, ValueError) as ex:
            raise ProbeError(f"no answer: {ex}") from None
        if not isinstance(data, dict) or not data.get("succeeded"):
            raise ProbeError(_message(data))
        return data.get("result") or {}

    def tapir(self, name: str, parameters: dict | None = None, timeout: float = 120) -> dict:
        result = self.command("API.ExecuteAddOnCommand", {
            "addOnCommandId": {"commandNamespace": "TapirCommand", "commandName": name},
            "addOnCommandParameters": parameters or {}}, timeout)
        answer = result.get("addOnCommandResponse") or {}
        if answer.get("error") or answer.get("success") is False:
            raise ProbeError(_message(answer))
        return answer


def _message(data) -> str:
    error = data.get("error") if isinstance(data, dict) else None
    if isinstance(error, dict):
        return f"{error.get('message', 'error')} (code {error.get('code')})"
    return str(error or "the answer has no result")


def find(ports=PORTS) -> list[int]:
    """The ports where an Archicad answers. In parallel: Windows waits about 2 s on each closed port."""
    def alive(port: int) -> int | None:
        try:
            Archicad(port).command("API.IsAlive", timeout=5)
            return port
        except ProbeError:
            return None
    with concurrent.futures.ThreadPoolExecutor(len(ports)) as pool:
        return [port for port in pool.map(alive, ports) if port]


def ifc_ids(path: pathlib.Path) -> dict[str, str]:
    """GlobalId -> IFC class of each rooted entity in a file."""
    row = re.compile(r"^#\d+\s*=\s*(IFC\w+)\s*\(\s*'([0-3][0-9A-Za-z_$]{21})'\s*,", re.IGNORECASE)
    found = {}
    with open(path, encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if m := row.match(line):
                found[m[2]] = m[1].upper()
    return found


def compare(a: dict[str, str], b: dict[str, str]) -> dict:
    """How many GlobalIds two exports share, and the classes of the ones that they do not."""
    def classes(ids, source):
        count: dict[str, int] = {}
        for i in ids:
            count[source[i]] = count.get(source[i], 0) + 1
        return dict(sorted(count.items(), key=lambda x: -x[1])[:12])
    return {"first": len(a), "second": len(b), "same": len(a.keys() & b.keys()),
            "only_first": classes(a.keys() - b.keys(), a), "only_second": classes(b.keys() - a.keys(), b)}


class Probe:
    def __init__(self, archicad: Archicad, say=print):
        self.ac, self.say, self.private = archicad, say, set()
        self.report: dict = {"probe": 1, "system": platform.platform(), "steps": {}}

    def step(self, name: str, work):
        """Run one question; a failure is an answer too, and does not stop the others."""
        start = time.perf_counter()
        value, entry = None, {}
        try:
            value, entry["answer"] = work()
        except ProbeError as ex:
            entry["error"] = str(ex)
        except (KeyError, TypeError, AttributeError, IndexError) as ex:
            entry["error"] = f"an answer with another format: {type(ex).__name__} {ex}"
        entry["seconds"] = round(time.perf_counter() - start, 3)
        self.report["steps"][name] = entry
        self.say(f"{'FAIL' if 'error' in entry else 'ok':4} {entry['seconds']:8.2f} s  {name}: "
                 f"{self.clean(entry.get('error') or entry.get('answer'))}")
        return value

    def keep_private(self, *texts) -> None:
        self.private.update(str(t) for t in texts if t and len(str(t)) > 2)

    def clean(self, value):
        """The value without the names of people, projects, servers and the user's folder."""
        if isinstance(value, dict):
            return {k: self.clean(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.clean(v) for v in value]
        if isinstance(value, str):
            for text in sorted(self.private | {str(pathlib.Path.home())}, key=len, reverse=True):
                value = re.sub(re.escape(text), "<private>", value, flags=re.IGNORECASE)
        return value

    def run(self, exports: int = 0, translator: str = "", out: pathlib.Path = OUT) -> dict:
        ac = self.ac

        def product():
            p = ac.command("API.GetProductInfo")
            return p, {k: p.get(k) for k in ("version", "buildNumber", "languageCode")}

        def project():
            p = ac.tapir("GetProjectInfo")
            self.keep_private(p.get("projectName"), p.get("projectPath"), p.get("projectLocation"))
            return p, {"isTeamwork": p["isTeamwork"], "isUntitled": p["isUntitled"]}

        def teamwork():
            p = ac.tapir("GetTeamworkProjectInfo")
            self.keep_private(p.get("userName"), p.get("serverUrl"), p.get("projectName"))
            status = ac.tapir("GetTeamworkStatus")
            users = status.get("users") or []
            for user in users:
                self.keep_private(user.get("userName"), user.get("fullName"))
            return p, {"isTeamwork": p["isTeamwork"], "isOnline": p["isOnline"], "members": len(users)}

        def stories():
            count = len(ac.tapir("GetStories")["stories"])
            return count, {"stories": count}

        def elements():
            found = {t: ac.tapir("GetElementsByType", {"elementType": t}).get("elements") or [] for t in TYPES}
            every = [e for group in found.values() for e in group]
            return every, {"total": len(every), **{t: len(g) for t, g in found.items() if g}}

        self.step("Archicad", product)
        if self.step("Tapir", lambda: (True, ac.tapir("GetAddOnVersion")["version"])) is None:
            self.say("Tapir does not answer. Install it and check Options > Add-On Manager.")
            return self.report
        self.step("Project", project)
        self.step("Teamwork", teamwork)
        self.step("Stories", stories)
        every = self.step("Elements", elements) or []

        def reservations(part):
            rows = ac.tapir("GetReservationStatusOfElements", {"elements": part})["reservationStatuses"]
            count: dict[str, int] = {}
            for row in rows:
                state = row.get("status") or "Error"
                count[state] = count.get(state, 0) + 1
            return rows, count

        def identifiers(part):
            rows = ac.tapir("GetIFCIdsOfElements", {"elements": part})["elementIFCIds"]
            known = {r.get("ifcGlobalId") or r["ifcId"]: r["elementId"]["guid"] for r in rows if "ifcId" in r}
            return known, {"with_id": len(known), "errors": sum("error" in r for r in rows)}

        ids: dict[str, str] = {}
        for size in sorted({min(s, len(every)) for s in (*SIZES, len(every))} - {0}):
            part = every[:size]
            self.step(f"Reservations of {size}", lambda: reservations(part))
            ids = self.step(f"IFC ids of {size}", lambda: identifiers(part)) or ids
            self.step(f"Details of {size}",
                      lambda: (True, {"rows": len(ac.tapir("GetDetailsOfElements", {"elements": part},
                                                           600)["detailsOfElements"])}))

        def back():
            some = list(ids)[:SIZES[-1]]
            rows = ac.tapir("GetElementsByIFCIds", {"ifcIds": some})["elementsByIFCIds"]
            right = sum(ids.get(r["ifcId"], "").lower() in {e["elementId"]["guid"].lower() for e in r["elements"]}
                        for r in rows)
            return right, {"asked": len(some), "found_again": right}

        if ids:
            self.step("Elements from IFC ids", back)
        translators = self.step("IFC translators", lambda: (
            lambda names: (names, {"translators": len(names)}))(
                [t["name"] for t in ac.tapir("GetIFCExportTranslators")["translators"]])) or []
        self.keep_private(*translators)
        if exports:
            self.exports(exports, translator or (translators[0] if translators else ""), ids, out)
        elif translators:
            self.say("Names for --translator: " + "; ".join(translators))
        return self.report

    def exports(self, times: int, translator: str, ids: dict[str, str], out: pathlib.Path) -> None:
        out.mkdir(parents=True, exist_ok=True)
        files = []
        for n in range(1, times + 1):
            path = out / f"export-{time.strftime('%Y%m%d-%H%M%S')}-{n}.ifc"

            def save():
                options = {"translatorName": translator, "elementsToExport": "EntireProject"} if translator else {}
                self.ac.tapir("IFCFileOperation", {"method": "save", "ifcFilePath": str(path), "fileType": "ifc",
                                                   "overwrite": False, **options}, 3600)
                if not path.is_file():
                    raise ProbeError("Archicad reported success, but there is no file")
                return ifc_ids(path), {"megabytes": round(path.stat().st_size / 1e6, 2)}

            found = self.step(f"IFC export {n}", save)
            if found is not None:
                files.append(found)
        if files and ids:
            self.step("Archicad's ids in the export", lambda: (
                True, {"ids": len(ids), "in_file": len(ids.keys() & files[0].keys())}))
        if len(files) > 1:
            self.step("Export 1 and 2", lambda: (True, compare(files[0], files[1])))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--port", type=int, help="the port of one Archicad, when several are open")
    parser.add_argument("--export", type=int, default=0, metavar="N", help="save the project as IFC N times and compare")
    parser.add_argument("--translator", default="", help="the IFC export translator; without it, the first one")
    parser.add_argument("--compare", nargs=2, type=pathlib.Path, metavar="IFC", help="compare two IFC files and stop")
    parser.add_argument("--out", type=pathlib.Path, default=OUT, help="folder for the report and the IFC files")
    ns = parser.parse_args(argv)
    if ns.compare:
        print(json.dumps(compare(*(ifc_ids(p) for p in ns.compare)), indent=1))
        return 0
    ports = [ns.port] if ns.port else find()
    if not ports:
        print("No Archicad answers. Open Archicad with a project, close its dialogs, and try again.")
        return 1
    if len(ports) > 1:
        print(f"Several Archicads are open. Choose one with --port: {', '.join(map(str, ports))}")
        return 1
    probe = Probe(Archicad(ports[0]))
    report = probe.clean(probe.run(ns.export, ns.translator, ns.out.resolve()))
    ns.out.mkdir(parents=True, exist_ok=True)
    path = ns.out / f"report-{time.strftime('%Y%m%d-%H%M%S')}.json"
    path.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"Report: {path}")
    return 1 if any("error" in s for s in report["steps"].values()) else 0


if __name__ == "__main__":
    sys.exit(main())
