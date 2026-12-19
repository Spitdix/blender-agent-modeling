"""modelkit : bibliothèque commune des scripts de pièces 3D.

Blender 5.3, sans interface :
    Blender -b --factory-startup --python build.py -- --renders

REPÈRE. Tout ce qu'on passe à modelkit (positions, tailles) est en repère du jeu :
x vers la droite, y vers le haut, z vers la sortie, en mètres.
Dans Blender, le même point s'écrit (x, y, z)_blender = (x, z, y)_jeu : on échange y et z.
En bpy ou bmesh brut, on est en repère Blender : convertir avec modelkit.to_blender(x, y, z).

Auto-test : Blender -b --factory-startup --python modelkit.py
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

# ------------------------------------------------------------------ repère

def to_blender(x, y=None, z=None):
    """Point, vecteur ou taille du repère du jeu -> Vector en repère Blender."""
    if y is None:
        x, y, z = x
    return Vector((x, z, y))


def to_game(v):
    """Vector Blender (scène de travail) -> tuple en repère du jeu."""
    return (v[0], v[2], v[1])


# ------------------------------------------------------------------ scène

def empty_scene():
    """Scène vide, unités métriques, 1 unité = 1 m."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.unit_settings.system = "METRIC"
    s.unit_settings.scale_length = 1.0
    return s


def _monde(ob):
    """Matrice monde calculée à la main (matrix_world n'est pas à jour sans interface)."""
    if ob.parent is None:
        return ob.matrix_basis.copy()
    return _monde(ob.parent) @ ob.matrix_parent_inverse @ ob.matrix_basis


def set_parent(ob, parent):
    """Parente sans déplacer : ob.location reste une position monde."""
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
    """Objet vide à l'origine : le pivot de la pièce. Tout le reste lui est parenté."""
    ob = bpy.data.objects.new(name, None)
    ob.empty_display_size = 0.25
    return _lier(ob, None)


def empty(name, position, parent=None):
    """Point d'accroche (objet vide) à une position du repère du jeu."""
    ob = bpy.data.objects.new(name, None)
    ob.empty_display_type = "PLAIN_AXES"
    ob.empty_display_size = 0.1
    ob.location = to_blender(position)
    return _lier(ob, parent)


def descendants(ob):
    """ob et tous ses enfants, parents d'abord."""
    sortie = [ob]
    for enfant in sorted(ob.children, key=lambda o: o.name):
        sortie += descendants(enfant)
    return sortie


# ------------------------------------------------------------------ couleurs

# Palette d'exemple : remplacez-la par celle de votre projet (nom -> #RRGGBB).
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
    """Matériau uni pour une teinte donnée par une fiche ('#RRGGBB'). Pas de texture."""
    hex_code = hex_code.upper()
    name = name or "hex_" + hex_code[1:]
    m = bpy.data.materials.get(name)
    if m is not None:
        return m
    m = bpy.data.materials.new(name)
    couleur = _lineaire(hex_code)
    m.diffuse_color = couleur          # rendu de contrôle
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
    """Matériau uni de la palette, par son nom (voir PALETTE)."""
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
    """Boîte arrondie. taille = (largeur x, hauteur y, profondeur z).

    centre : centre du volume ; ou base : centre de la face du dessous (pièce posée).
    Sans l'un ni l'autre : posée au sol, à l'origine.
    rayon : arrondi des arêtes ; None = 5 % de la plus petite cote ; 0 = arêtes vives.
    L'origine de l'objet est au centre du volume.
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


_AXES = {  # axe du jeu -> rotation qui couche l'axe Z de Blender dessus
    "y": Matrix.Identity(3),
    "x": Matrix.Rotation(math.radians(90), 3, "Y"),
    "z": Matrix.Rotation(math.radians(-90), 3, "X"),
}


def cylinder(name, radius, height, axis="y", center=None, base=None, top_radius=None,
             arrondi=None, vertices=24, segments=2, mat=None, parent=None):
    """Cylindre arrondi (cône tronqué si rayon_haut), d'axe x, y ou z du jeu.

    hauteur : longueur le long de l'axe. centre : milieu de l'axe ; ou base : centre du
    bout bas (côté négatif de l'axe). arrondi : None = 5 % de la plus petite cote ; 0 = vif.
    L'origine de l'objet est au milieu de l'axe : c'est le pivot d'une pièce qui tourne.
    """
    haut = radius if top_radius is None else top_radius
    if center is None:
        b = list(base or (0.0, 0.0, 0.0))
        b["xyz".index(axis)] += height / 2
        center = tuple(b)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=vertices,
                          radius1=radius, radius2=haut, depth=height)
    r = 0.05 * min(2 * min(radius, haut), height) if arrondi is None else arrondi
    _biseau_bm(bm, r, segments, math.radians(40))
    bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=_AXES[axis], verts=bm.verts[:])
    return _objet(name, bm, center, mat, parent)


def lathe(name, profile, axis="y", center=(0.0, 0.0, 0.0), vertices=24, mat=None, parent=None):
    """Solide de révolution autour d'un axe du jeu.

    profil : liste de (rayon, hauteur le long de l'axe), dans l'ordre du contour.
    Un rayon 0 ferme en pointe. Pour une pièce creuse (entonnoir, cuve), le profil monte
    par l'extérieur et redescend par l'intérieur. Les bouts ouverts sont bouchés à plat.
    L'origine de l'objet est en « centre », hauteur 0 du profil.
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
    """Contour plan épaissi le long d'un axe du jeu (languette, plaque, pale, came).

    contour : liste de points 2D dans le plan perpendiculaire à l'axe, relatifs à « base » :
    (x, z) pour axe "y", (x, y) pour axe "z", (y, z) pour axe "x". Sens indifférent.
    Contour simple (sans croisement) ; un contour concave est permis.
    hauteur : épaisseur vers le côté positif de l'axe, à partir de « base ».
    rayon : arrondi des arêtes ; None = 5 % de la plus petite cote ; 0 = vif.
    L'origine de l'objet est en « base ».
    """
    outline = list(outline[:-1] if tuple(outline[0]) == tuple(outline[-1]) else outline)
    assert len(outline) >= 3, "extruder : il faut au moins 3 points"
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
    """Maillage libre. sommets en repère du jeu (monde), faces = listes d'indices.
    materiaux_faces : un nom de matériau par face (plusieurs couleurs dans un seul maillage) ;
    sinon mat pour tout l'objet. Le sens des faces est indifférent.
    L'origine de l'objet reste à l'origine du monde : voir origine()."""
    bm = bmesh.new()
    vs = [bm.verts.new(to_blender(s)) for s in vertices]
    noms = list(dict.fromkeys(face_materials)) if face_materials else []
    assert not noms or len(face_materials) == len(faces), "maillage : un matériau par face"
    for n, f in enumerate(faces):
        face = bm.faces.new([vs[i] for i in f])
        if noms:
            face.material_index = noms.index(face_materials[n])
    ob = _objet(name, bm, (0.0, 0.0, 0.0), None if noms else mat, parent)
    for m in noms:
        ob.data.materials.append(_materiau(m))
    return ob


def ring(name, sections, mat=None, parent=None):
    """Maillage bouclé sur lui-même, sans bouchons : jante, tore, bague, trémie à coins ronds.
    sections : contours fermés de même nombre de points (x, y, z), en repère du jeu, dans
    l'ordre du tour ; la dernière section est reliée à la première."""
    n, m = len(sections[0]), len(sections)
    assert m >= 3 and all(len(c) == n for c in sections), "anneau : 3 sections au moins, de même longueur"
    faces = [(k * n + i, k * n + (i + 1) % n, (k + 1) % m * n + (i + 1) % n, (k + 1) % m * n + i)
             for k in range(m) for i in range(n)]
    return mesh(name, [q for c in sections for q in c], faces, mat=mat, parent=parent)


def planar_uv(ob, axes=("x", "z"), minimum=None, maximum=None, name="UVMap"):
    """UV par projection plane en repère du jeu, indépendante du pivot.

    axes : les deux axes du jeu qui donnent u et v (("x", "z") = vu de dessus, v le long de z).
    minimum, maximum : coins du cadre projeté sur 0..1 ; par défaut la boîte de l'objet
    (UV plein cadre, pour une plaque ou une étiquette). Pour une bande qui défile, donner
    le cadre d'une case : minimum=(-0.35, -0.5), maximum=(0.35, 0.5).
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
    """Arrondit les arêtes vives d'un objet (angle entre faces > angle_min degrés).
    rayon None = 5 % de la plus petite cote de l'objet."""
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
    """Opération booléenne appliquée tout de suite (DIFFERENCE, UNION, INTERSECT)."""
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
    """Fond plusieurs objets maillés en un seul (le premier), matériaux conservés."""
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
    cible.data.materials.clear()       # avant to_mesh : clear() remet les indices des faces à 0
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
    """Place l'origine (le pivot) de l'objet à une position du jeu, sans bouger sa forme.
    À faire avant de lui parenter des enfants."""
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
    """Sutherland-Hodgman : polygone 2D « sujet » découpé par le triangle 2D « masque »."""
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
    """Le point est-il dans cette coque ? Parité des traversées, sur trois rayons (majorité)."""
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


COPLANAR = 2.5e-3     # deux faces à moins de 2,5 mm l'une de l'autre sont « dans le même plan » (Unity scintille dès 2 mm)
COPLANAR_COS = 0.9999   # et leurs normales à moins de 0,8° (0.999 : 2,6°, pour chercher les faces presque coplanaires)


def _coplanaires(plans, sol):
    """Faces dans le même plan à 2,5 mm près, tournées du même côté, de deux matériaux différents,
    qui se recouvrent : elles scintillent dans Unity (1 mm d'écart
    ne suffit pas, 2 mm non plus). Toutes les orientations, tous les objets de la pièce.
    - aire : recouvrement visible, en m2 ; 0 attendu, écart au-delà de 1 cm2 (0,0001).
    - aire_au_sol : recouvrement de faces horizontales posées au sol (cachées par le sol), à part.
    - aire_cachee : recouvrement enfoui dans une coque (un point pris 0,5 mm devant les deux faces
      est dans une coque fermée, n'importe laquelle, testée coque par coque), à part.
    - aire_totale : la somme des trois, tout ce qui est coplanaire (à comparer au calcul de Unity).
    plans : triangles en repère du jeu, (objet, matériau, normale sortante, distance, 3 points, coque).
    Limite : « même plan » = normales à moins de 0,8° et tous les sommets à 2,5 mm du plan de
    l'autre ; deux grandes faces inclinées de 1° l'une sur l'autre (flancs inclinés d'un cadre)
    ne sont pas comptées. Un point de test par paire de triangles, au centre du recouvrement."""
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
        if not arbres:                       # une fois, au premier recouvrement trouvé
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
    """Mesure une liste d'objets. conversion : point monde Blender -> repère du jeu.
    Sert à modelkit.measures (scène de travail) et à measure.py (FBX réimporté)."""
    bpy.context.view_layer.update()
    tous_min, tous_max = [math.inf] * 3, [-math.inf] * 3
    sortie = {"objects": [], "empties": [], "bones": []}
    materiaux = {}
    plans = []            # triangles en repère du jeu : (objet, matériau, normale sortante, distance, 3 points, coque)
    zero = Vector(conversion((0.0, 0.0, 0.0)))        # la conversion peut être un miroir (FBX relu) : il retourne les normales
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
        bmesh.ops.triangulate(bm, faces=bm.faces[:])     # sans effet sur une pièce livrée, déjà triangulée
        volume = bm.calc_volume(signed=True)
        nulles = sum(1 for f in bm.faces if f.calc_area() < 1e-10)
        noms = [m.name if m else "" for m in me.materials] or [""]
        coque, reste = {}, set(bm.faces)              # coques = morceaux d'un seul tenant, par les arêtes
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
            "open_edges": ouvertes,            # 0 = maillage fermé
            "volume": round(volume, 5),             # négatif = normales vers l'intérieur
            "suspect_normal_corners": douteux,      # 0 attendu
            "zero_area_triangles": nulles,         # 0 attendu (sommets alignés sur une face)
            "non_triangle_polygons": sum(1 for p in me.polygons if len(p.vertices) != 3),  # 0 : livré triangulé
        })
    if total:
        sortie["bbox"] = {"min": _arrondi(tous_min), "max": _arrondi(tous_max),
                           "size": _arrondi([b - a for a, b in zip(tous_min, tous_max)])}
    sortie["triangles"] = total
    sortie["coplanar"] = _coplanaires(plans, tous_min[1] if total else 0.0)
    sortie["materials"] = [{"name": n, "hex": h} for n, h in sorted(materiaux.items())]
    # Couleurs de la pièce (règle conseillée : 4 au plus, toutes de PALETTE). Un indicateur lumineux
    # (objet nommé Indicator*) ne compte pas.
    teintes = sorted({materiaux[m] for o in sortie["objects"] if not o["name"].lower().startswith("indicator")
                      for m in o["materials"] if m in materiaux})
    sortie["colors"] = {"excluding_indicators": teintes, "count": len(teintes),                # 4 au plus
                          "off_palette": [h for h in teintes if h not in PALETTE.values()]}  # vide attendu
    return sortie


def measures(root_ob, id=None, batch=None, assumptions=None):
    """JSON de mesures de la pièce, en repère du jeu et en mètres."""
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
    """Applique et retire les modificateurs de ces objets."""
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
    """Le maillage livré est triangulé ici, une fois : Unity reçoit ces triangles-là et ne
    retriangule rien (sa propre triangulation faisait des éclats d'aire nulle
    sur les faces à sommet aligné, et un volume différent sur les quads non plans).
    Avant : les sommets alignés au milieu d'une arête droite (2 arêtes, même direction) sont dissous."""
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
    # une face à trou (contour relié au trou par deux arêtes confondues) peut donner des triangles
    # retournés, qui se recouvrent : vu sur un FBX relu (0,48 m2 à l'envers)
    retournes = sum(1 for t, f in carte.items() if t.calc_area() > 1e-10 and t.normal.dot(avant[f]) < 0)
    assert not retournes, "%d triangle(s) retourné(s) à la triangulation : découper la face à trou" % retournes


def _normaliser(objects, sharp_angle):
    """Modificateurs appliqués, maillage triangulé, lissage, échelle 1 et rotation 0 partout."""
    mailles = [o for o in objects if o.type == "MESH"]
    for o in mailles:
        if o.data.users > 1:
            o.data = o.data.copy()
    _appliquer([o for o in mailles if o.modifiers])   # les modificateurs de la pièce d'abord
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
    """Tourne toute la pièce d'un demi-tour autour de la verticale (exact, réversible)."""
    r = Matrix.Diagonal((-1.0, -1.0, 1.0, 1.0))
    for o in objects:
        o.location.x, o.location.y = -o.location.x, -o.location.y
        if o.type == "MESH":
            o.data.transform(r)
    bpy.context.view_layer.update()


def export_fbx(objects, path):
    """Le SEUL endroit qui règle l'export vers Unity.

    But : dans Unity, sans réglage à l'import, échelle 1, rotation 0, +Y haut, +Z sortie,
    pivot au sol.
    - Réglage classique Blender -> Unity (avant -Z, haut Y, transformation appliquée,
      échelle « unités FBX ») : un point Blender (x, y, z) arrive dans Unity en (-x, z, -y).
    - La scène de travail est en (x, z, y)_jeu : on la tourne d'un demi-tour le temps de
      l'export, et le point arrive en (x, z, y) = repère du jeu.
    Vérifié : relecture du FBX par measure.py (auto-test), puis import de la pièce témoin
    (examples/axes-test-piece) dans Unity 6, réglages par défaut de l'importeur : échelle 1,
    rotation 0, positions, pivots et normales exacts. Ne pas modifier sans refaire ce test.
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
    """Textures : l'exporteur FBX de Blender écrit toujours le chemin absolu de l'image (FileName,
    Filename, Path), même quand il l'embarque. Unity ne trouve pas ce chemin hors du projet et
    importe le matériau sans texture, sans message. Le temps de l'export,
    seul le nom du fichier est écrit, et l'image est embarquée dans le FBX (embed_textures, qui
    demande path_mode COPY). Vérifié : le FBX copié seul dans un dossier vide se relit avec sa
    texture. L'en-tête (Original|ApplicationNativeFile) ne garde lui aussi que le nom du .blend.
    Renvoie la fonction qui rétablit l'exporteur."""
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
    """Noms des images que les matériaux des maillages utilisent (nœuds Image Texture)."""
    return sorted({n.image.name for o in objects if o.type == "MESH" for m in o.data.materials
                   if m is not None and m.node_tree is not None for n in m.node_tree.nodes
                   if n.type == "TEX_IMAGE" and n.image is not None})


def fbx_absolute_paths(fbx_root):
    """Chemins absolus (avec au moins un dossier) d'un FBX lu par parse_fbx, hors contenu des images
    embarquées, rangés en deux listes : « images » (nœuds Texture et Video, ce que Unity suit pour
    trouver une texture) et « autres » (l'en-tête, qui garde le chemin du .blend source).
    Le « /foobar.fbx » que l'exporteur écrit par défaut, sans dossier, passe."""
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
    """Nœuds Video d'un FBX lu par parse_fbx sans image embarquée (contenu absent ou vide)."""
    vides = []
    for objs in (e for e in fbx_root.elems if e.id == b"Objects"):
        for e in objs.elems:
            if e.id == b"Video":
                contenu = [c for c in e.elems if c.id == b"Content"]
                if not (contenu and contenu[0].props and len(contenu[0].props[0])):
                    vides.append(e.props[1].split(b"\x00")[0].decode("utf-8", "replace"))
    return vides


def fbx_sibling_images(fbx_root, path):
    """Chaque image embarquée d'un FBX lu par parse_fbx doit avoir son PNG à côté du FBX, au nom
    écrit dans le FBX (RelativeFilename) et aux mêmes octets : Unity 6000.6 ne lie au matériau que
    ce fichier voisin (voir poser_images). Renvoie la liste des écarts."""
    folder, ecarts = pathlib.Path(path).parent, []
    for objs in (e for e in fbx_root.elems if e.id == b"Objects"):
        for e in (e for e in objs.elems if e.id == b"Video"):
            champ = {c.id: c.props[0] for c in e.elems if c.props}
            contenu, name = champ.get(b"Content"), champ.get(b"RelativeFilename") or champ.get(b"Filename")
            if not contenu or not name:
                continue                    # image non embarquée : images_vides_fbx le signale
            name = os.path.basename(name.decode("utf-8", "replace").replace("\\", "/"))
            voisin = folder / name
            if not voisin.is_file():
                ecarts.append("PNG absent à côté du FBX (Unity ne lie pas la texture) : " + name)
            elif voisin.read_bytes() != bytes(contenu):
                ecarts.append("PNG voisin différent de l'image embarquée : " + name)
    return ecarts


def _fichier_image(img):
    """Nom du fichier de l'image, celui que le FBX garde (voir _chemins_courts)."""
    return os.path.basename(bpy.path.abspath(img.filepath_raw or img.filepath))


def place_images(objects, path):
    """Copie chaque image des matériaux à côté du FBX, sous le nom que le FBX garde.
    Unity 6000.6 ne lie pas au matériau l'image embarquée : il ne la trouve que si le PNG est
    dans le dossier du FBX (sinon la texture manque). L'embarquement
    reste, pour les autres outils."""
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
                    raise AssertionError("image sans fichier ni contenu : " + img.name)


def fbx_textures(objects, path):
    """Contrôle d'un FBX qu'on vient d'exporter : aucun chemin absolu (images ni en-tête), et chaque
    image des matériaux embarquée et posée à côté du FBX. Renvoie la liste des écarts."""
    from io_scene_fbx import parse_fbx
    root, _ = parse_fbx.parse(str(path))
    absolus = fbx_absolute_paths(root)
    erreurs = ["chemin absolu : " + t for t in absolus["images"] + absolus["others"]]
    vides = fbx_empty_images(root)
    erreurs += ["image non embarquée : " + n for n in vides]
    pleines = sum(1 for o in root.elems if o.id == b"Objects" for e in o.elems if e.id == b"Video") - len(vides)
    images = material_images(objects)
    if pleines < len(images):
        erreurs.append("%d image(s) embarquée(s) pour %d dans les matériaux (%s)" % (pleines, len(images), ", ".join(images)))
    return erreurs + fbx_sibling_images(root, path)


BACKGROUND = "#A8A29A"       # gris chaud, assez sombre pour détacher l'émail crème
VIEWS = {               # direction de l'objet vers la caméra, repère du jeu
    "front": (0.0, 0.0, 1.0),          # on regarde la face de sortie ; +x du jeu est à gauche
    "side": (1.0, 0.0, 0.0),        # flanc droit ; la sortie est à droite de l'image
    "top": (0.0, 1.0, 0.0),        # sortie en haut de l'image, +x à droite
    "three-quarter": (math.sin(math.radians(45)) * math.cos(math.radians(30)),
                     math.sin(math.radians(30)),
                     math.cos(math.radians(45)) * math.cos(math.radians(30))),
}


def renders(folder, objects=None, size=1024, views=None):
    """4 vues orthographiques à la même échelle dans <dossier>/renders/ :
    face.png, profil.png, dessus.png, trois-quarts.png ; ou les vues données ({nom: direction de
    l'objet vers la caméra, repère du jeu})."""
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
    # Vie privée : aucune métadonnée dans les PNG (sinon Blender y écrit le chemin du .blend et la date).
    for k in [k for k in dir(s.render) if k.startswith("use_stamp")]:
        try:
            setattr(s.render, k, False)
        except (AttributeError, TypeError):
            pass
    s.view_settings.view_transform = "Standard"
    # Moteur EEVEE : lumière blanche partout, fond gris chaud vu par la caméra seulement.
    s.render.engine = "BLENDER_EEVEE"
    s.eevee.taa_render_samples = 16
    s.eevee.use_raytracing = True          # occlusion : les creux se lisent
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
    soleil.parent = cam                      # la lumière vient du haut à gauche de chaque vue
    soleil.rotation_euler = (math.radians(-40), math.radians(-30), 0.0)
    sortie = pathlib.Path(folder) / "renders"
    sortie.mkdir(parents=True, exist_ok=True)
    fichiers = []
    for name, direction in (views or VIEWS).items():
        d = to_blender(direction).normalized()
        cam.location = center + d * (2 * radius + 5)
        if name == "top":
            cam.rotation_euler = (0.0, 0.0, 0.0)     # haut de l'image = +z du jeu
        else:
            cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
        s.render.filepath = str(sortie / (name + ".png"))
        bpy.ops.render.render(write_still=True)
        fichiers.append(name + ".png")
    bpy.data.objects.remove(soleil)
    bpy.data.objects.remove(cam)
    return fichiers


def deliver(root_ob, id, folder, renders=False, assumptions=None, batch=None, sharp_angle=50):
    """Finit la pièce et écrit dans <dossier> : <id>.blend, <id>.fbx, measures.json,
    et renders/*.png si demandé. Applique lissage, modificateurs, échelle et rotation.
    angle_vif : au-delà de cet angle entre deux faces, l'arête reste vive (par objet :
    ob["angle_vif"] = 30)."""
    folder = pathlib.Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    objects = descendants(root_ob)
    _normaliser(objects, sharp_angle)
    m = measures(root_ob, id, batch, assumptions)
    bpy.context.preferences.filepaths.save_version = 0      # pas de fichier .blend1
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / (id + ".blend")), compress=True)
    export_fbx(objects, folder / (id + ".fbx"))
    images = globals()["renders"](folder, objects) if renders else []
    m["files"] = {"blend": id + ".blend", "fbx": id + ".fbx", "renders": images}
    (folder / "measures.json").write_text(json.dumps(m, indent=2, ensure_ascii=False) + "\n",
                                          encoding="utf-8")
    b = m["bbox"]
    print("LIVRE %s : %s m, %d triangles, %d objets, %d vides" % (
        id, " x ".join("%.3f" % c for c in b["size"]) if b else "-", m["triangles"],
        len(m["objects"]), len(m["empties"])))
    return m


def cli_args(**options):
    """Lit ce qui suit « -- » : --renders, plus une option par mot-clé (valeur par défaut
    donnée). Exemple : args = modelkit.cli_args(taille="2x2") lit « -- --taille 3x2 »."""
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
    box("Bloc", (1.0, 2.0, 3.0), mat="ivory", parent=r)                 # 1 x 2 x 3 m, au sol
    box("Plot", (0.2, 0.2, 0.2), center=(0.7, 0.1, 1.7), mat="brass", parent=r)  # côté +x, +z
    cylinder("Axe", 0.1, 0.5, axis="z", base=(-0.3, 2.1, 0.0), mat="brown", parent=r)
    extrude("Fleche", [(-0.2, 0.0), (0.2, 0.0), (0.0, 0.3), (0.0, 0.1)], 0.1,
             base=(0.0, 2.0, 0.0), mat="dark_brown", parent=r)   # concave, sur le bloc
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
    assert {p.material_index for p in duo.data.polygons} == {0, 1}, "joindre perd les matériaux"
    uvs = [tuple(round(c, 3) for c in d.uv) for d in plaque.data.uv_layers["UVMap"].data]
    assert len(plaque.data.materials) == 2 and min(uvs) == (0.0, 0.0) and max(uvs) == (1.0, 1.0), uvs
    empty("Repere", (0.25, 1.5, 1.0), parent=r)
    # dalle à sommet aligné au milieu d'un bord (x = 0) : dissous à la livraison, aucun éclat
    mesh("Dalle", [(-0.1, 2.0, 0.6), (0.0, 2.0, 0.6), (0.1, 2.0, 0.6), (0.1, 2.0, 0.8), (-0.1, 2.0, 0.8),
                       (-0.1, 2.04, 0.6), (0.0, 2.04, 0.6), (0.1, 2.04, 0.6), (0.1, 2.04, 0.8), (-0.1, 2.04, 0.8)],
             [(4, 3, 2, 1, 0), (5, 6, 7, 8, 9), (0, 1, 2, 7, 6, 5), (2, 3, 8, 7), (3, 4, 9, 8), (4, 0, 5, 9)],
             mat="sky_blue", parent=r)
    # faces coplanaires de même sens, deux matériaux : un patin posé à fleur du flanc +x du bloc
    patin = box("Patin", (0.1, 0.2, 0.2), center=(0.45, 1.0, -1.0), mat="pink", parent=r)
    # et deux cales de deux matériaux, dessus à 2 mm l'un de l'autre, noyées dans le bloc : enfoui, compté à part
    cales = [box("Cale", (0.3, 0.5, 0.3), base=(0.0, 0.5, 0.0), radius=0, mat="pink", parent=r),
             box("Cale", (0.2, 0.398, 0.5), base=(0.0, 0.6, 0.0), radius=0, mat="mint", parent=r)]
    fleur = survey(descendants(r), to_game, r)["coplanar"]
    assert 0.03 < fleur["area"] <= 0.04, fleur     # face plate du patin (0,2 x 0,2 m moins ses arrondis) sur x = 0,5
    assert abs(fleur["area_hidden"] - 0.2 * 0.3) < 1e-4 and fleur["area_on_ground"] == 0, fleur   # dessus des cales, y = 1,0 et 0,998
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
        erreurs.append("réglages FBX : %s" % b["fbx"])
    if erreurs:
        print("AUTOTEST ECHEC\n  " + "\n  ".join(erreurs))
        sys.exit(1)
    print("AUTOTEST OK : %d triangles, boîte %s" % (a["triangles"], a["bbox"]["size"]))


if __name__ == "__main__":
    _autotest()
