---
description: Export images, set the sun, animate shadows, and render a walkthrough video.
section: Document
order: 370
---

# Images, sun and walkthroughs

![The sample house, exported with ray tracing on macOS](img/style-render.webp)

## Export an image

*File › Export image…* writes the active view as PNG or JPEG at the size you type.

| Option | Result |
|---|---|
| (none) | The view as you see it |
| Photorealistic | Ray-traced shadows and reflections, with the model's materials and the sun |
| Global illumination | Path tracing with soft indirect light. Much slower |

On macOS the graphics driver does not support ray tracing in NicBim. These options use a studio style
instead: shadows and a sky gradient, without annotations.

## Sun

*View › Sun…* sets the sun by azimuth and altitude, or by latitude, longitude, date and time. *View › Sun
shadows* shows the shadows in the 3D view.

*View › Sun animation…* writes one image per step between two times.

## Walkthrough

*View › Walkthrough…* moves a camera along a path.

1. Set the 3D view, then press *Add current view*. Repeat for each position.
2. Set the duration, frame rate and size.
3. Press *Preview* to see it, and *Render video…* to write an MP4, MOV or WebM file.

*Save* keeps the walkthrough in the project. Rendering needs [ffmpeg](https://ffmpeg.org). Put it on the
`PATH`, or set `KIMBIM_FFMPEG` to the program.

## From the command line

```bash
pixi run kimbim --project my-house snapshot take --view 3d --out house.png
pixi run kimbim --project my-house snapshot take --view plan --level "Level 1" --out plan.png
```

`--style` takes `shaded`, `white`, `lines`, `textured`, `render` or `pathtrace`.

## Image model

*Model › Analysis and checking › AI visualiser…* sends a sketch and a prompt to an image model, and saves
the picture that it returns. It uses an external service with your own key. Set `KIMBIM_IMAGE_API_KEY`
before you start NicBim. `KIMBIM_IMAGE_ENDPOINT` and `KIMBIM_IMAGE_MODEL` select another service or model.
