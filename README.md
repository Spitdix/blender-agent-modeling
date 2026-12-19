# Blender Agent Modeling

**Let Claude model game-ready 3D assets in Blender: as code, measured, and checked by a second agent.**

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Blender 5.3](https://img.shields.io/badge/Blender-5.3-orange.svg)](https://www.blender.org)
[![Claude Code skill](https://img.shields.io/badge/Claude%20Code-skill-8A2BE2.svg)](https://docs.claude.com/en/docs/claude-code/skills)
[![check](https://github.com/Spitdix/blender-agent-modeling/actions/workflows/check.yml/badge.svg)](https://github.com/Spitdix/blender-agent-modeling/actions/workflows/check.yml)

![Front, side, top and three-quarter renders of the axes test piece, produced automatically by the skill](assets/axes-test-piece-views.png)

Most AI-to-3D tools hand you a mesh you cannot edit. This skill has Claude write **one Python script per model** that rebuilds it from scratch in headless Blender. The script **measures** the result and **renders four views**. Then **another agent re-measures the exported FBX** before the model is accepted. Each model leaves a lesson in a knowledge file, so the next one goes faster.

It was built in production: about 90 assets for an indie Unity game (machines, conveyors, furniture, a modular map kit, a rigged hand with 8 animation clips).

## Why it works

| | |
|---|---|
| **Rebuildable** | Each model is a `build.py`. Change a dimension, run it again. Reviewable in git, like any code. |
| **Measured, not eyeballed** | `measures.json`: bounding box, pivot, triangles, volume, open edges, zero-area triangles, overlapping coplanar faces (z-fighting), colors. |
| **Checked by someone else** | A checker agent imports the FBX into an empty Blender and compares it to the brief. Three correction rounds at most. |
| **Engine-correct export** | One FBX export path, verified in Unity: scale 1, rotation 0, +Y up, +Z forward, no conversion at import. |
| **Learns** | Each model writes a short retro. After a batch, the retros are merged into `KNOWLEDGE.md`. |
| **Clean files** | Renders carry no metadata. FBX files carry no absolute paths. |

## Quick start

You need [Claude Code](https://docs.claude.com/en/docs/claude-code) and [Blender](https://www.blender.org/download/) (tested with 5.3).

Install it as a plugin:

```
/plugin marketplace add Spitdix/blender-agent-modeling
/plugin install blender-agent-modeling@blender-agent-modeling
```

Or copy `skills/blender-agent-modeling/` into `~/.claude/skills/`.

Then ask, in your game project:

> Set up blender-agent-modeling in `art/3d/`, then model a wooden crate: 0.6 m cube, two colors, under 500 triangles.

Claude copies the library into your project and runs its self-test. It then builds an axes test piece for you to import into your engine, and models the crate.

## How it works

```mermaid
flowchart LR
  B["Brief<br/>dimensions + sources"] --> M["Modeler agent<br/>writes build.py"]
  M --> R["Headless Blender<br/>.blend · .fbx · measures.json · 4 renders"]
  R --> C["Checker agent<br/>re-measures the FBX"]
  C -- "fix (3 rounds max)" --> M
  C -- "pass" --> K["Retro → KNOWLEDGE.md"]
```

1. **Brief**: every dimension has a source. Contradictions are raised before modeling.
2. **Model**: `build.py` uses the `modelkit` library and runs with `blender -b --factory-startup`.
3. **Look**: the modeler reads `measures.json` and the four renders.
4. **Check**: a separate agent runs `measure.py` on the FBX and writes `check.json` (`pass`, `fix` or `blocked`).
5. **Learn**: one retro per model, merged into `KNOWLEDGE.md` after each batch.

## A build script

```python
import pathlib
import modelkit as mk                     # the skill copies the library into <your 3d folder>/_lib/

HERE = pathlib.Path(__file__).resolve().parent

def build():
    mk.scene_vide()                       # empty scene, metres
    root = mk.racine("Crate")             # empty at the origin = pivot, on the ground
    mk.boite("Body", (0.6, 0.6, 0.6), rayon=0.03, mat="wood", parent=root)
    mk.boite("Band", (0.62, 0.06, 0.62), base=(0, 0.27, 0), rayon=0.01, mat="brass", parent=root)
    mk.vide("Handle_L", (-0.31, 0.45, 0.0), parent=root)   # attachment point for the engine
    return root

args = mk.arguments()                     # reads --rendus
m = mk.livrer(build(), "Crate", dossier=HERE, rendus=args.rendus)
assert m["triangles"] <= 500 and m["coplanaires"]["aire"] == 0
```

Positions are in game axes: x right, y up, z forward, in metres. The library speaks French (`boite` = box, `livrer` = deliver). Claude reads it fine; the cheat sheet in [`SKILL.md`](skills/blender-agent-modeling/SKILL.md) translates every function.

## What's inside

```
skills/blender-agent-modeling/
  SKILL.md              the method, as instructions for Claude
  CHECKER.md            instructions for the checker agent
  BRIEF-TEMPLATE.md     one brief per model
  KNOWLEDGE.md          starter knowledge base: recipes and pitfalls
  _lib/modelkit.py      shapes, materials, measures, renders, FBX export, self-test
  _lib/modelkit_rig.py  armatures, weights, poses, animation clips, rigged export
  _lib/measure.py       re-measures any FBX in an empty Blender
  examples/             axes test piece, two-bone rig
```

| Two-bone rig example | |
|---|---|
| ![Four renders of the two-bone rig example](assets/two-bone-rig-views.png) | Rigged export check: two bones, rigid weights, a pose kept in the `.blend`. `modelkit_rig.controler` re-imports the FBX and compares every bone and every vertex. |

## Engines

Unity is verified with default import settings. For Godot, Unreal or anything else, build `examples/axes-test-piece`, import it, and check that the arrow points to +Z and the tall post is on +X. If it does not, adjust `exporter_fbx` in one place.

## FAQ

**Which Claude model?** Any model that runs Claude Code. Use a strong model for the modeler and a cheaper one for the checker.

**Does it replace an artist?** No. It is for hard-surface props, kits and blockouts with exact dimensions. Organic sculpting stays a human job.

**Can it copy a model from a game or a brand?** No, and the skill tells Claude to refuse.

## Roadmap

- English API (aliases first): good first issue.
- Export presets checked in Godot and Unreal, plus glTF.
- CI that runs the Blender self-test.

Contributions welcome: see [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE)
