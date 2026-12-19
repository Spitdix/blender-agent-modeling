"""Pièce témoin des axes, volontairement asymétrique : à importer dans le moteur avant toute série.
Attendu sans réglage à l'import : échelle 1, rotation 0, pivot au sol, la flèche vers +Z, le plot haut côté +X,
Port_Out_0 en (-0,5 ; 0,70 ; +0,5), Port_In_0 en (-0,5 ; 0,70 ; -0,5), pivot du Volet en (-0,5 ; 0,30 ; 0,20).

C'est aussi le modèle d'un script de pièce.
"""
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
LIB = next(p / "_lib" for p in HERE.parents if (p / "_lib" / "modelkit.py").is_file())
sys.path.insert(0, str(LIB))
import modelkit  # noqa: E402

ID = "Temoin_Axes"
DIMS = {                       # mètres, repère du jeu (x droite, y haut, z sortie)
    "base_plate": (2.0, 0.2, 1.0),   # 2 x 1 cases
    "post_radius": 0.15,
    "post_height": 1.0,
}


def build():
    modelkit.empty_scene()
    root = modelkit.root(ID)
    h = DIMS["base_plate"][1]
    modelkit.box("Socle", DIMS["base_plate"], mat="ivory", parent=root)
    # Flèche : prisme triangulaire posé sur le socle, pointe vers +z.
    bas, haut = h, h + 0.1
    modelkit.mesh("Fleche", [
        (-0.25, bas, -0.10), (0.25, bas, -0.10), (0.0, bas, 0.45),
        (-0.25, haut, -0.10), (0.25, haut, -0.10), (0.0, haut, 0.45),
    ], [(0, 1, 2), (3, 5, 4), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)],
        mat="brown", parent=root)
    modelkit.cylinder("Plot", DIMS["post_radius"], DIMS["post_height"], base=(0.7, h, 0.0),
                   mat="brass", parent=root)
    # Pièce mobile : son pivot est sur sa charnière, pas à son centre.
    volet = modelkit.box("Volet", (0.4, 0.3, 0.06), center=(-0.5, 0.45, 0.20),
                        mat="sky_blue", parent=root)
    modelkit.set_origin(volet, (-0.5, 0.30, 0.20))
    modelkit.empty("Port_Out_0", (-0.5, 0.70, 0.5), parent=root)
    modelkit.empty("Port_In_0", (-0.5, 0.70, -0.5), parent=root)
    return root


if __name__ == "__main__":
    args = modelkit.cli_args()
    modelkit.deliver(build(), ID, folder=HERE, renders=args.renders)
