"""House: small one-storey house with an attached single-car garage on its +x side.

    Blender -b --factory-startup --python-exit-code 1 --python build.py -- --renders

Main house: gable facing the front (+z), ridge along z, front door between two windows.
Garage on the -x side (right of the front view): set back a little, ridge along x, gable on the -x end, roof running into the main roof.
Pivot: centre of the walls' footprint, on the ground. Door_0: on the front step, at the door.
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

ID = "House"
DIMS = {                        # metres, game axes; proportions read off house-concept.png (front view)
    "main_w": 7.0,              # main house width along x
    "main_d": 8.0,              # main house depth along z (top view: deeper than wide)
    "main_eave": 3.0,           # wall height under the eaves
    "main_ridge": 6.4,          # ridge height (front gable about as tall as the walls)
    "garage_w": 4.0,            # single-car garage, along x
    "garage_d": 6.0,            # along z
    "garage_setback": 0.5,      # garage front behind the house front
    "garage_eave": 2.7,
    "garage_ridge": 4.2,
    "overhang": 0.4,            # roof past the walls
    "roof_t": 0.2,              # roof slab thickness
    "plinth": (0.35, 0.06),     # height, how far it stands out
}
ASSUMPTIONS = [
    "All sizes estimated from the concept's proportions with a 7 m wide main house; no other source.",
    "Roof tiles, bricks, wall texture: painted detail, not modelled (flat colours only).",
    "Only the front facade carries openings, as on the concept; back and sides are plain.",
    "6 colours (cream, red, tan, ivory, wood, sky_blue): above the 4-colour starter rule, to keep the concept's door, glass and garage door readable.",
]

W, D = DIMS["main_w"] / 2, DIMS["main_d"] / 2
GX_IN, GX_OUT = -W, -W - DIMS["garage_w"]     # garage on the -x side: on the right of the front view, as on the concept
GZ1 = D - DIMS["garage_setback"]
GZ0 = GZ1 - DIMS["garage_d"]
GZC = (GZ0 + GZ1) / 2


def chevron(half, eave, ridge, t, overhang):
    """Gable roof section (u across the ridge, y up): slab of thickness t, overhang past the walls."""
    s = (ridge - eave) / half
    u = half + overhang
    ye = eave - overhang * s
    dt = t * math.sqrt(1 + s * s)            # vertical thickness of a slab of normal thickness t
    return [(-u, ye), (0.0, ridge), (u, ye), (u, ye + dt), (0.0, ridge + dt), (-u, ye + dt)]


def front_box(name, x, y0, w, h, proud, mat, z, parent, bury=0.05):
    """Box on a facade facing +z at depth z: from y0, h tall, standing `proud` out of the wall."""
    return mk.box(name, (w, h, proud + bury), center=(x, y0 + h / 2, z + (proud - bury) / 2),
                  radius=0.015, mat=mat, parent=parent)


def window(n, x, y0, z, parent, w=1.0, h=1.2, bar=0.1):
    front_box("Window_%d_Glass" % n, x, y0 + 0.02, w - 2 * bar + 0.04, h - bar, 0.03, "sky_blue", z, parent)
    front_box("Window_%d_Frame_L" % n, x - (w - bar) / 2, y0, bar, h, 0.08, "ivory", z, parent)
    front_box("Window_%d_Frame_R" % n, x + (w - bar) / 2, y0, bar, h, 0.08, "ivory", z, parent)
    front_box("Window_%d_Frame_T" % n, x, y0 + h - bar, w - 2 * bar + 0.02, bar, 0.08, "ivory", z, parent)
    front_box("Window_%d_Sill" % n, x, y0 - 0.06, w + 0.1, 0.1, 0.12, "ivory", z, parent)


def build():
    mk.empty_scene()
    root = mk.root(ID)
    ph, pp = DIMS["plinth"]

    # Bodies: gable-shaped walls, extruded.
    mk.extrude("Main_Body", [(-W, 0.0), (W, 0.0), (W, DIMS["main_eave"]), (0.0, DIMS["main_ridge"]),
                             (-W, DIMS["main_eave"])], DIMS["main_d"], axis="z", base=(0.0, 0.0, -D),
               radius=0.03, mat="cream", parent=root)
    mk.extrude("Garage_Body", [(0.0, GZ0), (0.0, GZ1), (DIMS["garage_eave"], GZ1),
                               (DIMS["garage_ridge"], GZC), (DIMS["garage_eave"], GZ0)],
               GX_IN + 0.2 - GX_OUT, axis="x", base=(GX_OUT, 0.0, 0.0), radius=0.03, mat="cream", parent=root)

    # Plinths, standing out of the walls.
    mk.box("Main_Plinth", (2 * (W + pp), ph, 2 * (D + pp)), base=(0.0, 0.0, 0.0), radius=0.02, mat="tan", parent=root)
    mk.box("Garage_Plinth", (GX_IN + 0.2 - (GX_OUT - pp), ph, DIMS["garage_d"] + 2 * pp),
           base=((GX_IN + 0.2 + GX_OUT - pp) / 2, 0.0, GZC), radius=0.02, mat="tan", parent=root)

    # Roofs: main ridge along z, garage ridge along x, running into the main roof.
    o, t = DIMS["overhang"], DIMS["roof_t"]
    mk.extrude("Main_Roof", chevron(W, DIMS["main_eave"], DIMS["main_ridge"], t, o),
               DIMS["main_d"] + 2 * o, axis="z", base=(0.0, 0.0, -D - o), radius=0.04, mat="red", parent=root)
    g = [(y, z + GZC) for z, y in chevron(DIMS["garage_d"] / 2, DIMS["garage_eave"], DIMS["garage_ridge"], t, o)]
    x_in = -1.4      # the garage roof ends inside the main roof (hidden under it at x > -1.4)
    mk.extrude("Garage_Roof", g, x_in - (GX_OUT - o), axis="x", base=(GX_OUT - o, 0.0, 0.0), radius=0.04, mat="red", parent=root)
    mk.cylinder("Main_Ridge", 0.12, DIMS["main_d"] + 2 * o + 0.1, axis="z",
                center=(0.0, DIMS["main_ridge"] + t * 1.4, 0.0), vertices=12, mat="red", parent=root)

    # Chimney on the garage-side slope, toward the back.
    cx, cz = -1.8, -1.2
    mk.box("Chimney", (0.6, 3.6, 0.6), base=(cx, 3.2, cz), radius=0.02, mat="red", parent=root)
    mk.box("Chimney_Cap", (0.78, 0.15, 0.78), base=(cx, 6.8, cz), radius=0.02, mat="tan", parent=root)

    # Front facade: door between two windows, step.
    step_h = 0.15
    mk.box("Step", (1.6, step_h, 0.6), base=(0.0, 0.0, D + 0.3), radius=0.02, mat="tan", parent=root)
    front_box("Door", 0.0, step_h, 1.0, 2.1, 0.07, "wood", D, root)
    front_box("Door_Frame_L", -0.6, step_h, 0.2, 2.25, 0.11, "ivory", D, root)
    front_box("Door_Frame_R", 0.6, step_h, 0.2, 2.25, 0.11, "ivory", D, root)
    front_box("Door_Frame_T", 0.0, step_h + 2.1, 1.02, 0.15, 0.11, "ivory", D, root)
    mk.cylinder("Door_Knob", 0.05, 0.08, axis="z", base=(0.3, step_h + 1.0, D + 0.07), vertices=10,
                mat="ivory", parent=root)
    window(0, -2.2, 1.0, D, root)
    window(1, 2.2, 1.0, D, root)

    # Garage door: horizontal slats in a frame.
    gx, gw, gh, n = (GX_IN + GX_OUT) / 2, 2.7, 2.2, 6
    for i in range(n):
        front_box("Garage_Door_%d" % i, gx, i * gh / n, gw, gh / n, 0.09, "ivory", GZ1, root)
    front_box("Garage_Frame_L", gx - gw / 2 - 0.05, 0.0, 0.2, gh + 0.15, 0.13, "cream", GZ1, root, bury=0.08)
    front_box("Garage_Frame_R", gx + gw / 2 + 0.05, 0.0, 0.2, gh + 0.15, 0.13, "cream", GZ1, root, bury=0.08)
    front_box("Garage_Frame_T", gx, gh, gw + 0.3, 0.15, 0.13, "cream", GZ1, root, bury=0.08)

    mk.empty("Door_0", (0.0, step_h, D + 0.3), parent=root)
    # Built around the main house's centre; move it so the pivot is the centre of the whole footprint.
    shift = (GX_OUT + W) / 2
    for ob in root.children:
        ob.location.x -= shift
    return root


if __name__ == "__main__":
    args = mk.cli_args()
    m = mk.deliver(build(), ID, folder=HERE, renders=args.renders, assumptions=ASSUMPTIONS)
    size = m["bbox"]["size"]
    assert 10 < size[0] < 13 and 6.5 < size[1] < 7.5 and 8 < size[2] < 10, size
    assert abs(m["bbox"]["min"][1]) < 1e-4, m["bbox"]
    assert m["pivot"] == [0.0, 0.0, 0.0], m["pivot"]
    assert m["triangles"] < 5000, m["triangles"]
    assert m["coplanar"]["area"] == 0, m["coplanar"]
    bad = [o["name"] for o in m["objects"] if o["open_edges"] or o["zero_area_triangles"]]
    assert not bad, bad
    assert [e["name"] for e in m["empties"]] == ["Door_0"], m["empties"]
    ob = {o["name"]: o for o in m["objects"]}
    cx = (ob["Garage_Body"]["bbox"]["min"][0] + ob["Main_Body"]["bbox"]["max"][0]) / 2
    cz = (ob["Main_Body"]["bbox"]["min"][2] + ob["Main_Body"]["bbox"]["max"][2]) / 2
    assert abs(cx) < 1e-3 and abs(cz) < 1e-3, (cx, cz)
    f = measure.measure_fbx(HERE / (ID + ".fbx"))
    assert f["coplanar"]["area"] == 0 and f["triangles"] == m["triangles"], (f["coplanar"], f["triangles"])
    assert not [o["name"] for o in f["objects"] if o["open_edges"] or o["zero_area_triangles"]]
