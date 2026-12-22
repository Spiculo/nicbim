# Renderer instancing: design and scope (W14.3)

## Current mesh path

`app_bridge.next_mesh_chunk` sends one `MeshChunk` per batch:

- `guids` and `types` per element;
- `voff` and `toff` ranges per element;
- vertices in **world coordinates**;
- triangles local to the chunk;
- a palette and one face-colour index per triangle.

`app/src/MeshChunk.h` documents this contract. `Viewport` builds one `ElementOwner` per element
range for picking, selection and hiding.

## Why instancing is not a small patch

Repeated library types share local geometry but sit at different placements. The current chunk has
already baked the placement into the vertices, so two chairs of the same type have different vertex
data. Reusing one VBO for both needs:

1. **Local geometry per type** plus a per-element 4x4 transform.
2. **Per-instance appearance**: face colours, material overrides and transparency can differ between
   elements of one type.
3. **Transform-aware picking and hiding**: `ElementOwner` currently maps directly to a vertex range.
4. **Edits**: replacing one element's mesh must update its transform/geometry, not the shared type
   geometry.

## Proposed phased plan

1. **Format extension.** Add an optional `instances` list to the chunk metadata:
   `{guid, type, source, matrix[16], voff, toff}`. `source` names a geometry block shared by several
   instances. Chunks without `instances` keep the current path.
2. **Python packing.** Group elements by `(type, geometry hash, palette/override hash)`. Emit one
   geometry block per group and one instance per element. Unique types keep a one-instance block.
3. **C++ parse and draw.** `MeshChunk` parses instances; `ElementOwner` carries a transform; the
   viewport draws a shared block with the instance matrix. Picking applies the inverse transform to
   the pick ray or the triangle vertices.
4. **Edit path.** `mesh_elements` sends a replacement chunk for the changed elements; shared blocks
   stay when their group is unchanged.
5. **App tests.** Repeated-chair grid renders the same as before; picking, hiding and selecting one
   instance work; editing one instance changes only that instance; undo restores it.

## Risks

- Per-instance material overrides and textures may force smaller groups, reducing the benefit.
- Picking tolerance and selection highlighting must respect the instance transform.
- Section planes and transparency sorting must use transformed bounds.

## Phase 1 built (D383)

The first phase is implemented:

- `_collect_meshes` groups elements by `(type, local-geometry hash, face-colour hash)`.
- One representative per group sends world geometry; the other elements send `instances` with a
  16-float relative world transform.
- `MeshChunk::parse` expands the instances into the existing world-space per-element arrays, so
  `ElementBatch`, `ElementOwner`, picking, hiding and the section helpers keep their ranges.
- Tests: `test_render_instancing.py` (two chairs -> one representative and one 2 m transform) and
  `test_mesh_chunk.cpp` (expansion, short matrix, bad group, missing GUID).

This reduces the mesh payload and Python-side duplication. It does not yet share a VBO across
instances or make picking transform-aware, so the GPU-level phase below remains.

## GPU-level constraint (phase 2)

The renderer is one `ElementBatch : AIS_InteractiveObject` per chunk. `Compute` merges every visible
element into one `Graphic3d_ArrayOfTriangles`, and `ComputeSelection` builds one indexed pick array
with one `ElementOwner` range per element. OCCT does not expose a per-instance matrix on
`Graphic3d_ArrayOfTriangles`: vertices must be pre-transformed. `AIS_ConnectedInteractive` shares
geometry but creates one AIS object per instance, which loses the batch's single-object selection and
the per-element owner model.

Phase 2 is therefore one of:

1. a custom OpenGL/OCCT shader path with per-instance matrices and a transform-aware pick array;
2. a hybrid where only large repeated groups use connected instances and the rest stay batched;
3. keep phase 1 (mesh transfer and memory deduplication) and treat GPU instancing as a future
   performance project.

Recommendation: option 3 unless a measured VRAM or draw bottleneck justifies the custom shader. The
batch already merges draw calls; phase 1 already removes duplicate geometry from the Python payload.

## Recommendation

The remaining GPU-level phase is a dedicated renderer change with `app-test-nogui` coverage. The
functional LOD work (simplified mode, per-type skip list) and phase 1 are already built.
