"""Chocolate chip cookie at real size (9 cm), from cookie-concept.png.

One closed skin for the dough, built ring by ring: irregular outline, rounded edge, flat lumpy top, darker
baked rim. Cracks are rows of narrow faces of that skin, darker and 0.4 mm lower: two wavy rings and a few
radial lines, so no face lies over another. The chips are small lathes sunk 3 mm into the dough, placed as
on the concept's top view.
"""
import math
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
LIB = next(p / "_lib" for p in HERE.parents if (p / "_lib" / "modelkit.py").is_file())
sys.path.insert(0, str(LIB))
sys.dont_write_bytecode = True     # nothing is written outside this folder, not even _lib/__pycache__
import measure  # noqa: E402
import modelkit as mk  # noqa: E402

ID = "Cookie"
DIMS = {  # metres
    "diameter": 0.09,        # brief: about 9 cm (width along x)
    "height": 0.014,         # dough, before lumps: concept side views, about 1/6 of the diameter
    "equator": 0.006,        # height of the widest point: thick round edge, as on the concept's side views
    "lump": 0.0009,          # amplitude of the lumps on top
    "chip_radius": 0.005,    # concept top view: 40 px for a 356 px cookie
    "chip_height": 0.0045,   # above the dough: half sunk, as on the concept
}
# Chips read on the concept's top view: (x, z) in cookie radii (x right, z up the image), size factor.
CHIPS = [
    (-0.38, 0.72, 1.00), (0.24, 0.66, 1.05), (-0.21, 0.42, 1.00), (0.65, 0.32, 1.00), (-0.66, 0.30, 0.95),
    (0.22, 0.13, 1.05), (-0.62, -0.22, 1.00), (-0.10, -0.24, 1.00), (0.62, -0.23, 0.95), (0.25, -0.51, 1.05),
    (-0.27, -0.66, 1.00),
    (-0.39, 0.04, 0.50), (0.50, -0.65, 0.55), (0.90, 0.07, 0.45), (0.26, 0.42, 0.40),      # small ones
]
CHIP_PROFILE = [(0.9, -0.7), (1.0, 0.1), (0.92, 0.4), (0.68, 0.72), (0.32, 0.93), (0.0, 1.05)]   # (radius, height), in chip sizes
ASSUMPTIONS = [
    "Real size: the 5 cm minimum thickness of the starter conventions does not apply to a 9 cm cookie.",
    "Cracks are 1 mm wide faces in the rim colour, on two wavy rings and seven radial lines: the concept's exact crack map is not copied.",
    "Crumbs of the concept are under 1 mm: not modelled.",
    "No front: the concept's top view is read with its top toward +z.",
]

SEGMENTS = 64
UNDER = (0.80, 0.88, 0.95, 0.99)                         # rings of the bottom edge, as fractions of the outline
# Rings of the top: (fraction of the outline, wave amplitude, wave phase). The two close pairs are the ring cracks.
RINGS = [(0.995, 0, 0), (0.975, 0, 0), (0.94, 0, 0), (0.88, 0, 0), (0.80, 0, 0), (0.68, 0.05, 1.0), (0.66, 0.05, 1.0),
         (0.50, 0, 0), (0.36, 0.05, 3.0), (0.34, 0.05, 3.0), (0.18, 0, 0)]
RIM, RING_A, RING_B = len(UNDER) + 3, len(UNDER) + 6, len(UNDER) + 9     # bands: last of the rim, the two ring cracks
# Radial cracks: (angle, first band, band after the last).
CRACKS = [(0.35, RING_A - 2, RING_A), (1.30, RING_A + 1, RING_B), (2.20, RING_A - 2, RING_A), (3.05, RING_A + 1, RING_B),
          (4.00, RING_A - 2, RING_B), (4.90, RING_A + 1, RING_B), (5.75, RING_A - 2, RING_A)]
CRACK_WIDTH, CRACK_DEPTH = 0.027, 0.0004        # radians (0.8 mm at two thirds of the radius), metres


def outline(theta):
    """Irregular outline, in mean radii."""
    return 1 + 0.03 * math.sin(2 * theta + 0.6) + 0.02 * math.sin(3 * theta + 1.9) + 0.012 * math.sin(5 * theta + 0.4)


_even = [2 * math.pi * i / SEGMENTS for i in range(SEGMENTS)]
_xs = [outline(t) * math.cos(t) for t in _even]
R0 = DIMS["diameter"] / (max(_xs) - min(_xs))             # mean radius that gives the diameter along x
# Mesh angles: even, except around each radial crack, which is one narrow segment.
ANGLES = sorted([t for t in _even if not any(c - 0.04 < t < c + CRACK_WIDTH + 0.04 for c, _, _ in CRACKS)]
                + [a for c, _, _ in CRACKS for a in (c, c + CRACK_WIDTH)])


def top(x, z):
    """Height of the top of the dough above (x, z)."""
    f = min(math.hypot(x, z) / (R0 * outline(math.atan2(z, x))), 1.0)
    lumps = math.sin(140 * x + 1.0) * math.cos(120 * z + 0.4) + 0.6 * math.sin(230 * z + 2.1) * math.cos(190 * x)
    return (DIMS["equator"] + (DIMS["height"] - DIMS["equator"]) * (1 - f ** 5) ** 0.4       # flat top, round shoulder
            + DIMS["lump"] * lumps * (1 - f * f))


def dough(root):
    def under(f):          # quarter round from the flat bottom up to the widest point
        y = DIMS["equator"] * (1 - math.sqrt(1 - ((f - UNDER[0]) / (1 - UNDER[0])) ** 2))
        return lambda x, z: y
    rings = [(f, 0, 0, under(f)) for f in UNDER] + [(1.0, 0, 0, top)] + [(f, a, p, top) for f, a, p in RINGS]
    verts, faces, mats, sunk = [(0.0, 0.0, 0.0)], [], [], set()
    for f, wave, phase, height in rings:
        for t in ANGLES:
            t += 0.08 * math.sin(8 * f + 3 * t)            # the radial mesh lines wander
            r = (f + wave * (0.6 * math.sin(3 * t + phase) + 0.4 * math.sin(5 * t + 2.5 * phase))) * R0 * outline(t)
            x, z = r * math.cos(t), r * math.sin(t)
            verts.append((x, height(x, z), z))
    verts.append((0.0, top(0.0, 0.0), 0.0))
    n, last = len(ANGLES), len(verts) - 1
    radial = {ANGLES.index(c): range(k0, k1) for c, k0, k1 in CRACKS}
    for i, t in enumerate(ANGLES):
        j = (i + 1) % n
        faces.append((0, 1 + i, 1 + j))
        mats.append("ochre")
        for k in range(len(rings) - 1):
            a, b = 1 + k * n, 1 + (k + 1) * n
            faces.append((a + i, a + j, b + j, b + i))
            crack = (k in radial.get(i, ()) or (k == RING_A and math.sin(4 * t + 0.7) < 0.75)
                     or (k == RING_B and math.sin(3 * t + 2.0) < 0.8))      # the ring cracks have gaps
            if crack:
                sunk.update(faces[-1])
            mats.append("ochre" if crack or k < RIM else "tan")
        a = 1 + (len(rings) - 1) * n
        faces.append((last, a + i, a + j))
        mats.append("tan")
    for v in sunk:
        verts[v] = (verts[v][0], verts[v][1] - CRACK_DEPTH, verts[v][2])
    return mk.mesh("Dough", verts, faces, face_materials=mats, parent=root)


def build():
    mk.empty_scene()
    root = mk.root(ID)
    dough(root)
    chips = []
    for x, z, size in CHIPS:
        x, z = x * R0, z * R0
        r, h = DIMS["chip_radius"] * size, DIMS["chip_height"] * size
        chips.append(mk.lathe("Chip", [(pr * r, ph * h) for pr, ph in CHIP_PROFILE], center=(x, top(x, z), z),
                              vertices=14 if size > 0.6 else 8, mat="dark_brown", parent=root))
    mk.set_origin(mk.join(chips, "Chips"), (0, 0, 0))
    return root


def check(m, source):
    box = m["bbox"]
    assert m["pivot"] == [0, 0, 0] and abs(box["min"][1]) < 1e-4, (source, m["pivot"], box)
    assert abs(box["size"][0] - DIMS["diameter"]) < 1e-3 and abs(box["size"][2] - DIMS["diameter"]) < 5e-3, (source, box)
    assert 0.015 < box["size"][1] < 0.022, (source, box)
    assert all(abs(box["min"][i] + box["max"][i]) < 4e-3 for i in (0, 2)), (source, box)     # pivot at the centre, 2 mm
    assert m["triangles"] < 5000, (source, m["triangles"])
    assert m["coplanar"]["area"] == 0, (source, m["coplanar"])
    assert m["colors"]["count"] <= 4 and not m["colors"]["off_palette"], (source, m["colors"])
    assert [o["name"] for o in m["objects"]] == ["Chips", "Dough"], (source, m["objects"])
    for o in m["objects"]:
        assert o["open_edges"] == 0 and o["zero_area_triangles"] == 0 and o["volume"] > 0, (source, o)


if __name__ == "__main__":
    args = mk.cli_args()
    check(mk.deliver(build(), ID, folder=HERE, renders=args.renders, assumptions=ASSUMPTIONS), "scene")
    check(measure.measure_fbx(HERE / (ID + ".fbx")), "fbx")     # only the re-read sees what the export changed
