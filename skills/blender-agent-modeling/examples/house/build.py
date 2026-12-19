"""House with an attached garage, modelled from a generated concept sheet (front, side, top, three-quarter).

    Blender -b --factory-startup --python-exit-code 1 --python build.py -- --renders

Main house: gable facing the front (+Z), ridge along z. Garage on the right of the front view (-x),
lower, with its ridge along x and its gable on the outer side. Pivot: centre of the footprint, on the ground.
"""
import math
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
LIB = next(p / "_lib" for p in HERE.parents if (p / "_lib" / "modelkit.py").is_file())
sys.path.insert(0, str(LIB))
import modelkit as mk  # noqa: E402

ID = "House"
# Dimensions read from the concept sheet (main house width taken as 6 m, the rest in proportion).
DIMS = {                   # metres, game axes (x right, y up, z forward)
    "main": (6.0, 7.0),    # width x, depth z
    "main_eave": 3.2,
    "main_ridge": 6.2,     # 45° roof
    "garage": (3.7, 5.0),  # width x, depth z
    "garage_eave": 2.6,
    "garage_ridge": 4.4,
    "garage_setback": 0.3, # garage front behind the house front
    "roof_thickness": 0.25,
    "overhang": 0.4,
    "plinth": 0.35,
}
MW, MD = DIMS["main"]
GW, GD = DIMS["garage"]
X_MIN = -(MW + GW) / 2           # outer side of the garage
X_JOIN = X_MIN + GW              # garage / house wall
MX = X_JOIN + MW / 2             # centre of the main house
GZ = MD / 2 - DIMS["garage_setback"] - GD / 2   # centre of the garage in z
T, OV = DIMS["roof_thickness"], DIMS["overhang"]


def slab(name, axis, centre, eave, ridge, half, extent, side, root, mat="red"):
    """One roof slab lying on a gable slope. axis "z": the slope runs in x, the slab extends along z;
    axis "x": the slope runs in z, the slab extends along x. centre = ridge position across the slope,
    half = half-width of the wall under it, extent = (start, end) along the ridge, side = -1 or +1."""
    run, rise = half, ridge - eave
    length = math.hypot(run, rise)
    u = (side * run / length, -rise / length)
    n = (side * rise / length, run / length)
    top = (centre, ridge)
    low = (top[0] + (length + OV) * u[0], top[1] + (length + OV) * u[1])
    outline = [top, low, (low[0] + T * n[0], low[1] + T * n[1]), (top[0] + T * n[0], top[1] + T * n[1])]
    def p(a, y, e):
        return (a, y, e) if axis == "z" else (e, y, a)
    verts = [p(a, y, extent[0]) for a, y in outline] + [p(a, y, extent[1]) for a, y in outline]
    faces = [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]
    return mk.mesh(name, verts, faces, mat=mat, parent=root)


def window(name, centre, facing, root):
    """Ivory frame with a light blue pane standing 3 cm in front of it. facing: "z" or "x"."""
    x, y, z = centre
    if facing == "z":
        mk.box(name + "_Frame", (1.1, 1.25, 0.08), base=(x, y - 0.625, z), radius=0.02, mat="ivory", parent=root)
        mk.box(name, (0.85, 1.0, 0.14), base=(x, y - 0.5, z), radius=0.02, mat="sky_blue", parent=root)
    else:
        mk.box(name + "_Frame", (0.08, 1.25, 1.1), base=(x, y - 0.625, z), radius=0.02, mat="ivory", parent=root)
        mk.box(name, (0.14, 1.0, 0.85), base=(x, y - 0.5, z), radius=0.02, mat="sky_blue", parent=root)


def build():
    mk.empty_scene()
    root = mk.root(ID)
    E, Rg = DIMS["main_eave"], DIMS["main_ridge"]
    e, rg = DIMS["garage_eave"], DIMS["garage_ridge"]
    # 1. main house: one pentagon (front gable) extruded along z, on a plinth
    mk.extrude("Walls", [(MX - MW / 2, 0), (MX + MW / 2, 0), (MX + MW / 2, E), (MX, Rg), (MX - MW / 2, E)],
               MD, axis="z", base=(0, 0, -MD / 2), radius=0.04, mat="cream", parent=root)
    mk.box("Plinth", (MW + 0.1, DIMS["plinth"], MD + 0.1), base=(MX, 0, 0), radius=0.02, mat="tan", parent=root)
    # 2. main roof and chimney
    for s, nm in ((-1, "Roof_L"), (1, "Roof_R")):
        slab(nm, "z", MX, E, Rg, MW / 2, (-MD / 2 - OV, MD / 2 + OV), s, root)
    mk.cylinder("Ridge", 0.16, MD + 2 * OV + 0.1, axis="z", center=(MX, Rg + T * 1.1, 0), mat="red", parent=root)
    cx = MX - 1.4
    mk.box("Chimney", (0.75, 2.4, 0.75), base=(cx, Rg - 1.6, -0.8), radius=0.03, mat="orange", parent=root)
    mk.box("Chimney_Cap", (0.95, 0.18, 0.95), base=(cx, Rg + 0.8, -0.8), radius=0.03, mat="orange", parent=root)
    # 3. garage: a pentagon (side gable) extruded along x, buried 0.2 m into the house wall
    zf, zb = GZ + GD / 2, GZ - GD / 2
    mk.extrude("Garage", [(0, zb), (0, zf), (e, zf), (rg, GZ), (e, zb)], GW + 0.2, axis="x",
               base=(X_MIN, 0, 0), radius=0.04, mat="cream", parent=root)
    mk.box("Garage_Plinth", (GW + 0.05, DIMS["plinth"], GD + 0.1), base=(X_MIN + GW / 2 - 0.025, 0, GZ),
           radius=0.02, mat="tan", parent=root)
    for s, nm in ((-1, "Garage_Roof_B"), (1, "Garage_Roof_F")):
        slab(nm, "x", GZ, e, rg, GD / 2, (X_MIN - OV, X_JOIN + 0.3), s, root)
    # 4. openings, all standing proud of the walls: no coplanar faces
    fz = MD / 2
    mk.box("Door", (1.0, 2.1, 0.16), base=(MX, DIMS["plinth"], fz), radius=0.02, mat="brown", parent=root)
    mk.box("Step", (1.6, 0.2, 0.6), base=(MX, 0, fz + 0.3), radius=0.02, mat="tan", parent=root)
    window("Window_FL", (MX + 1.7, 1.9, fz), "z", root)
    window("Window_FR", (MX - 1.7, 1.9, fz), "z", root)
    window("Window_S1", (X_JOIN + MW, 1.9, 1.5), "x", root)
    window("Window_S2", (X_JOIN + MW, 1.9, -1.5), "x", root)
    gx = X_MIN + GW / 2
    mk.box("Garage_Door", (2.7, 2.2, 0.16), base=(gx, 0, zf), radius=0.02, mat="ivory", parent=root)
    for i in range(1, 5):                       # sectional door: four grooves standing 1 cm proud
        mk.box("Garage_Groove_%d" % i, (2.5, 0.05, 0.18), base=(gx, 0.44 * i, zf), mat="steel_grey", parent=root)
    mk.empty("Door_Point", (MX, 0, fz + 1.0), parent=root)        # where a character enters
    mk.empty("Garage_Point", (X_MIN + GW / 2, 0, zf + 1.5), parent=root)
    return root


if __name__ == "__main__":
    args = mk.cli_args()
    m = mk.deliver(build(), ID, folder=HERE, renders=args.renders)
    sx, sy, sz = m["bbox"]["size"]
    assert m["bbox"]["min"][1] == 0.0, m["bbox"]
    assert sx < MW + GW + 2 * OV + 0.3 and sz < MD + 2 * OV + 0.4, m["bbox"]   # roof edge thickness, front step
    assert m["triangles"] <= 3000, m["triangles"]
    assert m["coplanar"]["area"] == 0, m["coplanar"]
    assert m["colors"]["count"] <= 8, m["colors"]
