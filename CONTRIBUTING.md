# Contributing

Thanks for helping. Small, focused pull requests are easiest to review.

## Good first issues

- **English internals**: rename private helpers and local variables in `_lib/` (the API, docstrings and comments are already in English).
- **Engine presets**: build `examples/axes-test-piece`, import it into Godot or Unreal, report what you see.
- **Knowledge**: a recipe or a pitfall for `KNOWLEDGE.md`, with the script excerpt that proves it.

## Before a pull request

1. Run the self-tests; both must pass:
   `blender -b --factory-startup --python-exit-code 1 --python skills/blender-agent-modeling/_lib/modelkit.py`
   `blender -b --factory-startup --python-exit-code 1 --python skills/blender-agent-modeling/_lib/modelkit_rig.py`
2. No absolute paths, no personal data, no assets copied from existing games or brands.
3. Images: PNG without metadata.

By contributing, you agree that your work is released under the MIT license.
