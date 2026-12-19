# Benchmark brief (identical for every model)

You are modelling two game assets with the `blender-agent-modeling` skill, from generated concept sheets.

- Skill: `skills/blender-agent-modeling/SKILL.md` (read it first, then CHECKER.md and KNOWLEDGE.md). Library: `skills/blender-agent-modeling/_lib`.
  Worked examples you may read: `skills/blender-agent-modeling/examples/axes-test-piece/build.py`, `skills/blender-agent-modeling/examples/two-bone-rig/build.py`.
- Blender: `/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --python-exit-code 1 --python build.py -- --renders`
  (run it from the asset's folder; it writes `measures.json`, the FBX and `renders/*.png`).

## Asset 1: House with garage
- Concept: `assets/benchmark-house-concept.png` (front, side, top, three-quarter).
- Write `skills/blender-agent-modeling/examples/house/build.py`, ID "House". A small house with an attached single-car garage, as on the concept.
- Plausible real size in metres. Pivot at the centre of the footprint, on the ground. Game axes (x right, y up, z forward).
- One empty at the front door where a character would enter.

## Asset 2: Chocolate chip cookie
- Concept: `assets/benchmark-cookie-concept.png`.
- Write `skills/blender-agent-modeling/examples/cookie/build.py`, ID "Cookie". Real size (about 9 cm). Pivot at the centre, on the ground.

## Rules for both
- Only the library's functions and bpy; no external files, no textures, flat colours from the palette (`mk.PALETTE`).
- Must pass: coplanar overlap area 0, no open edges, no zero-area triangles, under 5,000 triangles each.
- Look at your own renders (front, side, top, three-quarter) and compare them with the concept; iterate until you are satisfied
  or after at most 6 Blender runs per asset.
- Write only inside `skills/blender-agent-modeling/examples/house/` and `skills/blender-agent-modeling/examples/cookie/`. Do not read anything outside `skills/blender-agent-modeling/` (minus this benchmark folder and the house and cookie examples) and the two concept images.
- Do not change `_lib`.

## Report (your final message, plain text)
For each asset: number of Blender runs, the final DELIVERED line, and in 3 lines max what you matched from the concept and what you left out.
