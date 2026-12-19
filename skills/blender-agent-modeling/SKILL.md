---
name: blender-agent-modeling
description: Build game-ready 3D models in Blender from Python scripts, headless, one model at a time. Each model gets a brief with sourced dimensions, a rebuildable build.py, automatic measurements and four preview renders, an independent check of the exported FBX by a second agent, and a retro merged into a knowledge file. Use when the user wants Claude to model 3D assets in Blender (props, machines, furniture, modular kits, simple rigged parts) for a game engine such as Unity, write a modeling brief, check an exported FBX, or run a batch of models with subagents. Not for hand sculpting in the Blender UI or for image-to-3D generators.
---

# Blender agent modeling

Every model is a `build.py` that rebuilds it from scratch in headless Blender. Nothing is ever edited by hand in the `.blend`. A second agent checks what the first one exported.

## Setup in a project (once)

1. Pick the 3D folder with the user, for example `art/3d/`. Copy `_lib/` and `KNOWLEDGE.md` from this skill's directory into it. If the folder already has a `_lib/`, ask first.
2. Adapt with the user:
   - `_lib/modelkit.py`: `PALETTE` (name → `#RRGGBB`). Keep everything else.
   - `KNOWLEDGE.md` § 1: axes, pivot, which side is the front, attachment points, style rules (thinnest part, bevels, maximum colors per model).
3. Find Blender: `blender` on the PATH, or `/Applications/Blender.app/Contents/MacOS/Blender` on macOS. Below, `$BLENDER` means that path.
4. Run the self-test from the 3D folder. It must print `AUTOTEST OK`.
   `$BLENDER -b --factory-startup --python-exit-code 1 --python _lib/modelkit.py`
   For rigs, also: `$BLENDER -b --factory-startup --python-exit-code 1 --python _lib/modelkit_rig.py`
5. Copy `examples/axes-test-piece/` into the 3D folder and build it (command below). Ask the user to import its FBX into their engine with default settings and confirm what its docstring expects. Do not start a series before this import is confirmed.

## Axes

Everything passed to `modelkit` is in **game axes: x right, y up, z forward, metres**. Pivot: centre of the footprint, on the ground. In raw `bpy`/`bmesh`, Blender axes apply: convert with `mk.to_blender(x, y, z)` (game → Blender) and `mk.to_game(v)` (Blender → game). Never convert what you pass to `modelkit`.

## One model

1. **Brief**: write `<family>/<ID>/brief.md` from `BRIEF-TEMPLATE.md`. Every dimension cites its source (design doc, game code, reference). Report contradictions to the user before modeling; what the game code enforces wins.
2. **Script**: write `<family>/<ID>/build.py`. Dimensions go in a `DIMS` dict at the top, each with its source in a comment. Values taken without a source go in `ASSUMPTIONS`. Start from `examples/house/build.py` (several parts, computed shapes) or `examples/axes-test-piece/build.py` (minimal).
3. **Run**, from the model's folder:
   `$BLENDER -b --factory-startup --python-exit-code 1 --python build.py -- --renders`
   It writes `<ID>.blend`, `<ID>.fbx`, `measures.json` and `renders/` (front, side, top, three-quarter). A non-zero exit code is a failure: read the error.
4. **Look**: open the four renders and read `measures.json`. Compare with the brief. Fix and run again: three passes at most, then report what is left.
5. **Assert** at the end of `build.py` what the brief requires (size, pivot, triangles, object names, attachment points, `coplanar.area == 0`, and per object `zero_area_triangles == 0` and `open_edges == 0` for closed volumes). With `--python-exit-code 1`, a wrong model stops Blender.
6. **Check**: hand the folder to a different agent with `CHECKER.md`. It re-measures the FBX and writes `check.json`.
7. **Retro**: write `_retros/<ID>.md`: what worked, what failed, the fix, in five lines. After a batch, merge the retros into `KNOWLEDGE.md` (recipes § 3, pitfalls § 4) and delete what they repeat.

## A batch, with subagents

- One modeler subagent per model, with: this skill's rules, `KNOWLEDGE.md`, the brief. One checker subagent per delivered model, with `CHECKER.md`, on a cheaper model if available.
- At most two or three Blender processes at once on one machine.
- Models that depend on each other (a part that must fit another) run one after the other, in the same queue.
- Never accept a model on the modeler's word: only a `check.json` with `"verdict": "pass"`.

## Cheat sheet (`modelkit`, `modelkit_rig`, `measure`)

| Function | Does |
|---|---|
| `empty_scene()` | empty scene, metres |
| `root(name)` | root empty at the origin: the pivot |
| `empty(name, position, parent)` | empty: attachment point, socket |
| `box(name, size, center=, base=, radius=, mat=, parent=)` | rounded box; `base` = centre of the bottom face |
| `cylinder(name, radius, height, axis=, base=, top_radius=, ...)` | cylinder or cone |
| `lathe(name, profile, axis=, vertices=)` | revolution of a profile |
| `ring(name, sections)` | closed ring of sections: torus, rim, frame |
| `extrude(name, outline, height, axis=, radius=)` | extrusion with rounded edges |
| `mesh(name, vertices, faces, face_materials=)` | raw mesh |
| `boolean(ob, tool, "DIFFERENCE")` | applied boolean (EXACT solver) |
| `join(objects, name)` | join, keeps colors per face |
| `set_origin(ob, position)` | move an object's origin (hinge, wheel axis) |
| `bevel(ob, radius)` | bevel sharp edges |
| `planar_uv(ob, axes, minimum, maximum)` | planar UVs |
| `mat(name)` / `PALETTE` / `mat_hex(hex_code)` | flat material |
| `to_blender(x, y, z)` / `to_game(v)` | axis conversion for raw `bpy`/`bmesh` |
| `deliver(root, id, folder, renders=, assumptions=, sharp_angle=)` | triangulate, export FBX, save `.blend`, write `measures.json`, render |
| `cli_args(**options)` | parse `-- --renders --option value` |
| `survey(objects, conversion)` | measures of a set of objects, before joining them |
| `armature(name, bones)`, `weight(ob, arm, weights=)` | rig and weights |
| `pose`, `bend`, `rotate`, `move`, `rest`, `animate(arm, name, keys, loop=)` | poses and animation clips |
| `deliver_rigged(...)`, `verify(root, fbx, bends=)` | rigged export, then re-import and compare |
| `measure.measure_fbx(path)` | re-measure an FBX in an empty Blender |

Per-object shading: `ob["sharp_angle"] = 20` keeps more edges hard.

## Rules

- No absolute paths in scripts. No manual edits to `.blend` files. Never modify `_lib/` from a model's script: if a function is missing, say so.
- Thinnest part 5 cm, or what the user's style rules say. Under 10 % of the model's size, details are painted, not modeled.
- Never model an existing game asset, character, logo or brand. Refuse and propose an original design.
