# SPDX-License-Identifier: GPL-3.0-or-later
"""Site drawings (W7.4): contour lines from a terrain and a site-plan worksheet.

Contours are the intersections of the terrain mesh with horizontal planes at a fixed interval. The
site plan is a worksheet with the contours, the property lines and a north arrow, so it uses the
free 2D surface the worksheets already provide. Same protocol as app_bridge.
"""
from __future__ import annotations

import json
import math

from . import app_bridge as B
from . import terrain


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _segments(points, faces, z) -> list:
    segments = []
    for face in faces:
        corners = [points[int(index)] for index in face]
        hits = []
        for i in range(3):
            a, b = corners[i], corners[(i + 1) % 3]
            da, db = a[2] - z, b[2] - z
            if abs(da) < 1e-9 and abs(db) < 1e-9:
                continue
            if (da <= 0 <= db) or (db <= 0 <= da):
                if abs(db - da) < 1e-12:
                    continue
                t = da / (da - db)
                if -1e-9 <= t <= 1 + 1e-9:
                    hit = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, z)
                    if not any(math.dist(hit[:2], other[:2]) < 1e-6 for other in hits):
                        hits.append(hit)
        if len(hits) == 2:
            segments.append((hits[0], hits[1]))
    return segments


def _chain(segments, tolerance=0.005) -> list:
    def key(point):
        return (round(point[0] / tolerance), round(point[1] / tolerance))

    adjacency = {}
    for a, b in segments:
        adjacency.setdefault(key(a), []).append((a, b))
        adjacency.setdefault(key(b), []).append((b, a))
    used = set()
    lines = []
    for edges in adjacency.values():
        for a, b in edges:
            if (a, b) in used:
                continue
            line = [a, b]
            used.add((a, b))
            used.add((b, a))
            current = b
            while True:
                following = next((edge for edge in adjacency.get(key(current), [])
                                  if edge not in used), None)
                if following is None:
                    break
                used.add(following)
                used.add((following[1], following[0]))
                current = following[1]
                line.append(current)
            if len(line) >= 2:
                lines.append(line)
    return lines


def terrain_contours(terrain_guid: str, interval="0.5") -> str:
    """Contour polylines of a terrain at a fixed elevation interval."""
    if B._model is None:
        return _fail("no model open")
    element, _pset = terrain._terrain_element(terrain_guid)
    if element is None:
        return _fail("unknown terrain")
    try:
        step = float(interval)
    except (TypeError, ValueError):
        return _fail("the contour interval must be a number")
    if not 0.01 <= step <= 100.0:
        return _fail("the contour interval must be between 1 cm and 100 m")
    points, faces = terrain._mesh_data(element)
    if not points or not faces:
        return _fail("the terrain has no mesh")
    elevations = [point[2] for point in points]
    low, high = min(elevations), max(elevations)
    out = []
    z = math.ceil(low / step) * step
    while z <= high + 1e-9:
        for line in _chain(_segments(points, faces, z)):
            out.append({"elevation": round(z, 3),
                        "points": [[round(p[0], 6), round(p[1], 6), round(p[2], 6)] for p in line]})
        z += step
    return B._dump({"ok": True, "contours": out, "interval": step, "count": len(out)})


def create_site_plan(name: str, terrain_guid: str, interval="0.5", spot_spacing="0") -> str:
    """A worksheet with the terrain contours, the property lines, a north arrow and optional spot
    levels every `spot_spacing` metres. One undo step."""
    if B._model is None:
        return _fail("no model open")
    name = (name or "").strip() or "Site Plan"
    try:
        spot = float(spot_spacing or 0.0)
    except (TypeError, ValueError):
        return _fail("the spot level spacing must be a number")
    if spot and not 1.0 <= spot <= 100.0:
        return _fail("the spot level spacing must be between 1 and 100 m")
    result = json.loads(terrain_contours(terrain_guid, interval))
    if not result.get("ok"):
        return B._dump(result)
    contours = result.get("contours") or []
    if not contours:
        return _fail("the terrain has no contours")
    from . import console
    from . import drafting as D
    from . import parcels
    from . import symbols
    from . import worksheets

    made = {}
    try:
        with console.edit():
            worksheet = json.loads(worksheets.create_worksheet(name))
            if not worksheet.get("ok"):
                raise ValueError(worksheet.get("error") or "could not create the worksheet")
            guid = worksheet["guid"]
            for contour in contours:
                D.add_drafting(guid, "polyline", json.dumps([[p[0], p[1]] for p in contour["points"]]))
            for parcel in json.loads(parcels.parcels()).get("parcels", []):
                D.add_drafting(guid, "polyline", json.dumps([[p[0], p[1]] for p in parcel["points"]]),
                               json.dumps({"closed": True}))
            xs = [p[0] for contour in contours for p in contour["points"]]
            ys = [p[1] for contour in contours for p in contour["points"]]
            if xs and ys:
                symbols.add_symbol(guid, "north", json.dumps([[max(xs) + 2.0, max(ys) + 2.0]]))
            made["spots"] = 0
            if spot:
                x = min(xs)
                while x <= max(xs) + 1e-9:
                    y = min(ys)
                    while y <= max(ys) + 1e-9:
                        sample = json.loads(terrain.terrain_slope_at(terrain_guid, x, y))
                        if sample.get("ok"):
                            _spot(guid, x, y, float(sample["elevation"]))
                            made["spots"] += 1
                        y += spot
                    x += spot
            made["guid"] = guid
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "guid": made["guid"], "contours": len(contours),
                    "spots": made.get("spots", 0)})


def _spot(worksheet_guid: str, x: float, y: float, elevation: float) -> str:
    from . import annotations as N
    from . import drafting as D

    for dx, dy in ((0.6, 0.0), (-0.6, 0.0), (0.0, 0.6), (0.0, -0.6)):
        D.add_drafting(worksheet_guid, "line", json.dumps([[x, y], [x + dx, y + dy]]))
    text = json.loads(N.add_annotation(worksheet_guid, "text",
                                       json.dumps([[x, y + 0.8]]), f"{elevation:.2f}"))
    if not text.get("ok"):
        raise ValueError(text.get("error") or "could not add the spot label")
    return text["guid"]


def site_spot_level(worksheet_guid: str, terrain_guid: str, x, y) -> str:
    """A spot level (cross and elevation label) at a plan point on a site plan. One undo step."""
    if B._model is None:
        return _fail("no model open")
    try:
        x, y = float(x), float(y)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    sample = json.loads(terrain.terrain_slope_at(terrain_guid, x, y))
    if not sample.get("ok"):
        return B._dump(sample)
    from . import console

    made = {}
    try:
        with console.edit():
            made["label"] = _spot(worksheet_guid, x, y, float(sample["elevation"]))
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "elevation": sample["elevation"], **made})


def site_spot_grid(worksheet_guid: str, terrain_guid: str, spacing="5.0") -> str:
    """Spot levels on a grid across the terrain on a site plan. One undo step."""
    if B._model is None:
        return _fail("no model open")
    try:
        step = float(spacing)
    except (TypeError, ValueError):
        return _fail("the spot level spacing must be a number")
    if not 1.0 <= step <= 100.0:
        return _fail("the spot level spacing must be between 1 and 100 m")
    element, _pset = terrain._terrain_element(terrain_guid)
    if element is None:
        return _fail("unknown terrain")
    points, faces = terrain._mesh_data(element)
    if not points or not faces:
        return _fail("the terrain has no mesh")
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    from . import console

    count = 0
    labels = []
    try:
        with console.edit():
            x = min(xs)
            while x <= max(xs) + 1e-9:
                y = min(ys)
                while y <= max(ys) + 1e-9:
                    sample = json.loads(terrain.terrain_slope_at(terrain_guid, x, y))
                    if sample.get("ok"):
                        labels.append(_spot(worksheet_guid, x, y, float(sample["elevation"])))
                        count += 1
                    y += step
                x += step
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    if count == 0:
        return _fail("no spot level falls on the terrain")
    return B._dump({"ok": True, "count": count, "spacing": step, "labels": labels})
