---
description: Straight, L, U, spiral and sketched stairs, ramps, railings and the rules NicBim checks.
section: Model
order: 150
---

# Stairs, ramps and railings

## Stairs

1. Press **T**.
2. Choose *Stair* and a shape in the options bar.
3. Click where the stair starts, then the direction it climbs. It goes up to the next level.

| Shape | Notes |
|---|---|
| Straight | One flight |
| L-shaped | A quarter landing. Choose left or right |
| U-shaped | A half landing. Choose left or right |
| Spiral | |
| By sketch | Click the walking line. Each corner becomes a landing. **Enter** finishes |

The options bar also sets the width, tread, target riser and landing depth. *Winders* turns the corner
with three winder steps instead of a landing.

NicBim calculates the number of risers from the height and the target riser. When a stair arrives under
a slab, the slab gets an opening. The opening follows the stair.

To change a stair, select it and edit its values in *Properties*.

## Rules

NicBim shows a warning when a stair or ramp is outside the project's limits. It does not stop you.

| Limit | Default |
|---|---|
| Maximum riser | 0.18 m |
| Minimum tread | 0.25 m |
| 2 risers + tread | 0.60 m to 0.65 m |
| Maximum ramp slope | 8.33 % (1:12) |

*File › Project settings…* sets the riser target and the tread for new stairs, the arrow on the plan and
the riser numbers.

## Ramps

Press **T** and choose *Ramp*. Set the slope and the rise in the options bar. Click the start, then the
direction it goes up.

## Railings

Choose *Model › Railing*.

- **On a stair or ramp**: click it. Railings appear on both sides and follow the stair when it changes.
- **By path**: click the points of the path. **Enter** or a double-click finishes.

Set the height in the options bar.
