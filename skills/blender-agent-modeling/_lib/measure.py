"""measure: re-measures a delivered FBX in an empty Blender, without any .blend.

Usage:
    Blender -b --factory-startup --python measure.py -- <piece.fbx> <output.json>

The JSON has the measures.json format (game axes, metres), plus an "fbx" block:
axis settings read from the file, and objects whose rotation or scale is not neutral.
Positions are the ones Unity will give at import (see modelkit.export_fbx).
"""

import json
import pathlib
import sys

import bpy

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import modelkit  # noqa: E402
from io_scene_fbx import parse_fbx  # noqa: E402

# Axes of a "Y up, right-handed" FBX with unit = metre: what modelkit.export_fbx writes.
EXPECTED = {"UpAxis": 1, "UpAxisSign": 1, "FrontAxis": 2, "FrontAxisSign": 1,
           "CoordAxis": 0, "CoordAxisSign": 1, "UnitScaleFactor": 100.0}


def _to_unity(v):
    """Blender world point after FBX import -> position in Unity.
    Import turns the FBX (x, y, z) into Blender (x, -z, y); Unity flips x."""
    return (-v[0], v[2], -v[1])


def _enfants(elem, name):
    return [e for e in elem.elems if e.id == name]


def fbx_raw(path):
    """Reads the file without importing it: global settings and object transforms."""
    root, _ = parse_fbx.parse(str(path))
    reglages = {}
    for p in _enfants(_enfants(root, b"GlobalSettings")[0], b"Properties70")[0].elems:
        cle = p.props[0].decode()
        if cle in EXPECTED:
            reglages[cle] = p.props[4]
    non_neutres = []
    for modele in _enfants(_enfants(root, b"Objects")[0], b"Model"):
        name = modele.props[1].split(b"\x00")[0].decode()
        for p70 in _enfants(modele, b"Properties70"):
            for p in p70.elems:
                cle, valeurs = p.props[0], p.props[4:7]
                if cle in (b"Lcl Rotation", b"PreRotation", b"GeometricRotation") and any(abs(v) > 1e-4 for v in valeurs):
                    non_neutres.append("%s : %s %s" % (name, cle.decode(), list(valeurs)))
                if cle in (b"Lcl Scaling", b"GeometricScaling") and any(abs(v - 1) > 1e-4 for v in valeurs):
                    non_neutres.append("%s : %s %s" % (name, cle.decode(), list(valeurs)))
    ecarts = {k: reglages.get(k) for k, v in EXPECTED.items() if reglages.get(k) != v}
    # Unity does not follow an image path outside the project: image not embedded or absolute image path = failure.
    # The .blend path in the header does not affect import: warning, fixed at the next export.
    absolus = modelkit.fbx_absolute_paths(root)
    vides = modelkit.fbx_empty_images(root)
    voisines = modelkit.fbx_sibling_images(root, path)      # Unity only links the PNG next to the FBX
    avertissements = ["absolute path outside images (header), fixed at the next export: " + t for t in absolus["others"]]
    return {"settings": reglages, "non_neutral_models": non_neutres,
            "absolute_image_paths": absolus["images"], "images_not_embedded": vides,
            "sibling_images": voisines, "warnings": avertissements,
            "compliant": not ecarts and not non_neutres and not absolus["images"] and not vides and not voisines}


def measure_fbx(path):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.render.fps, bpy.context.scene.render.fps_base = 30, 1.0   # clips run at 30 frames per second
    bpy.ops.import_scene.fbx(filepath=str(path))
    objects = sorted(bpy.context.scene.objects, key=lambda o: o.name)
    racines = [o for o in objects if o.parent is None]
    root = racines[0] if len(racines) == 1 and racines[0].type == "EMPTY" else None
    r = modelkit.survey(objects, _to_unity, root)
    brut = fbx_raw(path)
    fautifs = {ligne.split(" : ")[0] for ligne in brut["non_neutral_models"]}
    for o in r["objects"]:
        o["scale_applied"] = o["name"] not in fautifs
    return {
        "id": root.name if root else pathlib.Path(path).stem,
        "source": pathlib.Path(path).name,
        "axes": "jeu : x droite, y haut, z sortie ; metres",
        "bbox": r.get("bbox"),
        "pivot": modelkit._arrondi(_to_unity(root.matrix_world.translation)) if root else None,
        "roots": [o.name for o in racines],
        "triangles": r["triangles"],
        "objects": r["objects"],
        "empties": r["empties"],
        "materials": r["materials"],
        "colors": r["colors"],
        "coplanar": r["coplanar"],
        "bones": r["bones"],
        "clips": [{"name": a.name.split("|")[-1], "images": int(round(a.frame_range[1] - a.frame_range[0])),
                   "duration_s": round((a.frame_range[1] - a.frame_range[0]) / 30, 4)}
                  for a in sorted(bpy.data.actions, key=lambda a: a.name)],
        "fbx": brut,
    }


if __name__ == "__main__":
    fbx, sortie = sys.argv[sys.argv.index("--") + 1:][:2]
    if not pathlib.Path(sortie).is_absolute():
        sys.exit("measure.py: the output file needs an absolute path (got %r)" % sortie)
    m = measure_fbx(fbx)
    pathlib.Path(sortie).write_text(json.dumps(m, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("MESURE %s : %s m, %d triangles, fbx conforme = %s" % (
        m["id"], m["bbox"]["size"] if m["bbox"] else "-", m["triangles"], m["fbx"]["compliant"]))
    for a in m["fbx"]["warnings"]:
        print("AVERTISSEMENT " + a)
