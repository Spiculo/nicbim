# Stable Python API

`kimbim.api` is the supported Python surface for scripts and integrations. Everything else is
internal: `kimbim.app_bridge` is the command table used by the app and the agent and may change
without notice.

```python
from kimbim import api

api.new_project("House")
level = api.levels()[0]["guid"]
wall_type = api.wall_types()[0]["guid"]
api.create_wall(level, wall_type, (0, 0), (6, 0))
api.export_ifc("house.ifc")
```

## Stability

- `api.API_VERSION` follows semantic versioning: a breaking change to a public function raises the
  major version.
- Functions in `api.__all__` are public. A public function is deprecated for at least one minor
  release (it emits `DeprecationWarning`) before removal.
- `api.command(name, *args)` calls any bridge command and decodes its JSON. It is an escape hatch for
  advanced use, not a stability promise on the command names.
- `api.deprecated(name, replacement)` records and warns about a deprecated helper; use it for your own
  extensions that follow the same policy.

## Functions

| Function | Result |
|----------|--------|
| `new_project(name)` | Starts an empty IFC4 project |
| `open_model(path)` / `save_model(path)` | Opens or saves a model |
| `levels()` | Levels with GlobalId, name and elevation |
| `wall_types()` | Wall types available in the project |
| `create_wall(level, type, start, end, height=3.0, ...)` | A wall between two (x, y) points |
| `create_room(level, at, name="Room")` | A room filling the enclosed region around a point |
| `rooms(level)` | Rooms on a level |
| `drawings()` | Drawings with GlobalId, name and kind |
| `generate_drawing(drawing)` | The drawing's SVG for the current state |
| `schedule(id_or_scheme)` | Rows of a schedule by id or scheme |
| `export_ifc(path)` / `export_cobie(path)` | IFC and COBie output |
| `command(name, *args)` | Call a bridge command (advanced) |
| `deprecated(name, replacement="")` | Emit the deprecation warning |

## Samples

Create four walls and a room, then export:

```python
from kimbim import api

api.new_project("Office")
level = api.levels()[0]["guid"]
wall_type = api.wall_types()[0]["guid"]
corners = [(0, 0), (6, 0), (6, 4), (0, 4)]
walls, last = [], ""
for i in range(4):
    wall = api.create_wall(level, wall_type, corners[i], corners[(i + 1) % 4],
                           3.0, last, walls[0] if i == 3 else "")
    walls.append(wall["guid"])
    last = walls[-1]
api.create_room(level, (3, 2), "Office")
api.export_ifc("office.ifc")
```

Run a built-in schedule:

```python
from kimbim import api

for row in api.schedule("walls")["rows"]:
    print(row["values"])
```
