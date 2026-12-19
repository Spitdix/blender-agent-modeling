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

Everything passed to `modelkit` is in **game axes: x right, y up, z forward, metres**. Pivot: centre of the footprint, on the ground. In raw `bpy`/`bmesh`, Blender axes apply: convert with `mk.J(x, y, z)` (game → Blender) and `mk.vers_jeu(v)` (Blender → game). Never convert what you pass to `modelkit`.

## One model

1. **Brief**: write `<family>/<ID>/brief.md` from `BRIEF-TEMPLATE.md`. Every dimension cites its source (design doc, game code, reference). Report contradictions to the user before modeling; what the game code enforces wins.
2. **Script**: write `<family>/<ID>/build.py`. Dimensions go in a `COTES` dict at the top, each with its source in a comment. Values taken without a source go in `HYPOTHESES`. Start from `examples/axes-test-piece/build.py`.
3. **Run**, from the model's folder:
   `$BLENDER -b --factory-startup --python-exit-code 1 --python build.py -- --rendus`
   It writes `<ID>.blend`, `<ID>.fbx`, `mesures.json` and `rendus/` (face, profil, dessus, trois-quarts). A non-zero exit code is a failure: read the error.
4. **Look**: open the four renders and read `mesures.json`. Compare with the brief. Fix and run again: three passes at most, then report what is left.
5. **Assert** at the end of `build.py` what the brief requires (size, pivot, triangles, object names, attachment points, `coplanaires.aire == 0`, `triangles_aire_nulle == 0`, `aretes_ouvertes == 0` for closed volumes). With `--python-exit-code 1`, a wrong model stops Blender.
6. **Check**: hand the folder to a different agent with `CHECKER.md`. It re-measures the FBX and writes `check.json`.
7. **Retro**: write `_retros/<ID>.md`: what worked, what failed, the fix, in five lines. After a batch, merge the retros into `KNOWLEDGE.md` (recipes § 3, pitfalls § 4) and delete what they repeat.

## A batch, with subagents

- One modeler subagent per model, with: this skill's rules, `KNOWLEDGE.md`, the brief. One checker subagent per delivered model, with `CHECKER.md`, on a cheaper model if available.
- At most two or three Blender processes at once on one machine.
- Models that depend on each other (a part that must fit another) run one after the other, in the same queue.
- Never accept a model on the modeler's word: only a `check.json` with `"verdict": "pass"`.

## Cheat sheet (`modelkit`, `modelkit_rig`)

| Function | Does |
|---|---|
| `scene_vide()` | empty scene, metres |
| `racine(name)` | root empty at the origin: the pivot |
| `vide(name, pos, parent)` | empty: attachment point, socket |
| `boite(name, size, centre=, base=, rayon=, mat=, parent=)` | rounded box; `base` = centre of the bottom face |
| `cylindre(name, r, h, axe=, base=, rayon_haut=, ...)` | cylinder or cone |
| `tour(name, profile, axe=, sommets=)` | lathe (revolution) |
| `anneau(name, sections)` | closed ring of sections: torus, rim, frame |
| `extruder(name, outline, h, axe=, rayon=)` | extrusion with rounded edges |
| `maillage(name, verts, faces, materiaux_faces=)` | raw mesh |
| `booleen(ob, tool, "DIFFERENCE")` | applied boolean (EXACT solver) |
| `joindre(objs, name)` | join, keeps colors per face |
| `origine(ob, pos)` | move an object's origin (hinge, wheel axis) |
| `biseau(ob, rayon)` | bevel sharp edges |
| `uv_plan(ob, axes, minimum, maximum)` | planar UVs |
| `mat(name)` / `PALETTE` | flat material from the palette |
| `livrer(root, id, dossier, rendus=, hypotheses=)` | triangulate, export FBX, save `.blend`, write `mesures.json`, render |
| `arguments(**options)` | parse `-- --rendus --opt value` |
| `armature(name, bones)`, `peser(ob, arm, ...)` | rig and weights |
| `pose`, `plier`, `tourner`, `deplacer`, `geste(arm, name, keys)` | poses and animation clips |
| `livrer_os(...)`, `controler(root, fbx)` | rigged export, then re-import and compare |

## Rules

- No absolute paths in scripts. No manual edits to `.blend` files. Never modify `_lib/` from a model's script: if a function is missing, say so.
- Thinnest part 5 cm, or what the user's style rules say. Under 10 % of the model's size, details are painted, not modeled.
- Never model an existing game asset, character, logo or brand. Refuse and propose an original design.
