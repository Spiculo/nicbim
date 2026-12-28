---
description: Create terrain from points or contours, grade it, add building pads, property lines, roads, planting and a site plan.
section: Model
order: 200
---

# Site and terrain

## Create terrain

*Model › Site › Terrain…* makes a triangulated surface. Paste one point per line as `x, y, z` in metres:

```text
0, 0, 1.20
10, 0, 1.45
10, 12, 2.10
0, 12, 1.80
```

You can enter survey points or contour polylines. Separate contour polylines with an empty line.

*Terrain from clicked points…* lets you click the points in the view and then type each height.

## Shape it

*Building pad…* is in *Model › Site*. The other commands are in the *Model* menu.

| Command | Use |
|---|---|
| Building pad… | Flatten a polygon to an elevation. You can clear the pads later |
| Grade to a point… | Flatten a circular area |
| Grade to a line… | Flatten a corridor along a line |
| Terrain subregions… | Regions with their own material and height offset, with cut and fill volumes |
| Slope arrow… | An arrow that points downhill, with the slope in percent |

## Site elements

*Model › Site* also has *Kerb…*, *Road marking…* (solid, dashed or double) and *Planting area…*. Click
the path or the outline and press **Enter**.

Trees, shrubs, hedges, paving, paths, parking spaces and cars are in the
[library](library-objects.md).

## Property lines

Select a closed polyline and choose *Model › Property lines… › From selection…*. NicBim shows the area,
the perimeter and the bearing of each side. *Tag* writes the name and area. *Site boundary* uses the
parcel as the boundary of the IFC site.

## Site plan

*Model › Site plan…* makes a worksheet with the contours, the property lines and a north arrow. You can
add spot levels.

## Georeferencing

*File › Georeferencing…* sets the survey point (easting, northing and height), the project rotation and
scale, the coordinate reference system and true north. *Clear* removes it.
