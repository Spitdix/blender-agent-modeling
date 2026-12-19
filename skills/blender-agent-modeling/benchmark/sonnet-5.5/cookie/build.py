"""Chocolate chip cookie, 9 cm wide, ~1.9 cm tall with the chips. Pivot at the centre, on the ground. Chips on top."""
import math
import pathlib
import sys

import bpy

HERE = pathlib.Path(__file__).resolve().parent
LIB = next(p / "_lib" for p in HERE.parents if (p / "_lib" / "modelkit.py").is_file())
sys.path.insert(0, str(LIB))
import modelkit as mk  # noqa: E402

ID = "Cookie"
R = 0.045                                    # radius, 9 cm cookie (brief)
# dough profile (radius, height), metres: flat base, rounded rim, slightly domed top
DOUGH = [(0.0, 0.0), (0.036, 0.0), (0.0425, 0.0025), (0.0450, 0.0075), (0.0445, 0.0125),
         (0.0405, 0.0158), (0.030, 0.0172), (0.015, 0.0180), (0.0, 0.0183)]
# chips from the concept's top view: (x cm, z cm, scale), image centre (260, 765), radius 180 px = 4.5 cm
CHIPS = [(190, 636, 1.0), (300, 647, 1.15), (221, 690, 1.1), (372, 707, 1.05), (139, 713, 1.0), (299, 743, 1.1),
         (188, 756, 0.6), (240, 808, 1.1), (148, 806, 1.0), (369, 806, 1.05), (303, 857, 1.15), (209, 882, 1.1),
         (347, 879, 0.6), (302, 690, 0.45)]
CHIP = [(0.0, 0.0), (0.0048, 0.0), (0.0052, 0.0022), (0.0043, 0.0050), (0.0026, 0.0072), (0.0, 0.0085)]
ASSUMPTIONS = ["Size 9 cm / 1.2 cm dough thickness read from the concept's proportions.",
               "Cracks and crumbs: painted (not modeled). Dough outline wobbled by a fixed 3-lobe + 5-lobe formula."]


def top(rho):
    """Dough top surface height at radius rho (linear on the upper part of DOUGH)."""
    for (r0, h0), (r1, h1) in zip(DOUGH[4:], DOUGH[5:]):
        if r0 <= rho <= r1 and r1 > r0:
            return h0 + (h1 - h0) * (rho - r0) / (r1 - r0)
    return DOUGH[-1][1]


def build():
    mk.empty_scene()
    root = mk.root(ID)
    d = mk.lathe("Dough", DOUGH, vertices=36, mat="ochre", parent=root)
    for v in d.data.vertices:                                  # irregular outline, same on every vertex ring
        a = math.atan2(v.co.y, v.co.x)
        k = 1 + 0.025 * math.sin(3 * a + 1.0) + 0.015 * math.sin(5 * a + 0.3)
        v.co.x *= k
        v.co.y *= k
    for i, (px, py, s) in enumerate(CHIPS):
        x, z = (px - 260) / 180 * R, (765 - py) / 180 * R
        y = top(math.hypot(x, z)) - 0.0025                      # base sunk 2.5 mm in the dough
        chip = [(r * s, h * s) for r, h in CHIP]
        mk.lathe("Chip_%02d" % i, chip, center=(x, y, z), vertices=10, mat="dark_brown", parent=root)
    return root


if __name__ == "__main__":
    args = mk.cli_args()
    m = mk.deliver(build(), ID, folder=HERE, renders=args.renders, assumptions=ASSUMPTIONS)
    assert m["coplanar"]["area"] == 0, m["coplanar"]
    assert m["triangles"] < 5000
    assert all(o["open_edges"] == 0 and o["zero_area_triangles"] == 0 for o in m["objects"]), \
        [(o["name"], o["open_edges"], o["zero_area_triangles"]) for o in m["objects"] if o["open_edges"] or o["zero_area_triangles"]]
    b = m["bbox"]
    assert abs(b["min"][1]) < 0.001 and 0.085 < b["size"][0] < 0.095, b
    assert abs(b["min"][0] + b["max"][0]) < 0.004 and abs(b["min"][2] + b["max"][2]) < 0.004, b
