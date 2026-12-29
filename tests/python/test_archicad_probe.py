# SPDX-License-Identifier: GPL-3.0-or-later
"""tools/archicad_probe.py against a simulated Archicad. The answers follow the documentation of Tapir 3.2.0; they are
not recorded from a real Archicad."""
import http.server
import importlib.util
import json
import pathlib
import threading

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("archicad_probe", ROOT / "tools" / "archicad_probe.py")
P = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(P)

READS = {"GetAddOnVersion", "GetProjectInfo", "GetTeamworkProjectInfo", "GetTeamworkStatus", "GetStories",
         "GetElementsByType", "GetReservationStatusOfElements", "GetIFCIdsOfElements", "GetDetailsOfElements",
         "GetElementsByIFCIds", "GetIFCExportTranslators", "IFCFileOperation"}
WALLS = [f"0000000{i}-AAAA-4AAA-8AAA-AAAAAAAAAAAA" for i in range(3)]
IDS = [f"0AbCdEfGhIjKlMnOpQrS{i:02d}" for i in range(3)]


class Fake:
    """One open Archicad with three walls: one free, one of the user, one of a colleague."""

    def __init__(self):
        self.calls, self.parameters, self.tapir, self.saves = [], [], True, 0

    def answer(self, body):
        if body["command"] == "API.IsAlive":
            return {"succeeded": True, "result": {"isAlive": True}}
        if body["command"] == "API.GetProductInfo":
            return {"succeeded": True, "result": {"version": 29, "buildNumber": 3000, "languageCode": "INT"}}
        name = body["parameters"]["addOnCommandId"]["commandName"]
        if not self.tapir:
            return {"succeeded": False, "error": {"code": 4010, "message": "the add-on command was not found"}}
        parameters = body["parameters"]["addOnCommandParameters"]
        self.calls.append(name)
        self.parameters.append(parameters)
        return {"succeeded": True, "result": {"addOnCommandResponse": self.reply(name, parameters)}}

    def reply(self, name, p):
        user = {"userId": 7, "userName": "Álvaro Íñiguez"}
        if name == "GetAddOnVersion":
            return {"version": "3.2.0"}
        if name == "GetProjectInfo":
            return {"isUntitled": False, "isTeamwork": True, "projectName": "Casa Secreta", "projectPath": "Clients/Casa Secreta"}
        if name == "GetTeamworkProjectInfo":
            return {"isTeamwork": True, "isOnline": True, "serverUrl": "https://cloud.studio.example", **user,
                    "projectName": "Casa Secreta"}
        if name == "GetTeamworkStatus":
            return {"isShared": True, "isOnline": True, "users": [{**user, "fullName": "Álvaro I.", "isConnected": True}]}
        if name == "GetStories":
            return {"firstStory": 0, "lastStory": 1, "actStory": 0, "skipNullFloor": False, "stories": [{}, {}]}
        if name == "GetElementsByType":
            return {"elements": [{"elementId": {"guid": g}} for g in WALLS] if p["elementType"] == "Wall" else []}
        if name == "GetReservationStatusOfElements":
            states = [{"status": "Free"}, {"status": "Editable", "reservedBy": user}, {"status": "Locked", "reservedBy": user}]
            return {"reservationStatuses": states[:len(p["elements"])]}
        if name == "GetIFCIdsOfElements":
            return {"elementIFCIds": [{"elementId": e["elementId"], "ifcId": i, "externalIFCId": ""}
                                      for e, i in zip(p["elements"], IDS)]}
        if name == "GetDetailsOfElements":
            return {"detailsOfElements": [{} for _ in p["elements"]]}
        if name == "GetElementsByIFCIds":
            return {"elementsByIFCIds": [{"ifcId": i, "elements": [{"elementId": {"guid": WALLS[IDS.index(i)]}}]}
                                         for i in p["ifcIds"]]}
        if name == "GetIFCExportTranslators":
            return {"translators": [{"name": "Casa Secreta export", "preview": True}]}
        if name == "IFCFileOperation":
            if self.saves < 0:
                return {"success": False, "error": {"code": -1, "message": f"cannot write {p['ifcFilePath']} of Casa Secreta"}}
            self.saves += 1
            extra = f"#9=IFCDOOR('1AbCdEfGhIjKlMnOpQrS{self.saves:02d}',#1,'x');\n"
            pathlib.Path(p["ifcFilePath"]).write_text(
                "".join(f"#{n + 1}= IFCWALL('{i}',#1,'Muro');\n" for n, i in enumerate(IDS)) + extra, encoding="utf-8")
            return {"success": True}
        raise AssertionError(name)


@pytest.fixture
def archicad():
    fake = Fake()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            data = json.dumps(fake.answer(body), ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    fake.port = server.server_address[1]
    yield fake
    server.shutdown()
    server.server_close()


def _report(folder):
    text = next(folder.glob("report-*.json")).read_text(encoding="utf-8")
    return text, json.loads(text)["steps"]


def test_the_probe_answers_and_only_reads(archicad, tmp_path, capsys):
    assert P.main(["--port", str(archicad.port), "--out", str(tmp_path)]) == 0
    text, steps = _report(tmp_path)
    assert set(archicad.calls) == READS - {"IFCFileOperation"}
    assert steps["Teamwork"]["answer"] == {"isTeamwork": True, "isOnline": True, "members": 1}
    assert steps["Elements"]["answer"] == {"total": 3, "Wall": 3}
    assert steps["Reservations of 3"]["answer"] == {"Free": 1, "Editable": 1, "Locked": 1}
    assert steps["Elements from IFC ids"]["answer"] == {"asked": 3, "found_again": 3}
    assert "Casa Secreta export" in capsys.readouterr().out  # the user needs the name for --translator


def test_the_report_has_no_private_names(archicad, tmp_path):
    archicad.saves = -1
    assert P.main(["--port", str(archicad.port), "--out", str(tmp_path), "--export", "1"]) == 1
    text, steps = _report(tmp_path)
    assert "cannot write" in steps["IFC export 1"]["error"]
    for name in ("Casa Secreta", "Álvaro", "Íñiguez", "cloud.studio.example", *WALLS, *IDS, str(pathlib.Path.home())):
        assert name not in text


def test_exports_are_saved_as_new_files_and_compared(archicad, tmp_path):
    assert P.main(["--port", str(archicad.port), "--out", str(tmp_path), "--export", "2"]) == 0
    _, steps = _report(tmp_path)
    assert steps["Archicad's ids in the export"]["answer"] == {"ids": 3, "in_file": 3}
    assert steps["Export 1 and 2"]["answer"] == {"first": 4, "second": 4, "same": 3, "only_first": {"IFCDOOR": 1},
                                                 "only_second": {"IFCDOOR": 1}}
    saves = [p for name, p in zip(archicad.calls, archicad.parameters) if name == "IFCFileOperation"]
    assert all(p["method"] == "save" and p["overwrite"] is False for p in saves)  # `open` would replace the project


def test_missing_tapir_and_missing_archicad_are_explained(archicad, tmp_path, capsys, monkeypatch):
    archicad.tapir = False
    assert P.main(["--port", str(archicad.port), "--out", str(tmp_path)]) == 1
    assert "Add-On Manager" in capsys.readouterr().out
    monkeypatch.setattr(P, "find", lambda: [])
    assert P.main(["--out", str(tmp_path)]) == 1
    assert "No Archicad answers" in capsys.readouterr().out


def test_find_returns_the_ports_that_answer(archicad):
    assert P.find(range(archicad.port, archicad.port + 1)) == [archicad.port]
