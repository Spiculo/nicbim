# 32 — Tools that are not built yet

Status: **Future**. This page lists what was asked for or found missing in December 2026 and not built, with
the reason and a way to do it. What was built is in [decisions.md](decisions.md), D390 to D406.

## Airflow simulation (CFD)

**Today.** *Engineering › HVAC › Airflow and duct sizing* sizes the ducts. *Natural ventilation* estimates each
room's air through its openings with formulas (D397, D406). Neither one shows the air's path, its speed at a point, or
wind around the building.

**Why not now.** A CFD result depends on the mesh, the turbulence model and the boundary conditions. It needs a
solver, long runs and someone who can judge the result. A picture without that check would mislead the user.

**How to do it.** Use OpenFOAM (GPL-3.0) as a separate program. Do not write a solver.

1. Export the case. Make a closed, simplified surface of the building or of one room, a domain box, and named
   surfaces for the inlet, outlet, walls and openings. The openings come from `naturalvent._openings`.
2. Write the mesh settings (`blockMesh`, `snappyHexMesh`) and a steady `simpleFoam` case with the k-omega SST
   model. Use the wind profile of `windload` for the outside case.
3. Run it outside the app, on this computer or on a server. Show the progress and let the user stop it.
4. Read back a few slices of speed and pressure and show them as a colour layer in the 3D view.
5. Check it against a published case (for example the AIJ benchmark for wind around a building) before release.

Step 1 is useful alone: the user can open the case in another tool.

**Decision needed.** Whether OpenFOAM is installed by the user or run on a server.

## Permissions for people

**Today.** NicBim has settings that limit agents (`agent_changes`, `agent_scripts`) and element locks. Anyone
who can open the `.nic` file can change all of it. NicGit has roles and protected options.

The app reads the rules of a NicGit project and warns about protected settings (D399, step 1).

**Next.** Protected model data, such as levels, and one policy for an organization. See
[33](33-organization-policy.md).

**Still deferred.** Limits by discipline or level, and element leases. They need live sessions with accounts,
which stay behind gate G2 (D388).

## Automatic pipe and duct routing

**Today.** The user clicks the points of a run. Fittings, slopes and sizes are automatic.

**How to do it.** Search a 3D grid between two ports. Give a cost to length, bends and crossings, avoid the
structure, and keep the slope of drains. Show the route as a proposal before it is created. Start with one pipe
between two ports on one level.

## Limits of what was built

D400 to D406 removed the limits that were listed here before. These remain:

| Tool | Not included |
|---|---|
| Fill applied to a wall (D401) | The finish does not follow a wall that moves. Apply the fill again |
| Bracing walls (D402) | Curved walls do not brace |
| Wind (D402) | Friction along long facades and roofs |
| Earthquake (D403) | Modal and time-history analysis. The static method is for regular buildings |
| Steel and timber members | They are checked with the EN 1993-1-1 formulas for every design code. The loads, combinations and strengths do follow the code |
| Concrete design (D404) | Anchorage, laps, crack width and ductile detailing. Sections that are not rectangles or circles get a stress check only. The bars are not created as elements |
| Foundations (D405) | Piles, groundwater, settlement in time, and the bars of rafts |
| Natural ventilation (D406) | Air that rises through stairs, and the path or speed of the air in a room (see CFD) |

## Other gaps

| Gap | Note |
|---|---|
| Building code checks (exits, accessibility, fire) | Rules with the user's own limits exist (D413). Checks of escape routes are not built. IDS checks and clash detection exist |
| Comfort and daylight | Needs weather data and a validated engine, such as EnergyPlus or Radiance, as a separate program |
| Dimension and geometry constraints in sketches | Gate G3 (D387): SolveSpace `libslvs` is recommended |
