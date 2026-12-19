"""Test_Os : pièce à deux os, pour vérifier l'export à armature de Blender vers Unity.

    Blender -b --factory-startup --python-exit-code 1 --python build.py -- --renders

La pièce, sa livraison et son contrôle sont dans _lib/modelkit_rig.py (piece_test, essai) :
ce script est l'auto-test de modelkit_rig, livré ici.
"""
import pathlib, sys
sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
LIB = next(p / "_lib" for p in HERE.parents if (p / "_lib" / "modelkit.py").is_file())
sys.path.insert(0, str(LIB))
import modelkit
import modelkit_rig

ID = "Test_Os"
BATCH = None
ASSUMPTIONS = [
    "Pièce de test : elle sert à lire les axes, l'échelle, les os et les poids après import.",
    "Export par modelkit_rig.exporter_fbx_os : aucune rotation ni échelle dans le fichier, pas d'os de bout de chaîne, pas d'animation.",
    "La queue de Os_Haut n'est pas dans le FBX (pas d'os de bout) : dans Unity elle se lit par l'axe Y local de l'os, long de 0,20 m.",
    "La pose Pli_45 (Os_Haut plié de 45° vers +z) est une action du .blend ; elle n'est pas exportée.",
]

args = modelkit.cli_args()
measures = modelkit_rig.run_test(HERE, renders=args.renders, assumptions=ASSUMPTIONS, batch=BATCH)
assert measures["id"] == ID and measures["triangles"] == 410
