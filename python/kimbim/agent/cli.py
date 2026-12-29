# SPDX-License-Identifier: GPL-3.0-or-later
"""The `kimbim` command line (D102, spec §7): one subcommand per agent tool, generated from the tool catalogue
(`kimbim <group> <verb> --param value ...`), plus the commands people use that agents never get (`project init`,
`versions save|show|merge|export-dxf|status|branch|switch|tag`, `script run FILE [MODEL]`, `serve`, `mcp`, `setup`)
and `help [--markdown]` (docs/17-agent-tools.md's tool table is its Markdown output).

A tool command goes to the project's background worker (started if needed) or, with `--no-worker`, runs in this
process: the project is opened, the tool runs, the task it started on its own is finished and the project is saved
and closed. Exit codes: 0 ok, 1 tool or engine error, 2 usage error."""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import sys

from .. import _core
from ..project import Changes, KimbimError, MergeConflicts, Project
from . import client as _client
from . import messages
from .catalogue import TOOLS, AgentError, call_tool
from .session import Session

SYMBOL = {"added": "+", "modified": "~", "removed": "-"}
MAX_LINES = 200
GROUP_HELP = {
    "project": "the project, its settings and levels", "versions": "saved versions, options, milestones",
    "task": "the task an agent's changes go in", "elements": "find, read and edit elements",
    "create": "create walls, slabs, openings, rooms...", "objects": "library objects", "drawings": "drawings",
    "sheets": "sheets", "schedules": "schedules", "sequence": "the construction schedule (4D)", "cost": "the cost estimate (5D)", "checks": "model checks", "rules": "the project's rules", "exchange": "a returned IFC file",
    "generator": "houses and apartment buildings from a room list", "levels": "levels",
    "fonts": "project fonts: files and roles",
    "selection": "the app's selection", "script": "run Python scripts", "snapshot": "pictures of the model",
    "nicgit": "the project on NicGit: create, push, pull requests, checks, releases, renders",
    "policy": "the changes in protected areas",
    "serve": "keep a project open for agent commands", "mcp": "MCP server for AI agents",
    "setup": "configure an AI client or the file associations", "sessions": "stored conversations, branches and worktrees (D111)",
    "studio": "long-running studio agents you steer while they work (D423)",
    "help": "this help, or the agent tools as a Markdown table",
}

_JSONISH = re.compile(r"^\s*([\[{]|-?\d+(\.\d+)?([eE][-+]?\d+)?\s*$|true\s*$|false\s*$|null\s*$)")


# ---------------------------------------------------------------- tool parameters on the command line

def _types(schema: dict) -> set[str]:
    out: set[str] = set()
    if "type" in schema:
        out |= {schema["type"]} if isinstance(schema["type"], str) else set(schema["type"])
    for option in schema.get("oneOf", ()):
        out |= _types(option)
    return out


def _words(schema: dict) -> set[str]:
    """Fixed words a parameter accepts as text (enum values), e.g. "selection"."""
    out = set(schema.get("enum", ()))
    for option in schema.get("oneOf", ()):
        out |= _words(option)
    return {w for w in out if isinstance(w, str)}


def parse_value(text: str, schema: dict):
    """A command line value as the tool wants it: JSON when it looks like JSON (list, object, number,
    true/false) unless the parameter is text only; an enum word ("selection") stays text; a parameter that
    takes a list also takes comma separated items (`--elements G1,G2`)."""
    types = _types(schema)
    if text in _words(schema):
        return text
    if types and types <= {"string"}:
        return text
    if _JSONISH.match(text):
        try:
            return json.loads(text)
        except ValueError:
            if text.lstrip()[:1] in ("[", "{"):
                raise ValueError(f"not valid JSON: {text}") from None
    if "array" in types and not types - {"array", "string", "object"}:
        return [p.strip() for p in text.split(",") if p.strip()]
    return text


def _option(name: str) -> str:
    return "--" + name.replace("_", "-")


def _first_sentence(text: str) -> str:
    m = re.match(r"(.+?(?<!\.\.)[.!?])(\s|$)", " ".join(text.split()))  # "wall... tables" goes on
    return m.group(1) if m else " ".join(text.split())


def _h(text: str) -> str:
    return text.replace("%", "%%")


def _add_globals(p: argparse.ArgumentParser, top: bool, skip: frozenset = frozenset(),
                 project_help: str = "") -> None:
    """The options every command takes: before the group on the top parser, and again after the verb (there
    they set a value only when given, so they never undo one given earlier)."""
    def d(v):
        return v if top else argparse.SUPPRESS

    for flag, kw in (
            ("project", dict(dest="g_project", default=d(None), metavar="P",
                             help=project_help or
                             "the project: a folder, .nic or .ifc (default: the current folder)")),
            ("json", dict(dest="g_json", action="store_true", default=d(False), help="print the result as JSON")),
            ("no-worker", dict(dest="g_no_worker", action="store_true", default=d(False),
                               help="run in this process instead of the project's background worker")),
            ("task", dict(dest="g_task", default=d(""), metavar="ID", help="the task to work in (default: $KIMBIM_TASK)")),
            ("session", dict(dest="g_session", default=d(""), metavar="ID",
                             help="a stored session to work in (default: $KIMBIM_SESSION)")),
            ("client", dict(dest="g_client", default=d("cli"), metavar="NAME",
                            help="who is calling (names the author of agent versions)"))):
        if flag not in skip:
            p.add_argument("--" + flag, **kw)


def fix_negative_values(argv: list[str], parser: argparse.ArgumentParser) -> list[str]:
    """argparse takes `--width -10%` for a flag; a value after an option that takes one is joined to it
    (`--width=-10%`) unless it is itself one of the CLI's options."""
    takes: dict[str, bool] = {}
    known: set[str] = set()

    def walk(p: argparse.ArgumentParser) -> None:
        for a in p._actions:
            if isinstance(a, argparse._SubParsersAction):
                for sub in a.choices.values():
                    walk(sub)
            for o in a.option_strings:
                known.add(o)
                value = a.nargs is None and not isinstance(a, argparse._StoreTrueAction)
                takes[o] = takes.get(o, False) or value

    walk(parser)
    out, i = [], 0
    while i < len(argv):
        tok = argv[i]
        nxt = argv[i + 1] if i + 1 < len(argv) else ""
        if takes.get(tok) and tok.startswith("--") and nxt.startswith("-") and len(nxt) > 1 and nxt not in known \
                and not nxt.startswith("--"):
            out.append(f"{tok}={nxt}")
            i += 2
            continue
        out.append(tok)
        i += 1
    return out


def build_parser() -> argparse.ArgumentParser:
    from .. import agent  # noqa: F401  (importing the package fills the catalogue)

    p = argparse.ArgumentParser(
        prog="kimbim", description="NicBim: versioned IFC projects and agent tools.",
        epilog="`kimbim <group> --help` lists a group's commands, `kimbim <group> <verb> --help` one command.")
    _add_globals(p, True)
    top = p.add_subparsers(dest="group", metavar="<group>", required=True)
    verbs: dict[str, argparse._SubParsersAction] = {}

    def group(name: str) -> argparse._SubParsersAction:
        if name not in verbs:
            gp = top.add_parser(name, help=GROUP_HELP.get(name, name), description=GROUP_HELP.get(name, name))
            verbs[name] = gp.add_subparsers(dest="verb", metavar="<verb>", required=True)
        return verbs[name]

    for name, t in TOOLS.items():
        if name.startswith("_") or name == "script.run":  # `kimbim script run` below does both
            continue
        g, verb = name.split(".", 1)
        if name == "versions.save":
            verb = "save_version"  # the people command `versions save FILE -m M` already owns that verb
        lp = group(g).add_parser(verb.replace("_", "-"), help=_h(_first_sentence(t.description)),
                                 description=t.description)
        props = t.params.get("properties", {})
        dests = {}
        for prop, schema in props.items():
            dests["p_" + prop] = prop
            boolean = _types(schema) == {"boolean"}
            lp.add_argument(_option(prop), dest="p_" + prop, default=argparse.SUPPRESS,
                            required=prop in t.params.get("required", ()), nargs="?" if boolean else None,
                            const="true" if boolean else None, metavar="true|false" if boolean else prop.upper(),
                            help=_h(schema.get("description", "")))
        _add_globals(lp, False, frozenset({"task"} if "task" in props else ()))
        lp.set_defaults(handler=_tool_command, tool=name, dests=dests)
    _people(group, top)
    from .. import nicgit as _nicgit

    _nicgit.add_commands(top, _add_globals)
    return p


def tool_args(ns: argparse.Namespace) -> dict:
    """The tool's arguments from a parsed command line (only the parameters that were given)."""
    schema = TOOLS[ns.tool].params["properties"]
    try:
        return {prop: parse_value(getattr(ns, dest), schema[prop]) for dest, prop in ns.dests.items() if hasattr(ns, dest)}
    except ValueError as e:
        raise UsageError(str(e)) from None


# ---------------------------------------------------------------- running a tool

class UsageError(Exception):
    pass


def discover(project: str | None) -> str:
    """--project, else the current folder when it has `.kimbim` or exactly one `.nic`."""
    if project:
        return str(pathlib.Path(project))
    here = pathlib.Path.cwd()
    if (here / ".kimbim").is_dir():
        return str(here)
    nics = sorted(here.glob("*.nic"))
    if len(nics) == 1:
        return str(nics[0])
    raise UsageError(messages.text("cli_no_project"))


def _tool_command(ns) -> int:
    return _call(ns, ns.tool, tool_args(ns))


def _call(ns, name: str, args: dict) -> int:
    project = discover(ns.g_project)
    task = ns.g_task or os.environ.get("KIMBIM_TASK", "")
    session = getattr(ns, "g_session", "") or os.environ.get("KIMBIM_SESSION", "")
    if ns.g_no_worker:
        envelope = _run_in_process(project, name, args, ns.g_client, task, session)
    else:
        envelope = _client.request(project, name, args, client=ns.g_client, task=task, session=session)
    return _report(name, envelope, ns.g_json, args)


def _run_in_process(project: str, name: str, args: dict, client: str, task: str, session_id: str = "") -> dict:
    from .worker import _stop  # parks an open task, saves, closes: what the worker does when it ends

    try:
        session = Session.open(project, client, session_id)
    except AgentError as ex:
        return ex.envelope()
    except Exception as ex:  # noqa: BLE001  (an agent sees an error, not a traceback)
        return AgentError("bridge_error", hint=str(ex)).envelope()
    try:
        session.tasks.resume(client, task)
        envelope = call_tool(session, name, args, client=client, task_id=task)
        implicit = session.tasks.implicit_task()
        if envelope.get("ok") and implicit:  # a write that started its own task: finish it so it is saved
            done = call_tool(session, "task.finish", {"summary": f"kimbim {name.replace('.', ' ')}"},
                             client=client, task_id=implicit)
            if done.get("ok"):
                envelope.setdefault("changes", {})["task"] = done["result"]["task"]
            else:  # the write is made: the error says so, with the write's result
                error = dict(done["error"])
                error["details"] = {**error.get("details", {}), "write": {
                    k: envelope[k] for k in ("result", "changes") if k in envelope}}
                return {"ok": False, "error": error}
        return envelope
    finally:
        _stop(session)


# ---------------------------------------------------------------- output

def _t(code: str, **fmt) -> str:
    return messages.text(code, **fmt)


def _brief(v) -> str:
    if isinstance(v, list):
        return _t("sum_items", n=len(v))
    if isinstance(v, dict):
        return "{" + ", ".join(list(v)[:6]) + (", ..." if len(v) > 6 else "") + "}"
    return str(v)


def _kind_of(envelope: dict, n: int) -> str:
    """"windows" when n of the modified elements are labelled Window..."""
    words: dict[str, int] = {}
    for m in (envelope.get("changes") or {}).get("modified", ()):
        word = (m.get("label") or "").split(" ", 1)[0].lower()
        if word:
            words[word] = words.get(word, 0) + 1
    hit = next((w for w, c in words.items() if c == n), None)
    return hit + ("" if hit.endswith("s") else "s") if hit else "elements"


def _dry(envelope: dict) -> bool:
    return bool((envelope.get("changes") or {}).get("dry_run"))


def _sum_dimensions(envelope, args):
    n = envelope["result"]["changed"]
    what = ", ".join(f"{k} {args[k]}" for k in ("width", "height", "sill", "length") if k in args)
    selector = args.get("elements")
    if isinstance(selector, str):
        try:
            selector = json.loads(selector)
        except ValueError:
            selector = None
    kind = selector.get("kind") if isinstance(selector, dict) else None
    if isinstance(kind, str) and kind.strip():  # the edit names a kind: hosts that changed too do not rename it
        word = kind.strip().lower()
        kind = word if word.endswith("s") else word + "s"
    else:
        kind = _kind_of(envelope, n)
    return _t("sum_dims_would" if _dry(envelope) else "sum_dims", n=n, kind=kind, what=what)


def _sum_count(code: str, key: str = "elements"):
    def summary(envelope, args):
        return _t(code + ("_would" if _dry(envelope) else ""), n=envelope["result"][key],
                  name=args.get("name", ""))
    return summary


def _sum_create(kind: str):
    def summary(envelope, args):
        if _dry(envelope):
            return _t("sum_created_would", kind=kind)
        return _t("sum_created", kind=kind, guid=envelope["result"]["guids"][0])
    return summary


def _sum_task_start(envelope, args):
    r = envelope["result"]
    return _t("sum_task_started", title=r["title"], id=r["id"], mode=r["mode"])


def _sum_task_finish(envelope, args):
    r = envelope["result"]["task"]
    return _t("sum_task_finished", title=r["title"], id=r["id"], status=r["status"])


def _sum_diff(envelope, args):
    r = envelope.get("result") or {}
    changes = r.get("changes") or {k: r.get(k) or [] for k in ("added", "modified", "removed")}
    lines = [f"{len(changes.get('added', ()))} added, {len(changes.get('modified', ()))} modified, "
             f"{len(changes.get('removed', ()))} removed"]
    if r.get("settings"):
        lines.append("project settings changed")
    if r.get("other"):
        lines.append(f"{r['other']} other record(s) (relationships, types, styles)")
    for cls, counts in (r.get("categories") or {}).items():
        lines.append(f"  {cls}: {counts.get('added', 0)} added, {counts.get('modified', 0)} modified, "
                     f"{counts.get('removed', 0)} removed")
    by_guid = {d["guid"]: d for d in r.get("details", ())}
    for kind, symbol in (("added", "+"), ("modified", "~"), ("removed", "-")):
        for item in (changes.get(kind) or [])[:MAX_LINES]:
            detail = by_guid.get(item.get("guid"), {})
            name = f" {item['name']!r}" if item.get("name") else ""
            level = f"  ({detail['level']})" if detail.get("level") else ""
            lines.append(f"  {symbol} {item['type']}{name}  [{item['guid']}]{level}")
            for attr in detail.get("attributes", ()):
                lines.append(f"      {attr['name']}: {attr['old']!r} -> {attr['new']!r}")
            for prop in detail.get("properties", ()):
                lines.append(f"      {prop['pset']}.{prop['property']}: {prop['old']!r} -> {prop['new']!r}")
    return "\n".join(lines)


# A one-line summary for the main tools: fn(envelope, args) -> text. Others use the generic line.
SUMMARIES = {
    "versions.diff": _sum_diff,
    "elements.set_dimensions": _sum_dimensions,
    "elements.rename": _sum_count("sum_renamed"),
    "elements.move": _sum_count("sum_moved"),
    "elements.delete": _sum_count("sum_deleted", "requested"),
    "task.start": _sum_task_start,
    "task.finish": _sum_task_finish,
    "snapshot.take": lambda envelope, args: _t("sum_snapshot", path=envelope["result"]["path"]),
    **{"create." + k: _sum_create(k) for k in ("wall", "slab", "column", "beam", "opening", "room")},
}


def summarize(name: str, envelope: dict, args: dict | None = None) -> str:
    """One line for a person: the tool's own summary, else the counts in `changes`, else the result's keys."""
    args = args or {}
    result, changes = envelope.get("result"), envelope.get("changes")
    if name == "versions.log" and isinstance(result, dict):
        return "\n".join(f"{v['short']}  {v['author']}  {(v['message'].strip().splitlines() or [''])[0]}"
                         for v in result["versions"]) or _t("cli_no_versions")
    if name in SUMMARIES:
        try:
            return SUMMARIES[name](envelope, args)
        except (KeyError, TypeError, IndexError):
            pass  # an unexpected result shape: the generic line
    if changes is not None:
        counts = [_t("sum_" + k, n=len(changes[k])) for k in ("added", "modified", "removed") if changes.get(k)]
        if not counts:
            return _t("sum_no_changes")
        what = ", ".join(counts)
        line = _t("sum_would", what=what) if changes.get("dry_run") else _t("sum_changed", what=what)
        task = changes.get("task")
        return line + (_t("sum_task", id=task["id"], status=task["status"]) if task else "")
    if isinstance(result, dict) and result:
        return ", ".join(f"{k}: {_brief(v)}" for k, v in result.items())
    if isinstance(result, list):
        return _t("sum_items", n=len(result))
    return _t("sum_ok") if result in (None, "", {}) else str(result)


def _error_lines(error: dict) -> None:
    print(_t("cli_error", message=error.get("message", "failed")), file=sys.stderr)
    if error.get("hint"):
        print(f"  {error['hint']}", file=sys.stderr)


def _report(name: str, envelope: dict, as_json: bool, args: dict | None = None) -> int:
    if as_json:
        print(json.dumps(envelope, ensure_ascii=False, indent=1, default=str))
        return 0 if envelope.get("ok") else 1
    if not envelope.get("ok"):
        error = envelope.get("error") or {}
        write = (error.get("details") or {}).get("write")
        if write:  # the write is made but its task did not finish: say what it did, then the error
            print(summarize(name, {"ok": True, **write}, args))
        _error_lines(error)
        return 1
    print(summarize(name, envelope, args))
    for w in envelope.get("warnings", ()):
        print(_t("cli_warning", message=w), file=sys.stderr)
    return 0


# ---------------------------------------------------------------- people commands (agents never get these)

def _print_changes(changes: Changes, as_json: bool = False):
    if as_json:
        data = {k: [vars(c) for c in changes.of(k)] for k in ("added", "modified", "removed")}
        print(json.dumps(data, ensure_ascii=False, indent=1))
        return
    print(f"{len(changes.added)} added, {len(changes.modified)} modified, {len(changes.removed)} removed")
    for c in changes.items[:MAX_LINES]:
        name = f" {c.name!r}" if c.name else ""
        print(f"  {SYMBOL[c.kind]} {c.ifc_type}{name}  [{c.key}]")
    if len(changes.items) > MAX_LINES:
        print(f"  ... {len(changes.items) - MAX_LINES} more (use --json for all)")


def _people(group, top) -> None:
    def leaf(name_group: str, name: str, handler, **kw) -> argparse.ArgumentParser:
        lp = group(name_group).add_parser(name, **kw)
        _add_globals(lp, False)
        lp.set_defaults(handler=handler)
        return lp

    s = leaf("project", "init", _init, help="make a folder a NicBim project", description="Make a folder a NicBim project.")
    s.add_argument("dir", nargs="?")
    s = leaf("project", "new", _new, help="start a new project from scratch, with its first version",
             description="Create a new NicBim project (D424): a versioned folder, or a .nic file when PATH ends in "
                         ".nic, with site, building and a first level. With --lat/--lon it is georeferenced (IfcSite "
                         "reference, map conversion in a projected CRS, true north).")
    s.add_argument("dir", nargs="?", help="a new or empty folder, or a .nic file (default: --project)")
    s.add_argument("--name", default="", help="the project's name (title blocks)")
    s.add_argument("--number", default="", help="the project number (title blocks)")
    s.add_argument("--client-name", default="", help="the client (title blocks)")
    s.add_argument("--address", default="", help="street and number")
    s.add_argument("--town", default="")
    s.add_argument("--country", default="")
    s.add_argument("--schema", default="IFC4", choices=("IFC4", "IFC4X3"))
    s.add_argument("--lat", type=float, help="latitude, decimal degrees (south negative)")
    s.add_argument("--lon", type=float, help="longitude, decimal degrees (west negative)")
    s.add_argument("--elevation", type=float, default=0.0, help="metres above sea level of the project's zero")
    s.add_argument("--north", type=float, default=0.0,
                   help="degrees the building's +Y axis is turned clockwise from true north")
    s.add_argument("--crs", default="auto", help="auto (UTM of the longitude), EPSG:5382 (Uruguay), EPSG:327zz...")
    s.add_argument("--agent-changes", default="option", choices=("option", "direct", "agent_decides"),
                   help="where an AI agent's changes go: a design option to review (default), straight into the "
                        "model, or the agent decides")
    s.add_argument("-m", "--message", default="New project")
    s.add_argument("--level", action="append", default=[], metavar="NAME=ELEVATION",
                   help="levels to add, e.g. \"Planta alta=3\" (repeatable; metres). The first level is renamed "
                        "to the first NAME when its elevation is 0")
    s = leaf("versions", "save", _save, help="save a new version (of an IFC file, or of the open project)",
             description="Save a new version. With FILE, that IFC file becomes the version; without, the project's "
                         "working model (the project must not be open in a worker or the app).")
    s.add_argument("file", nargs="?")
    s.add_argument("-m", "--message", required=True)
    s = leaf("versions", "status", _status, help="show what saving an IFC file would change")
    s.add_argument("file")
    s = leaf("versions", "import", _reconciled, help="re-import an IFC, matching its objects to the project (people only)",
             description="Re-import an IFC whose GlobalIds may have changed: match its objects to the project's by "
                         "GlobalId, Tag and (with --accept-heuristic) similarity, then save the result as an "
                         "ordinary version. --dry-run only prints the reconciliation report.")
    s.add_argument("file")
    s.add_argument("-m", "--message", required=True)
    s.add_argument("--accept-heuristic", action="store_true",
                   help="apply the heuristic matches too (review them in the report first)")
    s.add_argument("--dry-run", action="store_true", help="print the report and save nothing")
    s.add_argument("--report", metavar="OUT", help="also write the report as JSON")
    s = leaf("versions", "remotes", _remotes, help="list, add or remove Git remotes (people only)")
    s.add_argument("--add", metavar="NAME=URL", help="add or update a remote")
    s.add_argument("--remove", metavar="NAME", help="remove a remote")
    s = leaf("versions", "push", _push, help="push the current option to a Git remote (people only)")
    s.add_argument("remote", nargs="?", default="origin")
    s.add_argument("--branch", default="", help="the branch (default: the current option)")
    s = leaf("versions", "pull", _pull, help="pull the current option from a Git remote (people only)")
    s.add_argument("remote", nargs="?", default="origin")
    s.add_argument("--branch", default="", help="the branch (default: the current option)")
    s.add_argument("--merge", action="store_true",
                   help="combine a diverged remote through NicBim's record merge instead of refusing")
    s = leaf("versions", "show", _show, help="print one canonical record")
    s.add_argument("key")
    s.add_argument("--rev", default="HEAD")
    s = leaf("versions", "branch", _branch, help="list or create design options (branches)")
    s.add_argument("name", nargs="?")
    s.add_argument("--rev", default="HEAD")
    s = leaf("versions", "switch", _switch, help="switch to a design option (branch)")
    s.add_argument("name")
    s = leaf("versions", "tag", _tag, help="list, set or delete milestones (annotated tags)")
    s.add_argument("name", nargs="?")
    s.add_argument("-m", "--message", default="")
    s.add_argument("--rev", default="HEAD")
    s.add_argument("--delete", action="store_true")
    s = leaf("versions", "merge", _merge, help="combine another design option into the current one (people only)")
    s.add_argument("option")
    s.add_argument("-m", "--message", default="")
    s.add_argument("--resolve", action="append", default=[], metavar="CONFLICT=CHOICE",
                   help="a conflict's choice (ours, theirs, or one of its options); repeatable")
    s = leaf("versions", "export-dxf", _export_dxf, help="write a version's drawings and sheets as DXF")
    s.add_argument("out", help="a folder, or a .dxf file for one drawing or sheet")
    s.add_argument("--rev", default="HEAD")
    s.add_argument("--force", action="store_true")
    s.add_argument("--drawing", action="append", default=[], metavar="NAME",
                   help="a drawing to export, by name (repeatable; default every drawing and sheet)")
    s.add_argument("--sheet", action="append", default=[], metavar="NUMBER", help="a sheet to export, by number (repeatable)")
    s.add_argument("--layers", choices=("layer", "kind"), default="layer", help="layers by NicBim layer (default) or by element kind")
    s.add_argument("--purpose", default="", help="the purpose (pens, visibility) to draw with")
    s = leaf("versions", "export-dwg", _export_dwg, help="write a version's drawings and sheets as DWG (people only)",
             description="Like export-dxf, then LibreDWG's dxf2dwg (or KIMBIM_DXF2DWG). Needs the `dwg` pixi "
                         "environment or a converter on PATH.")
    s.add_argument("out", help="a folder, or a .dwg file for one drawing or sheet")
    s.add_argument("--rev", default="HEAD")
    s.add_argument("--force", action="store_true")
    s.add_argument("--drawing", action="append", default=[], metavar="NAME")
    s.add_argument("--sheet", action="append", default=[], metavar="NUMBER")
    s.add_argument("--layers", choices=("layer", "kind"), default="layer")
    s.add_argument("--purpose", default="")
    s = leaf("script", "run", _script_run, help="run a Python script on the project, or on an IFC model offline (D92)",
             description="With MODEL: a batch job on that IFC file, offline: the script runs in the console's namespace "
                         "(ifc, selection(), bridge...) and the changed model is written back. Without MODEL: the "
                         "script runs on the project like the script.run tool (needs agent_scripts on; as a task).")
    s.add_argument("script", help="the Python script to run")
    s.add_argument("model", nargs="?", help="the IFC model it edits (omit to run on the project)")
    s.add_argument("-o", "--out", default="", help="write the changed model here (default: the model, in place)")
    s.add_argument("--select", action="append", default=[], metavar="GLOBALID",
                   help="elements the script sees as the selection (repeatable)")
    s.add_argument("--dry-run", action="store_true", help="on a project: report what would change, then roll it back")
    s = leaf("sessions", "list", _sessions_list, help="list stored sessions for the project",
             description="List the stored conversations (id, status, title). They live in the app's data folder, "
                         "not in the project.")
    s.add_argument("--all", action="store_true", help="include archived sessions")
    s = leaf("sessions", "new", _sessions_new, help="start a stored session",
             description="Start a stored conversation: a branch agent/<slug> and, for a folder project, its own "
                         "worktree. Prints the session id.")
    s.add_argument("title", nargs="?")
    s.add_argument("--provider", default="")
    s.add_argument("--model", default="")
    s = leaf("sessions", "show", _sessions_show, help="show a session and its transcript")
    s.add_argument("id")
    s = leaf("sessions", "rename", _sessions_rename, help="rename a session")
    s.add_argument("id")
    s.add_argument("title")
    s = leaf("sessions", "archive", _sessions_archive, help="archive a session (it cannot write)")
    s.add_argument("id")
    s = leaf("sessions", "restore", _sessions_restore, help="restore an archived session")
    s.add_argument("id")
    s = leaf("sessions", "delete", _sessions_delete, help="delete a session's transcript and worktree")
    s.add_argument("id")
    s.add_argument("--confirm", action="store_true", help="also delete a proposal that is waiting for review")
    s.add_argument("--branch", action="store_true", help="also delete its design option (branch)")
    s = leaf("sessions", "fork", _sessions_fork, help="copy a session to try another answer")
    s.add_argument("id")
    s.add_argument("--title", default="")
    s = leaf("studio", "start", _studio_start, help="start a studio agent on a brief",
             description="Start a long-running studio agent (D423) on the project: it plans, builds, draws and "
                         "delivers while you work in the app, and keeps running (waiting for you) when it has done "
                         "what it was asked. Prints the session id. Detached unless --foreground.")
    s.add_argument("brief", nargs="?", default="", help="the brief as text, or @FILE to read it from a file")
    s.add_argument("--title", default="")
    s.add_argument("--provider", default="", help="anthropic or openai (default: the app's Assistant preference)")
    s.add_argument("--model", default="")
    s.add_argument("--effort", default="high", choices=("low", "medium", "high", "xhigh", "max"))
    s.add_argument("--base-url", default="")
    s.add_argument("--foreground", action="store_true", help="run in this terminal (Ctrl+C stops it)")
    s.add_argument("--exit-when-done", action="store_true", help="end when the agent stops asking for tools")
    for verb, text_help in (("say", "tell the agent something (it reads it before its next step)"),
                            ("task", "a small task; a helper does it while the agent carries on")):
        s = leaf("studio", verb, _studio_send, help=text_help)
        s.add_argument("id")
        s.add_argument("text", nargs="+")
        s.set_defaults(kind=verb)
    for verb, help_text in (("pause", "pause the agent after its current step"),
                            ("stop", "stop the agent after its current step")):
        s = leaf("studio", verb, _studio_send, help=help_text)
        s.add_argument("id")
        s.set_defaults(kind=verb, text=[])
    s = leaf("studio", "resume", _studio_resume, help="resume a paused agent, or restart a stopped one",
             description="A paused agent continues; a stopped one is started again from its plan, notes and summary.")
    s.add_argument("id")
    s.add_argument("--foreground", action="store_true")
    s = leaf("studio", "status", _studio_status, help="show a studio agent's state, plan and notes")
    s.add_argument("id")
    s = leaf("studio", "log", _studio_log, help="print a studio agent's transcript")
    s.add_argument("id")
    s.add_argument("--follow", "-f", action="store_true", help="keep printing as it works (Ctrl+C to leave)")
    s.add_argument("--last", type=int, default=40, help="how many entries to show first (default 40)")
    leaf("studio", "list", _studio_list, help="list studio agents of the project")
    sp = top.add_parser("serve", help=GROUP_HELP["serve"], description=GROUP_HELP["serve"])
    sp.add_argument("project")
    sp.add_argument("--session", default="", help="a stored session: keep its worktree open")
    sp.add_argument("--idle", type=float, default=None, help="seconds without a request before exiting")
    sp.set_defaults(handler=_serve)
    only_project = frozenset({"json", "no-worker", "task", "client", "session"})
    mp = top.add_parser("mcp", help=GROUP_HELP["mcp"], description=GROUP_HELP["mcp"] + " (stdio). Without --project, "
                        "every tool call names its project.")
    _add_globals(mp, False, only_project,
                 project_help="the project: a folder, .nic or .ifc (default: none; every tool call names it)")
    mp.add_argument("--session", default="", metavar="ID", help="a stored session to work in")
    mp.set_defaults(handler=_mcp)
    st = top.add_parser("setup", help=GROUP_HELP["setup"],
                        description="Write the AI client's configuration for `kimbim mcp`, or open .nic/.ifc "
                                    "files with the app (associations).")
    st.add_argument("client", choices=("claude-desktop", "claude-code", "opencode", "associations"))
    st.add_argument("--print", dest="print_only", action="store_true",
                    help="print the configuration (for claude-code, the `claude mcp add` line) instead of writing it")
    st.add_argument("--exe", default="", help="associations: the kimbim-app executable (default: KIMBIM_APP or PATH)")
    st.add_argument("--remove", action="store_true", help="associations: remove the file associations")
    _add_globals(st, False, only_project)
    st.set_defaults(handler=_setup)
    ins = top.add_parser("install", help="install the portable NicBim build for this user",
                         description="Copy dist/NicBim to the user's application folder, write an install marker "
                                     "and associate .nic/.ifc. No administrator is needed.")
    ins.add_argument("--source", default="", help="the packaged build (default: dist/NicBim)")
    ins.add_argument("--dest", default="", help="where to install (default: the user's application folder)")
    ins.add_argument("--force", action="store_true", help="replace an existing NicBim installation")
    ins.add_argument("--dry-run", action="store_true", help="print the actions without changing anything")
    ins.add_argument("--no-associations", action="store_true", help="do not change .nic/.ifc associations")
    ins.set_defaults(handler=_install)
    uni = top.add_parser("uninstall", help="remove a NicBim installation and its associations",
                         description="Remove an installation this tool made (a folder without its marker is refused).")
    uni.add_argument("--dest", default="", help="the installation folder (default: the user's application folder)")
    uni.add_argument("--dry-run", action="store_true", help="print the actions without changing anything")
    uni.set_defaults(handler=_uninstall)
    sg = top.add_parser("sign", help="code-sign the packaged app with your certificate",
                        description="Sign kimbim-app with a .pfx/.p12 certificate (signtool on Windows, "
                                    "osslsigncode on Linux). The password can come from KIMBIM_SIGN_PASSWORD.")
    sg.add_argument("--exe", default="", help="the app executable (default: dist/NicBim's)")
    sg.add_argument("--certificate", default="", help="the .pfx/.p12 certificate (required)")
    sg.add_argument("--password", default=None, help="certificate password (prefer KIMBIM_SIGN_PASSWORD)")
    sg.add_argument("--timestamp", default="http://timestamp.digicert.com", help="RFC 3161 timestamp URL")
    sg.add_argument("--tool", default="", help="signtool/osslsigncode path (default: PATH)")
    sg.add_argument("--verify", action="store_true", help="verify the signature after signing")
    sg.add_argument("--dry-run", action="store_true", help="print the command without signing")
    sg.set_defaults(handler=_sign)
    hp = top.add_parser("help", help=GROUP_HELP["help"], description=GROUP_HELP["help"] + ".")
    hp.add_argument("--markdown", action="store_true", help="print the agent tools as a Markdown table")
    hp.set_defaults(handler=_help)


def _init(ns) -> int:
    target = pathlib.Path(ns.dir or ns.g_project or ".")
    Project.init(target)
    print(f"Initialized NicBim project in {target.resolve()}")
    return 0


def _new(ns) -> int:
    """A new project from the engine's template, saved as its first version: a folder, or a .nic file. With a latitude and a
    longitude it is on the map."""
    from .. import app_bridge as B
    from .. import authoring as A
    from .. import documents as D
    from .. import levels as L
    from .. import settings as S
    from .. import sheets as SH
    from .. import site as SITE

    target = pathlib.Path(ns.dir or ns.g_project or ".").resolve()
    nic = target.suffix.lower() == ".nic"
    if nic and target.exists():
        raise KimbimError(f"{target} exists")
    if not nic and target.exists() and any(target.iterdir()):
        raise KimbimError(f"{target} is not empty")
    if (ns.lat is None) != (ns.lon is None):
        raise KimbimError("give both --lat and --lon")

    def check(out: str) -> dict:
        data = json.loads(out)
        if data.get("ok") is False or ("ok" not in data and data.get("error")):
            raise KimbimError(data.get("error") or "could not start the project")
        return data

    located = None
    try:
        check(A.new_project(ns.name or target.stem, ns.schema))
        check(S.set_project_settings(json.dumps({"agent_changes": ns.agent_changes})))
        info = {k: v for k, v in (("number", ns.number), ("name", ns.name), ("client", ns.client_name),
                                  ("address", ns.address)) if v}
        if info:
            check(SH.set_project_info(json.dumps(info)))
        if ns.lat is not None:
            located = check(SITE.locate(json.dumps({
                "latitude": ns.lat, "longitude": ns.lon, "elevation": ns.elevation, "north": ns.north, "crs": ns.crs,
                "address": ns.address, "town": ns.town, "country": ns.country})))
        for i, spec in enumerate(ns.level):
            name, _, elevation = spec.partition("=")
            try:
                z = float(elevation or 0)
            except ValueError:
                raise KimbimError(f"not a level: {spec} (NAME=ELEVATION)") from None
            first = B._model.by_type("IfcBuildingStorey")[0]
            if i == 0 and abs(z) < 1e-9:
                check(L.rename_storey(first.GlobalId, name.strip()))
            else:
                check(A.add_storey(name.strip(), z))  # metres
        target.parent.mkdir(parents=True, exist_ok=True)
        check((D.save_as_nic if nic else D.save_as_folder)(str(target), ns.message))
        out = {"ok": True, "project": str(target), "schema": ns.schema, "message": ns.message,
               "levels": [s.Name for s in B._model.by_type("IfcBuildingStorey")]}
    finally:
        D.close_document()  # nothing stays open or locked
        B._model = None
    if not nic:
        proj = Project.open(target)
        out.update(branch=proj.current_branch(), id=proj.log(proj.current_branch(), 1)[0].id)
    if located:
        out.update({k: located.get(k) for k in ("crs", "eastings", "northings")})
    if getattr(ns, "g_json", False):
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print(f"[{out['branch']} {out['id'][:10]}] {ns.message}" if not nic else f"{ns.message}: {target}")
        if located:
            print(f"{out['crs']} E {out['eastings']} N {out['northings']}")
    return 0


def _save(ns) -> int:
    if ns.file:
        proj = Project.open(discover(ns.g_project))
        cid, changes = proj.commit(ns.file, ns.message)
        print(f"[{proj.current_branch()} {cid[:10]}] {ns.message}")
        _print_changes(changes)
        return 0
    from .. import versioning as V
    from .worker import _stop

    session = Session.open(discover(ns.g_project), ns.g_client)
    try:
        out = json.loads(V.save_version(ns.message))
        if not out.get("ok"):
            raise KimbimError(out.get("error", "could not save the version"))
        print(f"[{out.get('option', '')} {str(out.get('id', ''))[:10]}] {ns.message}".replace("[ ", "["))
    finally:
        _stop(session)
    return 0


def _status(ns) -> int:
    changes = Project.open(discover(ns.g_project)).status(ns.file)
    _print_changes(changes) if changes else print("no changes")
    return 0


def _reconciled(ns) -> int:
    proj = Project.open(discover(ns.g_project))
    report = proj.import_ifc(ns.file, ns.message, accept_heuristic=ns.accept_heuristic, dry_run=ns.dry_run)
    if ns.report:
        pathlib.Path(ns.report).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    if ns.g_json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 0
    counts = report["counts"]
    print(f"Matched by GlobalId   {counts['globalid']}")
    print(f"Matched by Tag        {counts['tag']}")
    if counts["heuristic_review"]:
        print(f"Heuristic (review)    {counts['heuristic_review']}  (pass --accept-heuristic to apply them)")
    elif counts["heuristic"]:
        print(f"Heuristic (applied)   {counts['heuristic']}")
    print(f"Unmatched -> new      {counts['new']}")
    print(f"Missing -> deleted    {counts['deleted']}")
    if counts["skipped"]:
        print(f"Moved GlobalIds       {counts['changed']}  ({counts['skipped']} kept: the id is still used)")
    else:
        print(f"Moved GlobalIds       {counts['changed']}")
    print(f"Identity kept         {report['identity_rate'] * 100:.1f}%")
    if ns.dry_run:
        print("(dry run: nothing was saved)")
    else:
        print(f"[{proj.current_branch()} {report['id'][:10]}] {ns.message}")
    return 0


def _remotes(ns) -> int:
    proj = Project.open(discover(ns.g_project))
    if ns.add:
        name, _, url = ns.add.partition("=")
        if not url:
            raise UsageError("--add takes NAME=URL")
        proj.add_remote(name, url)
    if ns.remove:
        proj.remove_remote(ns.remove)
    for remote in proj.remotes():
        print(f"{remote['name']}  {remote['url']}")
    return 0


def _push(ns) -> int:
    proj = Project.open(discover(ns.g_project))
    result = proj.push(ns.remote, ns.branch)
    print(f"pushed {result['branch']} to {result['remote']} ({result['url']})")
    return 0


def _pull(ns) -> int:
    proj = Project.open(discover(ns.g_project))
    result = proj.pull(ns.remote, ns.branch, merge=ns.merge)
    print(f"pulled {result['branch']} from {result['remote']} ({result['status']}, {result['head'][:10]})")
    return 0


def _show(ns) -> int:
    print(json.dumps(Project.open(discover(ns.g_project)).show(ns.key, ns.rev), ensure_ascii=False, indent=1, sort_keys=True))
    return 0


def _branch(ns) -> int:
    proj = Project.open(discover(ns.g_project))
    if ns.name:
        proj.create_branch(ns.name, ns.rev)
        print(f"created design option {ns.name}")
    else:
        current = proj.current_branch()
        for b in proj.branches():
            print(f"{'*' if b == current else ' '} {b}")
    return 0


def _switch(ns) -> int:
    Project.open(discover(ns.g_project)).switch(ns.name)
    print(f"switched to {ns.name}")
    return 0


def _tag(ns) -> int:
    proj = Project.open(discover(ns.g_project))
    if ns.name and ns.delete:
        proj.delete_tag(ns.name)
        print(f"deleted milestone {ns.name}")
    elif ns.name:
        proj.tag(ns.name, ns.message, ns.rev)
        print(f"milestone {ns.name} on {proj.repo.resolve(ns.rev)[:10]}")
    else:
        for t in proj.tags():
            first_line = (t.message.strip().splitlines() or [""])[0]
            print(f"{t.name}  {t.target[:10]}  {first_line}")
    return 0


def _merge(ns) -> int:
    proj = Project.open(discover(ns.g_project))
    resolutions = dict(r.rsplit("=", 1) for r in ns.resolve if "=" in r)
    message = ns.message or f"Combine {ns.option} into {proj.current_branch()}"
    try:
        cid = proj.merge(ns.option, message, resolutions)
    except MergeConflicts as e:
        conflicts = [c.to_dict() for c in e.result.conflicts if c.id in e.result.unresolved]
        if ns.g_json:
            print(json.dumps(conflicts, ensure_ascii=False, indent=1, default=str))
        else:
            print(f"{len(conflicts)} conflict(s); choose with --resolve ID=CHOICE:")
            for c in conflicts:
                what = c["attribute"] or ""
                if c["property"]:
                    what += f"[{c['property']}]"
                print(f"  {c['id']}  {c['kind']}  {c['ifc_type']} {c['name']!r} {what}  options: {', '.join(c['options'])}")
                if c["kind"] in ("attribute", "property", "class"):
                    print(f"      base {json.dumps(c['base'], default=str)[:80]}  ours {json.dumps(c['ours'], default=str)[:80]}"
                          f"  theirs {json.dumps(c['theirs'], default=str)[:80]}")
        return 1
    print(f"[{proj.current_branch()} {cid[:10]}] {message}")
    return 0


def _export_dwg(ns) -> int:
    """Drawings and sheets of a version as DWG files: DXF first, then LibreDWG's dxf2dwg."""
    import tempfile

    from .. import app_bridge, dwg, dxf

    if not dwg.available() or dwg.from_dxf_tool() is None:
        raise KimbimError(dwg.error())
    proj = Project.open(discover(ns.g_project))
    with tempfile.TemporaryDirectory(prefix="kimbim-dwg-") as tmp:
        ifc = proj.export(pathlib.Path(tmp) / "version.ifc", ns.rev, overwrite=True, one_owner=True)
        opened = json.loads(app_bridge.open_model(str(ifc)))
    if not opened.get("ok"):
        raise KimbimError(opened.get("error", "could not open the version"))
    targets = json.loads(dxf.dxf_targets())
    by_name = {d["name"]: d["guid"] for d in targets["drawings"]}
    numbers = {s["number"] for s in targets["sheets"]}
    missing = [n for n in ns.drawing if n not in by_name] + [n for n in ns.sheet if n not in numbers]
    if missing:
        raise KimbimError(f"no drawing or sheet called {', '.join(missing)} in {ns.rev}")
    items = [{"drawing": by_name[n]} for n in ns.drawing] + [{"sheet": n} for n in ns.sheet]
    if not items:
        items = [{"drawing": d["guid"]} for d in targets["drawings"]] + [{"sheet": s["number"]} for s in targets["sheets"]]
    if not items:
        raise KimbimError(f"{ns.rev} has no drawings or sheets")
    options = json.dumps({"layers": ns.layers, "purpose": ns.purpose or None})
    out = pathlib.Path(ns.out)
    with tempfile.TemporaryDirectory(prefix="kimbim-dwg-out-") as tmp:
        folder = out if out.suffix.lower() != ".dwg" else pathlib.Path(tmp)
        folder.mkdir(parents=True, exist_ok=True)
        files = []
        for item in items:
            key = item.get("drawing") or item.get("sheet")
            made = pathlib.Path(tmp) / "one.dxf"
            r = json.loads(dxf.export_drawing_dxf(key, str(made), options) if "drawing" in item
                           else dxf.export_sheet_dxf(key, str(made), options))
            if not r.get("ok"):
                raise KimbimError(r.get("error", "the DXF step failed"))
            name = (dxf.file_name(key) + ".dwg") if "sheet" in item else (dxf.file_name(item["drawing"]) + ".dwg")
            target = pathlib.Path(folder) / name
            dwg.dxf_to_dwg(made, target)
            files.append(str(target))
        if out.suffix.lower() == ".dwg":
            if len(files) != 1:
                raise KimbimError("a .dwg file holds one drawing or sheet; give a folder for more")
            if out.exists() and not ns.force:
                raise KimbimError(f"{out} already exists (use --force to overwrite)")
            pathlib.Path(files[0]).replace(out)
            files = [str(out)]
    for f in files:
        print(f"wrote {f}")
    return 0


def _script_run(ns) -> int:
    if ns.model:
        return _run_script(ns)
    code = pathlib.Path(ns.script).read_text(encoding="utf-8")
    args = {"code": code, **({"dry_run": True} if ns.dry_run else {})}
    return _call(ns, "script.run", args)


def _run_script(ns) -> int:
    """A headless batch job (D92): the script runs in the console's namespace (ifc, selection(), bridge...)
    against the model and the changed model is written back. The person runs it, so there is no task gate."""
    from .. import app_bridge, console

    opened = json.loads(app_bridge.open_model(ns.model))
    if not opened.get("ok"):
        raise KimbimError(opened.get("error", "could not open the model"))
    console.reset()
    result = json.loads(console.console_run_file(ns.script, json.dumps(ns.select)))
    if not result.get("ok"):
        raise KimbimError(result.get("error", "the script could not run"))
    sys.stdout.write(result.get("output", ""))
    if result.get("traceback"):
        print(result["traceback"], file=sys.stderr)
        return 1
    if result.get("edited"):
        out = ns.out or ns.model
        saved = json.loads(app_bridge.save(out))
        if not saved.get("ok"):
            raise KimbimError(saved.get("error", "could not save the model"))
        print(f"wrote {out}")
    return 0


def _export_dxf(ns) -> int:
    """Drawings and sheets of a version as DXF files (D83): the version is written to a temporary IFC,
    opened the way the app opens it, and exported with the built-in graphics (or --purpose)."""
    import tempfile

    from .. import app_bridge, dxf

    proj = Project.open(discover(ns.g_project))
    with tempfile.TemporaryDirectory(prefix="kimbim-dxf-") as tmp:
        ifc = proj.export(pathlib.Path(tmp) / "version.ifc", ns.rev, overwrite=True, one_owner=True)
        opened = json.loads(app_bridge.open_model(str(ifc)))
    if not opened.get("ok"):
        raise KimbimError(opened.get("error", "could not open the version"))
    targets = json.loads(dxf.dxf_targets())
    by_name = {d["name"]: d["guid"] for d in targets["drawings"]}
    numbers = {s["number"] for s in targets["sheets"]}
    missing = [n for n in ns.drawing if n not in by_name] + [n for n in ns.sheet if n not in numbers]
    if missing:
        raise KimbimError(f"no drawing or sheet called {', '.join(missing)} in {ns.rev}")
    items = [{"drawing": by_name[n]} for n in ns.drawing] + [{"sheet": n} for n in ns.sheet]
    if not items:
        items = [{"drawing": d["guid"]} for d in targets["drawings"]] + [{"sheet": s["number"]} for s in targets["sheets"]]
    if not items:
        raise KimbimError(f"{ns.rev} has no drawings or sheets")
    options = json.dumps({"layers": ns.layers, "purpose": ns.purpose or None})
    out = pathlib.Path(ns.out)
    if out.suffix.lower() == ".dxf":
        if len(items) != 1:
            raise KimbimError("a .dxf file holds one drawing or sheet; give a folder for more")
        if out.exists() and not ns.force:
            raise KimbimError(f"{out} already exists (use --force to overwrite)")
        item = items[0]
        r = json.loads(dxf.export_drawing_dxf(item["drawing"], str(out), options) if "drawing" in item
                       else dxf.export_sheet_dxf(item["sheet"], str(out), options))
        files, errors = ([r["path"]], []) if r.get("ok") else ([], [{"item": str(out), "error": r.get("error")}])
    else:
        r = json.loads(dxf.export_dxf(json.dumps(items), str(out), options))
        if "files" not in r:
            raise KimbimError(r.get("error", "export failed"))
        files, errors = r["files"], r["errors"]
    for f in files:
        print(f"wrote {f}")
    for e in errors:
        print(_t("cli_error", message=f"{e['item']}: {e['error']}"), file=sys.stderr)
    return 1 if errors else 0


def _sessions_store(ns):
    from . import sessions as S

    return S, S.Store()


def _sessions_project(ns) -> str:
    return ns.g_project or ""


def _sessions_list(ns) -> int:
    S, store = _sessions_store(ns)
    project = _sessions_project(ns)
    records = store.all(project, include_archived=ns.all)
    if ns.g_json:
        print(json.dumps([r.to_dict() for r in records], ensure_ascii=False, indent=1))
        return 0
    for r in records:
        print(f"{r.id}  {r.status:8}  {r.updated}  {r.title}")
    if not records:
        print(_t("cli_no_sessions"))
    return 0


def _sessions_new(ns) -> int:
    S, store = _sessions_store(ns)
    project = _sessions_project(ns)
    if not project:
        project = discover(None)
    record = store.create(project, ns.title or "", provider=ns.provider, model=ns.model)
    if ns.g_json:
        print(json.dumps(record.to_dict(), ensure_ascii=False, indent=1))
    else:
        print(record.id)
    return 0


def _sessions_show(ns) -> int:
    S, store = _sessions_store(ns)
    record = store.get(ns.id)
    data = {"session": record.to_dict(), "transcript": store.transcript(ns.id)}
    if ns.g_json:
        print(json.dumps(data, ensure_ascii=False, indent=1))
        return 0
    print(f"{record.id}  {record.status}  {record.title}")
    print(f"  project: {record.project}")
    print(f"  branch: {record.branch or '-'}  worktree: {record.worktree or '-'}")
    for entry in data["transcript"]:
        role = entry.get("role", "")
        if role == "tool":
            print(f"  · {entry.get('summary') or entry.get('name', '')}")
        elif entry.get("text"):
            print(f"  {role}: {entry['text']}")
    return 0


def _sessions_rename(ns) -> int:
    S, store = _sessions_store(ns)
    record = store.rename(ns.id, ns.title)
    print(f"{record.id}  {record.title}")
    return 0


def _sessions_archive(ns) -> int:
    S, store = _sessions_store(ns)
    record = store.archive(ns.id)
    print(f"{record.id}  {record.status}")
    return 0


def _sessions_restore(ns) -> int:
    S, store = _sessions_store(ns)
    record = store.restore(ns.id)
    print(f"{record.id}  {record.status}")
    return 0


def _sessions_delete(ns) -> int:
    S, store = _sessions_store(ns)
    out = store.delete(ns.id, confirm=ns.confirm, remove_branch=ns.branch)
    if ns.g_json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


def _sessions_fork(ns) -> int:
    S, store = _sessions_store(ns)
    record = store.fork(ns.id, ns.title)
    if ns.g_json:
        print(json.dumps(record.to_dict(), ensure_ascii=False, indent=1))
    else:
        print(record.id)
    return 0


def _serve(ns) -> int:
    from .worker import main as serve_main

    args = [ns.project]
    if ns.session:
        args += ["--session", ns.session]
    if ns.idle is not None:
        args += ["--idle", str(ns.idle)]
    return serve_main(args)


def _install(ns) -> int:
    from .. import installer

    try:
        result = installer.install(ns.source or None, ns.dest or None, force=ns.force,
                                   dry_run=ns.dry_run, associations=not ns.no_associations)
    except (OSError, ValueError) as e:
        print(_t("cli_error", message=e), file=sys.stderr)
        return 1
    for action in result["actions"]:
        print(action)
    if result["dry_run"]:
        print("dry run: nothing changed")
    else:
        print(f"installed NicBim in {result['path']}")
    return 0


def _uninstall(ns) -> int:
    from .. import installer

    try:
        result = installer.uninstall(ns.dest or None, dry_run=ns.dry_run)
    except (OSError, ValueError) as e:
        print(_t("cli_error", message=e), file=sys.stderr)
        return 1
    for action in result["actions"]:
        print(action)
    print("dry run: nothing changed" if result["dry_run"] else f"removed {result['path']}")
    return 0


def _sign(ns) -> int:
    from .. import installer, signing

    exe = ns.exe
    if not exe:
        try:
            exe = str(installer.app_executable(installer.default_source()))
        except ValueError as e:
            print(_t("cli_error", message=e), file=sys.stderr)
            return 1
    if not ns.certificate:
        print(_t("cli_error", message="give --certificate (a .pfx/.p12 file)"), file=sys.stderr)
        return 1
    try:
        result = signing.plan(exe, ns.certificate, password=ns.password, timestamp=ns.timestamp,
                              tool=ns.tool or None, verify=ns.verify)
        print(result["display"])
        if ns.verify:
            print(result["verify_display"])
        if ns.dry_run:
            print("dry run: nothing signed")
            return 0
        signing.sign(exe, ns.certificate, password=ns.password, timestamp=ns.timestamp,
                     tool=ns.tool or None)
        print(f"signed {exe}")
        if ns.verify:
            signing.verify(exe, tool=ns.tool or None)
            print("signature verified")
    except (OSError, ValueError) as e:
        print(_t("cli_error", message=e), file=sys.stderr)
        return 1
    return 0


def _mcp(ns) -> int:
    from .mcp_server import serve

    return serve(ns.g_project, ns.session)


def _setup(ns) -> int:
    if ns.client == "associations":
        from .. import associations as assoc

        exe = ns.exe or assoc.default_exe()
        try:
            if ns.remove:
                removed = assoc.remove()
                for path in removed:
                    print(f"removed {path}")
                return 0
            if ns.print_only:
                print(assoc.describe(assoc.plan(exe)))
                return 0
            written = assoc.apply(exe)
        except (OSError, ValueError) as e:
            print(_t("cli_error", message=e), file=sys.stderr)
            return 1
        for path in written:
            print(f"wrote {path}")
        print(f".nic and .ifc now open with {exe}")
        return 0

    from . import clients

    try:
        text, written = clients.setup(ns.client, ns.g_project, ns.print_only)
    except (clients.SetupError, OSError) as e:
        print(_t("cli_error", message=e), file=sys.stderr)
        return 1
    if text:
        print(text)
    for path in written:
        print(_t("setup_wrote", path=path))
    if written:
        print(_t("setup_restart", client=ns.client))
    return 0


def tools_markdown() -> str:
    """The agent tools as a Markdown table, in the groups' order: the MCP name, the command line, what it does and
    whether it changes the model (docs/17-agent-tools.md pastes it)."""
    from .. import agent  # noqa: F401  (importing the package fills the catalogue)

    order = list(GROUP_HELP)
    names = sorted((n for n in TOOLS if not n.startswith("_")),
                   key=lambda n: (order.index(n.split(".")[0]) if n.split(".")[0] in order else len(order), n))
    lines = ["| Tool (MCP) | Command line | What it does | Changes the model |", "|---|---|---|---|"]
    # `versions.save` is the CLI's `versions save-version`; the people command owns `versions save`.
    for name in names:
        group, verb = name.split(".", 1)
        if name == "versions.save":
            verb = "save_version"
        what = _first_sentence(TOOLS[name].description).replace("|", "\\|")
        lines.append(f"| `{name.replace('.', '_')}` | `kimbim {group} {verb.replace('_', '-')}` | {what} | "
                     f"{'yes' if TOOLS[name].writes else ''} |")
    return "\n".join(lines)


def _help(ns) -> int:
    if ns.markdown:
        print(tools_markdown())
    else:
        build_parser().print_help()
    return 0


# ---------------------------------------------------------------- main

def _utf8_streams():
    """Names can be in any script; Windows pipes default to the legacy code page."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    from ..nicgit import NicGitError

    _utf8_streams()
    try:
        parser = build_parser()
        ns = parser.parse_args(fix_negative_values(list(sys.argv[1:] if argv is None else argv), parser))
    except SystemExit as e:  # --help is 0, a usage error 2
        return e.code if isinstance(e.code, int) else 2
    try:
        return ns.handler(ns)
    except UsageError as e:
        print(_t("cli_error", message=e), file=sys.stderr)
        return 2
    except AgentError as e:
        print(_t("cli_error", message=e), file=sys.stderr)
        return 1
    except NicGitError as e:
        print(_t("cli_error", message=e), file=sys.stderr)
        return 1
    except KimbimError as e:
        print(_t("cli_error", message=e), file=sys.stderr)
        for m in getattr(e, "messages", [])[:20]:
            print(f"  {m}", file=sys.stderr)
        return 1
    except (OSError, _core.RepoError) as e:
        print(_t("cli_error", message=e), file=sys.stderr)
        return 1


# ---------------------------------------------------------------- studio agents (D423)

def _studio_text(value: str) -> str:
    if value.startswith("@"):
        return pathlib.Path(value[1:]).read_text(encoding="utf-8")
    return value


def _studio_start(ns) -> int:
    from . import studio
    project = ns.g_project or discover(None)
    out = studio.start(project, _studio_text(ns.brief or ""), title=ns.title, provider=ns.provider, model=ns.model,
                       effort=ns.effort, base_url=ns.base_url, foreground=ns.foreground,
                       exit_when_done=ns.exit_when_done)
    if ns.g_json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print(out["session"])
        if not ns.foreground:
            print(f"  follow it:  kimbim studio log {out['session']} -f", file=sys.stderr)
            print(f"  steer it:   kimbim studio say {out['session']} \"...\"", file=sys.stderr)
    return 0


def _studio_send(ns) -> int:
    from . import studio
    current = studio.status(ns.id)
    if ns.kind in ("say", "task") and current.get("state") not in studio.LIVE_STATES:
        print(f"note: session {ns.id} is {current.get('state') or 'not running'}; the message waits until "
              f"`kimbim studio resume {ns.id}`", file=sys.stderr)
    entry = studio.send(ns.id, ns.kind, " ".join(ns.text))
    if ns.g_json:
        print(json.dumps(entry, ensure_ascii=False, indent=1))
    return 0


def _studio_resume(ns) -> int:
    from . import studio
    current = studio.status(ns.id)
    if current.get("state") == "paused":
        studio.send(ns.id, "resume")
        print(f"{ns.id} resumed")
        return 0
    out = studio.resume(ns.id, foreground=ns.foreground)
    print(json.dumps(out, ensure_ascii=False, indent=1) if ns.g_json else f"{out['session']} restarted")
    return 0


def _studio_status(ns) -> int:
    from . import studio
    state = studio.status(ns.id)
    plan = studio.read_file(ns.id, studio.PLAN)
    notes = studio.read_file(ns.id, studio.NOTES)
    if ns.g_json:
        print(json.dumps({"state": state, "plan": plan, "notes": notes}, ensure_ascii=False, indent=1))
        return 0
    print(f"{ns.id}: {state.get('state', 'unknown')}  {state.get('provider', '')} {state.get('model', '')}  "
          f"{state.get('calls', 0)} tool calls")
    if state.get("error"):
        print(f"  last error: {state['error']}")
    if plan:
        print("\nPlan:\n" + plan.strip())
    if notes:
        print("\nLatest notes:\n" + "\n".join(notes.strip().splitlines()[-15:]))
    return 0


def _studio_line(entry: dict) -> str:
    agent = entry.get("agent") or "main"
    who = "" if agent == "main" else f"[{agent}] "
    role = entry.get("role")
    when = str(entry.get("time", ""))[11:19]
    if role == "tool":
        mark = "ok " if entry.get("ok") else "ERR"
        return f"{when} {who}  {mark} {entry.get('summary', '')}"
    if role == "tool_result":
        return ""
    if role == "user":
        return f"{when} >> {entry.get('source', 'architect')}: {entry.get('text', '')}"
    if role == "thinking":
        text = " ".join(str(entry.get("text", "")).split())
        return f"{when} {who}  (thinking) {text[:300]}"
    label = {"assistant": "", "note": "note: ", "question": "QUESTION: ", "status": "-- "}.get(role, f"{role}: ")
    return f"{when} {who}{label}{entry.get('text', '')}"


def _studio_log(ns) -> int:
    import time as _time
    from . import studio
    out = studio.feed(ns.id, 0)
    entries = out["entries"]
    for entry in entries[-ns.last:] if ns.last else entries:
        line = _studio_line(entry)
        if line:
            print(line, flush=True)
    since = out["next"]
    if not ns.follow:
        return 0
    try:
        while True:
            _time.sleep(1.0)
            out = studio.feed(ns.id, since)
            for entry in out["entries"]:
                line = _studio_line(entry)
                if line:
                    print(line, flush=True)
            since = out["next"]
            if out["state"].get("state") in ("stopped", "failed", "done") and not out["entries"]:
                print(f"-- the agent is {out['state'].get('state')}", flush=True)
                return 0
    except KeyboardInterrupt:
        return 0


def _studio_list(ns) -> int:
    from . import studio
    rows = studio.running(ns.g_project or "")
    if ns.g_json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        return 0
    for row in rows:
        print(f"{row['session']}  {row['state']:<8} {row['calls']:>5} calls  {row['title']}")
    return 0
