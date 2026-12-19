"""House with an attached single-car garage, from house-concept.png (front, side, top, three-quarter).

Front is +z: door centred under the main gable, one window each side. The garage is on -x, set back
0.7 m, its ridge at right angles to the main one and running into the main roof.
Door_0 is the threshold of the front door. Door and GarageDoor are separate parts, origin on their hinge line.
Roof tiles are wedge-shaped courses; each course is a convex prism, so nothing concave is left to triangulate.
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

ID = "House"
DIMS = {  # metres, game axes. Scale: the concept's front door is 2.0 m tall, so 1 px = 2.2 cm on the front view
    "main": (5.6, 6.0),            # walls x, z: concept front view 250 px; top view square
    "main_eave": 3.0,              # wall height at the eaves: concept 137 px
    "main_pitch": 45,              # degrees: concept gable rises 135 px over 125 px
    "garage": (3.6, 4.6),          # walls x, z: concept front view 165 px; top view 77 % of the main depth, centred
    "garage_eave": 2.45,           # concept 110 px
    "garage_pitch": 35,            # concept: garage ridge about 4.2 m above the ground
    "plinth": 0.3,                 # concept: 14 px under the door
    "door": (0.95, 2.0),           # concept 47 x 90 px
    "window": (1.0, 1.4),          # frame included: concept 49 x 69 px
    "window_sill": 0.95,           # concept 40 px above the ground
    "window_offset": 1.75,         # concept: 78 px either side of the door
    "garage_door": (2.6, 2.0),     # concept 119 x 89 px
    "chimney": (0.7, 6.38),        # side, height of its top: concept 40 px wide, top just above the ridge
    "chimney_from_ridge": (-1.6, -0.8),  # x toward the garage, z toward the back: concept front and top views
}
ASSUMPTIONS = [
    "No dimension on the concept: scale set by a 2.0 m front door.",
    "Pivot at the centre of the walls' footprint (9.2 x 6.0 m); roof overhangs and the front steps go past it.",
    "The concept's side view shows a second gable behind the garage that its other views contradict: front, top and three-quarter views win.",
    "One window on the +x wall and one on the back wall, hinted by the slivers on the concept's front and side views.",
    "8 flat palette colours, to keep the concept's materials apart (the starter convention says 4).",
    "Left out, too small to model: individual tiles along a course, bricks, door knob, garage handle, gutters.",
]

WALL, ROOF, STONE, TRIM = "ivory", "red", "tan", "steel_grey"
MW, MD = DIMS["main"]
GW, GD = DIMS["garage"]
XM = GW / 2                       # centre of the main house; walls span x = -(MW + GW) / 2 .. +(MW + GW) / 2
XG = -MW / 2                      # centre of the garage
XJ = XM - MW / 2                  # wall shared by the house and the garage
ZF, ZG = MD / 2, GD / 2           # front walls of the house and of the garage


def roof_layer(name, axis, base, length, half_span, wall_peak, pitch, d_bot, d_top, mat, root, courses=1, lip=0.0):
    """One layer of a gable roof, as wedge-shaped courses extruded along the ridge.
    d_bot, d_top: distances of its two faces from the walls' slope plane, measured square to the slope.
    Returns the parts and the height of the top face at the ridge."""
    a = math.radians(pitch)
    u, n = (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))
    thick, peak = d_top - d_bot, wall_peak + d_top / math.cos(a)
    ex, ey = -half_span, peak - half_span * math.tan(a)
    step = half_span / math.cos(a) / courses

    def at(along, off):
        return (ex + u[0] * along + n[0] * off, ey + u[1] * along + n[1] * off)

    parts = []
    for side in (1, -1):
        for k in range(courses):
            last = k == courses - 1            # the top course is cut plumb under the ridge
            quad = [at(k * step, -thick), at(k * step, lip),
                    (0.0, peak) if last else at((k + 1) * step, 0.0),
                    (0.0, peak - thick / math.cos(a)) if last else at((k + 1) * step, -thick)]
            quad = [(side * s, y) if axis == "z" else (y, side * s) for s, y in quad]
            parts.append(mk.extrude(name, quad, length, axis=axis, base=base, radius=0, mat=mat, parent=root))
    return parts, peak


def frame_ring(name, to_world, u, v, w, h, border, d0, d1, mat, root):
    """Mitred rectangular frame, centred on (u, v) in the plane given by to_world(u, v, depth)."""
    corners = [(u - w / 2, v - h / 2, 1, 1), (u + w / 2, v - h / 2, -1, 1),
               (u + w / 2, v + h / 2, -1, -1), (u - w / 2, v + h / 2, 1, -1)]
    return mk.ring(name, [[to_world(cu, cv, d0), to_world(cu, cv, d1),
                           to_world(cu + su * border, cv + sv * border, d1),
                           to_world(cu + su * border, cv + sv * border, d0)]
                          for cu, cv, su, sv in corners], mat=mat, parent=root)


def window(wall, u, root):
    """Frame, sill, glazing bar and glass on a wall = (to_world(u, v, depth), axis of its normal)."""
    to_world, axis = wall
    w, h = DIMS["window"]
    v = DIMS["window_sill"] + h / 2

    def slab(name, v_, d, size, mat):
        su, sv, sd = size
        return mk.box(name, (su, sv, sd) if axis == "z" else (sd, sv, su), center=to_world(u, v_, d),
                      radius=0, mat=mat, parent=root)
    trim = [frame_ring("Frame", to_world, u, v, w, h, 0.09, -0.05, 0.08, TRIM, root),
            slab("Sill", v - h / 2 - 0.04, 0.06, (w + 0.16, 0.08, 0.18), TRIM),
            slab("Bar", v, 0.05, (w - 0.06, 0.06, 0.04), TRIM)]
    return trim, slab("Pane", v, 0.02, (w - 0.08, h - 0.08, 0.06), "sky_blue")


def door_frame(cx, y0, w, h, border, wall_z, root):
    """Two jambs and a head, 9 cm proud of the wall. No sill: the legs stand on what is below."""
    zc, depth = wall_z + 0.02, 0.14
    return [mk.box("Jamb", (border, h - border, depth), base=(cx + s * (w - border) / 2, y0, zc),
                   radius=0, mat=TRIM, parent=root) for s in (-1, 1)] + [
            mk.box("Head", (w, border, depth), base=(cx, y0 + h - border, zc), radius=0, mat=TRIM, parent=root)]


def merged(parts, name):
    return mk.set_origin(mk.join(parts, name), (0, 0, 0))


def build():
    mk.empty_scene()
    root = mk.root(ID)
    plinth, m_eave, g_eave = DIMS["plinth"], DIMS["main_eave"], DIMS["garage_eave"]
    m_peak = m_eave + MW / 2 * math.tan(math.radians(DIMS["main_pitch"]))
    g_peak = g_eave + GD / 2 * math.tan(math.radians(DIMS["garage_pitch"]))

    # Walls: two gabled prisms, started inside the plinth. The garage runs 0.2 m into the house.
    merged([
        mk.extrude("Main", [(-MW / 2, 0.15), (MW / 2, 0.15), (MW / 2, m_eave), (0, m_peak), (-MW / 2, m_eave)],
                   MD, axis="z", base=(XM, 0, -ZF), radius=0.03, mat=WALL, parent=root),
        mk.extrude("Garage", [(0.15, -ZG), (g_eave, -ZG), (g_peak, 0), (g_eave, ZG), (0.15, ZG)],
                   GW + 0.2, axis="x", base=(XG - GW / 2, 0, 0), radius=0.03, mat=WALL, parent=root),
    ], "Walls")

    # Plinth 5 cm proud of the walls, and two steps up to the door.
    merged([
        mk.box("Main", (MW + 0.1, plinth, MD + 0.1), base=(XM, 0, 0), radius=0.02, mat=STONE, parent=root),
        mk.box("Garage", (GW + 0.15, plinth, GD + 0.1), base=(XG + 0.025, 0, 0), radius=0.02, mat=STONE, parent=root),
        mk.box("Step", (1.6, plinth, 0.5), base=(XM, 0, ZF + 0.25), radius=0.02, mat=STONE, parent=root),
        mk.box("Step", (2.0, plinth / 2, 0.6), base=(XM, 0, ZF + 0.6), radius=0.02, mat=STONE, parent=root),
    ], "Plinth")

    # Roofs: a board layer under a tile layer. The garage roof ends inside the house, under the main roof.
    gx0 = XG - GW / 2
    boards, _ = roof_layer("Main", "z", (XM, 0, -ZF - 0.18), MD + 0.36, MW / 2 + 0.22, m_peak,
                           DIMS["main_pitch"], -0.04, 0.08, STONE, root)
    more, _ = roof_layer("Garage", "x", (gx0 - 0.16, 0, 0), GW + 1.56, ZG + 0.20, g_peak,
                         DIMS["garage_pitch"], -0.04, 0.08, STONE, root)
    merged(boards + more, "Fascia")
    tiles, m_top = roof_layer("Main", "z", (XM, 0, -ZF - 0.35), MD + 0.70, MW / 2 + 0.40, m_peak,
                              DIMS["main_pitch"], 0.08, 0.28, ROOF, root, courses=7, lip=0.06)
    more, g_top = roof_layer("Garage", "x", (gx0 - 0.30, 0, 0), GW + 1.90, ZG + 0.35, g_peak,
                             DIMS["garage_pitch"], 0.08, 0.26, ROOF, root, courses=5, lip=0.05)
    merged(tiles + more + [
        mk.cylinder("Ridge", 0.13, MD + 0.76, axis="z", center=(XM, m_top - 0.03, 0), rounding=0, vertices=12,
                    mat=ROOF, parent=root),
        mk.cylinder("Ridge", 0.11, GW + 1.83, axis="x", base=(gx0 - 0.33, g_top - 0.03, 0), rounding=0, vertices=12,
                    mat=ROOF, parent=root),
    ], "Roof")

    # Chimney through the garage-side slope: shaft, hollow collar, dark flue seen through the collar.
    side, top = DIMS["chimney"]
    cx, cz = XM + DIMS["chimney_from_ridge"][0], DIMS["chimney_from_ridge"][1]
    merged([
        mk.box("Shaft", (side, top - 0.16 - 3.6, side), base=(cx, 3.6, cz), radius=0.03, mat="orange", parent=root),
        frame_ring("Collar", lambda u, v, d: (cx + u, top - 0.23 + d, cz + v), 0, 0, side + 0.2, side + 0.2, 0.2,
                   0.0, 0.23, "orange", root),
        mk.box("Flue", (side - 0.1, 0.12, side - 0.1), base=(cx, top - 0.20, cz), radius=0, mat="dark_brown",
               parent=root),
    ], "Chimney")

    # Windows: two on the front, one on the +x wall, one on the back.
    trim, panes = [], []
    front = (lambda u, v, d: (XM + u, v, ZF + d), "z")
    for wall, u in ((front, -DIMS["window_offset"]), (front, DIMS["window_offset"]),
                    ((lambda u, v, d: (XM + MW / 2 + d, v, u), "x"), 0.0),
                    ((lambda u, v, d: (XM - u, v, -ZF - d), "z"), 0.0)):
        t, pane = window(wall, u, root)
        trim += t
        panes.append(pane)
    merged(panes, "Glass")

    # Front door, hinged on its -x edge; the frame's legs go down into the top step.
    dw, dh = DIMS["door"]
    trim += door_frame(XM, 0.2, dw + 0.2, plinth + dh + 0.12 - 0.2, 0.1, ZF, root)
    door = mk.box("Door", (dw + 0.04, dh + 0.06, 0.06), base=(XM, plinth - 0.02, ZF), radius=0, mat="wood", parent=root)
    mk.set_origin(door, (XM - dw / 2, plinth, ZF))
    mk.empty("Door_0", (XM, plinth, ZF), parent=root)

    # Garage door: four panels, hinged at the top. It starts 1 cm above the ground, in front of the plinth.
    gw, gh = DIMS["garage_door"]
    trim += door_frame(XG, 0.01, gw + 0.24, gh + 0.12, 0.12, ZG, root)
    panel = (gh + 0.02) / 4
    garage_door = mk.join([mk.box("Panel", (gw + 0.04, panel, 0.10), base=(XG, 0.01 + i * panel, ZG + 0.02),
                                  radius=0.015, segments=1, mat=TRIM, parent=root) for i in range(4)], "GarageDoor")
    mk.set_origin(garage_door, (XG, 0.01 + gh, ZG))
    merged(trim, "Trim")
    return root


def check(m, source):
    assert m["pivot"] == [0, 0, 0] and abs(m["bbox"]["min"][1]) < 1e-4, (source, m["pivot"], m["bbox"])
    assert m["triangles"] < 5000, (source, m["triangles"])
    assert m["coplanar"]["area"] == 0, (source, m["coplanar"])
    assert not m["colors"]["off_palette"], (source, m["colors"])
    for o in m["objects"]:
        assert o["open_edges"] == 0 and o["zero_area_triangles"] == 0 and o["volume"] > 0, (source, o)
    objects = {o["name"]: o for o in m["objects"]}
    assert set(objects) == {"Walls", "Plinth", "Fascia", "Roof", "Chimney", "Glass", "Trim", "Door", "GarageDoor"}, objects.keys()
    walls = objects["Walls"]["bbox"]            # the footprint: centred on the pivot
    half = [(MW + GW) / 2, MD / 2]
    assert all(abs(walls["min"][i] + h) < 1e-3 and abs(walls["max"][i] - h) < 1e-3 for i, h in zip((0, 2), half)), walls
    assert abs(m["bbox"]["max"][1] - DIMS["chimney"][1]) < 1e-3, m["bbox"]
    assert [(e["name"], e["position"]) for e in m["empties"]] == [("Door_0", [XM, DIMS["plinth"], ZF])], m["empties"]
    assert objects["Door"]["origin"] == [round(XM - DIMS["door"][0] / 2, 4), DIMS["plinth"], ZF], objects["Door"]


if __name__ == "__main__":
    args = mk.cli_args()
    check(mk.deliver(build(), ID, folder=HERE, renders=args.renders, assumptions=ASSUMPTIONS), "scene")
    if args.renders:        # the four standard views are taken from +x: one more, to see the garage as on the concept
        mk.renders(HERE, views={"garage-side": (-0.612, 0.5, 0.612)})
    check(measure.measure_fbx(HERE / (ID + ".fbx")), "fbx")     # only the re-read sees what the export changed
