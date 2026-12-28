# SPDX-License-Identifier: GPL-3.0-or-later
"""D402-D405: walls that brace, wind off centre and at an angle, hills, gusts, roof suction, earthquakes, second-order
effects, concrete design and foundations on soil."""
import json
import math

import ifcopenshell.util.element
import ifcopenshell.validate
import numpy as np
import pytest
from kimbim import settings as st
from test_structanalysis import bay, call

from kimbim import app_bridge as B
from kimbim import concrete, designcodes, engsettings, frame, lateral, soil
from kimbim import structanalysis as SA


def put(**values):
    r = call(engsettings.set_engineering_settings, "structure_settings", json.dumps(values))
    assert r["ok"], r
    return r["settings"]


def cfg(code="eurocode", **values):
    return {**engsettings._defaults("structure_settings", {"design_code": code}), "design_code": code, **values}


def mark(guid, bearing=True):
    import ifcopenshell.api.pset

    w = B._model.by_guid(guid)
    found = ifcopenshell.util.element.get_pset(w, "Pset_WallCommon")
    pset = B._model.by_id(found["id"]) if found else ifcopenshell.api.pset.add_pset(B._model, product=w, name="Pset_WallCommon")
    ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties={"LoadBearing": bearing})


def concrete_wall(level, *line, height=3.0, marked=True, door=None):
    t = call("wall_types")["types"][0]["guid"]
    g = call("create_wall", level, t, *line, height)["guid"]
    if door is not None:
        r = call("insert_opening", "door", g, call("opening_types", "door")["types"][0]["guid"], door, 1.0, 2.1, 0.0)
        assert r["ok"], r
    w = B._model.by_guid(g)
    import ifcopenshell.api.material

    m = ifcopenshell.api.material.add_material(B._model, name="C25/30", category="concrete")
    ifcopenshell.api.material.assign_material(B._model, products=[w], type="IfcMaterial", material=m)
    mark(g, marked)
    return g


# ---------------------------------------------------------------- solver

def test_a_deep_member_bends_and_shears():
    E, G, A, I, h = 30e6, 12.5e6, 0.2 * 4, 0.2 * 4 ** 3 / 12, 3.0
    m = {"i": 0, "j": 1, "E": E, "G": G, "A": A, "Iy": I, "Iz": 0.01, "J": 0.01, "zref": np.array([1.0, 0, 0]),
         "shear": 12 * E * I / (G * A / 1.2 * h * h)}
    r = frame.solve_nodal([(0, 0, 0), (0, 0, h)], [m], {0: (True,) * 6}, [{1: (100.0, 0, 0, 0, 0, 0)}])
    assert r["displacements"][0][1][0] == pytest.approx(100 * h ** 3 / (3 * E * I) + 1.2 * 100 * h / (G * A), rel=1e-9)
    assert abs(r["My"][0, 0, 0]) == pytest.approx(300) and r["reactions"][0][0][0] == pytest.approx(-100)


def test_axial_load_makes_a_column_softer_until_it_buckles():
    E, I, h, n = 200e6, 1e-5, 4.0, 8
    nodes = [(0, 0, h * i / n) for i in range(n + 1)]
    members = [{"i": i, "j": i + 1, "E": E, "G": 80e6, "A": 0.01, "Iy": I, "Iz": I, "J": I} for i in range(n)]
    euler = math.pi ** 2 * E * I / (2 * h) ** 2
    push = [{n: (1.0, 0, 0, 0, 0, 0)}]
    still = frame.solve_nodal(nodes, members, {0: (True,) * 6}, push)["displacements"][0][n][0]
    loaded = frame.solve_nodal(nodes, members, {0: (True,) * 6}, push, axial=[-euler / 2] * n)["displacements"][0][n][0]
    assert loaded / still == pytest.approx(2.0, rel=0.02)  # 1 / (1 - P / Pcr)
    r = frame.solve_nodal(nodes, members, {0: (True,) * 6}, push, axial=[-euler / 2] * n)
    assert abs(r["Mz"][0, 0, 0]) + abs(r["My"][0, 0, 0]) == pytest.approx(1.0 * h + euler / 2 * loaded, rel=1e-6)  # H h + P d
    assert abs(r["Mz"][0, -1, -1]) + abs(r["My"][0, -1, -1]) < 1e-9
    with pytest.raises(frame.Unstable):
        frame.solve_nodal(nodes, members, {0: (True,) * 6}, push, axial=[-1.05 * euler] * n)


# ---------------------------------------------------------------- walls

def test_only_marked_walls_brace():
    l1, _l2 = bay(span=6.0)
    guid = concrete_wall(l1, 0, 0, 6, 0, marked=False)
    put(wind_speed=40.0)
    loose = SA.run_analysis()
    assert loose["ok"] and not loose["_analysis"].lateral.piers
    mark(guid)
    braced = SA.run_analysis()
    pier = next(w for w in braced["walls"] if "pier" in w)
    assert pier["guid"] == guid and pier["V"] > 0 and pier["status"] == "pass" and "vertical" in pier["reinforcement"]
    x = lambda r: abs(np.mean([v for v in [r["_analysis"].cases["Wx"]["node"][n][0] for n in r["_analysis"].cases["Wx"]["node"]]]))  # noqa: E731
    assert x(loose) > 0
    assert braced["sway"]["displacement"] < loose["sway"]["displacement"]
    # the frame's columns are relieved along the wall
    top = lambda r: max(m["My"] + m["Mz"] for m in r["members"] if m["kind"] == "column")  # noqa: E731
    assert top(braced) < top(loose)


def _model(walls, settings=None, slab=((0, 0), (8, 0), (8, 6), (0, 6))):
    assert call("new_project", "Walls")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    l2 = call("add_storey", "Level 2", 3.0)["guid"]
    guids = [concrete_wall(l1, *w) for w in walls]
    st = call("slab_types")["types"][0]["guid"]
    assert call("create_slab", l2, st, json.dumps([list(p) for p in slab]))["ok"]
    put(**{"wind_speed": 40.0, **(settings or {})})
    return l1, l2, guids


def test_a_wall_on_one_side_turns_the_building():
    even = [(0, 0, 8, 0), (0, 6, 8, 6), (0, 0, 0, 6), (8, 0, 8, 6)]
    _model(even)
    r = SA.run_analysis()
    model = r["_analysis"].lateral
    assert r["ok"] and r["members"] == [] and len([w for w in r["walls"] if "pier" in w]) == 4
    solved = lateral.solve(model, [r["_analysis"].cases["Wx"]["node"], r["_analysis"].cases["Tx"]["node"]])
    centred, turned = (lateral.movement(model, model.levels[0], d) for d in solved["displacements"])
    assert abs(centred[2]) < 1e-9 < abs(turned[2])
    total = sum(v[0] for v in r["_analysis"].cases["Wx"]["node"].values())
    assert -sum(v[0][0] for v in solved["reactions"].values()) == pytest.approx(total, rel=1e-6)
    # the off-centre case is a pure turn: 0.15 x the width x the force
    turn = sum(model.nodes[n][0] * v[1] - model.nodes[n][1] * v[0] for n, v in r["_analysis"].cases["Tx"]["node"].items())
    width = float(model.hi[1] - model.lo[1])
    assert turn == pytest.approx(0.15 * width * total, rel=1e-6)
    _model([(0, 0, 8, 0), (0, 0, 0, 6), (8, 0, 8, 6)])  # no wall on the far side
    r = SA.run_analysis()
    model = r["_analysis"].lateral
    skew = lateral.movement(model, model.levels[0], lateral.solve(model, [r["_analysis"].cases["Wx"]["node"]])["displacements"][0])
    assert abs(skew[2]) > 1e-7


def test_walls_that_meet_work_as_a_core():
    def stiffness(walls):
        _model(walls, slab=((0, 0), (3, 0), (3, 3), (0, 3)))
        an = SA.run_analysis()["_analysis"]
        case = lateral.push(an.lateral, an.lateral.levels[0], 0, 100.0)
        u = lateral.solve(an.lateral, [case])["displacements"][0]
        return 100 / lateral.movement(an.lateral, an.lateral.levels[0], u)[0]

    joined = stiffness([(0, 0, 3, 0), (3, 0, 3, 3), (0, 3, 3, 3), (0, 0, 0, 3)])
    apart = stiffness([(0.4, 0, 2.6, 0), (3, 0.4, 3, 2.6), (0.4, 3, 2.6, 3), (0, 0.4, 0, 2.6)])
    assert joined > 1.3 * apart * 1.0


def test_a_door_makes_two_piers():
    l1, _l2, _guids = _model([(0, 6, 8, 6), (0, 0, 0, 6), (8, 0, 8, 6)])
    guid = concrete_wall(l1, 0, 0, 8, 0, door=4.0)
    r = SA.run_analysis()
    rows = [w for w in r["walls"] if w["guid"] == guid]
    assert [w["pier"] for w in rows] == [1, 2]
    assert sum(w["length"] for w in rows) == pytest.approx(7.0, abs=0.05)


def test_a_marked_wall_in_the_air_does_not_brace_and_says_so():
    l1, l2 = bay(span=6.0)
    concrete_wall(l2, 0, 0, 6, 0)
    put(wind_speed=30.0)
    r = SA.run_analysis()
    assert any("no load-bearing wall or foundation is under it" in w for w in r["warnings"])


def test_two_storeys_of_walls_stand_on_each_other():
    l1, l2, guids = _model([(0, 0, 8, 0), (0, 6, 8, 6), (0, 0, 0, 6), (8, 0, 8, 6)])
    upper = [concrete_wall(l2, *w) for w in ((0, 0, 8, 0), (0, 6, 8, 6), (0, 0, 0, 6), (8, 0, 8, 6))]
    r = SA.run_analysis()
    rows = {w["guid"]: w for w in r["walls"] if "pier" in w}
    assert set(rows) == set(guids) | set(upper) and len(r["_analysis"].lateral.levels) == 2
    assert rows[guids[0]]["V"] > rows[upper[0]]["V"] and rows[guids[0]]["base_kN"] > rows[upper[0]]["base_kN"]


# ---------------------------------------------------------------- wind

def test_a_hill_speeds_up_the_wind():
    flat = cfg(wind_speed=30.0)
    hill = {**flat, "hill_shape": "ridge", "hill_height": 60.0, "hill_length": 240.0}
    assert designcodes.orography(flat, 10) == 1.0
    top = designcodes.orography(hill, 10)
    # slope 0.25, z / Le = 0.0417: s = 1.0124 - 1.9115 r + 1.8133 r2 ...
    r = 10 / 240
    assert top == pytest.approx(1 + 2 * 0.25 * (1.0124 - 1.9115 * r + 1.8133 * r ** 2 - 0.8575 * r ** 3 + 0.1552 * r ** 4), rel=1e-6)
    assert 1.0 < designcodes.orography({**hill, "hill_distance": 100.0}, 10) < top
    # ASCE 7 figure 26.8-1, exposure C: H / Lh 0.5, at the crest and on the ground: Kzt = (1 + 0.72)2
    asce = cfg("aci", hill_shape="ridge", hill_height=60.0, hill_length=240.0)
    assert designcodes.orography(asce, 0) == pytest.approx(1.725, abs=0.001)


def test_asce_pressure_and_gusts():
    # exposure C, 10 m: Kz = 1.0; 0.613 x 0.85 x 50^2 = 1303 N/m2
    assert designcodes.velocity_pressure(50, "II", 10) == pytest.approx(1.303, rel=0.01)
    stiff, tower = cfg(wind_speed=30.0), cfg("aci", wind_speed=50.0)
    assert designcodes.gust_factor(stiff, 10, 10, 10, 2.0) == 1.0
    assert designcodes.gust_factor(stiff, 100, 25, 25, 0.46) == pytest.approx(0.95, abs=0.1)  # EN 1991-1-4 annex D: about 0.95
    assert designcodes.gust_factor(stiff, 100, 25, 25, 0.15) > designcodes.gust_factor(stiff, 100, 25, 25, 0.46)
    assert designcodes.gust_factor(tower, 10, 10, 10, 2.0) == 0.85
    assert designcodes.gust_factor(tower, 180, 30, 30, 0.2) > 0.95


def test_wind_lifts_the_roof():
    assert call("new_project", "Roof")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    ct, bt = call("column_types")["types"][0]["guid"], call("beam_types")["types"][0]["guid"]
    corners = [(0, 0), (10, 0), (10, 10), (0, 10)]
    for x, y in corners:
        call("create_column", l1, ct, x, y, 3.0)
    for a, b in zip(corners, corners[1:] + corners[:1]):
        call("create_beam", l1, bt, *a, *b, 3.0)
    l2 = call("add_storey", "Roof", 3.0)["guid"]
    g = call("create_slab", l2, call("slab_types")["types"][0]["guid"], json.dumps([list(c) for c in corners]))["guid"]
    B._model.by_guid(g).PredefinedType = "ROOF"
    put(wind_speed=45.0)
    r = SA.run_analysis()
    an = r["_analysis"]
    up = sum(l["w"][2] * SA._loaded_length(an, l) for l in an.cases["U"]["member"])
    # e = 2 h: a strip of 0.64 m or so round the roof takes the edge value
    q, strip = an.suction["inner"] / 0.9, an.suction["strip"]
    edge = 100 - (10 - 2 * strip) ** 2
    assert up == pytest.approx(q * (0.9 * (100 - edge) + 1.6 * edge), rel=0.05)
    assert "U" in r["combinations"]["ULS wind light +X"] and "U" not in r["combinations"]["ULS wind +X"]
    assert min(x["min"] for x in r["reactions"]) < min(x["force"][2] for x in r["reactions"])


# ---------------------------------------------------------------- earthquake and second order

def test_the_seismic_coefficient_of_each_code():
    # EN 1998-1: ground B type 1, 0.2 g, q 1.5, T on the plateau: 0.2 x 1.2 x 2.5 / 1.5
    assert designcodes.seismic(cfg(seismic_ag=0.2), 6, 2, None)["coefficient"] == pytest.approx(0.4, rel=1e-6)
    assert designcodes.seismic(cfg(seismic_ag=0.2), 12, 4, None)["coefficient"] == pytest.approx(0.34, rel=1e-6)  # x 0.85
    # ASCE 7: SDS / (R / Ie), and SD1 / (T R / Ie) for long periods
    a = cfg("aci", seismic_sds=1.0, seismic_sd1=0.6, seismic_factor=5.0)
    assert designcodes.seismic(a, 6, 2, None)["coefficient"] == pytest.approx(0.2)
    tall = designcodes.seismic(a, 80, 25, None)
    assert tall["coefficient"] == pytest.approx(0.6 / (0.0488 * 80 ** 0.75 * 5)) and 1 < tall["power"] < 2
    # INPRES-CIRSOC 103: zone 4, site D, R 3.5: 2.5 x 0.40 / 3.5
    c = designcodes.seismic(cfg("cirsoc", seismic_ag=0.35, seismic_soil="D"), 6, 2, None)
    assert c["coefficient"] == pytest.approx(2.5 * 0.40 / 3.5) and c["vertical"] == pytest.approx(0.20)


def test_an_earthquake_reaches_the_supports():
    bay()
    put(seismic_ag=0.25)
    r = SA.run_analysis()
    q = r["seismic"]
    model = r["_analysis"].lateral
    level = model.levels[0]
    assert q["weight"] == pytest.approx(level.weight["G"] + 0.3 * level.weight["Q"], rel=0.01)
    shear = q["directions"][0]["shear_kN"]
    assert sum(v[0] for v in r["_analysis"].cases["Ex"]["node"].values()) == pytest.approx(shear, rel=1e-3)
    assert r["drift"]["movement"] > 0 and any(n.startswith("ULS quake +X+Y") for n in r["combinations"])
    assert r["combinations"]["ULS quake +X+Y left"] == {"G": 1.0, "Q": 0.3, "S": 0.0, "Ex": 1.0, "Ey": 0.3, "Rx": 1.0}
    assert {c.ActionSource for c in B._model.by_type("IfcStructuralLoadCase")} == set()
    assert call(SA.analyse_structure, True)["ok"]
    assert "EARTHQUAKE_E" in {c.ActionSource for c in B._model.by_type("IfcStructuralLoadCase")}
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(B._model, logger, express_rules=True)
    assert logger.statements == []


def test_a_flexible_building_gets_second_order_effects():
    bay()
    first = SA.run_analysis()
    assert first["second_order"] is False and first["stability"][0]["alpha"] > 10
    put(second_order="always", wind_speed=40.0)
    r = SA.run_analysis()
    assert r["second_order"] and "ULS lean +X" in r["combinations"]
    put(second_order="never")
    plain = SA.run_analysis()
    col = lambda x: max(m["My"] + m["Mz"] for m in x["members"] if m["kind"] == "column")  # noqa: E731
    assert col(r) > col(plain)
    put(second_order="auto", use_loads={"A": 400.0})
    heavy = SA.run_analysis()
    assert heavy["second_order"] or not heavy["ok"]


# ---------------------------------------------------------------- concrete

def test_beam_bars_follow_the_code():
    en = concrete.strengths(cfg())
    # 300 x 500, d 450, M 150 kNm, C25/30, B500: K = 0.148, z = 0.414 m, As = 150 / (434.8e3 x 0.414)
    steel, back, _u = concrete.bending(150, 0.3, 0.45, 0.05, en)
    assert steel * 1e4 == pytest.approx(8.34, abs=0.01) and back == 0
    steel, back, _u = concrete.bending(400, 0.3, 0.45, 0.05, en)
    assert back > 0 and steel > back
    us = concrete.strengths(cfg("aci"))
    # phi Mn = phi As fy (d - a / 2)
    steel, _b, _u = concrete.bending(150, 0.3, 0.45, 0.05, us)
    a = steel * 420e3 / (0.85 * 28e3 * 0.3)
    assert 0.9 * steel * 420e3 * (0.45 - a / 2) == pytest.approx(150, rel=1e-6)
    assert concrete.strengths(cfg(), "Hormigón H-30")["fc"] == 30 and concrete.strengths(cfg(), "C35/45")["fc"] == 35


def test_shear_and_bars():
    en = concrete.strengths(cfg())
    # V 300 kN: cot 2.5, z 0.405: Asw / s = 300 / (0.405 x 434.8e3 x 2.5) = 6.8 cm2/m
    s, u, largest = concrete.shear(300, 0.3, 0.45, 0.001, en)
    assert s * 1e4 == pytest.approx(6.81, abs=0.1) and u < 1 and largest == pytest.approx(0.3375)
    assert concrete.pick_bars(8.6e-4, 0.24, en)["area"] >= 8.6e-4
    assert concrete.pick_mesh(5e-4, en)["text"] == "Ø8 / 100"
    assert concrete.shear(5000, 0.3, 0.45, 0.001, en)[1] > 1


def test_a_column_needs_more_bars_with_more_load():
    for code in ("eurocode", "aci"):
        st = concrete.strengths(cfg(code))
        light = concrete.column(0.4, 0.4, 3.0, [500], [30], [0], 20, st)
        heavy = concrete.column(0.4, 0.4, 3.0, [1800], [150], [40], 60, st)
        assert light["steel"] < heavy["steel"] and light["utilisation"] < heavy["utilisation"] <= 1
        over = concrete.column(0.4, 0.4, 3.0, [6000], [300], [0], 60, st)
        assert over["utilisation"] > 1 and "too small" in over["reinforcement"]
    # pure compression of the section and its bars, EN: 0.16 x 16.7e3 + As x 435e3
    st = concrete.strengths(cfg())
    N, M = concrete._curve(0.4, 0.4, concrete._layers(0.4, 4, 20, st), st)
    assert N.max() == pytest.approx(0.16 * 25e3 / 1.5 + 4 * concrete.bar_area(20) * 500e3 / 1.15, rel=0.01)


def test_concrete_members_and_slabs_get_bars_in_the_model():
    bay()
    r = call(SA.analyse_structure, True)
    column = next(m for m in r["members"] if m["category"] == "concrete")
    assert "Ø" in column["reinforcement"] and column["governing"] != "stress (concrete, indicative)"
    stored = ifcopenshell.util.element.get_pset(B._model.by_guid(column["guid"]), SA.RESULT_PSET)
    assert stored["Reinforcement"] == column["reinforcement"]
    slab = r["slabs"][0]
    # 4 m x 4 m on four beams: the farthest point is 2 m from a beam, M = w 4^2 / 8
    an = SA.run_analysis()["_analysis"]
    rec = an.slab_loads[slab["guid"]]
    w = (1.35 * rec["G"] + 1.5 * rec["Q"]) / rec["area"]
    assert slab["moment"] == pytest.approx(w * 16 / 8, rel=0.06) and "both ways" in slab["reinforcement"]


# ---------------------------------------------------------------- soil

def test_pressure_under_a_footing():
    assert soil.pressure(400, 0, 0, 2, 2) == 100
    assert soil.pressure(400, 80, 0, 2, 2) == pytest.approx(400 / ((2 - 0.4) * 2))
    assert soil.pressure(400, 420, 0, 2, 2) == math.inf


def test_footings_are_checked_or_proposed():
    l1, _l2 = bay()
    r = SA.run_analysis()
    assert len(r["footings"]) == 4 and all(f["proposed"] and f["status"] != "fail" for f in r["footings"])
    assert call("create_pad_foundation", l1, 0, 0, 0.4, 0.4, 0.3)["ok"]
    assert call("create_pad_foundation", l1, 4, 0, 1.6, 1.6, 0.4)["ok"]
    r = SA.run_analysis()
    mine = {f["size"]: f for f in r["footings"] if not f["proposed"]}
    assert len(mine) == 2 and len(r["footings"]) == 4
    small, large = mine["0.40 x 0.40 x 0.30 m"], mine["1.60 x 1.60 x 0.40 m"]
    assert small["status"] == "fail" and large["status"] == "pass" and "Ø" in large["reinforcement"]
    column = next(x for x in r["reactions"] if x["point"][:2] == [4.0, 0.0])
    sls = column["force"][2] / 1.4  # between 1.35 and 1.5
    assert large["pressure"] > (sls + 25 * 1.6 * 1.6 * 0.4) / 2.56 * 0.9


def test_soft_soil_puts_the_columns_on_springs():
    l1, _l2 = bay()
    for x in (0, 4):
        for y in (0, 4):
            assert call("create_pad_foundation", l1, x, y, 1.2, 1.2, 0.4)["ok"]
    put(wind_speed=40.0)
    rigid = SA.run_analysis()
    put(soil_stiffness=20000.0)
    soft = SA.run_analysis()
    support = next(iter(soft["_analysis"].supports.values()))
    assert support[2] == pytest.approx(20000 * 1.44)
    assert soft["sway"]["displacement"] > rigid["sway"]["displacement"]
    assert soft["total_reaction_kN"] == pytest.approx(soft["total_uls_kN"], rel=1e-6)
    assert call(SA.analyse_structure, True)["ok"]


# ---------------------------------------------------------------- settings

def test_a_design_code_changes_the_defaults_not_the_users_values():
    bay()
    put(design_code="cirsoc", uls_wind={"W": 1.5})
    s = engsettings.get("structure_settings")
    assert s["uls"] == {"G": 1.2, "Q": 1.6, "S": 0.5} and s["uls_wind"] == {"G": 1.2, "Q": 0.5, "S": 0.5, "W": 1.5}
    assert s["concrete_design"]["fy"] == 420 and s["concrete_design"]["cover"] == 0.03
    r = SA.run_analysis()
    assert "ULS dead" in r["combinations"] and "CIRSOC" in r["assumptions"][0]
    shown = call(engsettings.engineering_settings, "structure_settings")
    assert shown["defaults"]["uls"]["G"] == 1.2 and shown["choices"]["design_code"] == ["eurocode", "aci", "cirsoc"]
    put(combinations={"Fire": {"G": 1.0, "Q": 0.5}})
    assert SA.run_analysis()["combinations"]["ULS Fire"] == {"G": 1.0, "Q": 0.5}
    assert not call(engsettings.set_engineering_settings, "structure_settings", '{"design_code": "other"}')["ok"]
    assert not call(engsettings.set_engineering_settings, "structure_settings", '{"bar_sizes": "big"}')["ok"]


def test_walls_are_marked_together():
    st.load(None)
    assert call("new_project", "Muros")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    t = call("wall_types")["types"][0]["guid"]
    walls = [call("create_wall", level, t, 0, y, 5, y, 3.0, "", "")["guid"] for y in (0, 4)]
    bearing = lambda: [call("toggle_load_bearing", json.dumps(g))["marked"] for g in (walls[:1], walls, walls)]  # noqa: E731
    assert bearing() == [True, True, False]
    assert call("toggle_load_bearing", "[]")["walls"] == 0
    st.load(None)
