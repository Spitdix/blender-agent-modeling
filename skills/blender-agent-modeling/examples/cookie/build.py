"""Chocolate chip cookie, modelled from a generated concept sheet: a thick golden disc with a wobbly,
darker baked rim, a gently bumpy domed top, and teardrop chips half sunk into it.

    Blender -b --factory-startup --python-exit-code 1 --python build.py -- --renders

Real size (9 cm). Pivot: centre, on the ground. Everything is deterministic (sums of sines, golden angle).
"""
import math
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
LIB = next(p / "_lib" for p in HERE.parents if (p / "_lib" / "modelkit.py").is_file())
sys.path.insert(0, str(LIB))
import modelkit as mk  # noqa: E402

ID = "Cookie"
DIMS = {                     # metres, game axes (x right, y up, z forward)
    "radius": 0.045,
    "thickness": 0.016,      # at the rim
    "dome": 0.003,           # extra height at the centre
    "wobble": 0.04,          # rim irregularity, fraction of the radius
    "chips": 13,
    "chip_radius": 0.0045,
}
R, H, DOME = DIMS["radius"], DIMS["thickness"], DIMS["dome"]
SEG = 72                     # points around

# (radius fraction, height, on_top) from the centre of the bottom, out along the bottom, up the rim, over the top
PROFILE = [(0.0, 0.0, False), (0.88, 0.0, False), (0.97, 0.0015, False), (1.0, 0.005, False),
           (1.0, H - 0.005, False), (0.97, H - 0.0012, False), (0.88, H, True), (0.6, H + DOME * 0.6, True),
           (0.3, H + DOME * 0.9, True), (0.0, H + DOME, True)]


def wobble(a):
    """Radius factor around the rim: a baked cookie is never a perfect circle."""
    w = DIMS["wobble"]
    return 1 + w * (0.5 * math.sin(5 * a + 1.0) + 0.3 * math.sin(9 * a + 2.0) + 0.2 * math.sin(14 * a + 0.5))


def bump(f, a):
    """Small height variation on the top (f = radius fraction), zero at the rim."""
    return 0.0009 * math.sin(4 * a + 6 * f) * math.sin(math.pi * min(f / 0.88, 1.0))


def top_height(f, a):
    """Height of the top surface at radius fraction f and angle a (follows PROFILE)."""
    pts = [(ff, hh) for ff, hh, top in PROFILE if top][::-1]          # centre -> rim
    for (f0, h0), (f1, h1) in zip(pts, pts[1:]):
        if f0 <= f <= f1:
            return h0 + (h1 - h0) * (f - f0) / (f1 - f0) + bump(f, a)
    return H


def dough(root):
    """One closed mesh: a ring of SEG points per profile point, a single point at both poles."""
    verts, rings = [], []
    for f, h, top in PROFILE:
        if f == 0.0:
            rings.append([len(verts)])
            verts.append((0.0, h, 0.0))
            continue
        ring = []
        for k in range(SEG):
            a = 2 * math.pi * k / SEG
            r = R * f * wobble(a)
            ring.append(len(verts))
            verts.append((r * math.cos(a), h + (bump(f, a) if top else 0.0), r * math.sin(a)))
        rings.append(ring)
    faces, mats = [], []
    for j, (ra, rb) in enumerate(zip(rings, rings[1:])):
        mat = "tan" if PROFILE[j][2] or PROFILE[j + 1][2] and PROFILE[j][1] >= H else "ochre"
        for k in range(SEG):
            k1 = (k + 1) % SEG
            if len(ra) == 1:
                faces.append((ra[0], rb[k], rb[k1]))
            elif len(rb) == 1:
                faces.append((ra[k], rb[0], ra[k1]))
            else:
                faces.append((ra[k], rb[k], rb[k1], ra[k1]))
            mats.append(mat)
    return mk.mesh("Dough", verts, faces, face_materials=mats, parent=root)


def chip(name, x, z, cr, root):
    """Teardrop chip: lathed, flat bottom sunk 40 % into the dough, soft point on top."""
    h = cr * 1.5
    f = math.hypot(x, z) / R
    y = top_height(f, math.atan2(z, x)) - 0.4 * h
    prof = [(0.0, 0.0), (cr, 0.0), (cr * 0.97, 0.3 * h), (cr * 0.7, 0.65 * h), (cr * 0.25, 0.92 * h), (0.0, h)]
    return mk.lathe(name, prof, center=(x, y, z), vertices=10, mat="dark_brown", parent=root)


def build():
    mk.empty_scene()
    root = mk.root(ID)
    dough(root)
    golden = math.pi * (3 - math.sqrt(5))
    for i in range(DIMS["chips"]):              # sunflower spiral: even spread, no randomness
        r = 0.035 * math.sqrt((i + 0.6) / DIMS["chips"])
        a = i * golden
        cr = DIMS["chip_radius"] * (0.75 + 0.5 * ((i * 7) % 5) / 4)
        chip("Chip_%02d" % i, r * math.cos(a), r * math.sin(a), cr, root)
    return root


if __name__ == "__main__":
    args = mk.cli_args()
    m = mk.deliver(build(), ID, folder=HERE, renders=args.renders, sharp_angle=60)
    sx, sy, sz = m["bbox"]["size"]
    assert 2 * R * 0.95 < sx < 2 * R * 1.1 and 2 * R * 0.95 < sz < 2 * R * 1.1, m["bbox"]
    assert m["bbox"]["min"][1] == 0.0, m["bbox"]
    assert m["coplanar"]["area"] == 0 and m["colors"]["count"] == 3, (m["coplanar"], m["colors"])
