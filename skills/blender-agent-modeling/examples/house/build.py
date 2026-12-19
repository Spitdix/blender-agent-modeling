"""Small house: gable walls, two roof slabs, ridge, chimney, door and windows.

    Blender -b --factory-startup --python-exit-code 1 --python build.py -- --renders

Front (door) faces +Z. Pivot: centre of the footprint, on the ground.
"""
import math
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
LIB = next(p / "_lib" for p in HERE.parents if (p / "_lib" / "modelkit.py").is_file())
sys.path.insert(0, str(LIB))
import modelkit as mk  # noqa: E402

ID = "House"
DIMS = {                    # metres, game axes (x right, y up, z forward)
    "width": 4.0,           # x
    "depth": 3.0,           # z
    "eave": 2.6,            # height of the side walls
    "ridge": 3.9,           # height of the gable top
    "roof_thickness": 0.12,
    "overhang": 0.3,        # roof beyond the walls, along the slope and at the gables
}
W, D, EAVE, RIDGE = DIMS["width"], DIMS["depth"], DIMS["eave"], DIMS["ridge"]
T, OVER = DIMS["roof_thickness"], DIMS["overhang"]


def roof_slab(name, side, root):
    """One roof slab, lying on the gable slope of the walls, from the ridge to past the eave."""
    run, rise = W / 2, RIDGE - EAVE
    length = math.hypot(run, rise)
    u = (side * run / length, -rise / length)          # down the slope
    n = (side * rise / length, run / length)           # outward normal of the slope
    top = (0.0, RIDGE)
    low = (top[0] + (length + OVER) * u[0], top[1] + (length + OVER) * u[1])
    outline = [top, low, (low[0] + T * n[0], low[1] + T * n[1]), (top[0] + T * n[0], top[1] + T * n[1])]
    z0, z1 = -D / 2 - OVER, D / 2 + OVER
    verts = [(x, y, z0) for x, y in outline] + [(x, y, z1) for x, y in outline]
    faces = [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]
    return mk.mesh(name, verts, faces, mat="red", parent=root)


def build():
    mk.empty_scene()
    root = mk.root(ID)
    # walls and gables in one extrusion: a pentagon in the (x, y) plane, along z
    mk.extrude("Walls", [(-W / 2, 0), (W / 2, 0), (W / 2, EAVE), (0, RIDGE), (-W / 2, EAVE)],
               D, axis="z", base=(0, 0, -D / 2), radius=0.03, mat="cream", parent=root)
    roof_slab("Roof_L", -1, root)
    roof_slab("Roof_R", 1, root)
    mk.cylinder("Ridge", 0.1, D + 2 * OVER + 0.1, axis="z", center=(0, RIDGE + T, 0), mat="brown", parent=root)
    mk.box("Chimney", (0.45, 1.3, 0.45), base=(1.1, 2.9, -0.6), radius=0.03, mat="brown", parent=root)
    # door and windows stand 4 cm proud of the walls: no coplanar faces
    mk.box("Door", (0.9, 1.9, 0.08), base=(-0.9, 0, D / 2), radius=0.02, mat="brown", parent=root)
    mk.box("Window_F", (0.9, 0.8, 0.08), base=(0.9, 1.0, D / 2), radius=0.02, mat="sky_blue", parent=root)
    mk.box("Window_L", (0.08, 0.8, 0.9), base=(-W / 2, 1.0, 0), radius=0.02, mat="sky_blue", parent=root)
    mk.box("Window_R", (0.08, 0.8, 0.9), base=(W / 2, 1.0, 0), radius=0.02, mat="sky_blue", parent=root)
    mk.empty("Door_Point", (-0.9, 0, D / 2 + 0.5), parent=root)    # where a character enters
    return root


if __name__ == "__main__":
    args = mk.cli_args()
    m = mk.deliver(build(), ID, folder=HERE, renders=args.renders)
    sx, sy, sz = m["bbox"]["size"]
    assert abs(sx - (W + 0.08 + 2 * OVER * W / 2 / math.hypot(W / 2, RIDGE - EAVE))) < 0.3, m["bbox"]
    assert m["bbox"]["min"][1] == 0.0 and sz >= D + 2 * OVER, m["bbox"]
    assert m["triangles"] <= 1500, m["triangles"]
    assert m["coplanar"]["area"] == 0, m["coplanar"]
    assert m["colors"]["count"] <= 4, m["colors"]
