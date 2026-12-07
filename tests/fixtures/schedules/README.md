# Schedule parity corpus

The first slice of the Revit parity corpus ([docs/25](../../../docs/25-revit-gap-closure-programme.md)).
It locks the schedule engine's existing output before W5.1–W5.3 add filters, sorting/grouping and
conditional formatting.

## What is here

- `parity_schemes.json`: schedule definitions, one object each. They are data, not Python, so the
  same file can drive a later CLI or a benchmark.
- `tests/python/test_schedule_parity.py`: builds the sample house with `tools/make_house.py`, opens
  it, runs every scheme and asserts explicit counts, values and totals.

The house is generated, not stored. `make_house.py` is deterministic and is already the M3/M4
fixture. The test does not use opaque snapshots: expected values are written next to the assertion,
so a reviewer can see what changed.

## Adding a scheme

1. Add an object to `parity_schemes.json`.
2. Add its expected count/rows/values to `EXPECTED` in the test.
3. Run `pixi run test-py -k schedule_parity -q`.

Keep the baseline schemes free of `filters`, `sort`, `grouping` and `formatting`. Those keys belong
to the W5.1–W5.3 schemes added later; keeping them separate proves that old schemes are unchanged.
