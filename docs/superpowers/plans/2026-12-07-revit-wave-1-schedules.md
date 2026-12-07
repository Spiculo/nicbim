<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Revit Wave 1: schedule filters, sorting/grouping and conditional formatting

> **For agentic workers:** use `superpowers:subagent-driven-development` or
> `superpowers:executing-plans`. Implement task by task, run the verification after each task, and do
> not start a phase before its checkpoint passes.

**Status: built and automatically verified (2026-12-07).** All tasks are implemented. Python tests,
the app suite, SPDX and translations pass. The manual UI check in Task 17 remains for a person at the
screen.

**Goal:** close W5.1–W5.3 of [25](../../25-revit-gap-closure-programme.md): schedule filters,
user sorting/grouping with headers and subtotals, and conditional formatting. Add the first slice of
the parity corpus so later waves inherit a regression suite.

**Architecture:** a schedule scheme stays one JSON object in the project settings (`schedules`).
New keys describe filters, sort keys, grouping options and formatting rules. The Python engine
evaluates them after it collects records and before it returns rows. The app dialog edits the same
JSON. Sheets and XLSX exports carry the formatting. No new dependency and no private format.

**Tech Stack:** Python 3.12 (pixi), IfcOpenShell 0.9, C++/Qt 6, pytest, ctest, openpyxl.

**Spec:** [25](../../25-revit-gap-closure-programme.md) W5.1–W5.3, [24](../../24-revit-parity-gaps.md)
P0-6, [14](../../14-tool-inventory.md) §15. Existing decisions: D77 (schedules), D92 (schedule
units and minimum opening area), D181 (calculated fields), D112 (schedules on sheets).

## Scope

In scope:

- Filters: flat AND/OR rules over any field (attributes, info, quantities, properties, formulas).
- Sorting: ordered sort keys, ascending or descending.
- Grouping: group headers, group footers with subtotals, and the existing grand total.
- Conditional formatting: per-field rules with fill, text colour and bold; dialog, sheet and XLSX.
- Parity corpus v1: a data-driven schedule fixture and a regression test.

Out of scope (later W5 slices):

- Key schedules, view filters, scope boxes, matchlines, dependent views, annotation crop, general
  legend views.
- Multi-category schedules beyond the existing class list.
- Schedule filters on linked models or worksets (they do not exist yet).
- A full schedule editor redesign beyond the tabs this plan adds.

## Global constraints

- Every source file starts with `SPDX-License-Identifier: GPL-3.0-or-later` in its first 5 lines.
- Run everything through pixi: `pixi run test-py`, `pixi run app-test-nogui`, `pixi run check-spdx`,
  `pixi run check-translations`.
- Commits: `git commit -s`, conventional prefix. No `Co-Authored-By` or generator lines.
- JSON keys, error codes and object names: English. UI: English and Spanish.
- Pre-1.0: old schemes without the new keys must behave exactly as today. No migration step is
  needed, but a missing key must never change rows, order or totals.
- One settings edit is one project-settings change; editing a schedule cell remains one undo step.
- The save path writes only known keys. Add each new key to the allow-list so an editor round-trip
  does not drop it.
- No new dependency.

## Scheme v2 data model

Add four optional keys to a scheme:

```json
{
  "filters": {
    "op": "and",
    "rules": [
      {"field": {"source": "property", "pset": "Pset_WallCommon", "name": "IsExternal"},
       "op": "is_true"},
      {"field": {"source": "quantity", "name": "area"}, "op": "gt", "value": 10}
    ]
  },
  "sort": [
    {"field": {"source": "quantity", "name": "area"}, "descending": true},
    {"field": {"source": "attribute", "name": "Name"}, "descending": false}
  ],
  "grouping": {"headers": true, "footers": true, "totals": true},
  "formatting": [
    {"field": {"source": "quantity", "name": "area"},
     "rules": [
       {"op": "gt", "value": 20,
        "style": {"fill": "#ffe5e5", "text": "#990000", "bold": true}}
     ]}
  ]
}
```

Rules:

- A **field** has the same shape as an entry in `fields[]`.
- `filters` is a **flat** list. `op` is `and` or `or` and applies to every rule. No nested groups.
- `filters` absent, `null` or with an empty `rules` list means "no filter".
- `sort` is ordered. Absent means the current default: level by elevation, then the first four
  field values, natural order. Present means exactly those keys; ties fall back to the first column.
- `grouping` only changes output when the window's merge checkbox is on (`merge=true`). It adds
  header and footer rows around each merged group. `totals` adds subtotals to the footer row. The
  grand total row is unchanged.
- `formatting` is per **displayed** field. `field` must be one of the scheme's `fields`. Rules are
  evaluated in order; the first match wins. Styles: `fill` and `text` are `#rrggbb` or empty;
  `bold` is a boolean. The table, sheet SVG, PDF and XLSX use the same styles.
- Units: records are scaled to the scheme's unit **before** filters, sort and formatting run. A
  threshold is written in the same unit the table shows (cm, mm or m). Formula results are plain
  numbers and are not scaled, as today.
- Unknown fields are allowed in JSON but produce no values; the UI only offers fields from
  `schedule_fields`. `formatting.field` must be a column, so it is strict.
- Limits: 50 filter rules, 8 sort keys, 20 formatting fields, 20 rules per field.

### Operators

| Kind | Operators |
|---|---|
| Text | `eq`, `ne`, `contains`, `not_contains`, `starts_with`, `ends_with`, `is_empty`, `is_not_empty` |
| Number | `eq`, `ne`, `gt`, `gte`, `lt`, `lte`, `is_empty`, `is_not_empty` |
| Boolean | `is_true`, `is_false`, `is_empty`, `is_not_empty` |

Text comparison is case-insensitive. `is_empty` matches `None` and `""`. A missing value only
matches `is_empty`. `eq`/`ne` work for any kind.

## Review focus

1. **Old behaviour is untouched.** A scheme with none of the new keys returns the same rows, order,
   totals, CSV and sheet output as today. Test with the built-in walls/doors schedules.
2. **Filters on hidden fields.** A filter may use a field that is not a column; the record
   collection must include it and the formula dependencies it needs.
3. **Units.** A cm schedule filters on cm, sorts on cm and formats on cm, not metres.
4. **Merged rows.** Filters run before merging; sorting and formatting run after merging. A group
   footer sums the already-filtered rows.
5. **Sheet and export parity.** The same style appears in the dialog, the sheet SVG, the PDF and the
   XLSX. CSV has no styles and says so.
6. **Bad JSON never crashes.** Every new key is validated; `schedule` returns `{"ok": false,
   "error": "..."}` and the sheet raises a clean error.

---

## Phase 0 — Baseline corpus and cache fix

### Task 1: Add the schedule parity corpus v1

**Files:**
- Create `tests/fixtures/schedules/parity_schemes.json`
- Create `tests/fixtures/schedules/README.md`
- Create `tests/python/test_schedule_parity.py`

**Steps:**
- [ ] Create four baseline schemes that use only today's features: `doors-by-level` (merged),
  `walls-face-areas`, `rooms`, and `materials` (takeoff). Keep the JSON in the fixture file, not in
  the test.
- [ ] The test builds `tools/make_house.py` into a module-scoped tmp path, opens it, and runs every
  scheme. Assert: `ok`, data row count, the columns, the total values where they are deterministic,
  and that every data row has at least one GlobalId.
- [ ] Add a test that exports one scheme to CSV and one to XLSX and asserts the header and total row.
- [ ] Add a test that places one scheme on a sheet (`sheets.place_schedule`), renders the sheet SVG,
  and asserts the `kimbim-schedule` group contains the title and the expected number of row texts.
- [ ] Document in the README: what the corpus is, how to add a scheme, that expected values are
  explicit (no opaque snapshots), and that later waves add house/office fixtures.
- [ ] Run `pixi run test-py -k schedule_parity -q`.

**Commit:** `test(schedules): add the first parity corpus`

### Task 2: Fix the record-cache key

**Files:**
- Modify `python/kimbim/schedules.py`
- Modify `tests/python/test_schedules.py`

**Problem:** `compute()` caches records by `(model id, state id, classes, fields)`. It ignores
`min_opening_area` and `takeoff`, and it will ignore filter-only fields. A scheme that changes only
the minimum opening area currently reuses stale records.

**Steps:**
- [ ] Add `_record_fields(scheme)` that returns every field needed: columns, filter leaves, sort
  keys, formatting fields, and the transitive dependencies of formula fields. Keep a visited set to
  stop cycles.
- [ ] Add `_field_from_key(key)` for formula references: `quantity:volume`, `attribute:Name`,
  `info:level`, `property:Pset:Name` (split the first two colons), and `formula:<expr>`.
- [ ] Use `_record_fields` in `_collect()` and pass it to `_takeoff()` instead of `scheme["fields"]`.
- [ ] Add `takeoff`, `min_opening_area` and `_record_fields` to the cache key.
- [ ] Add a test: compute the same walls scheme twice with different `min_opening_area` values and
  assert the opening areas change; assert `_records_cache` holds one entry when only the filter
  changes (after Task 4).
- [ ] Run `pixi run test-py -k schedules -q`.

**Commit:** `fix(schedules): key the record cache by everything that changes records`

**Checkpoint 0:** baseline corpus and cache tests pass; no behaviour change.

---

## Phase A — W5.1 filters

### Task 3: Extend the scheme model, validation and save path

**Files:**
- Modify `python/kimbim/schedules.py`
- Modify `tests/python/test_schedules.py`

**Steps:**
- [ ] Add constants: `FILTER_OPS`, `TEXT_OPS`, `NUMBER_OPS`, `BOOL_OPS`, `MAX_FILTER_RULES`,
  `MAX_SORT_KEYS`, `MAX_FORMAT_FIELDS`, `MAX_FORMAT_RULES`.
- [ ] Factor the existing field checks in `scheme_error` into `_field_error(field, where)` and reuse
  it for columns and condition fields.
- [ ] Add `_condition_error(rule, where, field_required=True)`:
  - `field` is a dict with a valid source/name; property needs `pset`.
  - `op` is in `FILTER_OPS`.
  - `gt/gte/lt/lte` need a number; `contains/not_contains/starts_with/ends_with` need a string;
    `is_empty/is_not_empty/is_true/is_false` take no value.
- [ ] Add `_filters_error(filters)`: dict, `op` in `and/or`, `rules` a list within the limit, each a
  leaf condition. Reject unknown keys? Keep them (forward compatibility); validate known ones.
- [ ] Add `_sort_error(sort)`: list within the limit, each `{field, descending}`, field valid,
  descending boolean, no duplicate field keys.
- [ ] Add `_grouping_error(grouping)`: dict, `headers/footers/totals` booleans when present.
- [ ] Add `_formatting_error(formatting, scheme)`: list within the limit; each field valid **and
  present in `scheme["fields"]`**; rules within the limit; each rule valid; style `fill`/`text`
  match `^#[0-9a-fA-F]{6}$` or are empty; `bold` is a boolean.
- [ ] Call all four from `scheme_error`, in this order: filters, sort, grouping, formatting.
- [ ] Add the four keys to the `save_schedule_scheme` allow-list.
- [ ] Add `kind` to each field returned by `schedule_fields` (`text`, `number`, `bool`, `any`).
  Quantity kinds map through `QUANTITIES`; formula is `number`; property kind is inferred from the
  first non-null sample value, else `any`.
- [ ] Tests: valid old scheme; each invalid case (bad op, missing value, bad colour, formatting field
  not a column, too many rules); a valid v2 scheme round-trips through `save_schedule_scheme` and
  `schedule_schemes`.
- [ ] Run `pixi run test-py -k schedules -q`.

**Commit:** `feat(schedules): add filter, sort, grouping and formatting keys`

### Task 4: Evaluate filters in `compute`

**Files:**
- Modify `python/kimbim/schedules.py`
- Modify `tests/python/test_schedules.py`

**Steps:**
- [ ] Add `_kind_of(field)`: quantity -> `QUANTITIES[name][0]`; formula -> `number`; else `text`.
- [ ] Add `_scale_records(records, fields, unit)`: return new records with numeric values for
  length/area/volume fields multiplied by `_kind_factor`; do not scale formulas, counts, booleans or
  text. Never mutate the cached records.
- [ ] Add `_matches(value, op, target)` with the operator table and case-insensitive text.
- [ ] Add `_filter_match(record, filters)`; no rules -> true; `and`/`or` across rules.
- [ ] In `compute`, after `_collect` and `_scale_records`, filter the records. Keep the existing
  default sort when `sort` is absent.
- [ ] Make sure filter-only fields are present in `_record_fields` so `collect_elements` fills them.
  For a formula filter, its dependencies are included and the formula is evaluated before scaling.
- [ ] Tests:
  - text (`info:level eq "Level 1"`), number (`quantity:volume gt 1`), boolean
    (`Pset_WallCommon.IsExternal is_true`), property string, `is_empty`.
  - AND and OR across two rules.
  - a filter on a field that is not a column.
  - a filter with `unit="cm"` uses cm thresholds.
  - no matches: `rows == []`, `count == 0`, totals are `None`.
  - the cache is reused when only the filter changes.
- [ ] Run `pixi run test-py -k schedules -q`.

**Commit:** `feat(schedules): filter rows by field conditions`

### Task 5: Filters tab in the scheme dialog

**Files:**
- Modify `app/src/SchedulesDialog.h`
- Modify `app/src/SchedulesDialog.cpp`

**Steps:**
- [ ] Replace the single scheme body with a `QTabWidget` (`scheduleSchemeTabs`). Keep the existing
  classes/fields/formula UI in the first tab, "Fields".
- [ ] Add a "Filters" tab:
  - `QComboBox* m_filterOp` (`and`/`or`), object name `scheduleFilterOp`.
  - `QTableWidget* m_filterRules` with columns Field, Condition, Value, object name
    `scheduleFilterRules`; read-only, row selection.
  - `QComboBox* m_filterField` (`scheduleFilterField`), `QComboBox* m_filterCondition`
    (`scheduleFilterCondition`), `QLineEdit* m_filterValue` (`scheduleFilterValue`), and buttons
    `scheduleFilterAdd`, `scheduleFilterUpdate`, `scheduleFilterRemove`.
  - Add/Update read the form into the selected row or append; selecting a row fills the form.
  - `m_filterField` is filled by `reloadConditionFields()` from `schedule_fields` for the checked
    classes; item data is the field object. Operators follow the field's `kind`; reset the value
    when the operator changes to an empty one.
- [ ] `scheme()` writes `filters` only when there is at least one rule; `op` comes from the combo.
- [ ] The constructor loads `scheme["filters"]` into the table and combo.
- [ ] `reloadFields()` calls `reloadConditionFields()` so the three tabs share the field list.
- [ ] Keep the group-by tick boxes in the Fields tab; add a tooltip that grouping options are in the
  Sorting/Grouping tab.
- [ ] Add `tr()` strings for every new label. No hard-coded English in the UI.
- [ ] Run `pixi run app-build`.

**Commit:** `feat(schedules): add the filter editor`

### Task 6: Agent and CLI surface for filters

**Files:**
- Modify `python/kimbim/agent/tools/documentation.py`
- Modify `tests/python/test_agent_documentation.py`

**Steps:**
- [ ] Add `filters`, `sort`, `grouping`, `formatting` to the `schedules.save` schema as
  `{"type": "object"}` / `{"type": "array"}` with clear descriptions. They are pass-through: the
  bridge validates them.
- [ ] Add optional parameters to `schedules_save` and copy them into `scheme` when not `None`.
- [ ] Test: save a scheme with a filter; `schedules.get` returns only the matching rows; an invalid
  operator is a clean tool error; `schedules.list` still lists it.
- [ ] Run `pixi run test-py -k agent_documentation -q`.

**Commit:** `feat(agent): let schedules.save set filters, sort and formatting`

**Checkpoint A:** filters work in Python, the dialog and the agent; old schemes are unchanged.

---

## Phase B — W5.2 sorting and grouping

### Task 7: Evaluate sort keys and build grouped rows

**Files:**
- Modify `python/kimbim/schedules.py`
- Modify `tests/python/test_schedules.py`

**Steps:**
- [ ] Add `_sort_rows(rows, sort, columns)`: stable sort by the ordered keys; `None` last;
  numeric and text use `_natural`; ties fall back to the first column. When `sort` is absent, keep
  the current default sort of records.
- [ ] Add row metadata. Header/footer rows get `kind` (`"group_header"` / `"group_footer"`); data
  rows keep today's shape (no `kind`), so an old scheme's JSON is unchanged. Keep `guids`, `values`,
  `count`, `varies` on every row.
- [ ] When `merge` is true and `grouping.headers/footers` are on:
  - Build one header row per group, in group order. Its values show the group fields that are also
    columns; other cells are `null`. `guids` is empty, `count` is 0.
  - Build one footer row after each group when `grouping.footers` is on. It shows the group label
    and count; `grouping.totals` adds the sum of every column with `sum=True` in that group
    (off = label and count only). Non-summed cells are `null`.
  - Do not add headers/footers when `merge` is false.
- [ ] Sort data rows before building groups. Header/footer rows stay attached to their group.
- [ ] Keep the grand total row at the end, as today.
- [ ] `count` in the reply is still the number of **data elements**, not rows.
- [ ] Tests:
  - sort by `quantity:area` descending and ascending; ties keep natural order.
  - sort by a field that is not a column.
  - group headers and footers with subtotals; `grouping.totals=false` gives blank footers.
  - no `sort`/`grouping` keys gives byte-for-byte the same rows as before (compare a deep copy of
    the old output).
  - a group footer's subtotal equals the sum of its data rows.
- [ ] Run `pixi run test-py -k schedules -q`.

**Commit:** `feat(schedules): sort and group schedule rows`

### Task 8: Sorting/Grouping tab in the scheme dialog

**Files:**
- Modify `app/src/SchedulesDialog.h`
- Modify `app/src/SchedulesDialog.cpp`

**Steps:**
- [ ] Add a "Sorting/Grouping" tab:
  - `QTableWidget* m_sortKeys` (Field, Order), object name `scheduleSortKeys`.
  - `QComboBox* m_sortField` (`scheduleSortField`), `QComboBox* m_sortOrder`
    (`scheduleSortOrder`: Ascending/Descending), buttons `scheduleSortAdd`, `scheduleSortUpdate`,
    `scheduleSortRemove`.
  - `QCheckBox* m_groupHeaders` (`scheduleGroupHeaders`), `m_groupFooters`
    (`scheduleGroupFooters`), `m_groupTotals` (`scheduleGroupTotals`).
  - A label explains that the group fields are the ticked fields in the Fields tab.
- [ ] `scheme()` writes `sort` only when the list is non-empty, and `grouping` only when any option
  is on. `descending` is a JSON bool.
- [ ] Load existing `sort`/`grouping` into the tab.
- [ ] Run `pixi run app-build`.

**Commit:** `feat(schedules): add the sorting and grouping editor`

### Task 9: Render grouped rows in the schedule window

**Files:**
- Modify `app/src/SchedulesDialog.cpp`
- Modify `app/src/SchedulesDialog.h`

**Steps:**
- [ ] Add `KindRole` (`Qt::UserRole + 3`) to the first cell of every row. `fill()` reads
  `row["kind"]` (default `"data"`).
- [ ] Header/footer rows: bold, not editable, not selectable; no GlobalIds. Data rows keep the
  current flags. The total row stays at the last table row.
- [ ] `dataRows()` returns the number of `kind == "data"` rows, not the table row count. Store
  `m_lastRow` for the total row.
- [ ] `onItemChanged` ignores every row that is not `kind == "data"`.
- [ ] `itemSelectionChanged` ignores header/footer rows (they have no guids).
- [ ] The status line still reports elements and, when merged, data rows.
- [ ] Run `pixi run app-build`.

**Commit:** `feat(schedules): show grouped rows in the schedule window`

**Checkpoint B:** sorting and grouping work in Python, the dialog and the window; old schemes are
unchanged.

---

## Phase C — W5.3 conditional formatting

### Task 10: Evaluate formatting rules

**Files:**
- Modify `python/kimbim/schedules.py`
- Modify `tests/python/test_schedules.py`

**Steps:**
- [ ] Add `_format_style(value, rules)`: first matching rule wins; return
  `{"fill": ..., "text": ..., "bold": ...}` or `None`. Reuse `_matches`.
- [ ] For each data row, build `styles`: a list aligned with `columns`, each `None` or a style dict,
  only when `formatting` is non-empty. Header/footer rows always get `{"bold": true}` on every cell.
  An old scheme with no formatting and no grouping keeps today's row keys.
- [ ] Formatting fields must be columns; look up the column index by `field_key`. A field that is
  not a column is a validation error (Task 3), so compute can trust it.
- [ ] Apply formatting after unit scaling, so thresholds match the table.
- [ ] Tests: number, text and boolean rules; first match wins; merged rows use the summed value;
  a row with no matching rule has `null`; header/footer rows are bold; the total row is not in
  `rows`.
- [ ] Run `pixi run test-py -k schedules -q`.

**Commit:** `feat(schedules): evaluate conditional formatting`

### Task 11: Carry styles to sheets and exports

**Files:**
- Modify `python/kimbim/sheets.py`
- Modify `python/kimbim/schedules.py`
- Modify `tests/python/test_sheets.py`
- Modify `tests/python/test_schedules.py`

**Steps:**
- [ ] Extend `_table_svg(title, header, body, total_row, entry, css, attr, value, styles=None)`.
  `styles` is a list aligned with `body`, each a list aligned with the header or `None`.
- [ ] In `row(cells, size, bold=False, row_styles=None)`: before the text, draw a `rect` for a cell
  with a `fill`; set the text `fill` and `font-weight="bold"` per cell. Keep the grid lines after the
  fills. A missing style keeps today's output exactly.
- [ ] `_schedule_group` passes `[r.get("styles") for r in data["rows"]]`. Header/footer rows are
  already bold through their styles.
- [ ] `_schedule_height` already counts every row; verify it includes headers/footers.
- [ ] XLSX export: apply `PatternFill` and `Font(bold, color)` per cell from `styles`. Header row and
  total row stay bold. Sanitize the worksheet title (replace `[]:*?/\` and trim to 31 characters);
  a schedule name may contain a colon. Add a test with a colon in the name. CSV ignores styles; add
  a short docstring note.
- [ ] `export` returns the number of **data** rows, not header/footer rows.
- [ ] Tests:
  - a sheet with a formatted schedule contains the fill colour and a bold text element.
  - a footer row appears between groups and the sheet height grows by one row per header/footer.
  - XLSX cell fill/font matches the style; CSV still parses and has the expected header/total.
  - an old scheme's sheet SVG is unchanged.
- [ ] Run `pixi run test-py -k "schedules or sheets" -q`.

**Commit:** `feat(schedules): render formatting on sheets and in XLSX`

### Task 12: Formatting tab in the scheme dialog

**Files:**
- Modify `app/src/SchedulesDialog.h`
- Modify `app/src/SchedulesDialog.cpp`

**Steps:**
- [ ] Add a "Formatting" tab:
  - `QTableWidget* m_formatRules` (Field, Condition, Value, Style), object name
    `scheduleFormatRules`; read-only, row selection.
  - `QComboBox* m_formatField` (`scheduleFormatField`), `QComboBox* m_formatCondition`
    (`scheduleFormatCondition`), `QLineEdit* m_formatValue` (`scheduleFormatValue`).
  - `QPushButton* m_formatFill` (`scheduleFormatFill`), `m_formatText` (`scheduleFormatText`):
    swatch buttons that open `QColorDialog`; a "No colour" action clears the colour.
  - `QCheckBox* m_formatBold` (`scheduleFormatBold`), buttons Add/Update/Remove
    (`scheduleFormatAdd`, `scheduleFormatUpdate`, `scheduleFormatRemove`).
  - The table's Style column shows a small swatch plus "Bold" when set.
- [ ] `scheme()` groups the table rows by field, preserving order, into `formatting`. Omit the key
  when there are no rows.
- [ ] Load existing `formatting` into the table.
- [ ] `m_formatField` only offers the scheme's current columns (formatting is per displayed field).
- [ ] Run `pixi run app-build`.

**Commit:** `feat(schedules): add the conditional formatting editor`

### Task 13: Apply styles in the schedule window

**Files:**
- Modify `app/src/SchedulesDialog.cpp`

**Steps:**
- [ ] In `fill()`, read `row["styles"]` and apply `QBrush` background/foreground and bold to each
  cell. Missing styles leave the default look.
- [ ] Keep the total row's bold font. Do not apply data styles to it.
- [ ] Run `pixi run app-build`.

**Commit:** `feat(schedules): show formatting in the schedule window`

**Checkpoint C:** formatting works in Python, the dialog, the window, sheets and XLSX.

---

## Phase D — Corpus, app tests, docs

### Task 14: Extend the parity corpus

**Files:**
- Modify `tests/fixtures/schedules/parity_schemes.json`
- Modify `tests/fixtures/schedules/README.md`
- Modify `tests/python/test_schedule_parity.py`

**Steps:**
- [ ] Add four schemes that exercise the new keys:
  - `external-walls`: filter on `Pset_WallCommon.IsExternal`, sort by net side area descending,
    formatting above a threshold.
  - `level-1-openings`: filter on level, sort by width, no grouping.
  - `large-rooms`: filter on area, merge, group headers/footers/subtotals, formatting.
  - `walls-in-cm`: `unit="cm"`, filter and formatting thresholds in cm.
- [ ] The test fixture marks the four Level 1 walls `IsExternal=True` and the four Level 2 walls
  `IsExternal=False`, and sets `Pset_DoorCommon.FireRating` on the doors. It does this once per
  module; the schemes that need the properties depend on it.
- [ ] Assert explicit expected counts and values; do not store opaque snapshots.
- [ ] Add a test that a scheme saved with the new keys round-trips through the project settings and
  still computes the same rows.
- [ ] Add a test that the same scheme produces the same output twice, with the cache warm.
- [ ] Run `pixi run test-py -k schedule_parity -q`.

**Commit:** `test(schedules): cover filters, sorting and formatting in the parity corpus`

### Task 15: App tests

**Files:**
- Modify `app/tests/test_main_window.cpp`

**Steps:**
- [ ] Add `scheduleFilterSortAndFormat` near `schedulesSelectAndEdit`:
  - New project, draw four walls with lengths 6, 4, 6, 4.
  - Save a walls scheme with a filter (`quantity:length gt 5`), sort by length descending, and a
    formatting rule (fill red, bold).
  - Open it with `w.openSchedules(...)`; assert `dataRows() == 2`, both rows are 6 m, the first
    cell has the expected background colour and bold font.
- [ ] Add `scheduleGroupHeadersAndFooters`:
  - Save a merged walls scheme with `grouping.headers/footers/totals` on.
  - Assert header/footer rows exist, `guidsOfRow` is empty for them, `dataRows()` counts only data
    rows, and the footer row's total equals the group sum.
- [ ] Add `scheduleSchemeDialogRoundTrips`:
  - Construct `ScheduleSchemeDialog` with a scheme containing filters, sort, grouping and
    formatting; call `scheme()`; compare the four keys to the input (field objects included).
  - No modal interaction is required.
- [ ] Add the new tests to the right test class and register any new widget object names in the test
  helpers.
- [ ] Run the new tests: `pixi run app-test-nogui` (or `ctest --test-dir build/app -R test_main_window
  --output-on-failure` with `KIMBIM_PYTHON_PATH` set as in `pixi.toml`).

**Commit:** `test(app): cover schedule filters, grouping and formatting`

### Task 16: Docs, translations and the decision log

**Files:**
- Modify `docs/14-tool-inventory.md`
- Modify `docs/24-revit-parity-gaps.md`
- Modify `docs/25-revit-gap-closure-programme.md`
- Modify `docs/decisions.md`
- Modify `app/translations/kimbim_es.ts`

**Steps:**
- [ ] `docs/14` §15: mark schedule filters, user sorting/grouping and conditional formatting done;
  note that key schedules, scope boxes, matchlines and legend views remain.
- [ ] `docs/24`: change the P0-6 row from "no schedule filters..." to "filters, sorting/grouping and
  conditional formatting done; key schedules, scope boxes, matchlines, view breaks and annotation
  crop remain".
- [ ] `docs/25`: mark W5.1–W5.3 done and update the first-90-days table.
- [ ] Add a decision row with the next free D number (D261 at the time of writing): the scheme v2
  keys, their semantics, units, limits and the CSV limitation. Status: Decided (agent), with tests.
- [ ] Run `pixi run update-translations`, then `python tools/fill_translations_es.py`, then
  `pixi run check-translations`. Add Spanish for every new string if the filler does not.
- [ ] Run `pixi run check-spdx`.

**Commit:** `docs(schedules): record filters, sorting and conditional formatting`

### Task 17: Final verification

**Steps:**
- [ ] `pixi run test-py`
- [ ] `pixi run app-test-nogui`
- [ ] `pixi run check-spdx`
- [ ] `pixi run check-translations`
- [ ] Manual check:
  - Open the sample house, open Schedules › Walls.
  - Edit the scheme: add a filter on Level, sort by area descending, add a formatting rule.
  - Confirm the table, the sheet, the PDF and the XLSX agree.
  - Turn merge on and confirm headers/footers/subtotals and that old schemes look unchanged.
  - Export a CSV and confirm it still opens (no styles, same values).
- [ ] Record the result in the commit message or the decision row.

**Commit:** `test(schedules): verify wave 1 end to end`

---

## Expected file summary

```text
python/kimbim/schedules.py            scheme keys, validation, record fields, filters, sort,
                                      grouping, formatting, export
python/kimbim/sheets.py               styled table cells
app/src/SchedulesDialog.h/.cpp        four-tab scheme editor, styled rows
app/translations/kimbim_es.ts         Spanish strings
python/kimbim/agent/tools/documentation.py  pass-through schema
tests/python/test_schedules.py        unit and integration tests
tests/python/test_sheets.py           styled sheet test
tests/python/test_schedule_parity.py  corpus runner
tests/fixtures/schedules/             schemes + README
app/tests/test_main_window.cpp        UI tests
docs/14, 24, 25, decisions.md         status, plan and decision
```

## Stop rules

- If a task changes the output of an old scheme, stop and fix it before continuing. The old-scheme
  test is the contract.
- If a style cannot be reproduced in the sheet SVG and the XLSX, stop and decide one representation.
  Do not ship a dialog-only style.
- If the filter/sort/formatting field set makes `collect_elements` slow on the parity house, profile
  before adding caches. The record cache already keys on the field set.
- Do not add key schedules, scope boxes or view filters to this slice. They are separate W5 tasks.
