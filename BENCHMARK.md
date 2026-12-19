# Benchmark: Sonnet 5.5, Opus 5.5 and Fable 5.2

![Same brief, same concept, three models](assets/benchmark.png)

## Protocol

- **One brief for everyone**: [`BRIEF.md`](skills/blender-agent-modeling/benchmark/BRIEF.md). Two assets, a house with an attached garage and a chocolate chip cookie, each from a generated concept sheet ([house](assets/benchmark-house-concept.png), [cookie](assets/benchmark-cookie-concept.png)).
- **One agent per model**, reasoning effort `high`, working alone in its own copy of the skill. The house and cookie examples of this repository were removed from that copy, so no model could start from them.
- **Same limits**: library functions and `bpy` only, palette colours only, at most 6 Blender runs per asset. Every asset must pass the delivery checks (no coplanar overlap, no open edges, no zero-area triangles, under 5,000 triangles).
- The three agents ran **at the same time** on one Apple Silicon laptop (Blender 5.3, headless). Wall times include waiting for each other's Blender runs, so read them as an order of magnitude.

The scripts each model wrote are kept unchanged in [`skills/blender-agent-modeling/benchmark/`](skills/blender-agent-modeling/benchmark/). Rebuild any of them with:

```bash
blender -b --factory-startup --python-exit-code 1 --python build.py -- --renders
```

## Results

| | Sonnet 5.5 | Opus 5.5 | Fable 5.2 |
|---|---|---|---|
| House: triangles / objects / colours | 228 / 17 / 8 | 3,880 / 34 / 6 | 1,812 / 9 / 8 |
| House: Blender runs | 5 | 2 | 3 |
| Cookie: triangles / objects / colours | 1,624 / 15 / 2 | 2,904 / 2 / 3 | 4,102 / 2 / 3 |
| Cookie: Blender runs | 2 | 2 | 5 |
| Delivery checks | all pass | all pass | all pass |
| Wall time (both assets) | 3 min 41 s | 5 min 09 s | 16 min 03 s |
| Tokens (both assets) | 133,736 | 161,181 | 231,947 |
| Tool calls | 26 | 27 | 32 |

## What we saw

- **Sonnet 5.5** is the fastest and the leanest: a 228-triangle house that reads well from far away. It keeps the main volumes of the concept and leaves out most detail (garage door ribs, roof edges). Its chips are rounded domes and the cookie stands a bit tall.
- **Opus 5.5** got both assets right in two runs each. It added the most built detail: a slatted garage door in a frame, a ridge cap, a chimney cap and a step. Its cookie has a lighter top, a darker baked side and teardrop chips merged into one object.
- **Fable 5.2** spent the most time looking at its own renders. It ran visual-only iterations after the checks already passed, and modelled roof tile courses, eave boards, a panelled garage door and cracks on the cookie. It also spotted that the four standard views never show the garage side, and rendered an extra view for it. It is the slowest and uses the most tokens.
- All three put the garage on the correct side, placed the door empty where a character enters, and used more than the 4 colours the starter `KNOWLEDGE.md` suggests for a house this detailed.

One run per model and per asset: this is a demonstration, not a statistical result. Run the brief again with your own concepts to compare on your assets.
