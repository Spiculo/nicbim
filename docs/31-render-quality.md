# Render Quality: what NicBim needs for photo-realistic pictures

**Status: Proposed** (2026-12-21). Nothing here is built. The confirmed facts come from a set of six building
models that were rendered twice: in NicBim, and from the NicBim IFC export in Blender Cycles.

## Summary

- The weak pictures do not come from the computer. They come from the render path. On macOS NicBim cannot
  trace light, so `render` and `pathtrace` fall back to a raster picture (D257).
- The same models, exported as IFC and rendered with Cycles on the same Mac (M5, 10 GPU cores, 16 GB), give
  clean A3 pictures in **19 s** (exterior) and **40 s** (interior) each.
- **A GPU server is not needed for still pictures.** It helps for walkthrough videos and for large batches.
- The recommended change is a **Cycles render path** in NicBim, run as a separate program.

## Why the present picture is limited

| Cause | Where | Effect |
|---|---|---|
| OCCT's ray tracer needs `GL_ARB_bindless_texture`. Apple's OpenGL 4.1 does not have it. | `Viewport::rayTracingAvailable()` in `app/src/Viewport.cpp` | On a Mac, `renderPhoto()` always calls `renderStudio()`: no reflected light, no real glass, no soft shadows |
| OCCT's image-based light crashes on macOS (its shader is GLSL 1.30). | OCCT | No light from a sky picture |
| Objects have one colour, or a texture without relief. | Surfaces and library | Walls and floors look like plastic |
| Rooms have no lamps as light sources. | Data model | Interiors are flat |

A GPU server with an NVIDIA card would make OCCT's path tracer run, because the driver has the extension. It
would not solve materials, lamps, plants or surroundings. Those give most of the difference.

## Measured

Mac M5 (10 GPU cores, 16 GB), Blender 5.3.1, Metal, denoised:

| Picture | Size | Samples | Time |
|---|---|---|---|
| Exterior: bridge, sea, city, trees | 2480 × 1754 | 64 | 19 s |
| Interior: changing room, lit by lamps and daylight | 2480 × 1754 | 64 | 40 s |
| Drafts | 992 × 702 | 24 to 48 | 2 to 31 s |

Loading the scene takes 4 to 9 s more. The largest model (737 rooms) needs most of the memory: do not run a
render and another heavy model job at the same time on 16 GB. The pictures become slow when macOS swaps.

## Proposed work, in order of effect

### 1. A Cycles render path

- Export the open model as a scene: one mesh per type, instances with their placement, a surface name per
  face. The instance groups of [30](30-renderer-instancing.md) already hold this.
- Start Blender in the background (`Blender -b -P scene.py -- job.json`), show progress, return the picture.
  Blender is GPL-3.0-or-later. NicBim is too, so there is no license conflict.
- Blender is about 950 MB. Do not put it in the installer. Find an installed copy, or download it once after
  the user agrees.
- `--style render` keeps its meaning. A new style name (for example `photo`) selects this path. The picture's
  metadata must name the renderer that made it.
- Later option: link Cycles itself (Apache-2.0) and drop the Blender download. This is more work: the scene,
  the materials and the denoiser must be built by hand.

### 2. Surfaces that carry a real material

- Each surface gets colour, roughness, normal map, real size in metres and a kind (glass, metal, water).
- A starter set from Poly Haven (CC0): stone, concrete, plaster, brick, oak, deck, tile, asphalt, sand, grass.
- Water and glass are kinds, not transparent colours.

### 3. An IFC export that keeps the surfaces

These export faults made the external render path hard. They also affect every other IFC viewer.

| Fault | Fix |
|---|---|
| Walls and slabs with layers lose their surface | Write the style of the outer and inner layer on the faces |
| Stairs, railings and imported meshes arrive as `DefaultMaterial` | Write their surface style |
| Some windows arrive with the frame's opening filled | Keep the hole in the frame's profile |
| Rooms and floors with corners less than 0.2 mm apart: IfcOpenShell rejects the shape, viewers skip the element | Merge corners closer than 0.5 mm before export |

Two faults in the model itself also remove parts from the pictures:

| Fault | Fix |
|---|---|
| Elements can share one shape. Deleting one of them removes the shape of the others | Remove a shape only when no other element uses it |
| A curtain wall copied to another level keeps the old `Base` in `KIMBIM_CurtainWall`. The next update builds it at the old height | Write the new base when an element is copied or moved, or read it from the placement |

### 4. Light

- Lamps as light sources: power, colour temperature and beam in the lamp type.
- Sky pictures (HDR) next to the calculated sun and sky.
- Automatic exposure per view. Interiors need it.

### 5. Plants, furniture and surroundings

- Dense plants and trees as render-only proxies: light in the viewport, detailed in the picture.
- Grass scattered near the camera.
- An importer for measured city data: footprints, heights, terrain, trees. Heights from OpenStreetMap were
  wrong by 4 to 7 m on average on six sites in Montevideo.
- A far city: coarse blocks, ground and an aerial photograph out to about 3 km. Without it, a view from the air
  shows where the data ends.
- Haze by distance, in the colour of the sky at the horizon, with a clear distance round the project. It must be
  off in plans, sections and exploded views.
- A check on furniture: a chair looks at its table, a cupboard has its back on a wall. In six models 6.5 % of the
  checks were wrong. Turn an object to the wall or the table beside it when the user places it.

### 6. Views made for presentation

- Cameras that find a good place in a room (eye at 1.55 m, clear of furniture).
- Plans and sections as rendered cuts at a standard scale.
- Line drawings and rendered pictures on one page, with the same scale and the same notes.
- Exploded views: a lift in metres for each storey.
- Sections that draw each layer of a wall or a floor at detail scales. Today they are one solid shape.
- A render queue: one picture after another, never at the same time as another heavy job.

## When a GPU server is worth it

| Job | Mac | Server with an NVIDIA RTX card |
|---|---|---|
| Still pictures, up to A3 at 150 dpi | Enough | Not needed |
| A3 at 300 dpi | Enough; about four times the pixels | Optional |
| Walkthrough video: 1 minute is 1,440 to 1,800 pictures | Blocks the computer for many hours | **Recommended** |
| Scenes that need more than 16 GB | Slow (swap) | Recommended, 24 GB of graphics memory |

The same scene script runs with OptiX, CUDA or HIP, so a server needs only Blender, the scene files and the
textures. This was not tested on a server. Uploading a project to a server is the owner's decision.

## Acceptance

- The same view, sun and model in `photo` style on macOS, Linux and Windows gives the same picture within a
  small tolerance.
- No element of the model is missing in the picture. The render reports the GlobalIds it could not draw.
- An interior with windows and lamps reads without manual exposure.
- Cancelling a render leaves no process behind.
