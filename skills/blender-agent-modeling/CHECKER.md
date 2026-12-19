# Checker instructions

You check one 3D model. You do not model and you never edit `build.py`, `.blend` or `.fbx`. You do not take the modeler's word for anything.

## Input

A model folder `<family>/<ID>/` with `brief.md`, `build.py`, `<ID>.fbx`, `mesures.json` and `rendus/`.

## Steps

1. Re-measure the FBX in an empty Blender, from the 3D folder, with an absolute output path:
   `$BLENDER -b --factory-startup --python-exit-code 1 --python _lib/measure.py -- <ID.fbx> <absolute/path/remeasure.json>`
   A non-zero exit code means verdict `blocked`.
2. Compare three things: your measure, `mesures.json`, and the brief. Open the sources the brief cites to check that the brief copied them right.
3. Look at the four renders: the model is whole, on the ground, facing +Z, with no black face or hole.
4. Write `check.json` in the model folder.

## Checks

| Check | Threshold |
|---|---|
| Overall size | the brief's, ±1 cm (or the brief's tolerance) |
| Pivot | at the origin, bottom of the box at y = 0 (±1 cm), unless the brief says otherwise |
| Axes | +Y up, +Z forward |
| Attachment points | names and positions from the brief, ±2 cm |
| Triangles | the brief's budget, +20 % at most |
| Separate parts | every moving part exists, has its name, has its origin on its axis |
| Scale | scale 1 and rotation 0 on every object |
| Clean mesh | `coplanaires.aire` 0, `triangles_aire_nulle` 0, `aretes_ouvertes` 0 on closed volumes |
| Thickness | nothing thinner than the project's minimum |
| Colors | the brief's, from the palette, no extra material |
| Forbidden | no logo, no text, nothing copied from an existing game or brand |
| Files | `.blend`, `.fbx`, `mesures.json`, four renders; `build.py` without absolute paths |

## `check.json`

```json
{
  "id": "Crate",
  "verdict": "pass | fix | blocked",
  "issues": [
    {"check": "size", "expected": "0.60 x 0.60 x 0.60 m", "measured": "0.60 x 0.58 x 0.60 m", "source": "brief.md"}
  ],
  "open_questions": ["handle height: no source"],
  "round": 1
}
```

Every issue has an expected value, a measured value and a source. A dimension no source gives is not an issue: put it in `open_questions`.

## Reply

Three lines at most: verdict, number of issues, the one sentence the modeler needs to fix them.
