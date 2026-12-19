"""Cookie: chocolate chip cookie, about 9 cm across, domed top, rounded rim, chips sitting in the dough.

    Blender -b --factory-startup --python-exit-code 1 --python build.py -- --renders

Pivot: centre of the cookie, on the ground.
"""
import math
import pathlib
import sys

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
LIB = next(p / "_lib" for p in HERE.parents if (p / "_lib" / "modelkit.py").is_file())
sys.path.insert(0, str(LIB))
import measure   # noqa: E402
import modelkit as mk  # noqa: E402

ID = "Cookie"
# Half profile of the dough (radius, height), metres: 9 cm across (brief), ~1.6 cm thick
# (concept side view: height about 1/6 of the width, chips included).
RIM_R, RIM_C = 0.0065, 0.0385     # rounded rim: arc of radius RIM_R around (RIM_C, RIM_R)
PROFILE = ([(0.0, 0.0)]
           + [(round(RIM_C + RIM_R * math.cos(math.radians(a)), 6), round(RIM_R + RIM_R * math.sin(math.radians(a)), 6))
              for a in (-90, -60, -30, 0, 30, 60)]
           + [(0.036, 0.0142), (0.025, 0.0154), (0.012, 0.016), (0.0, 0.0162)])
TOP_FROM = 5          # profile points from here on are the top of the cookie (lighter colour)
# Chips, (x, z, size) in metres, read off the concept's top view (scale 0.25 mm per pixel).
CHIPS = [(-0.017, 0.032, 1.0), (0.010, 0.030, 1.1), (-0.010, 0.019, 1.1), (-0.030, 0.013, 1.0),
         (0.029, 0.014, 1.0), (0.010, 0.006, 1.1), (-0.017, -0.002, 1.0), (-0.004, -0.011, 1.0),
         (0.028, -0.010, 1.0), (-0.028, -0.010, 1.0), (0.011, -0.023, 1.0), (-0.012, -0.029, 1.0),
         (0.023, -0.028, 0.7), (0.040, 0.003, 0.7), (0.011, 0.019, 0.6), (-0.020, 0.008, 0.6),
         (0.022, 0.025, 0.6)]
CHIP = [(0.0, -0.0025), (0.0036, -0.0025), (0.0038, 0.0), (0.0033, 0.0015), (0.0022, 0.0028),
        (0.0009, 0.0038), (0.0, 0.0042)]     # radius, height above the dough
ASSUMPTIONS = [
    "Thickness 1.6 cm and chip size 7 mm read off the concept; diameter 9 cm from the brief.",
    "Cracks and crumb texture: painted detail, not modelled. Chips are kept (the cookie's defining feature) though under the 5 cm thinnest-part rule, which does not fit a 9 cm object.",
    "Outline and top lumps made irregular by fixed sums of sines, so the build is reproducible.",
]


def wobble(theta):
    """Radial factor of the irregular outline."""
    return 1 + 0.018 * math.sin(3 * theta + 0.7) + 0.012 * math.sin(5 * theta + 2.1) + 0.006 * math.sin(9 * theta)


def top_height(r):
    """Height of the dough's top at radius r (linear between profile points)."""
    top = PROFILE[TOP_FROM - 1:][::-1]           # from the centre outward
    for (r0, h0), (r1, h1) in zip(top, top[1:]):
        if r0 <= r <= r1:
            return h0 + (h1 - h0) * (r - r0) / (r1 - r0)
    return top[-1][1]


def build():
    mk.empty_scene()
    root = mk.root(ID)
    body = mk.lathe("Dough", PROFILE, vertices=48, mat="ochre", parent=root)
    me = body.data
    me.materials.append(mk.mat("tan"))
    for v in me.vertices:                         # Blender axes: z is up
        f = wobble(math.atan2(v.co.y, v.co.x))
        v.co.x *= f
        v.co.y *= f
    top_z = PROFILE[TOP_FROM][1] - 1e-6
    for p in me.polygons:
        p.material_index = 1 if min(me.vertices[i].co.z for i in p.vertices) >= top_z else 0
    for v in me.vertices:                         # soft lumps on the top, bottom stays flat
        v.co.z += 0.0006 * (v.co.z / 0.0162) * math.sin(v.co.x * 260 + 1.0) * math.cos(v.co.y * 210)

    chips = []
    for n, (x, z, s) in enumerate(CHIPS):
        r = math.hypot(x, z)
        y = top_height(r / wobble(math.atan2(z, x)))    # Blender y = game z
        chips.append(mk.lathe("Chip_%d" % n, [(a * s, b * s) for a, b in CHIP], vertices=12,
                              center=(x, y, z), mat="dark_brown", parent=root))
    mk.set_origin(mk.join(chips, "Chips"), (0.0, 0.0, 0.0))
    return root


if __name__ == "__main__":
    args = mk.cli_args()
    m = mk.deliver(build(), ID, folder=HERE, renders=args.renders, assumptions=ASSUMPTIONS)
    sx, sy, sz = m["bbox"]["size"]
    assert 0.085 < sx < 0.095 and 0.085 < sz < 0.095 and 0.015 < sy < 0.025, m["bbox"]
    assert abs(m["bbox"]["min"][1]) < 1e-6 and m["pivot"] == [0.0, 0.0, 0.0], m["bbox"]
    assert all(abs(a + b) < 0.004 for a, b in zip(m["bbox"]["min"][::2], m["bbox"]["max"][::2])), m["bbox"]
    assert m["triangles"] < 5000, m["triangles"]
    assert m["coplanar"]["area"] == 0, m["coplanar"]
    assert sorted(o["name"] for o in m["objects"]) == ["Chips", "Dough"], m["objects"]
    bad = [o["name"] for o in m["objects"] if o["open_edges"] or o["zero_area_triangles"]]
    assert not bad, bad
    f = measure.measure_fbx(HERE / (ID + ".fbx"))
    assert f["coplanar"]["area"] == 0 and f["triangles"] == m["triangles"], (f["coplanar"], f["triangles"])
    assert not [o["name"] for o in f["objects"] if o["open_edges"] or o["zero_area_triangles"]]
