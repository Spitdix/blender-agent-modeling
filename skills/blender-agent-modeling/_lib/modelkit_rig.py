"""modelkit_rig: modelkit add-on for rigged pieces (skeleton and skin weights).

Same axes as modelkit: everything passed here is in game axes (x right, y up,
z forward, metres). modelkit.py and measure.py are not modified: this module imports them.

Use in a build.py (after "import modelkit"):
    import modelkit_rig
    arm = modelkit_rig.armature("Skeleton", [("Bone_Low", None, (0, 0, 0), (0, 0.2, 0)),
                                          ("Bone_High", "Bone_Low", (0, 0.2, 0), (0, 0.4, 0))], parent=root)
    modelkit_rig.weight(body, arm)                  # by distance to the bones
    modelkit_rig.weight(knob, arm, "Bone_High")     # the whole object on one bone
    modelkit_rig.animate(arm, "Wave", [(0, []), (0.4, [("Bone_High", (1, 0, 0), 60)]), (0.8, [])])   # exported clip
    measures = modelkit_rig.deliver_rigged(root, ID, HERE, renders=args.renders)
    assert not modelkit_rig.verify(root, HERE / (ID + ".fbx"))

Rules: weighted meshes and the armature are direct children of the root (not of the
skeleton), the root is at the origin, the armature is neither rotated nor scaled.

Self-test: Blender -b --factory-startup --python-exit-code 1 --python modelkit_rig.py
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

# Blender point of the working scene (x, y, z) -> point of the FBX file (-x, z, y).
# It is a rotation, and its own inverse. Unity flips x at import:
# the point arrives at (x, z, y)_blender = game axes.
_P = Matrix(((-1, 0, 0, 0), (0, 0, 1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))
# Exact inverse of the exporter's axis conversion (forward -Z, up Y): +90° around X.
_BASCULE = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))


# ------------------------------------------------------------------ squelette

def armature(name, bones, parent=None):
    """Armature. bones = list of (name, parent name or None, head, tail) in game axes,
    parents first. Bone orientation, fixed here to be the same everywhere: in Unity,
    the world rotation of a bone at rest is the smallest rotation that brings +Y onto its
    direction (a bone along +y has a zero rotation; along +z: 90° around X)."""
    ob = modelkit._lier(bpy.data.objects.new(name, bpy.data.armatures.new(name)), parent)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode="EDIT")       # bones can only be created in edit mode
    for n, p, tete, queue in bones:
        e = ob.data.edit_bones.new(n)
        e.head, e.tail = modelkit.to_blender(tete), modelkit.to_blender(queue)
        rot = Vector((0, 1, 0)).rotation_difference(_P @ (e.tail - e.head))    # in FBX axes
        e.matrix = Matrix.Translation(e.head) @ _P @ rot.to_matrix().to_4x4()
        e.parent = ob.data.edit_bones[p] if p else None
    bpy.ops.object.mode_set(mode="OBJECT")
    return ob


def _lier_armature(ob, arm):
    for m in [m for m in ob.modifiers if m.type == "ARMATURE"]:
        ob.modifiers.remove(m)
    if arm is not None:
        ob.modifiers.new("Armature", "ARMATURE").object = arm


def weight(ob, arm, weights=None, max_influences=4, power=4):
    """Weights a mesh to the bones: vertex groups and an Armature modifier.

    weights: the name of a bone (the whole object follows it); or a list, one {bone: weight} per vertex;
    or None: by distance, each vertex follows the "max_influences" nearest bones, with a
    weight of 1 / distance^power (the higher the power, the sharper the bend).
    1 % of the strongest weight is subtracted from each (a weight that falls to 0 is dropped,
    with no jump from one vertex to the next); the sum per vertex is brought back to 1.
    """
    if weights is None:
        bpy.context.view_layer.update()
        segments = [(b.name, arm.matrix_world @ b.head_local, arm.matrix_world @ b.tail_local)
                    for b in arm.data.bones]
        weights = []
        for v in ob.data.vertices:
            p = ob.matrix_world @ v.co
            proches = sorted((max((p - a.lerp(b, min(1.0, max(0.0, intersect_point_line(p, a, b)[1])))).length,
                                  1e-6), n) for n, a, b in segments)[:max_influences]
            weights.append({n: d ** -power for d, n in proches})
    elif isinstance(weights, str):
        weights = [{weights: 1.0}] * len(ob.data.vertices)
    assert len(weights) == len(ob.data.vertices), "weight: one set of weights per vertex"
    ob.vertex_groups.clear()
    groupes = {b.name: ob.vertex_groups.new(name=b.name) for b in arm.data.bones}
    for i, p in enumerate(weights):
        seuil = 0.01 * max(p.values())           # subtracted, not cut: the weight reaches 0 without a jump
        p = {n: w - seuil for n, w in p.items() if w - seuil > 1e-9 * seuil}
        for n, w in p.items():
            groupes[n].add([i], w / sum(p.values()), "REPLACE")
    _lier_armature(ob, arm)
    return ob


def weight_report(ob):
    """(maximum number of bones per vertex, number of unweighted vertices) of a mesh."""
    comptes = [sum(1 for g in v.groups if g.weight > 1e-6) for v in ob.data.vertices]
    return max(comptes, default=0), comptes.count(0)


# ------------------------------------------------------------------ poses de test

def bend(arm, name, toward, degrees):
    """Bends a bone around its head, by "degrees" toward a direction (Blender world vector)."""
    bpy.context.view_layer.update()
    monde = arm.matrix_world @ arm.pose.bones[name].matrix
    axis = monde.col[1].to_3d().cross(toward).normalized()
    lathe = Matrix.Rotation(math.radians(degrees), 4, axis)
    pivot = Matrix.Translation(monde.translation)
    arm.pose.bones[name].matrix = arm.matrix_world.inverted() @ pivot @ lathe @ pivot.inverted() @ monde
    bpy.context.view_layer.update()


def rest(arm):
    """Puts every bone back in rest pose."""
    for os_ in arm.pose.bones:
        os_.matrix_basis = Matrix.Identity(4)
    bpy.context.view_layer.update()


def pose(arm, name, bends):
    """Saves a test pose as action "name" (kept in the .blend, not in the
    FBX), then puts the armature back at rest. bends = {bone: (direction in game axes, degrees)},
    parents first. Used to judge deformations, not to animate the game."""
    action = bpy.data.actions.new(name)
    action.use_fake_user = True
    arm.animation_data_create().action = action
    for os_, (toward, degrees) in bends.items():
        bend(arm, os_, modelkit.to_blender(toward), degrees)
        arm.pose.bones[os_].keyframe_insert("rotation_quaternion", frame=1)
    arm.animation_data_clear()
    rest(arm)
    return action


# ------------------------------------------------------------------ animations (exported clips)

FPS = 30      # frames per second of the clips; Unity reads the duration from the file


def rotate(arm, name, degrees):
    """Rolls a bone around its own axis, counter-clockwise around head -> tail."""
    os_ = arm.pose.bones[name]
    os_.matrix = os_.matrix @ Matrix.Rotation(math.radians(degrees), 4, "Y")
    bpy.context.view_layer.update()


def move(arm, name, step):
    """Moves a bone (and its children) by "step" = (dx, dy, dz) in metres, game axes."""
    os_ = arm.pose.bones[name]
    os_.matrix = Matrix.Translation(arm.matrix_world.inverted().to_3x3() @ modelkit.to_blender(step)) @ os_.matrix
    bpy.context.view_layer.update()


def _actif(arm, action):
    """Assigns the action to the armature (with its slot, for slotted actions in Blender 4.4+)."""
    donnees = arm.animation_data_create()
    donnees.action = action
    if action is not None and getattr(donnees, "action_slot", None) is None and action.slots:
        donnees.action_slot = action.slots[0]


def animate(arm, name, keys, loop=False, interpolation="BEZIER"):
    """Saves an animation as action "name", exported as a clip in the FBX (deliver_rigged).
    keys = [(time in seconds, moves), ...], the first one at 0. moves = list, parents
    first, of (bone, direction in game axes, degrees): bend; (bone, "roulis", degrees):
    roll; (bone, "pas", (dx, dy, dz)): move. Each key starts from rest and sets ALL bones.
    loop=True: the last key must equal the first (checked), so the clip loops seamlessly.
    Keyframes at FPS frames per second; puts the armature back at rest."""
    assert keys and keys[0][0] == 0, "animation %s: first key must be at 0 s" % name
    action = bpy.data.actions.new(name)
    action.use_fake_user = True
    action["clip"], action["boucle"] = True, bool(loop)
    _actif(arm, action)
    avant, images = {}, []
    for temps, mouvements in keys:
        image = round(temps * FPS)
        assert abs(image - temps * FPS) < 1e-6 and (not images or image > images[-1]),\
            "animation %s: key at %s s is not on a 1/%d s frame, or not increasing" % (name, temps, FPS)
        images.append(image)
        rest(arm)
        for os_, quoi, valeur in mouvements:
            if quoi == "roulis":
                rotate(arm, os_, valeur)
            elif quoi == "pas":
                move(arm, os_, valeur)
            else:
                bend(arm, os_, modelkit.to_blender(quoi), valeur)
        for os_ in arm.pose.bones:
            q = os_.rotation_quaternion.copy()
            if os_.name in avant and avant[os_.name].dot(q) < 0:      # same hemisphere: no useless turn
                q.negate()
                os_.rotation_quaternion = q
            avant[os_.name] = q
            os_.keyframe_insert("rotation_quaternion", frame=image)
            os_.keyframe_insert("location", frame=image)
    for couche in action.layers:
        for bande in couche.strips:
            for sac in bande.channelbags:
                for courbe in sac.fcurves:
                    if loop:
                        e = abs(courbe.keyframe_points[0].co[1] - courbe.keyframe_points[-1].co[1])
                        assert e < 1e-5, "animation %s: the loop does not close (%s[%d], gap %g)" % (
                            name, courbe.data_path, courbe.array_index, e)
                    for point in courbe.keyframe_points:
                        point.interpolation = interpolation
                    courbe.update()
    arm.animation_data_clear()
    rest(arm)
    return action


def clips():
    """The actions to export (created by animate), by name."""
    return sorted((a for a in bpy.data.actions if a.get("clip")), key=lambda a: a.name)


def _sommets_clip(objects, conversion, action, images):
    """Deformed vertices of every mesh at the given frames of the clip, in game axes."""
    scene, sortie = bpy.context.scene, {}
    armatures = [o for o in objects if o.type == "ARMATURE"]
    for arm in armatures:
        _actif(arm, action)
    for image in images:
        scene.frame_set(int(image))
        dg = bpy.context.evaluated_depsgraph_get()
        sortie[image] = {"%s %d" % (o.name, v.index): conversion(o.evaluated_get(dg).matrix_world @ v.co)
                         for o in objects if o.type == "MESH" for v in o.evaluated_get(dg).data.vertices}
    for arm in armatures:
        arm.animation_data_clear()
        rest(arm)
    scene.frame_set(0)
    return sortie


def clips_report(objects, conversion=None):
    """For measures.json: name, frames, duration, loop and seam of each clip. raccord_m = largest
    gap of a vertex between the first and the last frame (0 expected for a loop)."""
    sortie = []
    for a in clips():
        debut, fin = (int(round(f)) for f in a.frame_range)
        s = _sommets_clip(objects, conversion or modelkit.to_game, a, (debut, fin))
        raccord = max((Vector(p) - Vector(s[fin][k])).length for k, p in s[debut].items())
        sortie.append({"name": a.name, "images": fin - debut, "duration_s": round((fin - debut) / FPS, 4),
                       "boucle": bool(a["boucle"]), "raccord_m": round(raccord, 5)})
    return sortie


# ------------------------------------------------------------------ livraison

def _repere_fbx(objects, parent):
    """Puts the piece in FBX file axes, the root tilted under "parent" (a temporary
    empty, not exported); with parent=None, puts it back: the same operation
    twice returns to the start. The tilt goes through matrix_parent_inverse and not through a
    rotation of the root: the matrix is exact, without the noise of a 90° float angle."""
    for o in objects:
        o.location = _P @ o.location
        if o.type in ("MESH", "ARMATURE"):
            o.data.transform(_P)
        if o.parent not in objects:
            o.parent = parent
            o.matrix_parent_inverse = _BASCULE if parent else Matrix.Identity(4)
    bpy.context.view_layer.update()


def export_fbx_rigged(objects, path):
    """Export to Unity for rigged pieces. Static pieces keep modelkit.export_fbx.

    Goal, the same as modelkit.export_fbx: in Unity, with default import settings, scale 1 and
    rotation 0 on every object, +Y up, +Z forward, no mirroring, bones in place.
    - bake_space_transform ("Apply Transform") stays False: it only handles
      meshes and empties. The armature and its bones would stay in Blender axes (Z up)
      under meshes turned Y up, and the bind poses would be wrong.
    - Without it, the exporter multiplies each root object by the axis conversion G
      (rotation of -90° around X): the usual "-90 on X" in Unity.
    - We cancel it before it happens: during export, the root is tilted by
      +90° around X (G x tilt = nothing) and the data (vertices, bones, object
      positions) are written in file axes, (x, y, z)_blender -> (-x, z, y).
      The file then has no rotation at all, on the root, the armature or
      the meshes. Bones keep a roll noise of about 0.00001°.
    - "FBX units" scale: UnitScaleFactor 100 and scale 1 on objects, as for
      static pieces. add_leaf_bones=False: no bone added at the end of chains.
      Bones with Y as primary axis, X secondary: their Blender matrix goes through as is.
    - Without animation: rest pose forced during export, no animation exported.
    - With animations (actions created by animate): each one becomes a clip with its name
      ("all actions", one key per frame at FPS frames per second, no simplification),
      from 0 s to its duration. Test poses (pose) stay in the .blend only.
      The exporter itself puts the armature at rest to write the bind pose.
    Checked by the self-test (FBX re-read in an empty Blender, at rest and bent).
    To be confirmed by an import into your engine (examples/two-bone-rig).
    """
    armatures = [o for o in objects if o.type == "ARMATURE"]
    for o in bpy.context.view_layer.objects:
        o.select_set(o in objects)
    gestes = bool(clips())
    scene = bpy.context.scene
    scene.render.fps, scene.render.fps_base = FPS, 1.0
    exclus = []           # test poses (pose) are not exported: an invalid curve excludes them
    for a in armatures:
        rest(a)
        if gestes:
            _actif(a, None)                       # the exporter only bakes objects that have animation data
        else:
            a.data.pose_position = "REST"
    if gestes:
        for action in bpy.data.actions:
            if not action.get("clip"):
                exclus += [(sac, sac.fcurves.new("not_a_clip")) for couche in action.layers
                           for bande in couche.strips for sac in bande.channelbags]
    bascule = bpy.data.objects.new("bascule_export", None)
    scene.collection.objects.link(bascule)
    _repere_fbx(objects, bascule)
    retablir = modelkit._chemins_courts()           # embedded textures, no absolute path (see modelkit)
    try:
        bpy.ops.export_scene.fbx(
            filepath=str(path), use_selection=True,
            object_types={"EMPTY", "MESH", "ARMATURE"},
            axis_forward="-Z", axis_up="Y", bake_space_transform=False,
            apply_unit_scale=True, apply_scale_options="FBX_SCALE_UNITS", global_scale=1.0,
            use_mesh_modifiers=True, mesh_smooth_type="OFF", use_tspace=False,
            add_leaf_bones=False, primary_bone_axis="Y", secondary_bone_axis="X",
            armature_nodetype="NULL", use_armature_deform_only=False,
            bake_anim=gestes, bake_anim_use_all_bones=True, bake_anim_use_nla_strips=False,
            bake_anim_use_all_actions=True, bake_anim_force_startend_keying=True,
            bake_anim_step=1.0, bake_anim_simplify_factor=0.0,       # one key per frame, nothing simplified
            use_custom_props=False, path_mode="COPY", embed_textures=True)
    finally:
        retablir()
        _repere_fbx(objects, None)
        bpy.data.objects.remove(bascule)
        for sac, courbe in exclus:
            sac.fcurves.remove(courbe)
        for a in armatures:
            a.data.pose_position = "POSE"
            a.animation_data_clear()
            rest(a)
        scene.frame_set(0)
    modelkit.place_images(objects, path)
    erreurs = modelkit.fbx_textures(objects, path)
    assert not erreurs, "export FBX : " + " ; ".join(erreurs)


def deliver_rigged(root_ob, id, folder, renders=False, assumptions=None, batch=None, sharp_angle=50):
    """Like modelkit.deliver, for a rigged piece: <id>.blend, <id>.fbx, measures.json
    and renders/*.png. measures.json also gets the list of bones ("bones" field), and per
    weighted object: armature, max_bones_per_vertex, unweighted_vertices; plus the "poses" field."""
    folder = pathlib.Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    objects = modelkit.descendants(root_ob)
    os_noms = {b.name for o in objects if o.type == "ARMATURE" for b in o.data.bones}
    doublons = sorted(os_noms & {o.name for o in objects})
    assert not doublons, ("object named like a bone: %s (Unity refuses the Humanoid avatar: \"Ambiguous Transform\"); "
                          "rename the object, not the bone" % ", ".join(doublons))
    liens = {o: m.object for o in objects for m in o.modifiers if m.type == "ARMATURE"}
    for o in liens:                       # modelkit._normaliser applies and removes every modifier
        _lier_armature(o, None)
    modelkit._normaliser(objects, sharp_angle)
    for o, arm in liens.items():
        _lier_armature(o, arm)
    m = modelkit.measures(root_ob, id, batch, assumptions)
    for o in m["objects"]:
        ob = bpy.data.objects[o["name"]]
        if ob in liens:
            o["armature"] = liens[ob].name
            o["max_bones_per_vertex"], o["unweighted_vertices"] = weight_report(ob)
    m["poses"] = sorted(a.name for a in bpy.data.actions if not a.get("clip"))
    m["clips"] = clips_report(objects)
    bpy.context.preferences.filepaths.save_version = 0      # no .blend1 file
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / (id + ".blend")), compress=True)
    export_fbx_rigged(objects, folder / (id + ".fbx"))
    images = modelkit.renders(folder, objects) if renders else []
    m["files"] = {"blend": id + ".blend", "fbx": id + ".fbx", "renders": images}
    (folder / "measures.json").write_text(json.dumps(m, indent=2, ensure_ascii=False) + "\n",
                                          encoding="utf-8")
    print("DELIVERED %s: %s m, %d triangles, %d objects, %d empties, %d bones, %d clips" % (
        id, " x ".join("%.3f" % c for c in m["bbox"]["size"]), m["triangles"],
        len(m["objects"]), len(m["empties"]), len(m["bones"]), len(m["clips"])))
    return m


# ------------------------------------------------------------------ check

def _etat(objects, conversion, direction, bends):
    """Everything compared between the scene and the re-read FBX, in game axes: bones, empties,
    weights, and deformed vertices at rest then with the bones of "bends" bent.
    conversion: Blender world point -> game; direction: game vector -> Blender world."""
    bpy.context.view_layer.update()
    etat = {}
    for o in objects:
        monde = o.matrix_world
        if o.type == "EMPTY":
            etat["vide " + o.name] = conversion(monde.translation)
        elif o.type == "MESH":
            etat["poids " + o.name] = weight_report(o)
        elif o.type == "ARMATURE":
            for os_ in o.data.bones:
                etat["bone %s parent" % os_.name] = os_.parent.name if os_.parent else "-"
                etat["bone %s head" % os_.name] = conversion(monde @ os_.head_local)
                etat["bone %s tail" % os_.name] = conversion(monde @ os_.tail_local)
    armatures = [o for o in objects if o.type == "ARMATURE"]
    for moment in ("rest", "bent"):
        for arm in armatures:
            rest(arm)
            for name, (toward, degrees) in bends.items() if moment == "bent" else ():
                if name in arm.pose.bones:
                    bend(arm, name, direction(toward), degrees)
        dg = bpy.context.evaluated_depsgraph_get()
        for o in objects:
            if o.type == "MESH":
                oe = o.evaluated_get(dg)
                for v in oe.data.vertices:
                    etat["%s %s %d" % (moment, o.name, v.index)] = conversion(oe.matrix_world @ v.co)
    for arm in armatures:
        rest(arm)
    return etat


def _ecarts(a, b, noms=("scene", "FBX"), tolerance=0.001):
    """Gap lines between two states. Tolerance: 1 mm."""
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
                " (axis %s flipped)" % ", ".join(inverses) if inverses else ""))
    return erreurs


def verify(root_ob, fbx, bends=None):
    """Compares the scene with the FBX re-read in an empty Blender (the working scene is lost):
    bones, empties, vertices at rest and bent, weights, raw file settings, and for each
    clip: its name, its frame count and the deformed vertices at three frames.
    bends = {bone: (direction in game axes, degrees)}. Returns the list of gaps."""
    objects = modelkit.descendants(root_ob)
    scene = _etat(objects, modelkit.to_game, modelkit.to_blender, bends or {})
    for a in clips():                 # first, middle and last frame of each clip
        debut, fin = (int(round(f)) for f in a.frame_range)
        scene["clip %s images" % a.name] = (float(fin - debut),)
        for i, pts in _sommets_clip(objects, modelkit.to_game, a, sorted({debut, (debut + fin) // 2, fin})).items():
            scene.update({"clip %s image %d %s" % (a.name, i - debut, k): p for k, p in pts.items()})
    relu = measure.measure_fbx(fbx)
    objects = list(bpy.context.scene.objects)
    fichier = _etat(objects, measure._to_unity, lambda v: Vector((-v[0], -v[2], v[1])), bends or {})
    for a in list(bpy.data.actions):  # the importer names the action "<object>|<clip>"
        name = a.name.split("|")[-1]
        debut, fin = (int(round(f)) for f in a.frame_range)
        fichier["clip %s images" % name] = (float(fin - debut),)
        for i, pts in _sommets_clip(objects, measure._to_unity, a, sorted({debut, (debut + fin) // 2, fin})).items():
            fichier.update({"clip %s image %d %s" % (name, i - debut, k): p for k, p in pts.items()})
    erreurs = _ecarts(scene, fichier)
    erreurs += ["%s: %d unweighted vertices (%s)" % (cle, e[cle][1], name)
                for name, e in (("scene", scene), ("FBX", fichier))
                for cle in e if cle.startswith("poids ") and e[cle][1]]
    brut = relu["fbx"]
    if brut["settings"] != measure.EXPECTED:
        erreurs.append("FBX settings: %s" % brut["settings"])
    noms_os = {os_["name"] for os_ in relu["bones"]}      # a bone is allowed to be rotated
    erreurs += ["rotation or scale in the FBX: " + ligne for ligne in brut["non_neutral_models"]
                if ligne.split(" : ")[0] not in noms_os]
    if len(relu["roots"]) != 1:
        erreurs.append("FBX roots: %s" % relu["roots"])
    return erreurs


# ------------------------------------------------------------------ two-bone test piece

TEST_BEND = {"Bone_Upper": ((0.0, 0.0, 1.0), 45.0)}        # Bone_Upper bent 45° toward +z
_C = math.sqrt(0.5) * 0.2                              # 0.1414 m: where the tail of Bone_Upper goes
EXPECTED_TEST = {
    "vide Two_Bone_Test": (0.0, 0.0, 0.0), "vide Grip": (0.0, 0.30, 0.05),
    "bone Bone_Lower parent": "-", "bone Bone_Lower head": (0.0, 0.0, 0.0), "bone Bone_Lower tail": (0.0, 0.2, 0.0),
    "bone Bone_Upper parent": "Bone_Lower", "bone Bone_Upper head": (0.0, 0.2, 0.0), "bone Bone_Upper tail": (0.0, 0.4, 0.0),
    "poids Body": (2, 0), "poids Knob": (1, 0), "poids Spike": (1, 0),
    "rest Body 0": (0.0, 0.0, 0.0), "bent Body 0": (0.0, 0.0, 0.0),            # the foot does not move
    "rest Body 145": (0.0, 0.4, 0.0), "bent Body 145": (0.0, 0.2 + _C, _C),    # the vertex follows Bone_Upper
}


def test_piece(id="Two_Bone_Test"):
    """Asymmetric two-bone piece, to read axes after import: an upright cylinder of
    0.10 x 0.40 x 0.10 m, two chained bones along y, a knob on the +x side on Bone_Upper, a
    spike toward +z on Bone_Lower, a Grip empty, and the "Bend_45" pose (Bone_Upper 45° toward +z)."""
    modelkit.empty_scene()
    r = modelkit.root(id)
    profile = [(0.0, 0.0)] + [(0.05, 0.05 * i) for i in range(9)] + [(0.0, 0.4)]
    corps = modelkit.lathe("Body", profile, vertices=16, mat="ivory", parent=r)
    plot = modelkit.box("Knob", (0.04, 0.04, 0.04), center=(0.07, 0.30, 0.0), mat="red", parent=r)
    pointe = modelkit.lathe("Spike", [(0.02, 0.0), (0.0, 0.06)], axis="z", center=(0.0, 0.10, 0.05),
                        vertices=8, mat="sky_blue", parent=r)
    modelkit.empty("Grip", (0.0, 0.30, 0.05), parent=r)
    arm = armature("Squelette", [("Bone_Lower", None, (0.0, 0.0, 0.0), (0.0, 0.2, 0.0)),
                                 ("Bone_Upper", "Bone_Lower", (0.0, 0.2, 0.0), (0.0, 0.4, 0.0))], parent=r)
    weight(corps, arm)                   # poids lisses autour de l'articulation
    weight(plot, arm, "Bone_Upper")
    weight(pointe, arm, "Bone_Lower")
    pose(arm, "Bend_45", TEST_BEND)
    animate(arm, "Sway", [(0, []), (0.5, [("Bone_Upper", (0.0, 0.0, 1.0), 30.0)]), (1.0, [])], loop=True)
    animate(arm, "Wave", [(0, []), (0.4, [("Bone_Lower", "pas", (0.0, 0.05, 0.0)), ("Bone_Upper", (1.0, 0.0, 0.0), 60.0),
                                         ("Bone_Upper", "roulis", 20.0)])])
    return r


def run_test(folder, renders=False, assumptions=None, batch=None):
    """Builds the test piece, delivers it into "folder", re-reads it and checks it.
    Stops Blender with exit code 1 at the first gap."""
    r = test_piece()
    m = deliver_rigged(r, r.name, folder, renders=renders, assumptions=assumptions, batch=batch)
    scene = _etat(modelkit.descendants(r), modelkit.to_game, modelkit.to_blender, TEST_BEND)
    erreurs = _ecarts({cle: scene.get(cle) for cle in EXPECTED_TEST}, EXPECTED_TEST, ("scene", "expected"))
    boites = {o["name"]: o["bbox"] for o in m["objects"]}
    if boites["Knob"]["min"][0] < 0.049 or boites["Spike"]["max"][2] < 0.109:
        erreurs.append("knob or spike on the wrong side: %s" % boites)
    if m["bbox"] != {"min": [-0.05, 0.0, -0.05], "max": [0.09, 0.4, 0.11], "size": [0.14, 0.4, 0.16]}:
        erreurs.append("bbox: %s" % m["bbox"])
    if m["poses"] != ["Bend_45"] or len(m["bones"]) != 2:
        erreurs.append("poses %s, os %s" % (m["poses"], m["bones"]))
    if [(c["name"], c["images"], c["duration_s"], c["boucle"], c["raccord_m"] < 1e-5) for c in m["clips"]] != [
            ("Sway", 30, 1.0, True, True), ("Wave", 12, 0.4, False, False)]:
        erreurs.append("clips : %s" % m["clips"])
    erreurs += verify(r, pathlib.Path(folder) / (r.name + ".fbx"), TEST_BEND)
    if erreurs:
        print("AUTOTEST OS ECHEC\n  " + "\n  ".join(erreurs))
        sys.exit(1)
    relus = sorted(a.name.split("|")[-1] for a in bpy.data.actions)
    if relus != ["Sway", "Wave"]:
        print("AUTOTEST OS FAILED\n  clips re-read from the FBX: %s" % relus)
        sys.exit(1)
    print("AUTOTEST OS OK: %d bones, %d vertices compared at rest and bent, %d clips re-read (%s), gap of 1 mm at most" % (
        len(m["bones"]), sum(1 for cle in scene if cle.startswith("rest ")), len(relus), ", ".join(relus)))
    return m


if __name__ == "__main__":
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        run_test(d, renders=True)
