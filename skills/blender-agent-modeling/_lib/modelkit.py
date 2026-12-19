"""modelkit : bibliothèque commune des scripts de pièces 3D.

Blender 5.3, sans interface :
    Blender -b --factory-startup --python build.py -- --rendus

REPÈRE. Tout ce qu'on passe à modelkit (positions, tailles) est en repère du jeu :
x vers la droite, y vers le haut, z vers la sortie, en mètres.
Dans Blender, le même point s'écrit (x, y, z)_blender = (x, z, y)_jeu : on échange y et z.
En bpy ou bmesh brut, on est en repère Blender : convertir avec modelkit.J(x, y, z).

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

def J(x, y=None, z=None):
    """Point, vecteur ou taille du repère du jeu -> Vector en repère Blender."""
    if y is None:
        x, y, z = x
    return Vector((x, z, y))


def vers_jeu(v):
    """Vector Blender (scène de travail) -> tuple en repère du jeu."""
    return (v[0], v[2], v[1])


# ------------------------------------------------------------------ scène

def scene_vide():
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


def parenter(ob, parent):
    """Parente sans déplacer : ob.location reste une position monde."""
    monde = _monde(ob)
    ob.parent = parent
    ob.matrix_parent_inverse = _monde(parent).inverted()
    ob.matrix_basis = monde
    return ob


def _lier(ob, parent):
    bpy.context.scene.collection.objects.link(ob)
    if parent is not None:
        parenter(ob, parent)
    return ob


def racine(nom):
    """Objet vide à l'origine : le pivot de la pièce. Tout le reste lui est parenté."""
    ob = bpy.data.objects.new(nom, None)
    ob.empty_display_size = 0.25
    return _lier(ob, None)


def vide(nom, position, parent=None):
    """Point d'accroche (objet vide) à une position du repère du jeu."""
    ob = bpy.data.objects.new(nom, None)
    ob.empty_display_type = "PLAIN_AXES"
    ob.empty_display_size = 0.1
    ob.location = J(position)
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


def _lineaire(hexa):
    def canal(c):
        c /= 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return tuple(canal(int(hexa[i:i + 2], 16)) for i in (1, 3, 5)) + (1.0,)


def mat_hex(hexa, nom=None):
    """Matériau uni pour une teinte donnée par une fiche ('#RRGGBB'). Pas de texture."""
    hexa = hexa.upper()
    nom = nom or "hex_" + hexa[1:]
    m = bpy.data.materials.get(nom)
    if m is not None:
        return m
    m = bpy.data.materials.new(nom)
    couleur = _lineaire(hexa)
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
    m["hex"] = hexa
    return m


def mat(nom):
    """Matériau uni de la palette, par son nom (voir PALETTE)."""
    return mat_hex(PALETTE[nom], nom)


def _materiau(m):
    if m is None or isinstance(m, bpy.types.Material):
        return m
    return mat_hex(m) if m.startswith("#") else mat(m)


# ------------------------------------------------------------------ formes

def _objet(nom, bm, position, materiau, parent):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new(nom)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(nom, me)
    ob.location = J(position)
    m = _materiau(materiau)
    if m is not None:
        me.materials.append(m)
    return _lier(ob, parent)


def _biseau_bm(bm, rayon, segments, angle_min):
    aretes = [e for e in bm.edges
              if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > angle_min]
    if aretes and rayon > 0:
        bmesh.ops.bevel(bm, geom=aretes, offset=rayon, segments=segments, profile=0.5,
                        affect="EDGES", clamp_overlap=True)


def boite(nom, taille, centre=None, base=None, rayon=None, segments=2, mat=None, parent=None):
    """Boîte arrondie. taille = (largeur x, hauteur y, profondeur z).

    centre : centre du volume ; ou base : centre de la face du dessous (pièce posée).
    Sans l'un ni l'autre : posée au sol, à l'origine.
    rayon : arrondi des arêtes ; None = 5 % de la plus petite cote ; 0 = arêtes vives.
    L'origine de l'objet est au centre du volume.
    """
    lx, hy, pz = taille
    if centre is None:
        bx, by, bz = base or (0.0, 0.0, 0.0)
        centre = (bx, by + hy / 2, bz)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=J(lx, hy, pz), verts=bm.verts[:])
    r = 0.05 * min(taille) if rayon is None else rayon
    _biseau_bm(bm, r, segments, math.radians(30))
    return _objet(nom, bm, centre, mat, parent)


_AXES = {  # axe du jeu -> rotation qui couche l'axe Z de Blender dessus
    "y": Matrix.Identity(3),
    "x": Matrix.Rotation(math.radians(90), 3, "Y"),
    "z": Matrix.Rotation(math.radians(-90), 3, "X"),
}


def cylindre(nom, rayon, hauteur, axe="y", centre=None, base=None, rayon_haut=None,
             arrondi=None, sommets=24, segments=2, mat=None, parent=None):
    """Cylindre arrondi (cône tronqué si rayon_haut), d'axe x, y ou z du jeu.

    hauteur : longueur le long de l'axe. centre : milieu de l'axe ; ou base : centre du
    bout bas (côté négatif de l'axe). arrondi : None = 5 % de la plus petite cote ; 0 = vif.
    L'origine de l'objet est au milieu de l'axe : c'est le pivot d'une pièce qui tourne.
    """
    haut = rayon if rayon_haut is None else rayon_haut
    if centre is None:
        b = list(base or (0.0, 0.0, 0.0))
        b["xyz".index(axe)] += hauteur / 2
        centre = tuple(b)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=sommets,
                          radius1=rayon, radius2=haut, depth=hauteur)
    r = 0.05 * min(2 * min(rayon, haut), hauteur) if arrondi is None else arrondi
    _biseau_bm(bm, r, segments, math.radians(40))
    bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=_AXES[axe], verts=bm.verts[:])
    return _objet(nom, bm, centre, mat, parent)


def tour(nom, profil, axe="y", centre=(0.0, 0.0, 0.0), sommets=24, mat=None, parent=None):
    """Solide de révolution autour d'un axe du jeu.

    profil : liste de (rayon, hauteur le long de l'axe), dans l'ordre du contour.
    Un rayon 0 ferme en pointe. Pour une pièce creuse (entonnoir, cuve), le profil monte
    par l'extérieur et redescend par l'intérieur. Les bouts ouverts sont bouchés à plat.
    L'origine de l'objet est en « centre », hauteur 0 du profil.
    """
    bm = bmesh.new()
    anneaux = []
    for r, h in profil:
        if r <= 1e-6:
            anneaux.append([bm.verts.new((0.0, 0.0, h))])
        else:
            anneaux.append([bm.verts.new((r * math.cos(2 * math.pi * i / sommets),
                                          r * math.sin(2 * math.pi * i / sommets), h))
                            for i in range(sommets)])
    for a, b in zip(anneaux, anneaux[1:]):
        for i in range(sommets):
            j = (i + 1) % sommets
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
    bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=_AXES[axe], verts=bm.verts[:])
    return _objet(nom, bm, centre, mat, parent)


def extruder(nom, contour, hauteur, axe="y", base=(0.0, 0.0, 0.0), rayon=None, segments=2,
             mat=None, parent=None):
    """Contour plan épaissi le long d'un axe du jeu (languette, plaque, pale, came).

    contour : liste de points 2D dans le plan perpendiculaire à l'axe, relatifs à « base » :
    (x, z) pour axe "y", (x, y) pour axe "z", (y, z) pour axe "x". Sens indifférent.
    Contour simple (sans croisement) ; un contour concave est permis.
    hauteur : épaisseur vers le côté positif de l'axe, à partir de « base ».
    rayon : arrondi des arêtes ; None = 5 % de la plus petite cote ; 0 = vif.
    L'origine de l'objet est en « base ».
    """
    contour = list(contour[:-1] if tuple(contour[0]) == tuple(contour[-1]) else contour)
    assert len(contour) >= 3, "extruder : il faut au moins 3 points"
    k = "xyz".index(axe)
    autres = [i for i in range(3) if i != k]

    def point(p, h):
        v = [0.0, 0.0, 0.0]
        v[autres[0]], v[autres[1]], v[k] = p[0], p[1], h
        return J(v)

    bm = bmesh.new()
    bas = [bm.verts.new(point(p, 0.0)) for p in contour]
    haut = [bm.verts.new(point(p, hauteur)) for p in contour]
    n = len(contour)
    bm.faces.new(bas)
    bm.faces.new(haut)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((bas[i], bas[j], haut[j], haut[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    if rayon is None:
        etendue = [max(p[i] for p in contour) - min(p[i] for p in contour) for i in (0, 1)]
        rayon = 0.05 * min(etendue + [hauteur])
    _biseau_bm(bm, rayon, segments, math.radians(30))
    return _objet(nom, bm, base, mat, parent)


def maillage(nom, sommets, faces, mat=None, parent=None, materiaux_faces=None):
    """Maillage libre. sommets en repère du jeu (monde), faces = listes d'indices.
    materiaux_faces : un nom de matériau par face (plusieurs couleurs dans un seul maillage) ;
    sinon mat pour tout l'objet. Le sens des faces est indifférent.
    L'origine de l'objet reste à l'origine du monde : voir origine()."""
    bm = bmesh.new()
    vs = [bm.verts.new(J(s)) for s in sommets]
    noms = list(dict.fromkeys(materiaux_faces)) if materiaux_faces else []
    assert not noms or len(materiaux_faces) == len(faces), "maillage : un matériau par face"
    for n, f in enumerate(faces):
        face = bm.faces.new([vs[i] for i in f])
        if noms:
            face.material_index = noms.index(materiaux_faces[n])
    ob = _objet(nom, bm, (0.0, 0.0, 0.0), None if noms else mat, parent)
    for m in noms:
        ob.data.materials.append(_materiau(m))
    return ob


def anneau(nom, sections, mat=None, parent=None):
    """Maillage bouclé sur lui-même, sans bouchons : jante, tore, bague, trémie à coins ronds.
    sections : contours fermés de même nombre de points (x, y, z), en repère du jeu, dans
    l'ordre du tour ; la dernière section est reliée à la première."""
    n, m = len(sections[0]), len(sections)
    assert m >= 3 and all(len(c) == n for c in sections), "anneau : 3 sections au moins, de même longueur"
    faces = [(k * n + i, k * n + (i + 1) % n, (k + 1) % m * n + (i + 1) % n, (k + 1) % m * n + i)
             for k in range(m) for i in range(n)]
    return maillage(nom, [q for c in sections for q in c], faces, mat=mat, parent=parent)


def uv_plan(ob, axes=("x", "z"), minimum=None, maximum=None, nom="UVMap"):
    """UV par projection plane en repère du jeu, indépendante du pivot.

    axes : les deux axes du jeu qui donnent u et v (("x", "z") = vu de dessus, v le long de z).
    minimum, maximum : coins du cadre projeté sur 0..1 ; par défaut la boîte de l'objet
    (UV plein cadre, pour une plaque ou une étiquette). Pour une bande qui défile, donner
    le cadre d'une case : minimum=(-0.35, -0.5), maximum=(0.35, 0.5).
    """
    i, j = "xyz".index(axes[0]), "xyz".index(axes[1])
    monde = _monde(ob)
    me = ob.data
    pts = [vers_jeu(monde @ v.co) for v in me.vertices]
    if minimum is None:
        minimum = (min(p[i] for p in pts), min(p[j] for p in pts))
    if maximum is None:
        maximum = (max(p[i] for p in pts), max(p[j] for p in pts))
    du, dv = (maximum[0] - minimum[0]) or 1.0, (maximum[1] - minimum[1]) or 1.0
    uv = me.uv_layers.get(nom) or me.uv_layers.new(name=nom)
    for boucle in me.loops:
        p = pts[boucle.vertex_index]
        uv.data[boucle.index].uv = ((p[i] - minimum[0]) / du, (p[j] - minimum[1]) / dv)
    return ob


def biseau(ob, rayon=None, segments=2, angle_min=30):
    """Arrondit les arêtes vives d'un objet (angle entre faces > angle_min degrés).
    rayon None = 5 % de la plus petite cote de l'objet."""
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    if rayon is None:
        cotes = [max(v.co[i] for v in bm.verts) - min(v.co[i] for v in bm.verts) for i in range(3)]
        rayon = 0.05 * min(c for c in cotes if c > 1e-6)
    _biseau_bm(bm, rayon, segments, math.radians(angle_min))
    bm.to_mesh(ob.data)
    bm.free()
    return ob


def booleen(ob, outil, operation="DIFFERENCE", garder_outil=False):
    """Opération booléenne appliquée tout de suite (DIFFERENCE, UNION, INTERSECT)."""
    m = ob.modifiers.new("booleen", "BOOLEAN")
    m.object = outil
    m.operation = operation
    m.solver = "EXACT"
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    neuf = bpy.data.meshes.new_from_object(ob.evaluated_get(dg), depsgraph=dg)
    ob.modifiers.remove(m)
    ancien, nom = ob.data, ob.data.name
    ob.data = neuf
    bpy.data.meshes.remove(ancien)
    neuf.name = nom
    if not garder_outil:
        bpy.data.objects.remove(outil)
    return ob


def joindre(objets, nom=None):
    """Fond plusieurs objets maillés en un seul (le premier), matériaux conservés."""
    cible = objets[0]
    inverse = _monde(cible).inverted()
    materiaux = []
    bm = bmesh.new()
    for o in objets:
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
    for o in objets[1:]:
        bpy.data.objects.remove(o)
    if nom:
        cible.name = cible.data.name = nom
    return cible


def origine(ob, position):
    """Place l'origine (le pivot) de l'objet à une position du jeu, sans bouger sa forme.
    À faire avant de lui parenter des enfants."""
    local = _monde(ob).inverted() @ J(position)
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
        direction, origine, n = Vector(direction).normalized(), point, 0
        while n < 1000:
            touche = arbre.ray_cast(origine, direction)[0]
            if touche is None:
                break
            n, origine = n + 1, touche + direction * 1e-5
        voix += n % 2
    return voix >= 2


COPLANAIRE = 2.5e-3     # deux faces à moins de 2,5 mm l'une de l'autre sont « dans le même plan » (Unity scintille dès 2 mm)
COPLANAIRE_COS = 0.9999   # et leurs normales à moins de 0,8° (0.999 : 2,6°, pour chercher les faces presque coplanaires)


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
    vide = {"aire": 0.0, "paires": 0, "exemples": [], "aire_au_sol": 0.0, "aire_cachee": 0.0, "aire_totale": 0.0}
    if len({p[1] for p in plans}) < 2:
        return vide
    mini = [min(q[c] for p in plans for q in p[4]) for c in range(3)]
    pas = max(0.05, max(max(q[c] for p in plans for q in p[4]) - mini[c] for c in range(3)) / 32)
    grille = {}
    for i, p in enumerate(plans):
        bornes = [range(math.floor((min(q[c] for q in p[4]) - COPLANAIRE - mini[c]) / pas),
                        math.floor((max(q[c] for q in p[4]) + COPLANAIRE - mini[c]) / pas) + 1) for c in range(3)]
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

    aires, faits, paires, exemples = {"aire": 0.0, "aire_au_sol": 0.0, "aire_cachee": 0.0}, set(), 0, []
    au_sol = [abs(p[2].y) > 0.99 and all(abs(q.y - sol) < 2e-4 for q in p[4]) for p in plans]
    for cellule in grille.values():
        if len({plans[i][1] for i in cellule}) < 2:
            continue
        for i in cellule:
            ob1, m1, n1, d1, p1, _ = plans[i]
            for j in cellule:
                ob2, m2, n2, d2, p2, _ = plans[j]
                if j <= i or m1 == m2 or n1.dot(n2) < COPLANAIRE_COS or (i, j) in faits:
                    continue
                if (any(abs(n1.dot(q) - d1) > COPLANAIRE for q in p2)
                        or any(abs(n2.dot(q) - d2) > COPLANAIRE for q in p1)):
                    continue
                faits.add((i, j))
                u = n1.orthogonal().normalized()
                v = n1.cross(u)
                poly = _decoupe([(q.dot(u), q.dot(v)) for q in p2], [(q.dot(u), q.dot(v)) for q in p1])
                aire = abs(sum(poly[a - 1][0] * poly[a][1] - poly[a][0] * poly[a - 1][1]
                               for a in range(len(poly)))) / 2
                if aire <= 1e-7:
                    continue
                centre = (u * (sum(q[0] for q in poly) / len(poly)) + v * (sum(q[1] for q in poly) / len(poly))
                          + n1 * (max(d1, n1.dot(sum(p2, Vector()) / 3)) + 5e-4))
                ou = "aire_au_sol" if au_sol[i] and au_sol[j] else "aire_cachee" if cache(centre) else "aire"
                aires[ou] += aire
                if ou == "aire":
                    paires += 1
                    if len(exemples) < 5:
                        exemples.append({"objets": sorted({ob1, ob2}), "materiaux": sorted([m1, m2]),
                                         "aire": round(aire, 6), "normale": _arrondi(n1), "point": _arrondi(centre)})
    return {"aire": round(aires["aire"], 5), "paires": paires, "exemples": exemples,
            "aire_au_sol": round(aires["aire_au_sol"], 5), "aire_cachee": round(aires["aire_cachee"], 5),
            "aire_totale": round(sum(aires.values()), 5)}


def releve(objets, conversion, racine_ob=None):
    """Mesure une liste d'objets. conversion : point monde Blender -> repère du jeu.
    Sert à modelkit.mesures (scène de travail) et à measure.py (FBX réimporté)."""
    bpy.context.view_layer.update()
    tous_min, tous_max = [math.inf] * 3, [-math.inf] * 3
    sortie = {"objets": [], "vides": [], "os": []}
    materiaux = {}
    plans = []            # triangles en repère du jeu : (objet, matériau, normale sortante, distance, 3 points, coque)
    zero = Vector(conversion((0.0, 0.0, 0.0)))        # la conversion peut être un miroir (FBX relu) : il retourne les normales
    sens = 1.0 if Matrix([Vector(conversion(e)) - zero for e in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]).determinant() > 0 else -1.0
    total = 0
    for o in objets:
        monde = o.matrix_world
        pos = conversion(monde.translation)
        if o.type == "EMPTY":
            if o is not racine_ob:
                sortie["vides"].append({"nom": o.name, "position": _arrondi(pos)})
            continue
        if o.type == "ARMATURE":
            for os_ in o.data.bones:
                sortie["os"].append({
                    "nom": os_.name, "parent": os_.parent.name if os_.parent else None,
                    "tete": _arrondi(conversion(monde @ os_.head_local)),
                    "queue": _arrondi(conversion(monde @ os_.tail_local))})
            continue
        if o.type != "MESH":
            continue
        me = o.data
        pts = [conversion(monde @ v.co) for v in me.vertices]
        mini = [min(p[i] for p in pts) for i in range(3)]
        maxi = [max(p[i] for p in pts) for i in range(3)]
        tous_min = [min(a, b) for a, b in zip(tous_min, mini)]
        tous_max = [max(a, b) for a, b in zip(tous_max, maxi)]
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
        sortie["objets"].append({
            "nom": o.name,
            "parent": o.parent.name if o.parent else None,
            "triangles": triangles,
            "boite": {"min": _arrondi(mini), "max": _arrondi(maxi)},
            "origine": _arrondi(pos),
            "materiaux": [m.name for m in me.materials if m is not None],
            "echelle_appliquee": rot.angle < 1e-5 and all(abs(c - 1) < 1e-5 for c in ech),
            "aretes_ouvertes": ouvertes,            # 0 = maillage fermé
            "volume": round(volume, 5),             # négatif = normales vers l'intérieur
            "coins_normale_douteuse": douteux,      # 0 attendu
            "triangles_aire_nulle": nulles,         # 0 attendu (sommets alignés sur une face)
            "polygones_non_triangles": sum(1 for p in me.polygons if len(p.vertices) != 3),  # 0 : livré triangulé
        })
    if total:
        sortie["boite"] = {"min": _arrondi(tous_min), "max": _arrondi(tous_max),
                           "taille": _arrondi([b - a for a, b in zip(tous_min, tous_max)])}
    sortie["triangles"] = total
    sortie["coplanaires"] = _coplanaires(plans, tous_min[1] if total else 0.0)
    sortie["materiaux"] = [{"nom": n, "hex": h} for n, h in sorted(materiaux.items())]
    # Couleurs de la pièce (règle conseillée : 4 au plus, toutes de PALETTE). Un indicateur lumineux
    # (objet nommé Indicator*) ne compte pas.
    teintes = sorted({materiaux[m] for o in sortie["objets"] if not o["nom"].lower().startswith("indicator")
                      for m in o["materiaux"] if m in materiaux})
    sortie["couleurs"] = {"hors_indicateurs": teintes, "nombre": len(teintes),                # 4 au plus
                          "hors_palette": [h for h in teintes if h not in PALETTE.values()]}  # vide attendu
    return sortie


def mesures(racine_ob, id=None, lot=None, hypotheses=None):
    """JSON de mesures de la pièce, en repère du jeu et en mètres."""
    r = releve(descendants(racine_ob), vers_jeu, racine_ob)
    return {
        "id": id or racine_ob.name,
        "lot": lot,
        "blender": bpy.app.version_string.split()[0],
        "repere": "jeu : x droite, y haut, z sortie ; metres",
        "boite": r.get("boite"),
        "pivot": _arrondi(vers_jeu(racine_ob.matrix_world.translation)),
        "triangles": r["triangles"],
        "objets": r["objets"],
        "vides": r["vides"],
        "materiaux": r["materiaux"],
        "couleurs": r["couleurs"],
        "coplanaires": r["coplanaires"],
        "os": r["os"],
        "hypotheses": list(hypotheses or []),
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
        ancien, nom = o.data, o.data.name
        o.data = neuf
        bpy.data.meshes.remove(ancien)
        neuf.name = nom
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


def _normaliser(objets, angle_vif):
    """Modificateurs appliqués, maillage triangulé, lissage, échelle 1 et rotation 0 partout."""
    mailles = [o for o in objets if o.type == "MESH"]
    for o in mailles:
        if o.data.users > 1:
            o.data = o.data.copy()
    _appliquer([o for o in mailles if o.modifiers])   # les modificateurs de la pièce d'abord
    for o in mailles:
        limite = math.radians(o.get("angle_vif", angle_vif))
        bm = bmesh.new()
        bm.from_mesh(o.data)
        _trianguler(bm)
        for f in bm.faces:
            f.smooth = True
        for e in bm.edges:
            e.smooth = not (len(e.link_faces) == 2 and e.calc_face_angle(0.0) > limite)
        bm.to_mesh(o.data)
        bm.free()
        m = o.modifiers.new("normales", "WEIGHTED_NORMAL")   # faces plates nettes, arrondis doux
        m.keep_sharp = True
    _appliquer(mailles)
    monde = {o: o.matrix_world.copy() for o in objets}
    for o in objets:                       # parents d'abord (ordre de descendants())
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


def _demi_tour(objets):
    """Tourne toute la pièce d'un demi-tour autour de la verticale (exact, réversible)."""
    r = Matrix.Diagonal((-1.0, -1.0, 1.0, 1.0))
    for o in objets:
        o.location.x, o.location.y = -o.location.x, -o.location.y
        if o.type == "MESH":
            o.data.transform(r)
    bpy.context.view_layer.update()


def exporter_fbx(objets, chemin):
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
        o.select_set(o in objets)
    _demi_tour(objets)
    retablir = _chemins_courts()
    try:
        bpy.ops.export_scene.fbx(
            filepath=str(chemin), use_selection=True,
            object_types={"EMPTY", "MESH", "ARMATURE"},
            axis_forward="-Z", axis_up="Y", bake_space_transform=True,
            apply_unit_scale=True, apply_scale_options="FBX_SCALE_UNITS", global_scale=1.0,
            use_mesh_modifiers=True, mesh_smooth_type="OFF", use_tspace=False,
            add_leaf_bones=False, bake_anim=False, use_custom_props=False,
            path_mode="COPY", embed_textures=True)
    finally:
        retablir()
        _demi_tour(objets)
    poser_images(objets, chemin)
    erreurs = textures_fbx(objets, chemin)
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
    origine, compose = export_fbx_bin._gen_vid_path, export_fbx_bin.elem_props_compound

    def court(img, scene_data):
        nom = os.path.basename(origine(img, scene_data)[1])
        return nom, nom

    def compose_court(elem, nom, custom=False):
        poser = compose(elem, nom, custom)
        return lambda t, n, v, *a, **k: poser(t, n, os.path.basename(v) if n == b"ApplicationNativeFile" else v, *a, **k)
    export_fbx_bin._gen_vid_path, export_fbx_bin.elem_props_compound = court, compose_court

    def retablir():
        export_fbx_bin._gen_vid_path, export_fbx_bin.elem_props_compound = origine, compose
    return retablir


def images_des_materiaux(objets):
    """Noms des images que les matériaux des maillages utilisent (nœuds Image Texture)."""
    return sorted({n.image.name for o in objets if o.type == "MESH" for m in o.data.materials
                   if m is not None and m.node_tree is not None for n in m.node_tree.nodes
                   if n.type == "TEX_IMAGE" and n.image is not None})


def chemins_absolus_fbx(racine_fbx):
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
    images = [t for o in racine_fbx.elems if o.id == b"Objects"
              for e in o.elems if e.id in (b"Texture", b"Video") for t in absolus(e)]
    return {"images": images, "autres": [t for t in absolus(racine_fbx) if t not in images]}


def images_vides_fbx(racine_fbx):
    """Nœuds Video d'un FBX lu par parse_fbx sans image embarquée (contenu absent ou vide)."""
    vides = []
    for objs in (e for e in racine_fbx.elems if e.id == b"Objects"):
        for e in objs.elems:
            if e.id == b"Video":
                contenu = [c for c in e.elems if c.id == b"Content"]
                if not (contenu and contenu[0].props and len(contenu[0].props[0])):
                    vides.append(e.props[1].split(b"\x00")[0].decode("utf-8", "replace"))
    return vides


def images_voisines_fbx(racine_fbx, chemin):
    """Chaque image embarquée d'un FBX lu par parse_fbx doit avoir son PNG à côté du FBX, au nom
    écrit dans le FBX (RelativeFilename) et aux mêmes octets : Unity 6000.6 ne lie au matériau que
    ce fichier voisin (voir poser_images). Renvoie la liste des écarts."""
    dossier, ecarts = pathlib.Path(chemin).parent, []
    for objs in (e for e in racine_fbx.elems if e.id == b"Objects"):
        for e in (e for e in objs.elems if e.id == b"Video"):
            champ = {c.id: c.props[0] for c in e.elems if c.props}
            contenu, nom = champ.get(b"Content"), champ.get(b"RelativeFilename") or champ.get(b"Filename")
            if not contenu or not nom:
                continue                    # image non embarquée : images_vides_fbx le signale
            nom = os.path.basename(nom.decode("utf-8", "replace").replace("\\", "/"))
            voisin = dossier / nom
            if not voisin.is_file():
                ecarts.append("PNG absent à côté du FBX (Unity ne lie pas la texture) : " + nom)
            elif voisin.read_bytes() != bytes(contenu):
                ecarts.append("PNG voisin différent de l'image embarquée : " + nom)
    return ecarts


def _fichier_image(img):
    """Nom du fichier de l'image, celui que le FBX garde (voir _chemins_courts)."""
    return os.path.basename(bpy.path.abspath(img.filepath_raw or img.filepath))


def poser_images(objets, chemin):
    """Copie chaque image des matériaux à côté du FBX, sous le nom que le FBX garde.
    Unity 6000.6 ne lie pas au matériau l'image embarquée : il ne la trouve que si le PNG est
    dans le dossier du FBX (sinon la texture manque). L'embarquement
    reste, pour les autres outils."""
    dossier = pathlib.Path(chemin).parent
    for o in objets:
        if o.type != "MESH":
            continue
        for m in o.data.materials:
            if m is None or m.node_tree is None:
                continue
            for n in m.node_tree.nodes:
                if n.type != "TEX_IMAGE" or n.image is None:
                    continue
                img, cible = n.image, dossier / _fichier_image(n.image)
                source = pathlib.Path(bpy.path.abspath(img.filepath_raw or img.filepath))
                if img.packed_file is not None:
                    cible.write_bytes(img.packed_file.data)
                elif source.is_file():
                    if source.resolve() != cible.resolve():
                        shutil.copyfile(source, cible)
                else:
                    raise AssertionError("image sans fichier ni contenu : " + img.name)


def textures_fbx(objets, chemin):
    """Contrôle d'un FBX qu'on vient d'exporter : aucun chemin absolu (images ni en-tête), et chaque
    image des matériaux embarquée et posée à côté du FBX. Renvoie la liste des écarts."""
    from io_scene_fbx import parse_fbx
    racine, _ = parse_fbx.parse(str(chemin))
    absolus = chemins_absolus_fbx(racine)
    erreurs = ["chemin absolu : " + t for t in absolus["images"] + absolus["autres"]]
    vides = images_vides_fbx(racine)
    erreurs += ["image non embarquée : " + n for n in vides]
    pleines = sum(1 for o in racine.elems if o.id == b"Objects" for e in o.elems if e.id == b"Video") - len(vides)
    images = images_des_materiaux(objets)
    if pleines < len(images):
        erreurs.append("%d image(s) embarquée(s) pour %d dans les matériaux (%s)" % (pleines, len(images), ", ".join(images)))
    return erreurs + images_voisines_fbx(racine, chemin)


FOND = "#A8A29A"       # gris chaud, assez sombre pour détacher l'émail crème
VUES = {               # direction de l'objet vers la caméra, repère du jeu
    "face": (0.0, 0.0, 1.0),          # on regarde la face de sortie ; +x du jeu est à gauche
    "profil": (1.0, 0.0, 0.0),        # flanc droit ; la sortie est à droite de l'image
    "dessus": (0.0, 1.0, 0.0),        # sortie en haut de l'image, +x à droite
    "trois-quarts": (math.sin(math.radians(45)) * math.cos(math.radians(30)),
                     math.sin(math.radians(30)),
                     math.cos(math.radians(45)) * math.cos(math.radians(30))),
}


def rendus(dossier, objets=None, taille=1024, vues=None):
    """4 vues orthographiques à la même échelle dans <dossier>/rendus/ :
    face.png, profil.png, dessus.png, trois-quarts.png ; ou les vues données ({nom: direction de
    l'objet vers la caméra, repère du jeu})."""
    s = bpy.context.scene
    objets = [o for o in (objets or s.objects) if o.type == "MESH"]
    bpy.context.view_layer.update()
    pts = [o.matrix_world @ v.co for o in objets for v in o.data.vertices]
    mini = Vector([min(p[i] for p in pts) for i in range(3)])
    maxi = Vector([max(p[i] for p in pts) for i in range(3)])
    centre, rayon = (mini + maxi) / 2, (maxi - mini).length / 2

    s.render.resolution_x = s.render.resolution_y = taille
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
    fond.inputs[0].default_value = _lineaire(FOND)
    rayon_camera, melange, sortie_monde = (n.new("ShaderNodeLightPath"), n.new("ShaderNodeMixShader"),
                                           n.new("ShaderNodeOutputWorld"))
    liens.new(rayon_camera.outputs["Is Camera Ray"], melange.inputs[0])
    liens.new(lumiere.outputs[0], melange.inputs[1])
    liens.new(fond.outputs[0], melange.inputs[2])
    liens.new(melange.outputs[0], sortie_monde.inputs[0])
    s.world = monde

    cam = bpy.data.objects.new("camera_controle", bpy.data.cameras.new("camera_controle"))
    s.collection.objects.link(cam)
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 2 * rayon * 1.08
    cam.data.clip_start, cam.data.clip_end = 0.01, 4 * rayon + 10
    s.camera = cam
    soleil = bpy.data.objects.new("soleil_controle", bpy.data.lights.new("soleil_controle", "SUN"))
    s.collection.objects.link(soleil)
    soleil.data.energy, soleil.data.angle = 1.5, math.radians(25)
    soleil.parent = cam                      # la lumière vient du haut à gauche de chaque vue
    soleil.rotation_euler = (math.radians(-40), math.radians(-30), 0.0)
    sortie = pathlib.Path(dossier) / "rendus"
    sortie.mkdir(parents=True, exist_ok=True)
    fichiers = []
    for nom, direction in (vues or VUES).items():
        d = J(direction).normalized()
        cam.location = centre + d * (2 * rayon + 5)
        if nom == "dessus":
            cam.rotation_euler = (0.0, 0.0, 0.0)     # haut de l'image = +z du jeu
        else:
            cam.rotation_euler = (-d).to_track_quat("-Z", "Y").to_euler()
        s.render.filepath = str(sortie / (nom + ".png"))
        bpy.ops.render.render(write_still=True)
        fichiers.append(nom + ".png")
    bpy.data.objects.remove(soleil)
    bpy.data.objects.remove(cam)
    return fichiers


def livrer(racine_ob, id, dossier, rendus=False, hypotheses=None, lot=None, angle_vif=50):
    """Finit la pièce et écrit dans <dossier> : <id>.blend, <id>.fbx, mesures.json,
    et rendus/*.png si demandé. Applique lissage, modificateurs, échelle et rotation.
    angle_vif : au-delà de cet angle entre deux faces, l'arête reste vive (par objet :
    ob["angle_vif"] = 30)."""
    dossier = pathlib.Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    objets = descendants(racine_ob)
    _normaliser(objets, angle_vif)
    m = mesures(racine_ob, id, lot, hypotheses)
    bpy.context.preferences.filepaths.save_version = 0      # pas de fichier .blend1
    bpy.ops.wm.save_as_mainfile(filepath=str(dossier / (id + ".blend")), compress=True)
    exporter_fbx(objets, dossier / (id + ".fbx"))
    images = globals()["rendus"](dossier, objets) if rendus else []
    m["fichiers"] = {"blend": id + ".blend", "fbx": id + ".fbx", "rendus": images}
    (dossier / "mesures.json").write_text(json.dumps(m, indent=2, ensure_ascii=False) + "\n",
                                          encoding="utf-8")
    b = m["boite"]
    print("LIVRE %s : %s m, %d triangles, %d objets, %d vides" % (
        id, " x ".join("%.3f" % c for c in b["taille"]) if b else "-", m["triangles"],
        len(m["objets"]), len(m["vides"])))
    return m


def arguments(**options):
    """Lit ce qui suit « -- » : --rendus, plus une option par mot-clé (valeur par défaut
    donnée). Exemple : args = modelkit.arguments(taille="2x2") lit « -- --taille 3x2 »."""
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--rendus", action="store_true")
    for nom, defaut in options.items():
        p.add_argument("--" + nom, default=defaut, type=type(defaut))
    return p.parse_args(argv)


# ------------------------------------------------------------------ auto-test

def _autotest():
    import tempfile
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import measure

    scene_vide()
    r = racine("Test")
    boite("Bloc", (1.0, 2.0, 3.0), mat="ivory", parent=r)                 # 1 x 2 x 3 m, au sol
    boite("Plot", (0.2, 0.2, 0.2), centre=(0.7, 0.1, 1.7), mat="brass", parent=r)  # côté +x, +z
    cylindre("Axe", 0.1, 0.5, axe="z", base=(-0.3, 2.1, 0.0), mat="brown", parent=r)
    extruder("Fleche", [(-0.2, 0.0), (0.2, 0.0), (0.0, 0.3), (0.0, 0.1)], 0.1,
             base=(0.0, 2.0, 0.0), mat="dark_brown", parent=r)   # concave, sur le bloc
    plaque = maillage("Plaque", [(-0.1, 2.0, 1.0), (0.1, 2.0, 1.0), (0.1, 2.0, 1.2), (-0.1, 2.0, 1.2),
                                 (-0.1, 2.05, 1.0), (0.1, 2.05, 1.0), (0.1, 2.05, 1.2), (-0.1, 2.05, 1.2)],
                      [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)],
                      materiaux_faces=["cream", "pink", "cream", "cream", "cream", "cream"], parent=r)
    uv_plan(plaque)
    import math
    jante = anneau("Jante", [[(-0.3 + 0.03 * math.cos(v), 2.0 + (0.1 + 0.03 * math.sin(v)) * math.cos(u),
                               1.6 + (0.1 + 0.03 * math.sin(v)) * math.sin(u))
                              for v in (0, math.pi / 2, math.pi, 3 * math.pi / 2)]
                             for u in [i * math.pi / 4 for i in range(8)]], mat="brass", parent=r)
    duo = joindre([boite("A", (0.1, 0.1, 0.1), centre=(-0.3, 2.05, 1.3), mat="mint", parent=r),
                   boite("B", (0.1, 0.1, 0.1), centre=(-0.3, 2.05, 1.45), mat="red", parent=r)], "Duo")
    assert {p.material_index for p in duo.data.polygons} == {0, 1}, "joindre perd les matériaux"
    uvs = [tuple(round(c, 3) for c in d.uv) for d in plaque.data.uv_layers["UVMap"].data]
    assert len(plaque.data.materials) == 2 and min(uvs) == (0.0, 0.0) and max(uvs) == (1.0, 1.0), uvs
    vide("Repere", (0.25, 1.5, 1.0), parent=r)
    # dalle à sommet aligné au milieu d'un bord (x = 0) : dissous à la livraison, aucun éclat
    maillage("Dalle", [(-0.1, 2.0, 0.6), (0.0, 2.0, 0.6), (0.1, 2.0, 0.6), (0.1, 2.0, 0.8), (-0.1, 2.0, 0.8),
                       (-0.1, 2.04, 0.6), (0.0, 2.04, 0.6), (0.1, 2.04, 0.6), (0.1, 2.04, 0.8), (-0.1, 2.04, 0.8)],
             [(4, 3, 2, 1, 0), (5, 6, 7, 8, 9), (0, 1, 2, 7, 6, 5), (2, 3, 8, 7), (3, 4, 9, 8), (4, 0, 5, 9)],
             mat="sky_blue", parent=r)
    # faces coplanaires de même sens, deux matériaux : un patin posé à fleur du flanc +x du bloc
    patin = boite("Patin", (0.1, 0.2, 0.2), centre=(0.45, 1.0, -1.0), mat="pink", parent=r)
    # et deux cales de deux matériaux, dessus à 2 mm l'un de l'autre, noyées dans le bloc : enfoui, compté à part
    cales = [boite("Cale", (0.3, 0.5, 0.3), base=(0.0, 0.5, 0.0), rayon=0, mat="pink", parent=r),
             boite("Cale", (0.2, 0.398, 0.5), base=(0.0, 0.6, 0.0), rayon=0, mat="mint", parent=r)]
    fleur = releve(descendants(r), vers_jeu, r)["coplanaires"]
    assert 0.03 < fleur["aire"] <= 0.04, fleur     # face plate du patin (0,2 x 0,2 m moins ses arrondis) sur x = 0,5
    assert abs(fleur["aire_cachee"] - 0.2 * 0.3) < 1e-4 and fleur["aire_au_sol"] == 0, fleur   # dessus des cales, y = 1,0 et 0,998
    for ob in [patin] + cales:
        bpy.data.objects.remove(ob)
    with tempfile.TemporaryDirectory() as d:
        a = livrer(r, "Test", d, rendus=True)
        dalle = next(o for o in a["objets"] if o["nom"] == "Dalle")
        assert len(bpy.data.objects["Dalle"].data.vertices) == 8 and dalle["triangles"] == 12, dalle
        assert all(len(p.vertices) == 3 for o in descendants(r) if o.type == "MESH" for p in o.data.polygons)
        assert all((pathlib.Path(d) / "rendus" / f).stat().st_size > 2000 for f in a["fichiers"]["rendus"])
        b = measure.mesurer_fbx(pathlib.Path(d) / "Test.fbx")
    attendu = {"min": [-0.5, 0.0, -1.5], "max": [0.8, 2.2, 1.8]}
    erreurs = []
    for cle in ("min", "max"):
        for i in range(3):
            for nom, m in (("scene", a), ("fbx", b)):
                if abs(m["boite"][cle][i] - attendu[cle][i]) > 0.001:
                    erreurs.append("boite %s %s[%d] = %s, attendu %s" % (nom, cle, i, m["boite"][cle][i], attendu[cle][i]))
    for nom, m in (("scene", a), ("fbx", b)):
        v = {x["nom"]: x["position"] for x in m["vides"]}.get("Repere")
        if v is None or max(abs(p - q) for p, q in zip(v, (0.25, 1.5, 1.0))) > 0.001:
            erreurs.append("vide Repere %s = %s" % (nom, v))
        for o in m["objets"]:
            if (not o["echelle_appliquee"] or o["volume"] <= 0 or o["coins_normale_douteuse"]
                    or o["aretes_ouvertes"] or o["triangles_aire_nulle"]):
                erreurs.append("objet %s %s : %s" % (nom, o["nom"], o))
    for nom, m in (("scene", a), ("fbx", b)):
        if m["coplanaires"]["aire"] > 1e-4:
            erreurs.append("coplanaires %s : %s" % (nom, m["coplanaires"]))
    if a["triangles"] != b["triangles"]:
        erreurs.append("triangles %s / %s" % (a["triangles"], b["triangles"]))
    if not b["fbx"]["conforme"]:
        erreurs.append("réglages FBX : %s" % b["fbx"])
    if erreurs:
        print("AUTOTEST ECHEC\n  " + "\n  ".join(erreurs))
        sys.exit(1)
    print("AUTOTEST OK : %d triangles, boîte %s" % (a["triangles"], a["boite"]["taille"]))


if __name__ == "__main__":
    _autotest()
