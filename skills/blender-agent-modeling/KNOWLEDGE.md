# Knowledge base

Starter knowledge from about 90 production models. Section 1 is yours to fill in; sections 3 and 4 grow after each batch.

## 1. Project conventions (fill in)

- Axes: x right, y up, z forward, metres. Pivot: centre of the footprint, on the ground.
- Front: +Z. Attachment points: empties named `<Kind>_<n>`.
- Thinnest part: 5 cm. Bevel: about 5 % of the smallest dimension.
- Colors: from `PALETTE` only, 4 per model at most.
- Triangle budgets: ...

## 2. The library

See the cheat sheet in `SKILL.md`. `livrer` returns the measures: assert on them at the end of every script.

## 3. Recipes that worked

- **Build with `bmesh` and `bpy.data`, not `bpy.ops.mesh.*`.** Headless Blender has no reliable active object or edit mode.
- **`matrix_world` is stale** until `bpy.context.view_layer.update()`. `racine.children` is a tuple: `next(o for o in root.children if o.name == name)`.
- **Booleans**: `booleen` uses the EXACT solver and applies the modifier. Make the tool three times taller than the part, centred, with no shared face, and give it the part's material.
- **Bevels**: 2 segments are enough. Only bevel edges sharper than 30 to 40°, or cylinder facets get bevelled too.
- **Shading**: `livrer` smooths everything, keeps edges sharper than `angle_vif` (50°) hard, and applies weighted normals. For a faceted object: `ob["angle_vif"] = 20`.
- **Re-read the FBX at the end of the script** (`measure.mesurer_fbx`): only the re-read sees zero-area triangles left by a boolean.
- **Mesh by sections** (frames, shells, bodies): one `maillage` built from rings with the same number of points, linked two by two, ends closed. Put the section table at the top of the script.
- **Hollow box without boolean**: one skin of "rounded rectangle" rings: bottom, outer wall, rolled rim, inner wall, floor.
- **Constant section** (rail, belt, trim): a half-profile with arcs, mirrored, then `extruder`. Flat ends match exactly between neighbouring pieces.
- **Second color on a shape**: append a material, then set `face.material_index` from `face.center` (Blender axes: `.z` is height). No overlapping faces.
- **Tubes**: one vertex, not a facet, pointing up: exact bounding box, and no coplanar faces between crossing bars.
- **Rigs**: weight rigid parts 100 % to one bone. Spread a 90° bend over every bone of the chain (35 to 40° per bone at most), or the skin pinches.

## 4. Pitfalls and fixes

| Pitfall | Fix |
|---|---|
| Two faces of different materials less than 2.5 mm apart, facing the same way: z-fighting in the engine | `coplanaires.aire == 0`; move one face 5 mm or more, then check its distance to every neighbouring face facing the same way |
| Vertices moved after a boolean cut: 49.99 mm instead of 50 | move vertices first, cut after |
| `joindre` on volumes that intersect: faces left inside the solid | boolean union, or keep them as separate objects touching back to back |
| `joindre` keeps the first object's origin | `origine(block, (0, 0, 0))` after joining, and assert it |
| Zero-area triangles from collinear vertices on a flat face | no intermediate point on a straight side; fan around a centre point or Delaunay for concave ends |
| Floats: `cos(pi / 2)` is 6e-17, `(0.45 - 0.03) + 0.03 != 0.45` | place end points directly, round section coordinates to 6 decimals, compare with `abs(a - b) < 1e-9` |
| Detail under 10 % of the model, invisible from the front | do not model it: it is painted. Say so in the hypotheses |
| Accessory that pushes the bounding box past the brief | recess the body, keep the accessory flush, assert the box |
| Brief that contradicts itself or gives no number | stop, write the contradiction with both sources, ask; meanwhile follow what the game code enforces |
| A pose judged on its best number | report the measure for every bone; look at every render before delivering |
| Retro that says "done" before the check | before the check, the status is "delivered, not checked yet" |

## 5. Script excerpts that worked

Add short, proven excerpts here as you go.
