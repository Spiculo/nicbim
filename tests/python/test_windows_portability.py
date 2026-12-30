# SPDX-License-Identifier: GPL-3.0-or-later
"""The package must run on Windows, where text defaults to a code page (cp1252) and not to UTF-8.

`git` writes UTF-8: read with the code page, a name such as "Álvaro" is wrong or stops the program."""
import ast
import pathlib

PACKAGE = pathlib.Path(__file__).resolve().parents[2] / "python" / "kimbim"
UNIX_ONLY = {"uname", "fork", "getuid", "geteuid", "getpgid", "killpg", "setsid"}


def _calls():
    for path in sorted(PACKAGE.rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call):
                name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
                yield f"{path.relative_to(PACKAGE).as_posix()}:{node.lineno}", name, node


def test_text_is_read_and_written_with_an_encoding():
    found = []
    for where, name, node in _calls():
        keys = {k.arg for k in node.keywords}
        if "encoding" in keys:
            continue
        if name in ("run", "Popen", "check_output") and keys & {"text", "universal_newlines"}:
            found.append(where)
        elif name == "read_text" and not node.args or name == "write_text" and len(node.args) == 1:
            found.append(where)
    assert not found, f"add encoding=\"utf-8\": {found}"


def test_no_unix_only_os_function():
    found = [where for where, name, node in _calls()
             if name in UNIX_ONLY and isinstance(node.func, ast.Attribute)
             and isinstance(node.func.value, ast.Name) and node.func.value.id == "os"]
    assert not found, f"these do not exist on Windows: {found}"
