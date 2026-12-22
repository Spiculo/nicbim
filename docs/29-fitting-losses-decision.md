# W6.5 fitting losses: decision needed

## Current state

- **HVAC sizing** uses `k_elbow`, `k_tee_straight` and `k_tee_branch` from `hvac_settings`, plus a
  per-fitting `KFactor` override stored on the fitting.
- **Plumbing sizing** uses a flat `fittings_allowance` (30 % of friction), not individual K values.
- **Drainage sizing** uses Manning capacity and slope checks; it has no minor-loss table.
- **Electrical sizing** uses cable rating, derating and voltage drop; it has no hydraulic K value.

So "full fitting tables and losses for every discipline" is not a code-only change. It needs a
source for the coefficients and a decision about what NicBim may ship.

## Decision needed

Choose the source and edition for each discipline:

- **HVAC:** SMACNA *HVAC Duct Construction Standards*, ASHRAE *Fundamentals* or EN 1505/1506.
- **Plumbing:** EN 806-3, CIBSE Guide C or ASPE.
- **Drainage:** EN 12056-2 or ASPE.
- **Electrical:** confirm that "loss" means cable derating and voltage drop only, not a K table.

Also choose one of these shipping policies:

1. **Built-in tables.** NicBim ships coefficient tables from the chosen standard. This needs
   permission to reproduce the values and a named edition.
2. **Project-editable tables only.** NicBim ships no new coefficients; the project can enter its
   own K values per discipline, and the calculations use them. The existing HVAC values and the
   plumbing allowance become editable defaults.
3. **Keep the current partial state.** HVAC keeps its three settings and per-fitting overrides;
   plumbing keeps the flat allowance; drainage and electrical stay unchanged.

## Recommendation

Start with **option 2**. It is useful immediately and adds no unverified engineering data:

- expose the existing HVAC K values as an editable table;
- expose the plumbing fittings allowance as an editable table;
- use a per-fitting `KFactor` when present;
- add a cross-discipline `fitting_loss(guid)` lookup for schedules and the system browser;
- add standard tables later, when the source and edition are approved.

Option 1 should not be implemented without the user naming the standard, edition and permission to
ship the values.
