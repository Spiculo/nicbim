# SPDX-License-Identifier: GPL-3.0-or-later
"""Project fonts (D419): the families a project's drawings, sheets and annotations print with.

Two project settings hold them, so they are versioned and merged like the others (D72):

- `fonts`: role -> family name. `body` is every text's default (dimensions, tags, notes, schedules,
  the title block); `heading` is for titles (a placed drawing's title, the title block's project name and
  sheet title, legend titles) and falls back to `body`. A project may add its own roles (for example
  `accent`); an annotation picks one, or a family by name, with its `Font` property.
- `font_files`: the font files kept with the project (TrueType or OpenType), named by their Git blob id
  like underlays (`<sha1>.ttf`), so a .nic and every version carry them (layout.referenced_files).

Drawings are generated in another process that does not see the settings, so generators keep writing
the generic `sans-serif` and mark headings and annotation fonts with `data-font="<role or family>"`;
`apply` resolves them when the SVG is served (drawings._drafted and sheets.sheet_svg). Qt's SVG renderer
reads `font-family` as one family name (a CSS fallback list is taken as one unknown name), so the
resolved value is always a single family. The app registers the project's font files with Qt
(`font_paths`) when a project opens and before a sheet is exported, so the PDF embeds them.

Same protocol as app_bridge for the bridge functions (strings in, JSON out, never raise).
"""
from __future__ import annotations

import json
import pathlib
import re
import shutil

GENERIC = "sans-serif"
ROLES = ("body", "heading")
SUFFIXES = {".ttf": ".ttf", ".otf": ".otf"}
FILE_NAME = re.compile(r"[0-9a-f]{40}\.(ttf|otf)")
_ROLE = re.compile(r"[a-z][a-z0-9_-]{0,31}")
_BAD_FAMILY = re.compile(r"[\"'<>&,;{}]")
_MARKED_TAG = re.compile(r'<[^<>]*\bdata-font="([^"]*)"[^<>]*>')
_FAMILY_ATTR = re.compile(r'\sfont-family="[^"]*"')


def _fail(message: str) -> str:
    return json.dumps({"ok": False, "error": message})


def validate_roles(value) -> str | None:
    """None when `value` is a valid `fonts` setting, else the error."""
    if not isinstance(value, dict):
        return "fonts is an object: role -> family name"
    for role, family in value.items():
        if not isinstance(role, str) or not _ROLE.fullmatch(role):
            return f"a font role is a short lowercase name, not {role!r}"
        if not isinstance(family, str) or len(family) > 100 or _BAD_FAMILY.search(family):
            return f"the {role} font must be one family name, without quotes or commas"
    return None


def validate_files(value) -> str | None:
    if not (isinstance(value, list) and all(isinstance(v, str) and FILE_NAME.fullmatch(v) for v in value)):
        return "font_files is a list of stored font file names (<sha1>.ttf or .otf)"
    return None


def _roles(settings: dict | None = None) -> dict:
    from . import settings as S

    data = (settings if settings is not None else S.current()).get("fonts") or {}
    return {k: v.strip() for k, v in data.items() if isinstance(v, str) and v.strip()}


def family(role: str = "body", settings: dict | None = None) -> str:
    """The family for a role, or a family named directly. A role that is not set (lowercase, like
    `heading` or `accent`) falls back to `body`; any other value is a family name; nothing set is
    `sans-serif`."""
    roles = _roles(settings)
    value = (role or "body").strip()
    if value in roles:
        return roles[value]
    if _ROLE.fullmatch(value) or _BAD_FAMILY.search(value):
        return roles.get("body", GENERIC)
    return value


def _attr(value: str) -> str:
    return value.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")


def apply(svg: str, settings: dict | None = None) -> str:
    """The SVG with the project's fonts: the generic family becomes the body font, every `data-font`
    mark gets its family, and the root element gets the body font so text without a family has one."""
    body = family("body", settings)
    out = svg
    if body != GENERIC:
        out = out.replace(f'font-family="{GENERIC}"', f'font-family="{_attr(body)}"')

    def mark(m: re.Match) -> str:
        # one family per element: the marked role or family replaces any family the tag already has
        tag = _FAMILY_ATTR.sub("", m.group(0))
        close = len(tag) - (2 if tag.endswith("/>") else 1)
        return f'{tag[:close]} font-family="{_attr(family(m.group(1), settings))}"{tag[close:]}'

    out = _MARKED_TAG.sub(mark, out)
    start = out.find("<svg")
    if start >= 0:
        end = out.find(">", start)
        if end > start and "font-family=" not in out[start:end]:
            out = out[:end] + f' font-family="{_attr(body)}"' + out[end:]
    return out


# ---------------------------------------------------------------- font files

def family_of(path) -> dict:
    """{family, style} read from a font file's name table; raises ValueError when it is not a font."""
    try:
        from fontTools.ttLib import TTFont
    except ImportError as ex:  # fontTools comes with ezdxf (THIRD_PARTY.md)
        raise ValueError("fontTools is not available") from ex
    try:
        font = TTFont(str(path), lazy=True)
        name = font["name"]
    except Exception as ex:  # noqa: BLE001 - any parse error means "not a font"
        raise ValueError(f"not a TrueType or OpenType font: {ex}") from None
    fam = name.getBestFamilyName() if hasattr(name, "getBestFamilyName") else name.getDebugName(1)
    style = name.getBestSubFamilyName() if hasattr(name, "getBestSubFamilyName") else name.getDebugName(2)
    if not fam:
        raise ValueError("the font has no family name")
    return {"family": str(fam), "style": str(style or "Regular")}


def file_path(name: str) -> pathlib.Path | None:
    """A stored font file on this computer, brought back from the history when needed (like underlays)."""
    from . import underlays

    return underlays.file_path(name) if FILE_NAME.fullmatch(name or "") else None


def _files(settings: dict | None = None) -> list[str]:
    from . import settings as S

    data = settings if settings is not None else S.current()
    return [n for n in data.get("font_files") or () if isinstance(n, str) and FILE_NAME.fullmatch(n)]


def fonts() -> str:
    """{ok, roles, files: [{file, family, style, available}], families}: what the project prints with."""
    from . import app_bridge as B

    files, families = [], []
    for name in _files():
        p = file_path(name)
        entry = {"file": name, "family": "", "style": "", "available": p is not None}
        if p is not None:
            try:
                entry.update(family_of(p))
            except ValueError:
                entry["available"] = False
        if entry["family"] and entry["family"] not in families:
            families.append(entry["family"])
        files.append(entry)
    roles = _roles()
    return B._dump({"ok": True, "roles": {r: roles.get(r, "") for r in sorted(set(ROLES) | set(roles))},
                    "resolved": {r: family(r) for r in sorted(set(ROLES) | set(roles))},
                    "files": files, "families": families})


def font_paths() -> str:
    """{ok, paths}: the project's font files on this computer, for the app to register with Qt."""
    from . import app_bridge as B

    paths = [str(p) for p in (file_path(n) for n in _files()) if p is not None]
    return B._dump({"ok": True, "paths": paths})


def _set(changes: dict) -> dict:
    from . import settings as S

    return json.loads(S.set_project_settings(json.dumps(changes)))


def add_font_file(path: str) -> str:
    """Keep a .ttf or .otf file with the project; returns its stored name and family. Adding the same file
    again is a no-op. The roles are not changed (set_fonts)."""
    from . import app_bridge as B
    from . import underlays

    source = pathlib.Path(path or "")
    suffix = SUFFIXES.get(source.suffix.lower())
    if suffix is None:
        return _fail("choose a .ttf or .otf font file")
    try:
        data = source.read_bytes()
    except OSError as ex:
        return _fail(f"cannot read {source}: {ex}")
    try:
        info = family_of(source)
    except ValueError as ex:
        return _fail(str(ex))
    name = underlays.blob_name(data, suffix)
    target = underlays.store_dir() / name
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.is_file():
            shutil.copyfile(source, target)
    except OSError as ex:
        return _fail(f"cannot store the font: {ex}")
    files = _files()
    if name not in files:
        r = _set({"font_files": files + [name]})
        if not r.get("ok"):
            return B._dump(r)
    return B._dump({"ok": True, "file": name, "path": str(target), **info})


def remove_font_file(name: str) -> str:
    """Stop keeping a font file with the project (older versions keep it in their history)."""
    from . import app_bridge as B

    files = _files()
    if name not in files:
        return _fail("the project has no such font file")
    r = _set({"font_files": [n for n in files if n != name]})
    return B._dump(r if not r.get("ok") else {"ok": True, "removed": name})


def set_fonts(roles_json: str) -> str:
    """Set font roles ({"body": "Barlow", "heading": "Barlow Condensed"}); an empty family clears a role."""
    from . import app_bridge as B

    try:
        changes = json.loads(roles_json or "{}")
    except ValueError as ex:
        return _fail(f"bad input: {ex}")
    if (err := validate_roles(changes)) is not None:
        return _fail(err)
    roles = {**_roles(), **{k: v.strip() for k, v in changes.items()}}
    roles = {k: v for k, v in roles.items() if v}
    r = _set({"fonts": roles})
    if not r.get("ok"):
        return B._dump(r)
    return B._dump({"ok": True, "roles": roles, "resolved": {k: family(k) for k in sorted(set(ROLES) | set(roles))}})
