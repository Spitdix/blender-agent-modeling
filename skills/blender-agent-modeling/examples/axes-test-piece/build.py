"""Pièce témoin des axes, volontairement asymétrique : à importer dans le moteur avant toute série.
Attendu sans réglage à l'import : échelle 1, rotation 0, pivot au sol, la flèche vers +Z, le plot haut côté +X,
Port_Out_0 en (-0,5 ; 0,70 ; +0,5), Port_In_0 en (-0,5 ; 0,70 ; -0,5), pivot du Volet en (-0,5 ; 0,30 ; 0,20).

C'est aussi le modèle d'un script de pièce.
"""
import pathlib
import sys

ICI = pathlib.Path(__file__).resolve().parent
LIB = next(p / "_lib" for p in ICI.parents if (p / "_lib" / "modelkit.py").is_file())
sys.path.insert(0, str(LIB))
import modelkit  # noqa: E402

ID = "Temoin_Axes"
COTES = {                       # mètres, repère du jeu (x droite, y haut, z sortie)
    "socle": (2.0, 0.2, 1.0),   # 2 x 1 cases
    "plot_rayon": 0.15,
    "plot_hauteur": 1.0,
}


def construire():
    modelkit.scene_vide()
    racine = modelkit.racine(ID)
    h = COTES["socle"][1]
    modelkit.boite("Socle", COTES["socle"], mat="ivory", parent=racine)
    # Flèche : prisme triangulaire posé sur le socle, pointe vers +z.
    bas, haut = h, h + 0.1
    modelkit.maillage("Fleche", [
        (-0.25, bas, -0.10), (0.25, bas, -0.10), (0.0, bas, 0.45),
        (-0.25, haut, -0.10), (0.25, haut, -0.10), (0.0, haut, 0.45),
    ], [(0, 1, 2), (3, 5, 4), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)],
        mat="brown", parent=racine)
    modelkit.cylindre("Plot", COTES["plot_rayon"], COTES["plot_hauteur"], base=(0.7, h, 0.0),
                   mat="brass", parent=racine)
    # Pièce mobile : son pivot est sur sa charnière, pas à son centre.
    volet = modelkit.boite("Volet", (0.4, 0.3, 0.06), centre=(-0.5, 0.45, 0.20),
                        mat="sky_blue", parent=racine)
    modelkit.origine(volet, (-0.5, 0.30, 0.20))
    modelkit.vide("Port_Out_0", (-0.5, 0.70, 0.5), parent=racine)
    modelkit.vide("Port_In_0", (-0.5, 0.70, -0.5), parent=racine)
    return racine


if __name__ == "__main__":
    args = modelkit.arguments()
    modelkit.livrer(construire(), ID, dossier=ICI, rendus=args.rendus)
