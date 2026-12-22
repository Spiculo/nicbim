# `.nicobj` object format

A library object is one JSON object with `format: "kimbim-object/1"`:

| Field | Meaning |
|-------|---------|
| `id` | Lower-case identifier (`chair`, `office:desk`). |
| `name` | English name; `name_es` is optional. |
| `category` | `furniture`, `lighting`, `sanitary`, `kitchen`, `site` or `office`. |
| `ifc` | IFC classes per schema: `{schema: [type class, predefined type, element class]}`. |
| `origin` | Local origin `[x, y]` in metres. |
| `params` | Parameter definitions: key, kind, label, default (number or formula), limits, options. |
| `materials` | Material slots and their default building materials. |
| `parts` | Swept solids and nested `use` parts. |
| `components` | Part groups shared by several objects. |
| `symbol` | Plan symbol lines and arcs. |

Formulas are expressions over parameter names (earlier parameters and `pi`), for example
`"width * 2"`. They use numbers, `+ - * / ^ %`, comparisons, `and`/`or`/`not`, `if()` and the
functions listed in `objexpr.py`; nothing is evaluated by Python.

## Migration policy

`objects.migrate(data)` is the only migration hook. A missing format or `kimbim-object/0` is upgraded
to the current format with defaults for the optional tables; a file from a newer format is refused
with a clear error rather than guessed. Loaders (`objects.load`, `load_file`, `from_text`) call the
hook, so a stored definition from an older project opens and can be re-saved.

Tests: `tests/python/test_object_migration.py`.
