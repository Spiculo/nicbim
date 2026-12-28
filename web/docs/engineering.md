---
description: Ducts, pipes, systems, sprinklers, circuits and structural members, with sizing calculations and the methods they use.
section: Coordinate
order: 430
---

# MEP and structural engineering

The calculations help you in early design. A qualified engineer must check the results before anyone
builds from them.

## Draw a network

These tools are in the menus. You can also add them to the toolbar: see [The window](interface.md#tools).

| Command | Where |
|---|---|
| Duct…, Pipe…, Cable tray… | *Model* menu. Click the points, **Esc** ends |
| Place terminal or equipment… | *Engineering › MEP*. Click each place, **Esc** ends |
| Drain run… | *Engineering › MEP*. A pipe that falls at a slope. Start at the high end |
| Flexible run… | *Engineering › MEP*. Click the start and the end |
| MEP space… | *Engineering › MEP*. Click inside each room, **Esc** ends |
| Sprinkler head… | *Engineering › Fire protection*. Click each place, **Esc** ends |
| Insulation… | *Engineering › MEP*, with ducts, pipes or trays selected |

Equipment includes diffusers, grilles, air handling units, fans, pumps, water heaters, sanitary fixtures,
floor and roof drains, distribution boards, sockets, switches and lights.

## Systems

*Engineering › MEP › MEP systems…* makes systems and assigns elements to them. A system has a kind, such
as supply air, domestic cold water, sanitary drainage or power.

- *Connect touching ports* joins every pair of free ports that touch.
- *Check network* reports the elements that are not connected to the source.
- *Zones…* groups spaces and equipment.

## Sizing

Each calculation shows a table. *Select failing* selects the elements with a problem. *Apply* writes the
sizes to the model as one undo step.

| Command | Calculates | Default method |
|---|---|---|
| HVAC › Airflow and duct sizing… | Room airflows, duct sizes, pressure drop and fan duty | EN 16798-1 airflows, equal friction with velocity limits |
| Plumbing › Water supply sizing… | Peak flows, pipe sizes and the pressure at each fixture | EN 806-3 loading units, DIN 1988-300 peak flow |
| Plumbing › Drainage sizing… | Sanitary and storm flows, pipe and stack sizes, slopes | EN 12056-2, Manning's formula |
| Electrical › Panel schedule… | Breakers, cables, voltage drop and phase loads | IEC 60364 |
| Fire protection › Sprinkler demand… | Heads, design area, flow and pressure | Density and area from the settings |

To make a circuit, place a distribution board, select the devices and choose *Electrical › Circuit from
selection…*. To make a sprinkler network, place the heads, select them and choose *Fire protection ›
Connect sprinklers…*.

## Natural ventilation

*Engineering › HVAC › Natural ventilation…* estimates the air that enters each room through its openings. It
compares the result with the fresh air that the room needs. The table shows the area that opens, the air
changes per hour, and how the air moves: through one facade, across the room, or through other rooms.

| Opening | How much of it opens by default |
|---|---|
| Windows, and outside doors that slide, fold or are mostly glass | 50 %. Fixed windows do not open |
| Other outside doors | Closed |
| Doors between rooms | 50 % |
| Curtain wall bays set to *Glass that opens* | A strip 0.60 m high |
| Empty wall openings and open bays | All |

Walls and masses in front of an opening slow the wind. To include a building nearby, model it as a mass, or
set the part of the wind that passes in the engineering settings. The wind, the temperature difference and the
values of the table are there too.

The estimate uses formulas for wind and for warm air. It does not simulate the flow of air.

## Structure

*Engineering › Structure › Analyse structure…* takes the loads from the model, runs a frame analysis and
checks the beams, columns, walls, slabs and footings. Choose what the table shows in the dialog. The design
code, the wind speed, the earthquake and the soil are in the same dialog.

| Step | Default |
|---|---|
| Design code | Eurocodes. Also ACI 318 with ASCE 7, and CIRSOC with INPRES-CIRSOC 103 |
| Loads | Self-weight, added dead load of 1.5 kN/m², and imposed load by use. The snow load is zero until you set it |
| Wind | None until you set the basic wind speed. Then it acts along X and Y, at an angle and off centre, and lifts the roofs. Set a hill near the building in the engineering settings |
| Earthquake | None until you set the acceleration of the site. Static forces, for regular buildings |
| Second-order effects | Added when the building is flexible enough to need them |
| Steel and timber | Cross-section and buckling checks, with the EN 1993-1-1 formulas for every design code |
| Concrete | The bars of beams, columns, walls and slabs, with shear and punching |
| Foundations | Soil pressure of 150 kN/m², sliding, lifting and bars. A column without a footing gets a proposed size |
| Deflection | Span/250, or span/125 for cantilevers |
| Sway in the wind | Height/300 |

Only walls that are marked as load-bearing resist wind and earthquake. To mark walls, select them and choose
*Engineering › Structure › Load-bearing walls*. Choose it again to remove the mark. Walls that meet at a
corner work together as a core.

The bars are results in the table. They are not created in the model.

*Force diagrams* draws the axial force, the shear, the bending or the deflected shape over the 3D view. Bending is
on the side in tension. The diagrams go away when you change the model.

*Save results to the model* stores the results. *Show utilisation* colours the members green, amber or red.

## Settings

*Engineering › Engineering settings…* shows every limit, table and coefficient with its default. Your
changes are saved in the project.
