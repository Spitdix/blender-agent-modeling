"""modelkit_rig : complément de modelkit pour les pièces à armature (squelette et poids de peau).

Même repère que modelkit : tout ce qu'on passe ici est en repère du jeu (x droite, y haut,
z sortie, mètres). modelkit.py et measure.py ne sont pas modifiés : ce module les importe.

Usage dans un build.py (après « import modelkit ») :
    import modelkit_rig
    arm = modelkit_rig.armature("Squelette", [("Os_Bas", None, (0, 0, 0), (0, 0.2, 0)),
                                          ("Os_Haut", "Os_Bas", (0, 0.2, 0), (0, 0.4, 0))], parent=racine)
    modelkit_rig.peser(corps, arm)                 # par proximité des os
    modelkit_rig.peser(plot, arm, "Os_Haut")       # tout l'objet sur un os
    modelkit_rig.geste(arm, "Salut", [(0, []), (0.4, [("Os_Haut", (1, 0, 0), 60)]), (0.8, [])])   # clip exporté
    mesures = modelkit_rig.livrer_os(racine, ID, ICI, rendus=args.rendus)
    assert not modelkit_rig.controler(racine, ICI / (ID + ".fbx"))

Règles : les maillages pesés et l'armature sont des enfants directs de la racine (pas du
squelette), la racine est à l'origine, l'armature n'est ni tournée ni mise à l'échelle.

Auto-test : Blender -b --factory-startup --python-exit-code 1 --python modelkit_rig.py
"""

import json
import math
import pathlib
import sys

sys.dont_write_bytecode = True

import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402
from mathutils.geometry import intersect_point_line  # noqa: E402

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import modelkit  # noqa: E402
import measure  # noqa: E402

# Point Blender de la scène de travail (x, y, z) -> point du fichier FBX (-x, z, y).
# C'est une rotation, et elle est son propre inverse. Unity inverse x à l'import :
# le point arrive en (x, z, y)_blender = repère du jeu.
_P = Matrix(((-1, 0, 0, 0), (0, 0, 1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))
# Inverse exact de la conversion d'axes de l'exporteur (avant -Z, haut Y) : +90° autour de X.
_BASCULE = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))


# ------------------------------------------------------------------ squelette

def armature(nom, os, parent=None):
    """Armature. os = liste de (nom, nom du parent ou None, tête, queue) en repère du jeu,
    parents d'abord. Orientation des os, fixée ici pour être la même partout : dans Unity,
    la rotation monde d'un os au repos est la plus petite rotation qui amène +Y sur sa
    direction (un os le long de +y a une rotation nulle ; le long de +z : 90° autour de X)."""
    ob = modelkit._lier(bpy.data.objects.new(nom, bpy.data.armatures.new(nom)), parent)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode="EDIT")       # les os ne se créent qu'en mode édition
    for n, p, tete, queue in os:
        e = ob.data.edit_bones.new(n)
        e.head, e.tail = modelkit.J(tete), modelkit.J(queue)
        rot = Vector((0, 1, 0)).rotation_difference(_P @ (e.tail - e.head))    # en repère FBX
        e.matrix = Matrix.Translation(e.head) @ _P @ rot.to_matrix().to_4x4()
        e.parent = ob.data.edit_bones[p] if p else None
    bpy.ops.object.mode_set(mode="OBJECT")
    return ob


def _lier_armature(ob, arm):
    for m in [m for m in ob.modifiers if m.type == "ARMATURE"]:
        ob.modifiers.remove(m)
    if arm is not None:
        ob.modifiers.new("Armature", "ARMATURE").object = arm


def peser(ob, arm, poids=None, maxi=4, puissance=4):
    """Pèse un maillage sur les os : groupes de sommets et modificateur Armature.

    poids : le nom d'un os (tout l'objet le suit) ; ou une liste, un {os: poids} par sommet ;
    ou None : par proximité, chaque sommet suit les « maxi » os les plus proches, avec un
    poids en 1 / distance^puissance (plus la puissance est grande, plus le pli est net).
    1 % du poids le plus fort est retranché à chacun (un poids qui tombe à 0 est abandonné,
    sans saut d'un sommet à l'autre) ; la somme par sommet est ramenée à 1.
    """
    if poids is None:
        bpy.context.view_layer.update()
        segments = [(b.name, arm.matrix_world @ b.head_local, arm.matrix_world @ b.tail_local)
                    for b in arm.data.bones]
        poids = []
        for v in ob.data.vertices:
            p = ob.matrix_world @ v.co
            proches = sorted((max((p - a.lerp(b, min(1.0, max(0.0, intersect_point_line(p, a, b)[1])))).length,
                                  1e-6), n) for n, a, b in segments)[:maxi]
            poids.append({n: d ** -puissance for d, n in proches})
    elif isinstance(poids, str):
        poids = [{poids: 1.0}] * len(ob.data.vertices)
    assert len(poids) == len(ob.data.vertices), "peser : un jeu de poids par sommet"
    ob.vertex_groups.clear()
    groupes = {b.name: ob.vertex_groups.new(name=b.name) for b in arm.data.bones}
    for i, p in enumerate(poids):
        seuil = 0.01 * max(p.values())           # retranché, pas coupé : le poids arrive à 0 sans saut
        p = {n: w - seuil for n, w in p.items() if w - seuil > 1e-9 * seuil}
        for n, w in p.items():
            groupes[n].add([i], w / sum(p.values()), "REPLACE")
    _lier_armature(ob, arm)
    return ob


def poids_releve(ob):
    """(nombre maximal d'os par sommet, nombre de sommets sans poids) d'un maillage."""
    comptes = [sum(1 for g in v.groups if g.weight > 1e-6) for v in ob.data.vertices]
    return max(comptes, default=0), comptes.count(0)


# ------------------------------------------------------------------ poses de test

def plier(arm, nom, vers, degres):
    """Plie un os autour de sa tête, de « degres » vers une direction (vecteur monde Blender)."""
    bpy.context.view_layer.update()
    monde = arm.matrix_world @ arm.pose.bones[nom].matrix
    axe = monde.col[1].to_3d().cross(vers).normalized()
    tour = Matrix.Rotation(math.radians(degres), 4, axe)
    pivot = Matrix.Translation(monde.translation)
    arm.pose.bones[nom].matrix = arm.matrix_world.inverted() @ pivot @ tour @ pivot.inverted() @ monde
    bpy.context.view_layer.update()


def repos(arm):
    """Remet tous les os en pose de repos."""
    for os_ in arm.pose.bones:
        os_.matrix_basis = Matrix.Identity(4)
    bpy.context.view_layer.update()


def pose(arm, nom, plis):
    """Enregistre une pose de test comme action « nom » (gardée dans le .blend, pas dans le
    FBX), puis remet l'armature au repos. plis = {os: (direction en repère du jeu, degrés)},
    parents d'abord. Sert à juger les déformations, pas à animer le jeu."""
    action = bpy.data.actions.new(nom)
    action.use_fake_user = True
    arm.animation_data_create().action = action
    for os_, (vers, degres) in plis.items():
        plier(arm, os_, modelkit.J(vers), degres)
        arm.pose.bones[os_].keyframe_insert("rotation_quaternion", frame=1)
    arm.animation_data_clear()
    repos(arm)
    return action


# ------------------------------------------------------------------ gestes (clips exportés)

IPS = 30      # images par seconde des clips ; Unity lit la durée dans le fichier


def tourner(arm, nom, degres):
    """Tourne un os autour de son propre axe (roulis), sens direct autour de tête -> queue."""
    os_ = arm.pose.bones[nom]
    os_.matrix = os_.matrix @ Matrix.Rotation(math.radians(degres), 4, "Y")
    bpy.context.view_layer.update()


def deplacer(arm, nom, pas):
    """Déplace un os (et ses enfants) de « pas » = (dx, dy, dz) en mètres, repère du jeu."""
    os_ = arm.pose.bones[nom]
    os_.matrix = Matrix.Translation(arm.matrix_world.inverted().to_3x3() @ modelkit.J(pas)) @ os_.matrix
    bpy.context.view_layer.update()


def _actif(arm, action):
    """Met l'action sur l'armature (avec son emplacement, actions à emplacements de Blender 4.4+)."""
    donnees = arm.animation_data_create()
    donnees.action = action
    if action is not None and getattr(donnees, "action_slot", None) is None and action.slots:
        donnees.action_slot = action.slots[0]


def geste(arm, nom, cles, boucle=False, interpolation="BEZIER"):
    """Enregistre un geste comme action « nom », exportée en clip dans le FBX (livrer_os).
    cles = [(temps en secondes, mouvements), ...], la première à 0. mouvements = liste, parents
    d'abord, de (os, direction en repère du jeu, degrés) : plier ; (os, "roulis", degrés) :
    tourner ; (os, "pas", (dx, dy, dz)) : deplacer. Chaque clé part du repos et fixe TOUS les os.
    boucle=True : la dernière clé doit redonner la première (vérifié), le clip se raccorde.
    Images clés à IPS images par seconde ; remet l'armature au repos."""
    assert cles and cles[0][0] == 0, "geste %s : première clé à 0 s" % nom
    action = bpy.data.actions.new(nom)
    action.use_fake_user = True
    action["clip"], action["boucle"] = True, bool(boucle)
    _actif(arm, action)
    avant, images = {}, []
    for temps, mouvements in cles:
        image = round(temps * IPS)
        assert abs(image - temps * IPS) < 1e-6 and (not images or image > images[-1]), \
            "geste %s : clé à %s s hors des images à 1/%d s, ou pas croissante" % (nom, temps, IPS)
        images.append(image)
        repos(arm)
        for os_, quoi, valeur in mouvements:
            if quoi == "roulis":
                tourner(arm, os_, valeur)
            elif quoi == "pas":
                deplacer(arm, os_, valeur)
            else:
                plier(arm, os_, modelkit.J(quoi), valeur)
        for os_ in arm.pose.bones:
            q = os_.rotation_quaternion.copy()
            if os_.name in avant and avant[os_.name].dot(q) < 0:      # même hémisphère : pas de tour inutile
                q.negate()
                os_.rotation_quaternion = q
            avant[os_.name] = q
            os_.keyframe_insert("rotation_quaternion", frame=image)
            os_.keyframe_insert("location", frame=image)
    for couche in action.layers:
        for bande in couche.strips:
            for sac in bande.channelbags:
                for courbe in sac.fcurves:
                    if boucle:
                        e = abs(courbe.keyframe_points[0].co[1] - courbe.keyframe_points[-1].co[1])
                        assert e < 1e-5, "geste %s : la boucle ne se raccorde pas (%s[%d], écart %g)" % (
                            nom, courbe.data_path, courbe.array_index, e)
                    for point in courbe.keyframe_points:
                        point.interpolation = interpolation
                    courbe.update()
    arm.animation_data_clear()
    repos(arm)
    return action


def clips():
    """Les actions à exporter (créées par geste), par nom."""
    return sorted((a for a in bpy.data.actions if a.get("clip")), key=lambda a: a.name)


def _sommets_clip(objets, conversion, action, images):
    """Sommets déformés de tous les maillages aux images données du clip, en repère du jeu."""
    scene, sortie = bpy.context.scene, {}
    armatures = [o for o in objets if o.type == "ARMATURE"]
    for arm in armatures:
        _actif(arm, action)
    for image in images:
        scene.frame_set(int(image))
        dg = bpy.context.evaluated_depsgraph_get()
        sortie[image] = {"%s %d" % (o.name, v.index): conversion(o.evaluated_get(dg).matrix_world @ v.co)
                         for o in objets if o.type == "MESH" for v in o.evaluated_get(dg).data.vertices}
    for arm in armatures:
        arm.animation_data_clear()
        repos(arm)
    scene.frame_set(0)
    return sortie


def clips_releve(objets, conversion=None):
    """Pour mesures.json : nom, images, durée, boucle et raccord de chaque clip. raccord_m = plus
    grand écart d'un sommet entre la première et la dernière image (0 attendu pour une boucle)."""
    sortie = []
    for a in clips():
        debut, fin = (int(round(f)) for f in a.frame_range)
        s = _sommets_clip(objets, conversion or modelkit.vers_jeu, a, (debut, fin))
        raccord = max((Vector(p) - Vector(s[fin][k])).length for k, p in s[debut].items())
        sortie.append({"nom": a.name, "images": fin - debut, "duree_s": round((fin - debut) / IPS, 4),
                       "boucle": bool(a["boucle"]), "raccord_m": round(raccord, 5)})
    return sortie


# ------------------------------------------------------------------ livraison

def _repere_fbx(objets, parent):
    """Met la pièce en repère du fichier FBX, la racine basculée sous « parent » (un vide
    provisoire, non exporté) ; avec parent=None, la remet en place : la même opération
    deux fois revient au départ. La bascule passe par matrix_parent_inverse et non par une
    rotation de la racine : la matrice est exacte, sans le bruit d'un angle de 90° en flottant."""
    for o in objets:
        o.location = _P @ o.location
        if o.type in ("MESH", "ARMATURE"):
            o.data.transform(_P)
        if o.parent not in objets:
            o.parent = parent
            o.matrix_parent_inverse = _BASCULE if parent else Matrix.Identity(4)
    bpy.context.view_layer.update()


def exporter_fbx_os(objets, chemin):
    """L'export vers Unity des pièces à armature. Les pièces fixes gardent modelkit.exporter_fbx.

    But, le même que modelkit.exporter_fbx : dans Unity, sans réglage à l'import, échelle 1 et
    rotation 0 sur tous les objets, +Y haut, +Z sortie, pas de miroir, os à leur place.
    - bake_space_transform (« Apply Transform ») reste à False : il ne traite que les
      maillages et les vides. L'armature et ses os resteraient en repère Blender (Z haut)
      sous des maillages passés en Y haut, et les poses de liaison seraient fausses.
    - Sans lui, l'exporteur multiplie chaque objet racine par la conversion d'axes G
      (rotation de -90° autour de X) : c'est le « -90 sur X » habituel dans Unity.
    - On l'annule avant qu'il n'arrive : le temps de l'export, la racine est basculée de
      +90° autour de X (G x bascule = rien) et les données (sommets, os, positions des
      objets) sont écrites en repère du fichier, (x, y, z)_blender -> (-x, z, y).
      Le fichier n'a alors plus aucune rotation, ni sur la racine, ni sur l'armature, ni
      sur les maillages. Les os gardent un bruit de roulis de l'ordre de 0,00001°.
    - Échelle « unités FBX » : UnitScaleFactor 100 et échelle 1 sur les objets, comme pour
      les pièces fixes. add_leaf_bones=False : pas d'os ajouté au bout des chaînes.
      Os en axe Y principal, X secondaire : leur matrice Blender passe telle quelle.
    - Sans geste : pose de repos forcée pendant l'export, aucune animation exportée.
    - Avec des gestes (actions créées par geste) : chaque geste part en clip à son nom
      (« toutes les actions », une clé par image à IPS images par seconde, sans simplification),
      de 0 s à sa durée. Les poses de test (pose) restent dans le .blend seulement.
      L'exporteur met lui-même l'armature au repos pour écrire la pose de liaison.
    Vérifié par l'auto-test (relecture du FBX dans un Blender vide, au repos et plié).
    À confirmer par un import dans votre moteur (examples/two-bone-rig).
    """
    armatures = [o for o in objets if o.type == "ARMATURE"]
    for o in bpy.context.view_layer.objects:
        o.select_set(o in objets)
    gestes = bool(clips())
    scene = bpy.context.scene
    scene.render.fps, scene.render.fps_base = IPS, 1.0
    exclus = []           # les poses de test (pose) ne partent pas : une courbe invalide les écarte
    for a in armatures:
        repos(a)
        if gestes:
            _actif(a, None)                       # l'exporteur ne cuit que les objets qui ont des données d'animation
        else:
            a.data.pose_position = "REST"
    if gestes:
        for action in bpy.data.actions:
            if not action.get("clip"):
                exclus += [(sac, sac.fcurves.new("pas_un_clip")) for couche in action.layers
                           for bande in couche.strips for sac in bande.channelbags]
    bascule = bpy.data.objects.new("bascule_export", None)
    scene.collection.objects.link(bascule)
    _repere_fbx(objets, bascule)
    retablir = modelkit._chemins_courts()           # textures embarquées, sans chemin absolu (voir modelkit)
    try:
        bpy.ops.export_scene.fbx(
            filepath=str(chemin), use_selection=True,
            object_types={"EMPTY", "MESH", "ARMATURE"},
            axis_forward="-Z", axis_up="Y", bake_space_transform=False,
            apply_unit_scale=True, apply_scale_options="FBX_SCALE_UNITS", global_scale=1.0,
            use_mesh_modifiers=True, mesh_smooth_type="OFF", use_tspace=False,
            add_leaf_bones=False, primary_bone_axis="Y", secondary_bone_axis="X",
            armature_nodetype="NULL", use_armature_deform_only=False,
            bake_anim=gestes, bake_anim_use_all_bones=True, bake_anim_use_nla_strips=False,
            bake_anim_use_all_actions=True, bake_anim_force_startend_keying=True,
            bake_anim_step=1.0, bake_anim_simplify_factor=0.0,       # une clé par image, rien de simplifié
            use_custom_props=False, path_mode="COPY", embed_textures=True)
    finally:
        retablir()
        _repere_fbx(objets, None)
        bpy.data.objects.remove(bascule)
        for sac, courbe in exclus:
            sac.fcurves.remove(courbe)
        for a in armatures:
            a.data.pose_position = "POSE"
            a.animation_data_clear()
            repos(a)
        scene.frame_set(0)
    modelkit.poser_images(objets, chemin)
    erreurs = modelkit.textures_fbx(objets, chemin)
    assert not erreurs, "export FBX : " + " ; ".join(erreurs)


def livrer_os(racine_ob, id, dossier, rendus=False, hypotheses=None, lot=None, angle_vif=50):
    """Comme modelkit.livrer, pour une pièce à armature : <id>.blend, <id>.fbx, mesures.json
    et rendus/*.png. mesures.json reçoit en plus la liste des os (champ « os »), et par
    objet pesé : armature, os_par_sommet_max, sommets_sans_poids ; plus le champ « poses »."""
    dossier = pathlib.Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    objets = modelkit.descendants(racine_ob)
    os_noms = {b.name for o in objets if o.type == "ARMATURE" for b in o.data.bones}
    doublons = sorted(os_noms & {o.name for o in objets})
    assert not doublons, ("objet au nom d'un os : %s (Unity refuse l'avatar Humanoid : « Ambiguous Transform ») ; "
                          "renommer l'objet, pas l'os" % ", ".join(doublons))
    liens = {o: m.object for o in objets for m in o.modifiers if m.type == "ARMATURE"}
    for o in liens:                       # modelkit._normaliser applique et retire tous les modificateurs
        _lier_armature(o, None)
    modelkit._normaliser(objets, angle_vif)
    for o, arm in liens.items():
        _lier_armature(o, arm)
    m = modelkit.mesures(racine_ob, id, lot, hypotheses)
    for o in m["objets"]:
        ob = bpy.data.objects[o["nom"]]
        if ob in liens:
            o["armature"] = liens[ob].name
            o["os_par_sommet_max"], o["sommets_sans_poids"] = poids_releve(ob)
    m["poses"] = sorted(a.name for a in bpy.data.actions if not a.get("clip"))
    m["clips"] = clips_releve(objets)
    bpy.context.preferences.filepaths.save_version = 0      # pas de fichier .blend1
    bpy.ops.wm.save_as_mainfile(filepath=str(dossier / (id + ".blend")), compress=True)
    exporter_fbx_os(objets, dossier / (id + ".fbx"))
    images = modelkit.rendus(dossier, objets) if rendus else []
    m["fichiers"] = {"blend": id + ".blend", "fbx": id + ".fbx", "rendus": images}
    (dossier / "mesures.json").write_text(json.dumps(m, indent=2, ensure_ascii=False) + "\n",
                                          encoding="utf-8")
    print("LIVRE %s : %s m, %d triangles, %d objets, %d vides, %d os, %d clips" % (
        id, " x ".join("%.3f" % c for c in m["boite"]["taille"]), m["triangles"],
        len(m["objets"]), len(m["vides"]), len(m["os"]), len(m["clips"])))
    return m


# ------------------------------------------------------------------ contrôle

def _etat(objets, conversion, direction, plis):
    """Tout ce qui se compare entre la scène et le FBX relu, en repère du jeu : os, vides,
    poids, et sommets déformés au repos puis avec les os de « plis » pliés.
    conversion : point monde Blender -> jeu ; direction : vecteur du jeu -> monde Blender."""
    bpy.context.view_layer.update()
    etat = {}
    for o in objets:
        monde = o.matrix_world
        if o.type == "EMPTY":
            etat["vide " + o.name] = conversion(monde.translation)
        elif o.type == "MESH":
            etat["poids " + o.name] = poids_releve(o)
        elif o.type == "ARMATURE":
            for os_ in o.data.bones:
                etat["os %s parent" % os_.name] = os_.parent.name if os_.parent else "-"
                etat["os %s tête" % os_.name] = conversion(monde @ os_.head_local)
                etat["os %s queue" % os_.name] = conversion(monde @ os_.tail_local)
    armatures = [o for o in objets if o.type == "ARMATURE"]
    for moment in ("repos", "plié"):
        for arm in armatures:
            repos(arm)
            for nom, (vers, degres) in plis.items() if moment == "plié" else ():
                if nom in arm.pose.bones:
                    plier(arm, nom, direction(vers), degres)
        dg = bpy.context.evaluated_depsgraph_get()
        for o in objets:
            if o.type == "MESH":
                oe = o.evaluated_get(dg)
                for v in oe.data.vertices:
                    etat["%s %s %d" % (moment, o.name, v.index)] = conversion(oe.matrix_world @ v.co)
    for arm in armatures:
        repos(arm)
    return etat


def _ecarts(a, b, noms=("scène", "FBX"), tolerance=0.001):
    """Lignes d'écart entre deux états. Tolérance : 1 mm."""
    erreurs = []
    for cle in sorted(set(a) | set(b)):
        p, q = a.get(cle), b.get(cle)
        if p is None or q is None:
            erreurs.append("%s : absent (%s)" % (cle, noms[p is not None]))
        elif isinstance(p, str):
            if p != q:
                erreurs.append("%s : %s / %s" % (cle, p, q))
        elif max(abs(u - v) for u, v in zip(p, q)) > tolerance:
            inverses = ["xyz"[i] for i in range(len(p)) if abs(p[i]) > tolerance and abs(p[i] + q[i]) <= tolerance]
            erreurs.append("%s : %s %s, %s %s%s" % (
                cle, noms[0], modelkit._arrondi(p), noms[1], modelkit._arrondi(q),
                " (axe %s inversé)" % ", ".join(inverses) if inverses else ""))
    return erreurs


def controler(racine_ob, fbx, plis=None):
    """Compare la scène au FBX relu dans un Blender vide (la scène de travail est perdue) :
    os, vides, sommets au repos et pliés, poids, réglages bruts du fichier, et pour chaque
    clip : son nom, son nombre d'images et les sommets déformés à trois images.
    plis = {os: (direction en repère du jeu, degrés)}. Renvoie la liste des écarts."""
    objets = modelkit.descendants(racine_ob)
    scene = _etat(objets, modelkit.vers_jeu, modelkit.J, plis or {})
    for a in clips():                 # première, milieu et dernière image de chaque clip
        debut, fin = (int(round(f)) for f in a.frame_range)
        scene["clip %s images" % a.name] = (float(fin - debut),)
        for i, pts in _sommets_clip(objets, modelkit.vers_jeu, a, sorted({debut, (debut + fin) // 2, fin})).items():
            scene.update({"clip %s image %d %s" % (a.name, i - debut, k): p for k, p in pts.items()})
    relu = measure.mesurer_fbx(fbx)
    objets = list(bpy.context.scene.objects)
    fichier = _etat(objets, measure._unity, lambda v: Vector((-v[0], -v[2], v[1])), plis or {})
    for a in list(bpy.data.actions):  # l'importeur nomme l'action « <objet>|<clip> »
        nom = a.name.split("|")[-1]
        debut, fin = (int(round(f)) for f in a.frame_range)
        fichier["clip %s images" % nom] = (float(fin - debut),)
        for i, pts in _sommets_clip(objets, measure._unity, a, sorted({debut, (debut + fin) // 2, fin})).items():
            fichier.update({"clip %s image %d %s" % (nom, i - debut, k): p for k, p in pts.items()})
    erreurs = _ecarts(scene, fichier)
    erreurs += ["%s : %d sommets sans poids (%s)" % (cle, e[cle][1], nom)
                for nom, e in (("scène", scene), ("FBX", fichier))
                for cle in e if cle.startswith("poids ") and e[cle][1]]
    brut = relu["fbx"]
    if brut["reglages"] != measure.ATTENDU:
        erreurs.append("réglages FBX : %s" % brut["reglages"])
    noms_os = {os_["nom"] for os_ in relu["os"]}      # un os a le droit d'être tourné
    erreurs += ["rotation ou échelle dans le FBX : " + ligne for ligne in brut["modeles_non_neutres"]
                if ligne.split(" : ")[0] not in noms_os]
    if len(relu["racines"]) != 1:
        erreurs.append("racines du FBX : %s" % relu["racines"])
    return erreurs


# ------------------------------------------------------------------ pièce de test à deux os

PLI_TEST = {"Os_Haut": ((0.0, 0.0, 1.0), 45.0)}        # Os_Haut plié de 45° vers +z
_C = math.sqrt(0.5) * 0.2                              # 0,1414 m : où va la queue de Os_Haut
ATTENDU_TEST = {
    "vide Test_Os": (0.0, 0.0, 0.0), "vide Grip": (0.0, 0.30, 0.05),
    "os Os_Bas parent": "-", "os Os_Bas tête": (0.0, 0.0, 0.0), "os Os_Bas queue": (0.0, 0.2, 0.0),
    "os Os_Haut parent": "Os_Bas", "os Os_Haut tête": (0.0, 0.2, 0.0), "os Os_Haut queue": (0.0, 0.4, 0.0),
    "poids Corps": (2, 0), "poids Plot": (1, 0), "poids Pointe": (1, 0),
    "repos Corps 0": (0.0, 0.0, 0.0), "plié Corps 0": (0.0, 0.0, 0.0),            # le pied ne bouge pas
    "repos Corps 145": (0.0, 0.4, 0.0), "plié Corps 145": (0.0, 0.2 + _C, _C),    # le sommet suit Os_Haut
}


def piece_test(id="Test_Os"):
    """Pièce asymétrique à deux os, pour lire les axes après import : un cylindre debout de
    0,10 x 0,40 x 0,10 m, deux os en chaîne le long de y, un plot côté +x sur Os_Haut, une
    pointe vers +z sur Os_Bas, un vide Grip, et la pose « Pli_45 » (Os_Haut de 45° vers +z)."""
    modelkit.scene_vide()
    r = modelkit.racine(id)
    profil = [(0.0, 0.0)] + [(0.05, 0.05 * i) for i in range(9)] + [(0.0, 0.4)]
    corps = modelkit.tour("Corps", profil, sommets=16, mat="ivory", parent=r)
    plot = modelkit.boite("Plot", (0.04, 0.04, 0.04), centre=(0.07, 0.30, 0.0), mat="red", parent=r)
    pointe = modelkit.tour("Pointe", [(0.02, 0.0), (0.0, 0.06)], axe="z", centre=(0.0, 0.10, 0.05),
                        sommets=8, mat="sky_blue", parent=r)
    modelkit.vide("Grip", (0.0, 0.30, 0.05), parent=r)
    arm = armature("Squelette", [("Os_Bas", None, (0.0, 0.0, 0.0), (0.0, 0.2, 0.0)),
                                 ("Os_Haut", "Os_Bas", (0.0, 0.2, 0.0), (0.0, 0.4, 0.0))], parent=r)
    peser(corps, arm)                   # poids lisses autour de l'articulation
    peser(plot, arm, "Os_Haut")
    peser(pointe, arm, "Os_Bas")
    pose(arm, "Pli_45", PLI_TEST)
    geste(arm, "Balance", [(0, []), (0.5, [("Os_Haut", (0.0, 0.0, 1.0), 30.0)]), (1.0, [])], boucle=True)
    geste(arm, "Salut", [(0, []), (0.4, [("Os_Bas", "pas", (0.0, 0.05, 0.0)), ("Os_Haut", (1.0, 0.0, 0.0), 60.0),
                                         ("Os_Haut", "roulis", 20.0)])])
    return r


def essai(dossier, rendus=False, hypotheses=None, lot=None):
    """Construit la pièce de test, la livre dans « dossier », la relit et la contrôle.
    Arrête Blender avec le code 1 au premier écart."""
    r = piece_test()
    m = livrer_os(r, r.name, dossier, rendus=rendus, hypotheses=hypotheses, lot=lot)
    scene = _etat(modelkit.descendants(r), modelkit.vers_jeu, modelkit.J, PLI_TEST)
    erreurs = _ecarts({cle: scene.get(cle) for cle in ATTENDU_TEST}, ATTENDU_TEST, ("scène", "attendu"))
    boites = {o["nom"]: o["boite"] for o in m["objets"]}
    if boites["Plot"]["min"][0] < 0.049 or boites["Pointe"]["max"][2] < 0.109:
        erreurs.append("plot ou pointe du mauvais côté : %s" % boites)
    if m["boite"] != {"min": [-0.05, 0.0, -0.05], "max": [0.09, 0.4, 0.11], "taille": [0.14, 0.4, 0.16]}:
        erreurs.append("boîte : %s" % m["boite"])
    if m["poses"] != ["Pli_45"] or len(m["os"]) != 2:
        erreurs.append("poses %s, os %s" % (m["poses"], m["os"]))
    if [(c["nom"], c["images"], c["duree_s"], c["boucle"], c["raccord_m"] < 1e-5) for c in m["clips"]] != [
            ("Balance", 30, 1.0, True, True), ("Salut", 12, 0.4, False, False)]:
        erreurs.append("clips : %s" % m["clips"])
    erreurs += controler(r, pathlib.Path(dossier) / (r.name + ".fbx"), PLI_TEST)
    if erreurs:
        print("AUTOTEST OS ECHEC\n  " + "\n  ".join(erreurs))
        sys.exit(1)
    relus = sorted(a.name.split("|")[-1] for a in bpy.data.actions)
    if relus != ["Balance", "Salut"]:
        print("AUTOTEST OS ECHEC\n  clips relus dans le FBX : %s" % relus)
        sys.exit(1)
    print("AUTOTEST OS OK : %d os, %d sommets comparés au repos et pliés, %d clips relus (%s), écart de 1 mm au plus" % (
        len(m["os"]), sum(1 for cle in scene if cle.startswith("repos ")), len(relus), ", ".join(relus)))
    return m


if __name__ == "__main__":
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        essai(d, rendus=True)
