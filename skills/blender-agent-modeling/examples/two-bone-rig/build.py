"""Two_Bone_Test: a two-bone piece, to check the rigged export from Blender to Unity.

    Blender -b --factory-startup --python-exit-code 1 --python build.py -- --renders

The piece, its delivery and its check live in _lib/modelkit_rig.py (test_piece, run_test):
this script is the self-test of modelkit_rig, delivered here.
"""
import pathlib, sys
sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
LIB = next(p / "_lib" for p in HERE.parents if (p / "_lib" / "modelkit.py").is_file())
sys.path.insert(0, str(LIB))
import modelkit
import modelkit_rig

ID = "Two_Bone_Test"
BATCH = None
ASSUMPTIONS = [
    "Test piece: it is used to read axes, scale, bones and weights after import.",
    "Exported by modelkit_rig.export_fbx_rigged: no rotation or scale in the file, no end bones, no animation.",
    "The tail of Bone_Upper is not in the FBX (no end bone): in Unity it is read along the bone's local Y axis, 0.20 m long.",
    "The Bend_45 pose (Bone_Upper bent 45° toward +z) is an action in the .blend; it is not exported.",
]

args = modelkit.cli_args()
measures = modelkit_rig.run_test(HERE, renders=args.renders, assumptions=ASSUMPTIONS, batch=BATCH)
assert measures["id"] == ID and measures["triangles"] == 410
