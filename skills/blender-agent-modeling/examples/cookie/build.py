"""Chocolate chip cookie: a lathed disc with a rounded rim and a slightly domed top, and chips half sunk in it.

    Blender -b --factory-startup --python-exit-code 1 --python build.py -- --renders

Real size (8 cm). Pivot: centre, on the ground.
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
    "radius": 0.04,
    "thickness": 0.012,      # at the rim
    "dome": 0.002,           # extra height at the centre
    "chips": 11,
    "chip_radius": 0.0045,
}
R, H, DOME = DIMS["radius"], DIMS["thickness"], DIMS["dome"]

# (radius, height) from the centre of the bottom, out along the bottom, up the rim, back over the top
PROFILE = [(0.0, 0.0), (R - 0.004, 0.0), (R - 0.0012, 0.0008), (R, 0.003), (R, H - 0.004),
           (R - 0.0012, H - 0.0008), (R - 0.004, H), (R * 0.5, H + DOME * 0.75), (0.0, H + DOME)]


def top_height(r):
    """Height of the top surface at distance r from the axis (follows PROFILE)."""
    pts = [(rr, hh) for rr, hh in PROFILE if hh >= H - 1e-9][::-1]     # centre -> rim
    for (r0, h0), (r1, h1) in zip(pts, pts[1:]):
        if r0 <= r <= r1:
            return h0 + (h1 - h0) * (r - r0) / (r1 - r0)
    return H


def build():
    mk.empty_scene()
    root = mk.root(ID)
    mk.lathe("Dough", PROFILE, vertices=48, mat="tan", parent=root)
    golden = math.pi * (3 - math.sqrt(5))
    for i in range(DIMS["chips"]):              # sunflower spiral: even spread, no randomness
        r = 0.031 * math.sqrt((i + 0.5) / DIMS["chips"])
        a = i * golden
        x, z = r * math.cos(a), r * math.sin(a)
        cr = DIMS["chip_radius"] * (0.8 + 0.4 * ((i * 7) % 5) / 4)
        mk.cylinder("Chip_%02d" % i, cr, 0.006, base=(x, top_height(r) - 0.0025, z), top_radius=cr * 0.45,
                    vertices=8, mat="dark_brown", parent=root)
    return root


if __name__ == "__main__":
    args = mk.cli_args()
    m = mk.deliver(build(), ID, folder=HERE, renders=args.renders, sharp_angle=60)
    sx, sy, sz = m["bbox"]["size"]
    assert abs(sx - 2 * R) < 1e-3 and abs(sz - 2 * R) < 1e-3, m["bbox"]
    assert m["bbox"]["min"][1] == 0.0, m["bbox"]
    assert m["coplanar"]["area"] == 0 and m["colors"]["count"] == 2, (m["coplanar"], m["colors"])
