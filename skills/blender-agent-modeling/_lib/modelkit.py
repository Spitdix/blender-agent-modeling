"""modelkit: shared library for 3D model scripts.

Blender 5.3, headless:
    Blender -b --factory-startup --python build.py -- --renders

AXES. Everything passed to modelkit (positions, sizes) is in game axes:
x to the right, y up, z forward, in metres.
In Blender, the same point is written (x, y, z)_blender = (x, z, y)_game: y and z are swapped.
In raw bpy or bmesh you are in Blender axes: convert with modelkit.to_blender(x, y, z).

Self-test: Blender -b --factory-startup --python modelkit.py
"""

import argparse
import json
import math
import os
import pathlib
import re
import shutil
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector

# ------------------------------------------------------------------ axes

def to_blender(x, y=None, z=None):
    """Point, vector or size in game axes -> Vector in Blender axes."""
    if y is None:
        x, y, z = x
    return Vector((x, z, y))


def to_game(v):
    """Blender Vector (working scene) -> tuple in game axes."""
    return (v[0], v[2], v[1])


# ------------------------------------------------------------------ scene

def empty_scene():
    """Empty scene, metric units, 1 unit = 1 m."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.unit_settings.system = "METRIC"
    s.unit_settings.scale_length = 1.0
    return s


def _monde(ob):
    """World matrix computed by hand (matrix_world is stale when headless)."""
    if ob.parent is None:
        return ob.matrix_basis.copy()
    return _monde(ob.parent) @ ob.matrix_parent_inverse @ ob.matrix_basis


def set_parent(ob, parent):
    """Parents without moving: ob.location stays a world position."""
    monde = _monde(ob)
    ob.parent = parent
    ob.matrix_parent_inverse = _monde(parent).inverted()
    ob.matrix_basis = monde
    return ob


def _lier(ob, parent):
    bpy.context.scene.collection.objects.link(ob)
    if parent is not None:
        set_parent(ob, parent)
    return ob


def root(name):
    """Empty object at the origin: the pivot of the piece. Everything else is parented to it."""
    ob = bpy.data.objects.new(name, None)
    ob.empty_display_size = 0.25
    return _lier(ob, None)


def empty(name, position, parent=None):
    """Attachment point (empty object) at a position in game axes."""
    ob = bpy.data.objects.new(name, None)
    ob.empty_display_type = "PLAIN_AXES"
    ob.empty_display_size = 0.1
    ob.location = to_blender(position)
    return _lier(ob, parent)


def descendants(ob):
    """ob and all its children, parents first."""
    sortie = [ob]
    for enfant in sorted(ob.children, key=lambda o: o.name):
        sortie += descendants(enfant)
    return sortie


# ------------------------------------------------------------------ couleurs

# Example palette: replace it with your project's (name -> #RRGGBB).
PALETTE = {
    "dark_brown": "#4A2C1D",
    "brown": "#7A4B2E",
    "tan": "#D2A86E",
    "ochre": "#C08A3E",
    "gold": "#E8B83A",
    "ivory": "#F1E8D2",
    "sky_blue": "#7FB8D9",
    "steel_grey": "#B8BEC6",
    "brass": "#B8923A",
    "wood": "#9C6B43",
    "cream": "#F6EBD5",
    "orange": "#E07B39",
    "red": "#D0453F",
    "mint": "#6FC2A0",
    "pink": "#EE9AB4",
}


def _lineaire(hex_code):
    def canal(c):
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return tuple(canal(int(hex_code[i:i + 2], 16)) for i in (1, 3, 5)) + (1.0,)


def mat_hex(hex_code, name=None):
    """Flat material for a colour given as '#RRGGBB'. No texture."""
    hex_code = hex_code.upper()
    name = name or "hex_" + hex_code[1:]
    m = bpy.data.materials.get(name)
    if m is not None:
        return m
    m = bpy.data.materials.new(name)
    couleur = _lineaire(hex_code)
    m.diffuse_color = couleur          # check render
    if m.node_tree is None:
        m.use_nodes = True
    bsdf = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        bsdf = m.node_tree.nodes.new("ShaderNodeBsdfPrincipled")
        sortie = m.node_tree.nodes.new("ShaderNodeOutputMaterial")
        m.node_tree.links.new(bsdf.outputs[0], sortie.inputs[0])
    bsdf.inputs["Base Color"].default_value = couleur
    bsdf.inputs["Roughness"].default_value = 0.6
    m["hex"] = hex_code
    return m


def mat(name):
    """Flat material from the palette, by name (see PALETTE)."""
    return mat_hex(PALETTE[name], name)


def _materiau(m):
    if m is None or isinstance(m, bpy.types.Material):
        return m
    return mat_hex(m) if m.startswith("#") else mat(m)


# ------------------------------------------------------------------ formes

def _objet(name, bm, position, materiau, parent):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    ob.location = to_blender(position)
    m = _materiau(materiau)
    if m is not None:
        me.materials.append(m)
    return _lier(ob, parent)


def _biseau_bm(bm, radius, segments, angle_min):
    aretes = [e for e in bm.edges
              if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > angle_min]
    if aretes and radius > 0:
        bmesh.ops.bevel(bm, geom=aretes, offset=radius, segments=segments, profile=0.5,
                        affect="EDGES", clamp_overlap=True)


def box(name, size, center=None, base=None, radius=None, segments=2, mat=None, parent=None):
    """Rounded box. size = (width x, height y, depth z).

    center: centre of the volume; or base: centre of the bottom face (piece standing on it).
    With neither: standing on the ground, at the origin.
    radius: edge rounding; None = 5 % of the smallest dimension; 0 = sharp edges.
    The object's origin is at the centre of the volume.
    """
    lx, hy, pz = size
    if center is None:
        bx, by, bz = base or (0.0, 0.0, 0.0)
        center = (bx, by + hy / 2, bz)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=to_blender(lx, hy, pz), verts=bm.verts[:])
    r = 0.05 * min(size) if radius is None else radius
    _biseau_bm(bm, r, segments, math.radians(30))
    return _objet(name, bm, center, mat, parent)


_AXES = {  # game axis -> rotation that lays Blender's Z axis onto it
    "y": Matrix.Identity(3),
    "x": Matrix.Rotation(math.radians(90), 3, "Y"),
    "z": Matrix.Rotation(math.radians(-90), 3, "X"),
}


def cylinder(name, radius, height, axis="y", center=None, base=None, top_radius=None,
             rounding=None, vertices=24, segments=2, mat=None, parent=None):
    """Rounded cylinder (truncated cone if top_radius), along game axis x, y or z.

    height: length along the axis. center: middle of the axis; or base: centre of the
    lower end (negative side of the axis). Rounding: None = 5 % of the smallest dimension; 0 = sharp.
    The object's origin is at the middle of the axis: the pivot of a rotating part.
    """
    haut = radius if top_radius is None else top_radius
    if center is None:
        b = list(base or (0.0, 0.0, 0.0))
        b["xyz".index(axis)] += height / 2
        center = tuple(b)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=vertices,
                          radius1=radius, radius2=haut, depth=height)
    r = 0.05 * min(2 * min(radius, haut), height) if rounding is None else rounding
    _biseau_bm(bm, r, segments, math.radians(40))
    bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=_AXES[axis], verts=bm.verts[:])
    return _objet(name, bm, center, mat, parent)


def lathe(name, profile, axis="y", center=(0.0, 0.0, 0.0), vertices=24, mat=None, parent=None):
    """Solid of revolution around a game axis.

    profile: list of (radius, height along the axis), in outline order.
    A radius of 0 closes to a point. For a hollow piece (funnel, tank), the profile goes up
    the outside and back down the inside. Open ends are capped flat.
    The object's origin is at "center", height 0 of the profile.
    """
    bm = bmesh.new()
    anneaux = []
    for r, h in profile:
        if r <= 1e-6:
            anneaux.append([bm.verts.new((0.0, 0.0, h))])
        else:
            anneaux.append([bm.verts.new((r * math.cos(2 * math.pi * i / vertices),
                                          r * math.sin(2 * math.pi * i / vertices), h))
                            for i in range(vertices)])
    for a, b in zip(anneaux, anneaux[1:]):
        for i in range(vertices):
            j = (i + 1) % vertices
            if len(a) == 1 and len(b) == 1:
                continue
            if len(a) == 1:
                bm.faces.new((a[0], b[i], b[j]))
            elif len(b) == 1:
                bm.faces.new((a[i], a[j], b[0]))
            else:
                bm.faces.new((a[i], a[j], b[j], b[i]))
    for bout in (anneaux[0], anneaux[-1]):
        if len(bout) > 1:
            bm.faces.new(bout)
    bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=_AXES[axis], verts=bm.verts[:])
    return _objet(name, bm, center, mat, parent)


def extrude(name, outline, height, axis="y", base=(0.0, 0.0, 0.0), radius=None, segments=2,
             mat=None, parent=None):
    """Flat outline thickened along a game axis (tab, plate, blade, cam).

    outline: list of 2D points in the plane perpendicular to the axis, relative to "base":
    (x, z) for axis "y", (x, y) for axis "z", (y, z) for axis "x". Any winding.
    Simple outline (no self-crossing); concave is allowed.
    height: thickness toward the positive side of the axis, from "base".
    radius: edge rounding; None = 5 % of the smallest dimension; 0 = sharp.
    The object's origin is at "base".
    """
    outline = list(outline[:-1] if tuple(outline[0]) == tuple(outline[-1]) else outline)
    assert len(outline) >= 3, "extrude: at least 3 points are needed"
    k = "xyz".index(axis)
    autres = [i for i in range(3) if i != k]

    def point(p, h):
        v = [0.0, 0.0, 0.0]
        v[autres[0]], v[autres[1]], v[k] = p[0], p[1], h
        return to_blender(v)

    bm = bmesh.new()
    bas = [bm.verts.new(point(p, 0.0)) for p in outline]
    haut = [bm.verts.new(point(p, height)) for p in outline]
    n = len(outline)
    bm.faces.new(bas)
    bm.faces.new(haut)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((bas[i], bas[j], haut[j], haut[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    if radius is None:
        etendue = [max(p[i] for p in outline) - min(p[i] for p in outline) for i in (0, 1)]
        radius = 0.05 * min(etendue + [height])
    _biseau_bm(bm, radius, segments, math.radians(30))
    return _objet(name, bm, base, mat, parent)


def mesh(name, vertices, faces, mat=None, parent=None, face_materials=None):
    """Free mesh. vertices in game axes (world), faces = lists of indices.
    face_materials: one material name per face (several colours in one mesh);
    otherwise mat for the whole object. Face winding does not matter.
    The object's origin stays at the world origin: see set_origin()."""
    bm = bmesh.new()
    vs = [bm.verts.new(to_blender(s)) for s in vertices]
    noms = list(dict.fromkeys(face_materials)) if face_materials else []
    assert not noms or len(face_materials) == len(faces), "mesh: one material per face"
    for n, f in enumerate(faces):
        face = bm.faces.new([vs[i] for i in f])
        if noms:
            face.material_index = noms.index(face_materials[n])
    ob = _objet(name, bm, (0.0, 0.0, 0.0), None if noms else mat, parent)
    for m in noms:
        ob.data.materials.append(_materiau(m))
    return ob


def ring(name, sections, mat=None, parent=None):
    """Mesh looped onto itself, without caps: rim, torus, ring, hopper with round corners.
    sections: closed outlines with the same number of points (x, y, z), in game axes, in
    order around the loop; the last section is linked to the first."""
    n, m = len(sections[0]), len(sections)
    assert m >= 3 and all(len(c) == n for c in sections), "ring: at least 3 sections, of the same length"
    faces = [(k * n + i, k * n + (i + 1) % n, (k + 1) % m * n + (i + 1) % n, (k + 1) % m * n + i)
             for k in range(m) for i in range(n)]
    return mesh(name, [q for c in sections for q in c], faces, mat=mat, parent=parent)


def planar_uv(ob, axes=("x", "z"), minimum=None, maximum=None, name="UVMap"):
    """UVs by planar projection in game axes, independent of the pivot.

    axes: the two game axes that give u and v (("x", "z") = seen from above, v along z).
    minimum, maximum: corners of the frame projected onto 0..1; by default the object's box
    (full-frame UVs, for a plate or a label). For a scrolling belt, give
    the frame of one tile: minimum=(-0.35, -0.5), maximum=(0.35, 0.5).
    """
    i, j = "xyz".index(axes[0]), "xyz".index(axes[1])
    monde = _monde(ob)
    me = ob.data
    pts = [to_game(monde @ v.co) for v in me.vertices]
    if minimum is None:
        minimum = (min(p[i] for p in pts), min(p[j] for p in pts))
    if maximum is None:
        maximum = (max(p[i] for p in pts), max(p[j] for p in pts))
    du, dv = (maximum[0] - minimum[0]) or 1.0, (maximum[1] - minimum[1]) or 1.0
    uv = me.uv_layers.get(name) or me.uv_layers.new(name=name)
    for loop in me.loops:
        p = pts[loop.vertex_index]
        uv.data[loop.index].uv = ((p[i] - minimum[0]) / du, (p[j] - minimum[1]) / dv)
    return ob


def bevel(ob, radius=None, segments=2, angle_min=30):
    """Rounds the sharp edges of an object (angle between faces > angle_min degrees).
    radius None = 5 % of the object's smallest dimension."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    if radius is None:
        cotes = [max(v.co[i] for v in bm.verts) - min(v.co[i] for v in bm.verts) for i in range(3)]
        radius = 0.05 * min(c for c in cotes if c > 1e-6)
    _biseau_bm(bm, radius, segments, math.radians(angle_min))
    bm.to_mesh(ob.data)
    bm.free()
    return ob


def boolean(ob, tool, operation="DIFFERENCE", keep_tool=False):
    """Boolean operation applied at once (DIFFERENCE, UNION, INTERSECT)."""
    m = ob.modifiers.new("booleen", "BOOLEAN")
    m.object = tool
    m.operation = operation
    m.solver = "EXACT"
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    neuf = bpy.data.meshes.new_from_object(ob.evaluated_get(dg), depsgraph=dg)
    ob.modifiers.remove(m)
    ancien, name = ob.data, ob.data.name
    ob.data = neuf
    bpy.data.meshes.remove(ancien)
    neuf.name = name
    if not keep_tool:
        bpy.data.objects.remove(tool)
    return ob


def join(objects, name=None):
    """Merges several mesh objects into one (the first), materials kept."""
    cible = objects[0]
    inverse = _monde(cible).inverted()
    materiaux = []
    bm = bmesh.new()
    for o in objects:
        index = []
        for m in o.data.materials:
            if m not in materiaux:
                materiaux.append(m)
            index.append(materiaux.index(m))
        tmp = bmesh.new()
        tmp.from_mesh(o.data)
        tmp.transform(inverse @ _monde(o))
        for f in tmp.faces:
            f.material_index = index[f.material_index] if index else 0
        me = bpy.data.meshes.new("tmp")
        tmp.to_mesh(me)
        tmp.free()
        bm.from_mesh(me)
        bpy.data.meshes.remove(me)
    cible.data.materials.clear()       # before to_mesh: clear() resets face indices to 0
    for m in materiaux:
        cible.data.materials.append(m)
    bm.to_mesh(cible.data)
    bm.free()
    for o in objects[1:]:
        bpy.data.objects.remove(o)
    if name:
        cible.name = cible.data.name = name
    return cible


def set_origin(ob, position):
    """Moves the object's origin (its pivot) to a game position, without moving its shape.
    Do it before parenting children to it."""
    local = _monde(ob).inverted() @ to_blender(position)
    ob.data.transform(Matrix.Translation(-local))
    ob.matrix_basis = ob.matrix_basis @ Matrix.Translation(local)
    return ob


# ------------------------------------------------------------------ mesures

def _arrondi(v):
    return [round(float(c), 4) for c in v]


def _hex(m):
    if "hex" in m:
        return m["hex"]
    c = m.diffuse_color

    def srgb(x):
        x = x * 12.92 if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055
        return round(max(0.0, min(1.0, x)) * 255)
    return "#%02X%02X%02X" % (srgb(c[0]), srgb(c[1]), srgb(c[2]))


def _decoupe(sujet, masque):
    """Sutherland-Hodgman: 2D "subject" polygon clipped by the 2D "mask" triangle."""
    sens = 1.0 if ((masque[1][0] - masque[0][0]) * (masque[2][1] - masque[0][1])
                   - (masque[1][1] - masque[0][1]) * (masque[2][0] - masque[0][0])) > 0 else -1.0
    for i in range(3):
        a, b = masque[i], masque[(i + 1) % 3]
        cote = lambda p: sens * ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]))
        entree, sujet = sujet, []
        for j, p in enumerate(entree):
            q = entree[j - 1]
            cp, cq = cote(p), cote(q)
            if (cp >= 0) != (cq >= 0):
                t = cq / (cq - cp)
                sujet.append((q[0] + t * (p[0] - q[0]), q[1] + t * (p[1] - q[1])))
            if cp >= 0:
                sujet.append(p)
        if not sujet:
            return []
    return sujet


def _dedans(arbre, point):
    """Is the point inside this shell? Crossing parity, over three rays (majority)."""
    voix = 0
    for direction in ((0.5377, 0.7071, 0.4592), (-0.6311, 0.2673, 0.7282), (0.3015, -0.9045, 0.3015)):
        direction, set_origin, n = Vector(direction).normalized(), point, 0
        while n < 1000:
            touche = arbre.ray_cast(set_origin, direction)[0]
            if touche is None:
                break
            n, set_origin = n + 1, touche + direction * 1e-5
        voix += n % 2
    return voix >= 2


COPLANAR = 2.5e-3     # two faces less than 2.5 mm apart are "in the same plane" (Unity flickers from 2 mm)
COPLANAR_COS = 0.9999   # and their normals less than 0.8° apart (0.999: 2.6°, to look for nearly coplanar faces)


def _coplanaires(plans, sol):
    """Faces in the same plane within 2.5 mm, facing the same way, of two different materials,
    that overlap: they flicker in Unity (a 1 mm gap
    is not enough, 2 mm neither). Every orientation, every object of the piece.
    - area: visible overlap, in m2; 0 expected, an issue beyond 1 cm2 (0.0001).
    - area_on_ground: overlap of horizontal faces lying on the ground (hidden by it), counted apart.
    - area_hidden: overlap buried inside a shell (a point taken 0.5 mm in front of both faces
      is inside a closed shell, any of them, tested shell by shell), counted apart.
    - area_total: the sum of the three, everything coplanar (to compare with Unity's figure).
    plans: triangles in game axes, (object, material, outward normal, distance, 3 points, shell).
    Limit: "same plane" = normals within 0.8° and every vertex within 2.5 mm of the other's
    plane; two large faces tilted 1° from each other (sloped sides of a frame)
    are not counted. One test point per pair of triangles, at the centre of the overlap."""
    empty = {"area": 0.0, "pairs": 0, "examples": [], "area_on_ground": 0.0, "area_hidden": 0.0, "area_total": 0.0}
    if len({p[1] for p in plans}) < 2:
        return empty
    mini = [min(q[c] for p in plans for q in p[4]) for c in range(3)]
    step = max(0.05, max(max(q[c] for p in plans for q in p[4]) - mini[c] for c in range(3)) / 32)
    grille = {}
    for i, p in enumerate(plans):
        bornes = [range(math.floor((min(q[c] for q in p[4]) - COPLANAR - mini[c]) / step),
                        math.floor((max(q[c] for q in p[4]) + COPLANAR - mini[c]) / step) + 1) for c in range(3)]
        for a in bornes[0]:
            for b in bornes[1]:
                for c in bornes[2]:
                    grille.setdefault((a, b, c), []).append(i)
    arbres = {}

    def cache(point):
        if not arbres:                       # once, at the first overlap found
            from mathutils.bvhtree import BVHTree
            par_coque = {}
            for p in plans:
                par_coque.setdefault(p[5], []).append(p[4])
            for coque, tris in par_coque.items():
                pts = [q for t in tris for q in t]
                arbres[coque] = (BVHTree.FromPolygons(pts, [(3 * k, 3 * k + 1, 3 * k + 2) for k in range(len(tris))]),
                                 [min(q[c] for q in pts) for c in range(3)], [max(q[c] for q in pts) for c in range(3)])
        return any(all(lo[c] < point[c] < hi[c] for c in range(3)) and _dedans(arbre, point)
                   for arbre, lo, hi in arbres.values())

    aires, faits, paires, exemples = {"area": 0.0, "area_on_ground": 0.0, "area_hidden": 0.0}, set(), 0, []
    au_sol = [abs(p[2].y) > 0.99 and all(abs(q.y - sol) < 2e-4 for q in p[4]) for p in plans]
    for cellule in grille.values():
        if len({plans[i][1] for i in cellule}) < 2:
            continue
        for i in cellule:
            ob1, m1, n1, d1, p1, _ = plans[i]
            for j in cellule:
                ob2, m2, n2, d2, p2, _ = plans[j]
                if j <= i or m1 == m2 or n1.dot(n2) < COPLANAR_COS or (i, j) in faits:
                    continue
                if (any(abs(n1.dot(q) - d1) > COPLANAR for q in p2)
                        or any(abs(n2.dot(q) - d2) > COPLANAR for q in p1)):
                    continue
                faits.add((i, j))
                u = n1.orthogonal().normalized()
                v = n1.cross(u)
                poly = _decoupe([(q.dot(u), q.dot(v)) for q in p2], [(q.dot(u), q.dot(v)) for q in p1])
                aire = abs(sum(poly[a - 1][0] * poly[a][1] - poly[a][0] * poly[a - 1][1]
                               for a in range(len(poly)))) / 2
                if aire <= 1e-7:
                    continue
                center = (u * (sum(q[0] for q in poly) / len(poly)) + v * (sum(q[1] for q in poly) / len(poly))
                          + n1 * (max(d1, n1.dot(sum(p2, Vector()) / 3)) + 5e-4))
                ou = "area_on_ground" if au_sol[i] and au_sol[j] else "area_hidden" if cache(center) else "area"
                aires[ou] += aire
                if ou == "area":
                    paires += 1
                    if len(exemples) < 5:
                        exemples.append({"objects": sorted({ob1, ob2}), "materials": sorted([m1, m2]),
                                         "area": round(aire, 6), "normal": _arrondi(n1), "point": _arrondi(center)})
    return {"area": round(aires["area"], 5), "pairs": paires, "examples": exemples,
            "area_on_ground": round(aires["area_on_ground"], 5), "area_hidden": round(aires["area_hidden"], 5),
            "area_total": round(sum(aires.values()), 5)}


def survey(objects, conversion, root_ob=None):
    """Measures a list of objects. conversion: Blender world point -> game axes.
    Used by modelkit.measures (working scene) and by measure.py (re-imported FBX)."""
    bpy.context.view_layer.update()
    tous_min, tous_max = [math.inf] * 3, [-math.inf] * 3
    sortie = {"objects": [], "empties": [], "bones": []}
    materiaux = {}
    plans = []            # triangles in game axes: (object, material, outward normal, distance, 3 points, shell)
    zero = Vector(conversion((0.0, 0.0, 0.0)))        # the conversion can be a mirror (re-read FBX): it flips the normals
    sens = 1.0 if Matrix([Vector(conversion(e)) - zero for e in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]).determinant() > 0 else -1.0
    total = 0
    for o in objects:
        monde = o.matrix_world
        pos = conversion(monde.translation)
        if o.type == "EMPTY":
            if o is not root_ob:
                sortie["empties"].append({"name": o.name, "position": _arrondi(pos)})
            continue
        if o.type == "ARMATURE":
            for os_ in o.data.bones:
                sortie["bones"].append({
                    "name": os_.name, "parent": os_.parent.name if os_.parent else None,
                    "head": _arrondi(conversion(monde @ os_.head_local)),
                    "tail": _arrondi(conversion(monde @ os_.tail_local))})
            continue
        if o.type != "MESH":
            continue
        me = o.data
        pts = [conversion(monde @ v.co) for v in me.vertices]
        mini = [min(p[i] for p in pts) for i in range(3)]
        max_influences = [max(p[i] for p in pts) for i in range(3)]
        tous_min = [min(a, b) for a, b in zip(tous_min, mini)]
        tous_max = [max(a, b) for a, b in zip(tous_max, max_influences)]
        triangles = sum(len(p.vertices) - 2 for p in me.polygons)
        total += triangles
        bm = bmesh.new()
        bm.from_mesh(me)
        bm.transform(monde)
        ouvertes = sum(1 for e in bm.edges if len(e.link_faces) != 2)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])     # no effect on a delivered piece, already triangulated
        volume = bm.calc_volume(signed=True)
        nulles = sum(1 for f in bm.faces if f.calc_area() < 1e-10)
        noms = [m.name if m else "" for m in me.materials] or [""]
        coque, reste = {}, set(bm.faces)              # shells = connected pieces, through edges
        while reste:
            pile, numero = [reste.pop()], (o.name, len(coque))
            while pile:
                f = pile.pop()
                coque[f] = numero
                for e in f.edges:
                    for g in e.link_faces:
                        if g in reste:
                            reste.discard(g)
                            pile.append(g)
        for f in bm.faces:
            if f.calc_area() >= 1e-10:
                pj = [Vector(conversion(v.co)) for v in f.verts]
                n = sens * (pj[1] - pj[0]).cross(pj[2] - pj[0]).normalized()
                plans.append((o.name, noms[min(f.material_index, len(noms) - 1)], n, n.dot(pj[0]), pj, coque[f]))
        bm.free()
        normales = me.corner_normals
        douteux = sum(1 for p in me.polygons for i in p.loop_indices
                      if p.normal.dot(normales[i].vector) < 0.2)
        _, rot, ech = monde.decompose()
        for m in me.materials:
            if m is not None:
                materiaux[m.name] = _hex(m)
        sortie["objects"].append({
            "name": o.name,
            "parent": o.parent.name if o.parent else None,
            "triangles": triangles,
            "bbox": {"min": _arrondi(mini), "max": _arrondi(max_influences)},
            "origin": _arrondi(pos),
            "materials": [m.name for m in me.materials if m is not None],
            "scale_applied": rot.angle < 1e-5 and all(abs(c - 1) < 1e-5 for c in ech),
            "open_edges": ouvertes,            # 0 = closed mesh
            "volume": round(volume, 5),             # negative = normals pointing inward
            "suspect_normal_corners": douteux,      # 0 attendu
            "zero_area_triangles": nulles,         # 0 expected (vertices aligned on a face)
            "non_triangle_polygons": sum(1 for p in me.polygons if len(p.vertices) != 3),  # 0: delivered triangulated
        })
    if total:
        sortie["bbox"] = {"min": _arrondi(tous_min), "max": _arrondi(tous_max),
                           "size": _arrondi([b - a for a, b in zip(tous_min, tous_max)])}
    sortie["triangles"] = total
    sortie["coplanar"] = _coplanaires(plans, tous_min[1] if total else 0.0)
    sortie["materials"] = [{"name": n, "hex": h} for n, h in sorted(materiaux.items())]
    # Colours of the piece (suggested rule: 4 at most, all from PALETTE). An indicator light
    # (object named Indicator*) does not count.
    teintes = sorted({materiaux[m] for o in sortie["objects"] if not o["name"].lower().startswith("indicator")
                      for m in o["materials"] if m in materiaux})
    sortie["colors"] = {"excluding_indicators": teintes, "count": len(teintes),                # 4 at most
                          "off_palette": [h for h in teintes if h not in PALETTE.values()]}  # vide attendu
    return sortie


def measures(root_ob, id=None, batch=None, assumptions=None):
    """Measures JSON of the piece, in game axes and metres."""
    r = survey(descendants(root_ob), to_game, root_ob)
    return {
        "id": id or root_ob.name,
        "batch": batch,
        "blender": bpy.app.version_string.split()[0],
        "axes": "jeu : x droite, y haut, z sortie ; metres",
        "bbox": r.get("bbox"),
        "pivot": _arrondi(to_game(root_ob.matrix_world.translation)),
        "triangles": r["triangles"],
        "objects": r["objects"],
        "empties": r["empties"],
        "materials": r["materials"],
        "colors": r["colors"],
        "coplanar": r["coplanar"],
        "bones": r["bones"],
        "assumptions": list(assumptions or []),
    }


# ------------------------------------------------------------------ livraison

def _appliquer(mailles):
    """Applies and removes the modifiers of these objects."""
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    for o in mailles:
        neuf = bpy.data.meshes.new_from_object(o.evaluated_get(dg),
                                               preserve_all_data_layers=True, depsgraph=dg)
        o.modifiers.clear()
        ancien, name = o.data, o.data.name
        o.data = neuf
        bpy.data.meshes.remove(ancien)
        neuf.name = name
    bpy.context.view_layer.update()


def _trianguler(bm):
    """The delivered mesh is triangulated here, once: Unity receives these triangles and
    retriangulates nothing (its own triangulation left zero-area slivers
    on faces with aligned vertices, and a different volume on non-planar quads).
    Before that, aligned vertices in the middle of a straight edge (2 edges, same direction) are dissolved."""
    alignes = []
    for v in bm.verts:
        if len(v.link_edges) == 2 and all(len(f.verts) > 3 for f in v.link_faces):
            d1, d2 = (e.other_vert(v).co - v.co for e in v.link_edges)
            if d1.length > 1e-9 and d2.length > 1e-9 and d1.normalized().dot(d2.normalized()) < -0.999999:
                alignes.append(v)
    if alignes:
        bmesh.ops.dissolve_verts(bm, verts=alignes)
    bm.normal_update()
    avant = {f: f.normal.copy() for f in bm.faces if len(f.verts) > 3}
    carte = bmesh.ops.triangulate(bm, faces=list(avant))["face_map"]
    bm.normal_update()
    # a face with a hole (outline linked to the hole by two coincident edges) can yield flipped
    # triangles that overlap: seen on a re-read FBX (0.48 m2 inside out)
    retournes = sum(1 for t, f in carte.items() if t.calc_area() > 1e-10 and t.normal.dot(avant[f]) < 0)
    assert not retournes, "%d triangle(s) flipped by triangulation: split the face with a hole" % retournes


def _normaliser(objects, sharp_angle):
    """Modifiers applied, mesh triangulated, shading, scale 1 and rotation 0 everywhere."""
    mailles = [o for o in objects if o.type == "MESH"]
    for o in mailles:
        if o.data.users > 1:
            o.data = o.data.copy()
    _appliquer([o for o in mailles if o.modifiers])   # the piece's modifiers first
    for o in mailles:
        limite = math.radians(o.get("sharp_angle", sharp_angle))
        bm = bmesh.new()
        bm.from_mesh(o.data)
        _trianguler(bm)
        for f in bm.faces:
            f.smooth = True
        for e in bm.edges:
            e.smooth = not (len(e.link_faces) == 2 and e.calc_face_angle(0.0) > limite)
        bm.to_mesh(o.data)
        bm.free()
        m = o.modifiers.new("normals", "WEIGHTED_NORMAL")   # faces plates nettes, arrondis doux
        m.keep_sharp = True
    _appliquer(mailles)
    monde = {o: o.matrix_world.copy() for o in objects}
    for o in objects:                       # parents d'abord (ordre de descendants())
        pos, rot, ech = monde[o].decompose()
        if o.type == "MESH":
            m = Matrix.LocRotScale(None, rot, ech)
            o.data.transform(m)
            if m.determinant() < 0:
                o.data.flip_normals()
        o.matrix_parent_inverse = Matrix.Identity(4)
        parent = monde[o.parent].translation if o.parent else Vector()
        o.matrix_basis = Matrix.Translation(pos - parent)
    bpy.context.view_layer.update()


def _demi_tour(objects):
    """Turns the whole piece half a turn around the vertical (exact, reversible)."""
    r = Matrix.Diagonal((-1.0, -1.0, 1.0, 1.0))
    for o in objects:
        o.location.x, o.location.y = -o.location.x, -o.location.y
        if o.type == "MESH":
            o.data.transform(r)
    bpy.context.view_layer.update()


def export_fbx(objects, path):
    """The ONLY place that sets the export to Unity.

    Goal: in Unity, with default import settings, scale 1, rotation 0, +Y up, +Z forward,
    pivot on the ground.
    - Usual Blender -> Unity setting (forward -Z, up Y, apply transform,
      "FBX units" scale): a Blender point (x, y, z) arrives in Unity at (-x, z, -y).
    - The working scene is in (x, z, y)_game: it is turned half a turn during
      export, and the point arrives at (x, z, y) = game axes.
    Checked: FBX re-read by measure.py (self-test), then import of the axes test piece
    (examples/axes-test-piece) in Unity 6, default importer settings: scale 1,
    rotation 0, exact positions, pivots and normals. Do not change without redoing this test.
    """
    for o in bpy.context.view_layer.objects:
        o.select_set(o in objects)
    _demi_tour(objects)
    retablir = _chemins_courts()
    try:
        bpy.ops.export_scene.fbx(
            filepath=str(path), use_selection=True,
            object_types={"EMPTY", "MESH", "ARMATURE"},
            axis_forward="-Z", axis_up="Y", bake_space_transform=True,
            apply_unit_scale=True, apply_scale_options="FBX_SCALE_UNITS", global_scale=1.0,
            use_mesh_modifiers=True, mesh_smooth_type="OFF", use_tspace=False,
            add_leaf_bones=False, bake_anim=False, use_custom_props=False,
            path_mode="COPY", embed_textures=True)
    finally:
        retablir()
        _demi_tour(objects)
    place_images(objects, path)
    erreurs = fbx_textures(objects, path)
    assert not erreurs, "export FBX : " + " ; ".join(erreurs)


def _chemins_courts():
    """Textures: Blender's FBX exporter always writes the image's absolute path (FileName,
    Filename, Path), even when it embeds it. Unity does not find that path outside the project and
    imports the material without its texture, silently. During export,
    only the file name is written, and the image is embedded in the FBX (embed_textures, which
    needs path_mode COPY). Checked: the FBX copied alone into an empty folder re-reads with its
    texture. The header (Original|ApplicationNativeFile) also keeps only the .blend's name.
    Returns the function that restores the exporter."""
    from io_scene_fbx import export_fbx_bin
    set_origin, compose = export_fbx_bin._gen_vid_path, export_fbx_bin.elem_props_compound

    def court(img, scene_data):
        name = os.path.basename(set_origin(img, scene_data)[1])
        return name, name

    def compose_court(elem, name, custom=False):
        poser = compose(elem, name, custom)
        return lambda t, n, v, *a, **k: poser(t, n, os.path.basename(v) if n == b"ApplicationNativeFile" else v, *a, **k)
    export_fbx_bin._gen_vid_path, export_fbx_bin.elem_props_compound = court, compose_court

    def retablir():
        export_fbx_bin._gen_vid_path, export_fbx_bin.elem_props_compound = set_origin, compose
    return retablir


def material_images(objects):
    """Names of the images used by the meshes' materials (Image Texture nodes)."""
    return sorted({n.image.name for o in objects if o.type == "MESH" for m in o.data.materials
                   if m is not None and m.node_tree is not None for n in m.node_tree.nodes
                   if n.type == "TEX_IMAGE" and n.image is not None})


def fbx_absolute_paths(fbx_root):
    """Absolute paths (with at least one folder) of an FBX read by parse_fbx, outside embedded
    image content, sorted into two lists: "images" (Texture and Video nodes, what Unity follows to
    find a texture) and "others" (the header, which keeps the source .blend's path).
    The "/foobar.fbx" the exporter writes by default, without a folder, passes."""
    def chaines(e):
        for v in e.props:
            if isinstance(v, (bytes, str)):
                yield v.decode("utf-8", "replace") if isinstance(v, bytes) else v
        for c in e.elems:
            if c.id != b"Content":
                yield from chaines(c)

    def absolus(e):
        return [t for t in chaines(e) if re.match(r"^(/[^/]+/|[A-Za-z]:[\\/]|\\\\)", t)]
    images = [t for o in fbx_root.elems if o.id == b"Objects"
              for e in o.elems if e.id in (b"Texture", b"Video") for t in absolus(e)]
    return {"images": images, "others": [t for t in absolus(fbx_root) if t not in images]}


def fbx_empty_images(fbx_root):
    """Video nodes of an FBX read by parse_fbx without an embedded image (content missing or empty)."""
    vides = []
    for objs in (e for e in fbx_root.elems if e.id == b"Objects"):
        for e in objs.elems:
            if e.id == b"Video":
                contenu = [c for c in e.elems if c.id == b"Content"]
                if not (contenu and contenu[0].props and len(contenu[0].props[0])):
                    vides.append(e.props[1].split(b"\x00")[0].decode("utf-8", "replace"))
    return vides


def fbx_sibling_images(fbx_root, path):
    """Each embedded image of an FBX read by parse_fbx must have its PNG next to the FBX, under the name
    written in the FBX (RelativeFilename) and with the same bytes: Unity 6000.6 only links
    this sibling file to the material (see place_images). Returns the list of issues."""
    folder, ecarts = pathlib.Path(path).parent, []
    for objs in (e for e in fbx_root.elems if e.id == b"Objects"):
        for e in (e for e in objs.elems if e.id == b"Video"):
            champ = {c.id: c.props[0] for c in e.elems if c.props}
            contenu, name = champ.get(b"Content"), champ.get(b"RelativeFilename") or champ.get(b"Filename")
            if not contenu or not name:
                continue                    # image not embedded: fbx_empty_images reports it
            name = os.path.basename(name.decode("utf-8", "replace").replace("\\", "/"))
            voisin = folder / name
            if not voisin.is_file():
                ecarts.append("PNG missing next to the FBX (Unity does not link the texture): " + name)
            elif voisin.read_bytes() != bytes(contenu):
                ecarts.append("sibling PNG differs from the embedded image: " + name)
    return ecarts


def _fichier_image(img):
    """File name of the image, the one the FBX keeps (see _chemins_courts)."""
    return os.path.basename(bpy.path.abspath(img.filepath_raw or img.filepath))


def place_images(objects, path):
    """Copies each material image next to the FBX, under the name the FBX keeps.
    Unity 6000.6 does not link the embedded image to the material: it only finds it if the PNG is
    in the FBX's folder (otherwise the texture is missing). Embedding
    stays, for other tools."""
    folder = pathlib.Path(path).parent
    for o in objects:
        if o.type != "MESH":
            continue
        for m in o.data.materials:
            if m is None or m.node_tree is None:
                continue
            for n in m.node_tree.nodes:
                if n.type != "TEX_IMAGE" or n.image is None:
                    continue
                img, cible = n.image, folder / _fichier_image(n.image)
                source = pathlib.Path(bpy.path.abspath(img.filepath_raw or img.filepath))
                if img.packed_file is not None:
                    cible.write_bytes(img.packed_file.data)
                elif source.is_file():
                    if source.resolve() != cible.resolve():
                        shutil.copyfile(source, cible)
                else:
                    raise AssertionError("image with neither file nor content: " + img.name)


def fbx_textures(objects, path):
    """Check of a freshly exported FBX: no absolute path (images or header), and every
    material image embedded and placed next to the FBX. Returns the list of issues."""
    from io_scene_fbx import parse_fbx
    root, _ = parse_fbx.parse(str(path))
    absolus = fbx_absolute_paths(root)
    erreurs = ["chemin absolu : " + t for t in absolus["images"] + absolus["others"]]
    vides = fbx_empty_images(root)
    erreurs += ["image not embedded: " + n for n in vides]
    pleines = sum(1 for o in root.elems if o.id == b"Objects" for e in o.elems if e.id == b"Video") - len(vides)
    images = material_images(objects)
    if pleines < len(images):
        erreurs.append("%d image(s) embedded for %d in the materials (%s)" % (pleines, len(images), ", ".join(images)))
    return erreurs + fbx_sibling_images(root, path)


BACKGROUND = "#A8A29A"       # warm grey, dark enough to set off light colours
VIEWS = {               # direction from the object to the camera, game axes
    "front": (0.0, 0.0, 1.0),          # looking at the front face; game +x is on the left
    "side": (1.0, 0.0, 0.0),        # right side; the front is on the right of the image
    "top": (0.0, 1.0, 0.0),        # front at the top of the image, +x on the right
    "three-quarter": (math.sin(math.radians(45)) * math.cos(math.radians(30)),
                     math.sin(math.radians(30)),
                     math.cos(math.radians(45)) * math.cos(math.radians(30))),
}


def renders(folder, objects=None, size=1024, views=None):
    """4 orthographic views at the same scale in <folder>/renders/:
    front.png, side.png, top.png, three-quarter.png; or the given views ({name: direction from
    the object to the camera, game axes})."""
    s = bpy.context.scene
    objects = [o for o in (objects or s.objects) if o.type == "MESH"]
    bpy.context.view_layer.update()
    pts = [o.matrix_world @ v.co for o in objects for v in o.data.vertices]
    mini = Vector([min(p[i] for p in pts) for i in range(3)])
    max_influences = Vector([max(p[i] for p in pts) for i in range(3)])
    center, radius = (mini + max_influences) / 2, (max_influences - mini).length / 2

    s.render.resolution_x = s.render.resolution_y = size
    s.render.resolution_percentage = 100
    s.render.film_transparent = False
    s.render.dither_intensity = 0.0
    s.render.image_settings.file_format = "PNG"
    s.render.image_settings.color_mode = "RGB"
    # Privacy: no metadata in the PNGs (otherwise Blender writes the .blend path and the date).
    for k in [k for k in dir(s.render) if k.startswith("use_stamp")]:
        try:
            setattr(s.render, k, False)
        except (AttributeError, TypeError):
            pass
    s.view_settings.view_transform = "Standard"
    # EEVEE engine: white light everywhere, warm grey background seen by the camera only.
    s.render.engine = "BLENDER_EEVEE"
    s.eevee.taa_render_samples = 16
    s.eevee.use_raytracing = True          # occlusion: hollows read clearly
    monde = bpy.data.worlds.new("fond")
    monde.use_nodes = True
    n, liens = monde.node_tree.nodes, monde.node_tree.links
    n.clear()
    lumiere, fond = n.new("ShaderNodeBackground"), n.new("ShaderNodeBackground")
    lumiere.inputs[0].default_value, lumiere.inputs[1].default_value = (1, 1, 1, 1), 0.5
    fond.inputs[0].default_value = _lineaire(BACKGROUND)
    rayon_camera, melange, sortie_monde = (n.new("ShaderNodeLightPath"), n.new("ShaderNodeMixShader"),
                                           n.new("ShaderNodeOutputWorld"))
    liens.new(rayon_camera.outputs["Is Camera Ray"], melange.inputs[0])
    liens.new(lumiere.outputs[0], melange.inputs[1])
    liens.new(fond.outputs[0], melange.inputs[2])
    liens.new(melange.outputs[0], sortie_monde.inputs[0])
    s.world = monde

    cam = bpy.data.objects.new("check_camera", bpy.data.cameras.new("check_camera"))
    s.collection.objects.link(cam)
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 2 * radius * 1.08
    cam.data.clip_start, cam.data.clip_end = 0.01, 4 * radius + 10
    s.camera = cam
    soleil = bpy.data.objects.new("check_sun", bpy.data.lights.new("check_sun", "SUN"))
    s.collection.objects.link(soleil)
    soleil.data.energy, soleil.data.angle = 1.5, math.radians(25)
    soleil.parent = cam                      # light comes from the top left of each view
    soleil.rotation_euler = (math.radians(-40), math.radians(-30), 0.0)
    sortie = pathlib.Path(folder) / "renders"
    sortie.mkdir(parents=True, exist_ok=True)
    fichiers = []
    for name, direction in (views or VIEWS).items():
        d = to_blender(direction).normalized()
        cam.location = center + d * (2 * radius + 5)
        if name == "top":
            cam.rotation_euler = (0.0, 0.0, 0.0)     # top of the image = game +z
        else:
            cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
        s.render.filepath = str(sortie / (name + ".png"))
        bpy.ops.render.render(write_still=True)
        fichiers.append(name + ".png")
    bpy.data.objects.remove(soleil)
    bpy.data.objects.remove(cam)
    return fichiers


def deliver(root_ob, id, folder, renders=False, assumptions=None, batch=None, sharp_angle=50):
    """Finishes the piece and writes into <folder>: <id>.blend, <id>.fbx, measures.json,
    and renders/*.png if asked. Applies shading, modifiers, scale and rotation.
    sharp_angle: beyond this angle between two faces, the edge stays sharp (per object:
    ob["sharp_angle"] = 30)."""
    folder = pathlib.Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    objects = descendants(root_ob)
    _normaliser(objects, sharp_angle)
    m = measures(root_ob, id, batch, assumptions)
    bpy.context.preferences.filepaths.save_version = 0      # no .blend1 file
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / (id + ".blend")), compress=True)
    export_fbx(objects, folder / (id + ".fbx"))
    images = globals()["renders"](folder, objects) if renders else []
    m["files"] = {"blend": id + ".blend", "fbx": id + ".fbx", "renders": images}
    (folder / "measures.json").write_text(json.dumps(m, indent=2, ensure_ascii=False) + "\n",
                                          encoding="utf-8")
    b = m["bbox"]
    print("DELIVERED %s: %s m, %d triangles, %d objects, %d empties" % (
        id, " x ".join("%.3f" % c for c in b["size"]) if b else "-", m["triangles"],
        len(m["objects"]), len(m["empties"])))
    return m


def cli_args(**options):
    """Reads what follows "--": --renders, plus one option per keyword (default value
    given). Example: args = modelkit.cli_args(size="2x2") reads "-- --size 3x2"."""
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--renders", action="store_true")
    for name, defaut in options.items():
        p.add_argument("--" + name, default=defaut, type=type(defaut))
    return p.parse_args(argv)


# ------------------------------------------------------------------ auto-test

def _autotest():
    import tempfile
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import measure

    empty_scene()
    r = root("Test")
    box("Bloc", (1.0, 2.0, 3.0), mat="ivory", parent=r)                 # 1 x 2 x 3 m, on the ground
    box("Knob", (0.2, 0.2, 0.2), center=(0.7, 0.1, 1.7), mat="brass", parent=r)  # +x, +z side
    cylinder("Axe", 0.1, 0.5, axis="z", base=(-0.3, 2.1, 0.0), mat="brown", parent=r)
    extrude("Arrow", [(-0.2, 0.0), (0.2, 0.0), (0.0, 0.3), (0.0, 0.1)], 0.1,
             base=(0.0, 2.0, 0.0), mat="dark_brown", parent=r)   # concave, on the block
    plaque = mesh("Plaque", [(-0.1, 2.0, 1.0), (0.1, 2.0, 1.0), (0.1, 2.0, 1.2), (-0.1, 2.0, 1.2),
                                 (-0.1, 2.05, 1.0), (0.1, 2.05, 1.0), (0.1, 2.05, 1.2), (-0.1, 2.05, 1.2)],
                      [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)],
                      face_materials=["cream", "pink", "cream", "cream", "cream", "cream"], parent=r)
    planar_uv(plaque)
    import math
    jante = ring("Jante", [[(-0.3 + 0.03 * math.cos(v), 2.0 + (0.1 + 0.03 * math.sin(v)) * math.cos(u),
                               1.6 + (0.1 + 0.03 * math.sin(v)) * math.sin(u))
                              for v in (0, math.pi / 2, math.pi, 3 * math.pi / 2)]
                             for u in [i * math.pi / 4 for i in range(8)]], mat="brass", parent=r)
    duo = join([box("A", (0.1, 0.1, 0.1), center=(-0.3, 2.05, 1.3), mat="mint", parent=r),
                   box("B", (0.1, 0.1, 0.1), center=(-0.3, 2.05, 1.45), mat="red", parent=r)], "Duo")
    assert {p.material_index for p in duo.data.polygons} == {0, 1}, "join loses the materials"
    uvs = [tuple(round(c, 3) for c in d.uv) for d in plaque.data.uv_layers["UVMap"].data]
    assert len(plaque.data.materials) == 2 and min(uvs) == (0.0, 0.0) and max(uvs) == (1.0, 1.0), uvs
    empty("Repere", (0.25, 1.5, 1.0), parent=r)
    # slab with a vertex aligned in the middle of an edge (x = 0): dissolved at delivery, no sliver
    mesh("Dalle", [(-0.1, 2.0, 0.6), (0.0, 2.0, 0.6), (0.1, 2.0, 0.6), (0.1, 2.0, 0.8), (-0.1, 2.0, 0.8),
                       (-0.1, 2.04, 0.6), (0.0, 2.04, 0.6), (0.1, 2.04, 0.6), (0.1, 2.04, 0.8), (-0.1, 2.04, 0.8)],
             [(4, 3, 2, 1, 0), (5, 6, 7, 8, 9), (0, 1, 2, 7, 6, 5), (2, 3, 8, 7), (3, 4, 9, 8), (4, 0, 5, 9)],
             mat="sky_blue", parent=r)
    # coplanar faces facing the same way, two materials: a pad flush with the block's +x side
    patin = box("Patin", (0.1, 0.2, 0.2), center=(0.45, 1.0, -1.0), mat="pink", parent=r)
    # and two shims of two materials, tops 2 mm apart, buried in the block: hidden, counted apart
    cales = [box("Cale", (0.3, 0.5, 0.3), base=(0.0, 0.5, 0.0), radius=0, mat="pink", parent=r),
             box("Cale", (0.2, 0.398, 0.5), base=(0.0, 0.6, 0.0), radius=0, mat="mint", parent=r)]
    fleur = survey(descendants(r), to_game, r)["coplanar"]
    assert 0.03 < fleur["area"] <= 0.04, fleur     # flat face of the pad (0.2 x 0.2 m minus its rounding) on x = 0.5
    assert abs(fleur["area_hidden"] - 0.2 * 0.3) < 1e-4 and fleur["area_on_ground"] == 0, fleur   # tops of the shims, y = 1.0 and 0.998
    for ob in [patin] + cales:
        bpy.data.objects.remove(ob)
    with tempfile.TemporaryDirectory() as d:
        a = deliver(r, "Test", d, renders=True)
        dalle = next(o for o in a["objects"] if o["name"] == "Dalle")
        assert len(bpy.data.objects["Dalle"].data.vertices) == 8 and dalle["triangles"] == 12, dalle
        assert all(len(p.vertices) == 3 for o in descendants(r) if o.type == "MESH" for p in o.data.polygons)
        assert all((pathlib.Path(d) / "renders" / f).stat().st_size > 2000 for f in a["files"]["renders"])
        b = measure.measure_fbx(pathlib.Path(d) / "Test.fbx")
    attendu = {"min": [-0.5, 0.0, -1.5], "max": [0.8, 2.2, 1.8]}
    erreurs = []
    for cle in ("min", "max"):
        for i in range(3):
            for name, m in (("scene", a), ("fbx", b)):
                if abs(m["bbox"][cle][i] - attendu[cle][i]) > 0.001:
                    erreurs.append("boite %s %s[%d] = %s, attendu %s" % (name, cle, i, m["bbox"][cle][i], attendu[cle][i]))
    for name, m in (("scene", a), ("fbx", b)):
        v = {x["name"]: x["position"] for x in m["empties"]}.get("Repere")
        if v is None or max(abs(p - q) for p, q in zip(v, (0.25, 1.5, 1.0))) > 0.001:
            erreurs.append("vide Repere %s = %s" % (name, v))
        for o in m["objects"]:
            if (not o["scale_applied"] or o["volume"] <= 0 or o["suspect_normal_corners"]
                    or o["open_edges"] or o["zero_area_triangles"]):
                erreurs.append("objet %s %s : %s" % (name, o["name"], o))
    for name, m in (("scene", a), ("fbx", b)):
        if m["coplanar"]["area"] > 1e-4:
            erreurs.append("coplanaires %s : %s" % (name, m["coplanar"]))
    if a["triangles"] != b["triangles"]:
        erreurs.append("triangles %s / %s" % (a["triangles"], b["triangles"]))
    if not b["fbx"]["compliant"]:
        erreurs.append("FBX settings: %s" % b["fbx"])
    if erreurs:
        print("AUTOTEST ECHEC\n  " + "\n  ".join(erreurs))
        sys.exit(1)
    print("AUTOTEST OK: %d triangles, bbox %s" % (a["triangles"], a["bbox"]["size"]))


if __name__ == "__main__":
    _autotest()
