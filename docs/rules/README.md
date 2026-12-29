# Rule files

NicBim has no building code in it (D413). These files are not part of the app: load one with the *Rules* tab of the Checks
panel, *File › Import...*. Each rule has its article, its words and the address of the official page.

## Montevideo: dwellings

[`uy-montevideo-vivienda.json`](uy-montevideo-vivienda.json) has 33 rules from the Digesto Departamental, Volumen XV,
Título II, Capítulo I "De la higiene de la vivienda". The owner approved the values on 2026-12-28.

**The text comes from archived copies of the official pages** (December 2024 to July 2026), because the live site was not
open from outside Uruguay. Compare the values with the [official site](https://normativa.montevideo.gub.uy/indice/82663)
before you use them for a permit. This file helps you to check a design. It does not replace the regulation.

### Rooms are picked by their names

| Rules | Rooms whose name contains |
|---|---|
| *Baño principal* | Baño, but not *auxiliar* or *secundario* |
| *Baño auxiliar*, *Toilette* | Baño and *auxiliar*; Toilette |
| *Cocina* | Cocina |
| *Pasillo*, *Corredor* | Pasillo; Corredor |
| *Habitación* | Any other name, except service spaces such as Hall, Depósito, Lavadero, Garaje or Terraza |

A room without a name is not checked.

### Warnings, not errors

A rule is a warning when the regulation has an exception that NicBim cannot see: interior kitchens, single-room dwellings,
split bathrooms, secondary stairs, short corridors, railings on the sloped part of a stair.

### One room in each dwelling

*Una habitación de 10 m² con un lado de 2,50 m* (D.3315 A) needs one such room in each dwelling. Put the rooms of each
apartment in a dwelling (*Model › Rooms and finishes › Dwelling...*). A project without dwellings is one dwelling.

### Off at the start

Three stair rules are for collective housing. Tick those that apply.

### Not in the file

- The part of a window that opens, covered patios and patio sizes, ducts, the step formula and ramps.
- The minimum areas of the national law (Ley 13.728, art. 18).

### How values are measured

- The minimum dwelling area is compared with the floor area of the whole building, so it is exact only for one dwelling.
- The area of a window or door is that of its whole frame. The regulation asks for the free area.
- The gap of a railing is the widest space between its posts and balusters, seen from above. It is known for the railings
  that NicBim makes. For a railing of another program the check says that it could not be measured.
- The side of a room is the widest circle that fits. In an L-shaped corridor it can be more than the narrowest part.
