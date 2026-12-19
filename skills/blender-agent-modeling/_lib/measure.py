"""measure : remesure un FBX livré, dans un Blender vide, sans aucun .blend.

Usage :
    Blender -b --factory-startup --python measure.py -- <piece.fbx> <sortie.json>

Le JSON a le format de mesures.json (repère du jeu, mètres), plus un bloc « fbx » :
réglages d'axes lus dans le fichier et objets dont la rotation ou l'échelle ne sont pas neutres.
Les positions sont celles que Unity donnera à l'import (voir modelkit.exporter_fbx).
"""

import json
import pathlib
import sys

import bpy

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import modelkit  # noqa: E402
from io_scene_fbx import parse_fbx  # noqa: E402

# Axes d'un FBX « Y haut, main droite » et unité = mètre : ce que modelkit.exporter_fbx écrit.
ATTENDU = {"UpAxis": 1, "UpAxisSign": 1, "FrontAxis": 2, "FrontAxisSign": 1,
           "CoordAxis": 0, "CoordAxisSign": 1, "UnitScaleFactor": 100.0}


def _unity(v):
    """Point monde Blender après import du FBX -> position dans Unity.
    L'import remet le FBX (x, y, z) en Blender (x, -z, y) ; Unity inverse x."""
    return (-v[0], v[2], -v[1])


def _enfants(elem, nom):
    return [e for e in elem.elems if e.id == nom]


def fbx_brut(chemin):
    """Lit le fichier sans l'importer : réglages globaux et transformations des objets."""
    racine, _ = parse_fbx.parse(str(chemin))
    reglages = {}
    for p in _enfants(_enfants(racine, b"GlobalSettings")[0], b"Properties70")[0].elems:
        cle = p.props[0].decode()
        if cle in ATTENDU:
            reglages[cle] = p.props[4]
    non_neutres = []
    for modele in _enfants(_enfants(racine, b"Objects")[0], b"Model"):
        nom = modele.props[1].split(b"\x00")[0].decode()
        for p70 in _enfants(modele, b"Properties70"):
            for p in p70.elems:
                cle, valeurs = p.props[0], p.props[4:7]
                if cle in (b"Lcl Rotation", b"PreRotation", b"GeometricRotation") and any(abs(v) > 1e-4 for v in valeurs):
                    non_neutres.append("%s : %s %s" % (nom, cle.decode(), list(valeurs)))
                if cle in (b"Lcl Scaling", b"GeometricScaling") and any(abs(v - 1) > 1e-4 for v in valeurs):
                    non_neutres.append("%s : %s %s" % (nom, cle.decode(), list(valeurs)))
    ecarts = {k: reglages.get(k) for k, v in ATTENDU.items() if reglages.get(k) != v}
    # Unity ne suit pas un chemin d'image hors du projet : image non embarquée ou chemin absolu d'image = échec.
    # Le chemin du .blend dans l'en-tête ne gêne pas l'import : avertissement, corrigé au prochain export.
    absolus = modelkit.chemins_absolus_fbx(racine)
    vides = modelkit.images_vides_fbx(racine)
    voisines = modelkit.images_voisines_fbx(racine, chemin)      # Unity ne lie que le PNG voisin
    avertissements = ["chemin absolu hors images (en-tête), corrigé au prochain export : " + t for t in absolus["autres"]]
    return {"reglages": reglages, "modeles_non_neutres": non_neutres,
            "chemins_absolus_images": absolus["images"], "images_non_embarquees": vides,
            "images_voisines": voisines, "avertissements": avertissements,
            "conforme": not ecarts and not non_neutres and not absolus["images"] and not vides and not voisines}


def mesurer_fbx(chemin):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps, bpy.context.scene.render.fps_base = 30, 1.0   # les clips sont à 30 images par seconde
    bpy.ops.import_scene.fbx(filepath=str(chemin))
    objets = sorted(bpy.context.scene.objects, key=lambda o: o.name)
    racines = [o for o in objets if o.parent is None]
    racine = racines[0] if len(racines) == 1 and racines[0].type == "EMPTY" else None
    r = modelkit.releve(objets, _unity, racine)
    brut = fbx_brut(chemin)
    fautifs = {ligne.split(" : ")[0] for ligne in brut["modeles_non_neutres"]}
    for o in r["objets"]:
        o["echelle_appliquee"] = o["nom"] not in fautifs
    return {
        "id": racine.name if racine else pathlib.Path(chemin).stem,
        "source": pathlib.Path(chemin).name,
        "repere": "jeu : x droite, y haut, z sortie ; metres",
        "boite": r.get("boite"),
        "pivot": modelkit._arrondi(_unity(racine.matrix_world.translation)) if racine else None,
        "racines": [o.name for o in racines],
        "triangles": r["triangles"],
        "objets": r["objets"],
        "vides": r["vides"],
        "materiaux": r["materiaux"],
        "couleurs": r["couleurs"],
        "coplanaires": r["coplanaires"],
        "os": r["os"],
        "clips": [{"nom": a.name.split("|")[-1], "images": int(round(a.frame_range[1] - a.frame_range[0])),
                   "duree_s": round((a.frame_range[1] - a.frame_range[0]) / 30, 4)}
                  for a in sorted(bpy.data.actions, key=lambda a: a.name)],
        "fbx": brut,
    }


if __name__ == "__main__":
    fbx, sortie = sys.argv[sys.argv.index("--") + 1:][:2]
    if not pathlib.Path(sortie).is_absolute():
        sys.exit("measure.py : chemin absolu exigé pour le fichier de sortie (reçu %r)" % sortie)
    m = mesurer_fbx(fbx)
    pathlib.Path(sortie).write_text(json.dumps(m, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("MESURE %s : %s m, %d triangles, fbx conforme = %s" % (
        m["id"], m["boite"]["taille"] if m["boite"] else "-", m["triangles"], m["fbx"]["conforme"]))
    for a in m["fbx"]["avertissements"]:
        print("AVERTISSEMENT " + a)
