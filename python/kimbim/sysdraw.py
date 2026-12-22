# SPDX-License-Identifier: GPL-3.0-or-later
"""MEP system drawings (W6.7): single-line and double-line plans, risers and schematics.

The drawings are SVG built from the MEP segments on a level. A system kind colours the lines and
the legend. Same protocol as app_bridge.
"""
from __future__ import annotations

import math
from xml.sax.saxutils import escape

import ifcopenshell.util.element

from . import app_bridge as B
from . import authoring as A
from . import mep as M

SCALE = 50.0  # pixels per metre


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _segments(storey_guid: str = "", system: str = ""):
    if B._model is None:
        return None, "no model open"
    storey = A._by_guid(storey_guid) if storey_guid else None
    if storey_guid and (storey is None or not storey.is_a("IfcBuildingStorey")):
        return None, "unknown level"
    want = str(system or "").strip().lower()
    if want and want not in M.SYSTEM_KINDS:
        return None, f"unknown system {system}"
    out, seen = [], set()
    for cls in ("IfcDuctSegment", "IfcPipeSegment", "IfcCableCarrierSegment", "IfcFlowSegment"):
        for element in B._model.by_type(cls):
            if element.GlobalId in seen:
                continue
            seen.add(element.GlobalId)
            if storey is not None and ifcopenshell.util.element.get_container(element) != storey:
                continue
            ends = M.segment_ends(element)
            if ends is None:
                continue
            p1, p2 = ends
            kind = M._segment_kind(element)
            ports = M.port_points(element)
            sk = M.port_kind(ports[0][0]) if ports else M.SEGMENT_DEFAULT_KIND[kind]
            sk = sk if sk in M.SYSTEM_KINDS else M.SEGMENT_DEFAULT_KIND[kind]
            if want and sk != want:
                continue
            width, height, shape = M.segment_size(element)
            info = M.SYSTEM_KINDS[sk]
            out.append({"guid": element.GlobalId, "kind": kind, "system": sk,
                        "label": info["label"], "colour": info["colour"],
                        "p1": [float(v) for v in p1], "p2": [float(v) for v in p2],
                        "width": float(width), "height": float(height), "shape": shape,
                        "vertical": abs(float(p2[2]) - float(p1[2])) > 0.5})
    return out, ""


def _frame(segments, title, scale):
    xs = [p[0] for seg in segments for p in (seg["p1"], seg["p2"])]
    ys = [p[1] for seg in segments for p in (seg["p1"], seg["p2"])]
    minx, maxx = min(xs) - 1.0, max(xs) + 1.0
    miny, maxy = min(ys) - 1.0, max(ys) + 1.0
    legend = sorted({seg["system"] for seg in segments})
    top = 26.0 + 12.0 * len(legend)
    width = max((maxx - minx) * scale, 120.0)
    height = max(top + (maxy - miny) * scale + 8.0, 80.0)

    def x(v):
        return (float(v) - minx) * scale

    def y(v):
        return top + (maxy - float(v)) * scale

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.1f}" height="{height:.1f}" '
           f'viewBox="0 0 {width:.1f} {height:.1f}">',
           f'<rect x="0" y="0" width="{width:.1f}" height="{height:.1f}" fill="#ffffff"/>',
           f'<text x="8" y="17" font-family="sans-serif" font-size="11" font-weight="bold">'
           f'{escape(title)}</text>']
    ly = 32
    for key in legend:
        seg = next(s for s in segments if s["system"] == key)
        out.append(f'<rect x="8" y="{ly - 8:.1f}" width="10" height="10" fill="{seg["colour"]}"/>')
        out.append(f'<text x="22" y="{ly:.1f}" font-family="sans-serif" font-size="8">'
                   f'{escape(seg["label"])}</text>')
        ly += 12
    return out, width, height, x, y


def _label(seg):
    size = (f"{seg['width'] * 1000:.0f}" if seg["shape"] == "round"
            else f"{seg['width'] * 1000:.0f}x{seg['height'] * 1000:.0f}")
    return f"{seg['label']} {size}"


def _line(out, x1, y1, x2, y2, seg, extra=""):
    out.append(f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" '
               f'stroke="{seg["colour"]}" stroke-width="1.6" '
               f'data-kind="{seg["kind"]}" data-system="{seg["system"]}"{extra}/>')


def _riser_mark(out, x, y, seg, scale):
    radius = max(seg["width"] / 2.0, 0.12) * scale
    out.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{radius:.2f}" fill="#ffffff" '
               f'stroke="{seg["colour"]}" stroke-width="1.6" data-riser="true" '
               f'data-kind="{seg["kind"]}" data-system="{seg["system"]}"/>')
    out.append(f'<text x="{x:.2f}" y="{y + 3:.2f}" text-anchor="middle" font-family="sans-serif" '
               f'font-size="8" fill="{seg["colour"]}">R</text>')


def _plan(storey_guid: str = "", system: str = "", scale: float = SCALE, double: bool = False) -> str:
    try:
        scale = float(scale)
    except (TypeError, ValueError):
        return _fail("the scale must be a number")
    if not 5.0 <= scale <= 500.0:
        return _fail("the scale must be between 5 and 500 pixels per metre")
    segments, error = _segments(storey_guid, system)
    if error:
        return _fail(error)
    if not segments:
        return B._dump({"ok": True, "segments": 0, "systems": {}, "svg": "<svg xmlns=\"http://www.w3.org/2000/svg\"/>"})
    storey = A._by_guid(storey_guid) if storey_guid else None
    mode = "Double-line" if double else "Single-line"
    title = f"{mode} MEP plan — {storey.Name if storey is not None else 'all levels'}"
    out, _w, _h, x, y = _frame(segments, title, scale)
    for seg in segments:
        p1, p2 = seg["p1"], seg["p2"]
        if seg["vertical"]:
            _riser_mark(out, x(p1[0]), y(p1[1]), seg, scale)
            continue
        if not double:
            _line(out, x(p1[0]), y(p1[1]), x(p2[0]), y(p2[1]), seg)
            out.append(f'<text x="{(x(p1[0]) + x(p2[0])) / 2:.2f}" '
                       f'y="{(y(p1[1]) + y(p2[1])) / 2 - 3:.2f}" text-anchor="middle" '
                       f'font-family="sans-serif" font-size="7" fill="{seg["colour"]}">'
                       f'{escape(_label(seg))}</text>')
            continue
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        length = math.hypot(dx, dy)
        if length < 1e-9:
            continue
        nx, ny = -dy / length, dx / length
        half = max(seg["width"] / 2.0, 0.02)
        for sign in (-1.0, 1.0):
            ox, oy = nx * half * sign, ny * half * sign
            _line(out, x(p1[0] + ox), y(p1[1] + oy), x(p2[0] + ox), y(p2[1] + oy), seg,
                  ' data-double="true"')
        _line(out, x(p1[0] + nx * half), y(p1[1] + ny * half),
              x(p1[0] - nx * half), y(p1[1] - ny * half), seg, ' data-double="true"')
        _line(out, x(p2[0] + nx * half), y(p2[1] + ny * half),
              x(p2[0] - nx * half), y(p2[1] - ny * half), seg, ' data-double="true"')
    out.append("</svg>")
    systems = {}
    for seg in segments:
        systems[seg["system"]] = systems.get(seg["system"], 0) + 1
    return B._dump({"ok": True, "segments": len(segments), "systems": systems, "svg": "\n".join(out)})


def single_line_plan(storey_guid: str = "", system: str = "", scale: float = SCALE) -> str:
    """A single-line MEP plan: one coloured line per segment, with riser circles."""
    return _plan(storey_guid, system, scale, double=False)


def double_line_plan(storey_guid: str = "", system: str = "", scale: float = SCALE) -> str:
    """A double-line MEP plan: two parallel lines per segment at its real width, with end caps."""
    return _plan(storey_guid, system, scale, double=True)


def riser_diagram(storey_guid: str = "", system: str = "", scale: float = SCALE) -> str:
    """A riser diagram: each segment on its own column, drawn at its real heights, with levels."""
    try:
        scale = float(scale)
    except (TypeError, ValueError):
        return _fail("the scale must be a number")
    if not 5.0 <= scale <= 500.0:
        return _fail("the scale must be between 5 and 500 pixels per metre")
    segments, error = _segments(storey_guid, system)
    if error:
        return _fail(error)
    if not segments:
        return B._dump({"ok": True, "segments": 0, "svg": "<svg xmlns=\"http://www.w3.org/2000/svg\"/>"})
    zs = [p[2] for seg in segments for p in (seg["p1"], seg["p2"])]
    minz, maxz = min(zs) - 0.5, max(zs) + 0.5
    legend = sorted({seg["system"] for seg in segments})
    top = 26.0 + 12.0 * len(legend)
    width = max(len(segments) * 1.2 * scale, 160.0)
    height = max(top + (maxz - minz) * scale + 20.0, 100.0)

    def x(index):
        return 20.0 + (index + 0.5) * 1.2 * scale

    def y(z):
        return top + (maxz - float(z)) * scale

    title = f"Riser diagram — {A._by_guid(storey_guid).Name if storey_guid else 'all levels'}"
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.1f}" height="{height:.1f}" '
           f'viewBox="0 0 {width:.1f} {height:.1f}">',
           f'<rect x="0" y="0" width="{width:.1f}" height="{height:.1f}" fill="#ffffff"/>',
           f'<text x="8" y="17" font-family="sans-serif" font-size="11" font-weight="bold">'
           f'{escape(title)}</text>']
    ly = 32
    for key in legend:
        seg = next(s for s in segments if s["system"] == key)
        out.append(f'<rect x="8" y="{ly - 8:.1f}" width="10" height="10" fill="{seg["colour"]}"/>')
        out.append(f'<text x="22" y="{ly:.1f}" font-family="sans-serif" font-size="8">'
                   f'{escape(seg["label"])}</text>')
        ly += 12
    for index, seg in enumerate(segments):
        cx = x(index)
        _line(out, cx, y(seg["p1"][2]), cx, y(seg["p2"][2]), seg)
        for z in (seg["p1"][2], seg["p2"][2]):
            out.append(f'<circle cx="{cx:.2f}" cy="{y(z):.2f}" r="3" fill="#ffffff" '
                       f'stroke="{seg["colour"]}" stroke-width="1.2" data-riser="true"/>')
        out.append(f'<text x="{cx:.2f}" y="{height - 6:.1f}" text-anchor="middle" '
                   f'font-family="sans-serif" font-size="7">{escape(_label(seg))}</text>')
    out.append("</svg>")
    return B._dump({"ok": True, "segments": len(segments), "svg": "\n".join(out)})


def schematic(system: str = "", scale: float = SCALE) -> str:
    """A network schematic: unique segment ends as nodes and segments as labelled edges."""
    segments, error = _segments("", system)
    if error:
        return _fail(error)
    if not segments:
        return B._dump({"ok": True, "nodes": 0, "edges": 0, "svg": "<svg xmlns=\"http://www.w3.org/2000/svg\"/>"})
    nodes, index = [], {}
    edges = []
    for seg in segments:
        pair = []
        for point in (seg["p1"], seg["p2"]):
            key = (round(point[0], 2), round(point[1], 2))
            if key not in index:
                index[key] = len(nodes)
                nodes.append({"x": key[0], "y": key[1], "index": len(nodes)})
            pair.append(index[key])
        edges.append({"a": pair[0], "b": pair[1], "system": seg["system"], "kind": seg["kind"],
                      "label": _label(seg)})
    xs = [node["x"] for node in nodes]
    ys = [node["y"] for node in nodes]
    minx, maxx = min(xs) - 1.0, max(xs) + 1.0
    miny, maxy = min(ys) - 1.0, max(ys) + 1.0
    top = 26.0 + 12.0 * len({seg["system"] for seg in segments})
    width = max((maxx - minx) * scale, 120.0)
    height = max(top + (maxy - miny) * scale + 20.0, 90.0)

    def x(v):
        return (v - minx) * scale

    def y(v):
        return top + (maxy - v) * scale

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.1f}" height="{height:.1f}" '
           f'viewBox="0 0 {width:.1f} {height:.1f}">',
           f'<rect x="0" y="0" width="{width:.1f}" height="{height:.1f}" fill="#ffffff"/>',
           '<text x="8" y="17" font-family="sans-serif" font-size="11" font-weight="bold">'
           'MEP schematic</text>']
    for edge in edges:
        a, b = nodes[edge["a"]], nodes[edge["b"]]
        seg = next(s for s in segments if s["system"] == edge["system"])
        _line(out, x(a["x"]), y(a["y"]), x(b["x"]), y(b["y"]), seg, f' data-edge="true"')
    for node in nodes:
        out.append(f'<circle cx="{x(node["x"]):.2f}" cy="{y(node["y"]):.2f}" r="4" fill="#ffffff" '
                   f'stroke="#333333" stroke-width="1.2" data-node="true"/>')
        out.append(f'<text x="{x(node["x"]) + 6:.2f}" y="{y(node["y"]) - 5:.2f}" '
                   f'font-family="sans-serif" font-size="7">N{node["index"] + 1}</text>')
    out.append("</svg>")
    return B._dump({"ok": True, "nodes": len(nodes), "edges": len(edges), "svg": "\n".join(out)})
