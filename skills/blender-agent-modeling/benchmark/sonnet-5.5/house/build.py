"""House with attached single-car garage. Gable end faces +Z (front), garage on the -X side (right of the front render, as on the concept), ridge along X.
Pivot: centre of the footprint, on the ground. Empty Door_Entry in front of the front door."""
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
LIB = next(p / "_lib" for p in HERE.parents if (p / "_lib" / "modelkit.py").is_file())
sys.path.insert(0, str(LIB))
import modelkit as mk  # noqa: E402

ID = "House"
DIMS = {                         # metres, game axes; assumed from the concept, plausible small house
    "house_x": (-1.3, 4.7), "house_z": (-3.5, 3.5),
    "garage_x": (-4.7, -1.3), "garage_z": (-2.0, 3.5),
    "house_eave": 3.3, "house_rise": 2.1, "house_over": 0.4,
    "garage_eave": 2.2, "garage_rise": 0.8, "garage_over": 0.4,
    "roof_t": 0.14, "plinth": 0.3,
}
GAP = 0.02                        # wall under roof: never coplanar with the roof underside
ASSUMPTIONS = ["Dimensions read from proportions of the concept, scaled to a 6 m wide house, 3.4 m garage.",
               "Roof tiles, bargeboards, garage door ribs, door knob: painted (under 10 % of the size)."]
D = DIMS


def roof_outline(c, hs, ye, r, ov, t):
    """Chevron (cross-section) of a gable roof: outer top passes (c, ye+r) and (c +- hs, ye)."""
    e = ye - ov * r / hs
    return [(c - hs - ov, e), (c, ye + r), (c + hs + ov, e), (c + hs + ov, e - t), (c, ye + r - t), (c - hs - ov, e - t)]


def build():
    mk.empty_scene()
    root = mk.root(ID)
    t, p = D["roof_t"], D["plinth"]
    x0, x1 = D["house_x"]
    z0, z1 = D["house_z"]
    gx0, gx1 = D["garage_x"]
    gz0, gz1 = D["garage_z"]

    def box(name, size, base, mat):
        return mk.box(name, size, base=base, radius=0, mat=mat, parent=root)

    # plinth under both volumes
    box("Plinth", (gx1 - x0 + 0.2, p, z1 - z0 + 0.2), ((x0 + gx1) / 2, 0, (z0 + z1) / 2), "tan")

    # house: walls (pentagon, extruded along z) + roof (chevron, extruded along z)
    cx, hs = (x0 + x1) / 2, (x1 - x0) / 2
    we, r, ov = D["house_eave"], D["house_rise"], D["house_over"]
    yw = we + t + GAP                                   # roof outer top at the wall line
    pent = [(x0, p / 3), (x1, p / 3), (x1, we), (cx, we + r), (x0, we)]
    mk.extrude("House_Walls", pent, z1 - z0, axis="z", base=(0, 0, z0), radius=0, mat="ivory", parent=root)
    mk.extrude("House_Roof", roof_outline(cx, hs, yw, r, ov, t), z1 - z0 + 2 * ov, axis="z",
               base=(0, 0, z0 - ov), radius=0, mat="red", parent=root)

    # garage: walls (pentagon extruded along x) + roof (ridge along x)
    gc, ghs = (gz0 + gz1) / 2, (gz1 - gz0) / 2
    ge, gr, gov = D["garage_eave"], D["garage_rise"], D["garage_over"]
    gpent = [(p / 3, gz0), (p / 3, gz1), (ge, gz1), (ge + gr, gc), (ge, gz0)]   # (y, z)
    mk.extrude("Garage_Walls", gpent, gx1 - gx0, axis="x", base=(gx0, 0, 0),
               radius=0, mat="ivory", parent=root)
    gy = ge + t + GAP
    mk.extrude("Garage_Roof", [(y, z) for z, y in roof_outline(gc, ghs, gy, gr, gov, t)], gx1 - gx0 + gov, axis="x",
               base=(gx0 - gov, 0, 0), radius=0, mat="red", parent=root)
    return root, (cx, z1, p)


def finish(root, cx, z1, p):
    def box(name, size, base, mat):
        return mk.box(name, size, base=base, radius=0, mat=mat, parent=root)

    def front(name, w, h, depth, x, y, zw, mat):      # slab on the front wall z=zw, sticking out by depth, 5 cm embedded
        return box(name, (w, h, depth + 0.05), (x, y, zw + (depth - 0.05) / 2), mat)

    # inner slabs start 2 cm higher than their frame: no coplanar bottoms

    # front door + frame + step
    front("Door_Frame", 1.2, 2.3, 0.06, cx, p, z1, "cream")
    front("Door", 1.0, 2.1, 0.09, cx, p + 0.02, z1, "brown")
    box("Door_Step", (1.5, 0.16, 0.6), (cx, 0.01, z1 + 0.25), "tan")
    # windows
    for i, wx in enumerate((cx - 1.9, cx + 1.9)):
        front("Window_Frame_%d" % i, 1.1, 1.4, 0.06, wx, 1.0, z1, "cream")
        front("Window_Glass_%d" % i, 0.9, 1.2, 0.09, wx, 1.1, z1, "sky_blue")
    # garage door
    gcx = (D["garage_x"][0] + D["garage_x"][1]) / 2
    gz = D["garage_z"][1]
    front("Garage_Frame", 2.8, 1.9, 0.06, gcx, p, gz, "cream")
    front("Garage_Door", 2.5, 1.7, 0.09, gcx, p + 0.02, gz, "steel_grey")
    # chimney on the left slope, near the ridge
    chx, chz = cx + 1.3, 0.5
    box("Chimney", (0.6, 2.0, 0.6), (chx, 4.0, chz), "red")
    box("Chimney_Cap", (0.76, 0.1, 0.76), (chx, 5.95, chz), "tan")
    box("Chimney_Flue", (0.34, 0.06, 0.34), (chx, 6.03, chz), "dark_brown")
    mk.empty("Door_Entry", (cx, 0.0, z1 + 0.9), parent=root)


if __name__ == "__main__":
    args = mk.cli_args()
    root, (cx, z1, p) = build()
    finish(root, cx, z1, p)
    m = mk.deliver(root, ID, folder=HERE, renders=args.renders, assumptions=ASSUMPTIONS)
    assert m["coplanar"]["area"] == 0, m["coplanar"]
    assert m["triangles"] < 5000
    assert all(o["open_edges"] == 0 and o["zero_area_triangles"] == 0 for o in m["objects"]), \
        [(o["name"], o["open_edges"], o["zero_area_triangles"]) for o in m["objects"] if o["open_edges"] or o["zero_area_triangles"]]
    b = m["bbox"]
    assert abs(b["min"][1]) < 0.01
    assert abs(b["min"][0] + b["max"][0]) < 0.1 and abs(b["min"][2] + b["max"][2]) < 0.2, b
    assert [e["name"] for e in m["empties"]] == ["Door_Entry"]
