"""Build `screen-board v2 (print)` in the `neck-v1` Fusion design (log 074).

Run through the Fusion MCP `script` tool with `neck-v1` active (not read-only). Re-running replaces the
previous v2 component. Nothing is saved. The user's own `screen-board` document is not touched; in
`neck-v1` the original bracket body is only hidden.

Frame: neck-v1, mm, Y up, front +z, +x = the robot's left. Side profiles are drawn in the y-z plane
and extruded across x.
  - tab + front lip + knuckle (x ±18.3, between the yoke arms at |x| 18.5), screwed to the screen boss
  - shelf y 279-283 (top as on the original, 1 mm over the yoke arms), with the original's top-board pocket
    39 x 20 x 1
  - 45 deg plate, 4.5 thick, x ±25, its outer face where the original's was; the HDMI board lies flat on top of
    that face, as on the original; the middle of the plate stops 4 mm short of the board's plug edge
  - ribs x ±(22.5-25) on the plate's outer face, either side of the board
  - corner ears under the board's plug-end corners; the ribs' lower ends trimmed to an arc about the tilt axis
  - nothing past the HDMI board's plug edge (the USB plug sits right on it): plate, ears and ribs stop there
  - 4 M2 holes on 39 x 39, all screwed from above: the top two Ø3.2 through for M2 inserts pressed in from the
    outer face, the two at the plug end Ø2.4 through into a hex pocket underneath for an M2 nut (an insert 2 mm
    from an edge has no wall)
  - 19 mm screwdriver window for the 4 tab screws, open at the plate's end; 4 Ø3.4 tab holes
  - cable dock on the robot's right (-x), along y at the tilt axis: a Brio lane 3.3 x 2.8 (clamps the 3 mm
    cable) beside a servo-lead lane 4.7 x 3.6, 2 M2 inserts,
    separate cover body `Brio cable cover (v2)`
Prints upside down: shelf top on the bed, no supports.
"""
import math

import adsk.core
import adsk.fusion

CM = 0.1
R2 = math.sqrt(2.0)
N = (0.0, -1 / R2, 1 / R2)          # board side of the plate (down-forward)
CX = -0.1                           # the screen boss / yoke hole pattern centre in x

# plate lines in the y-z plane: y - z = K
S_SEAT = 153.30                     # the original plate's outer face: the HDMI board's back lies on it
PLATE_T = 4.5
K_TOP = S_SEAT * R2                 # the plate's outer face (the board side)
K_UNDER = K_TOP - PLATE_T * R2      # its underside, towards the tilt axis
SHELF_UNDER, SHELF_TOP = 279.0, 283.0   # 1 mm over the yoke arms (y 278); the board's top edge is 0.8 below
FRONT = 108.0                       # lip / shelf front (screen back wall at z 111.5)
BOARD = 43.0                        # HDMI board, measured by the user
BOARD_C = -223.72                   # board centre, projected on D (same as the original part)
HOLE = 39.0
INSERT_R = 1.6                      # M2 heat-set inserts, Ø3.2 through the plate
THRU_R = 1.2                        # M2 clearance Ø2.4
NUT_AF, NUT_DEPTH = 4.2, 2.0        # pocket for an M2 nut (4.0 across flats, 1.6 thick)
E_EDGE = BOARD_C + BOARD / 2        # the board's plug edge: nothing of the bracket past it
E_MID_END = E_EDGE - 4.0            # middle of the plate stops 4 mm short of the plug edge
E_EAR_END = E_EDGE                  # corner ears end at the plug edge
RIB_X0, RIB_X1, RIB_H = 22.5, 25.0, 6.0
POCKET = (-19.6, 19.4, 71.2, 91.2)  # x0, x1, z0, z1 of the original's top-board pocket, floor y 282
TILT_Y, TILT_Z = 236.0, 94.5
R_TRIM_IN, R_TRIM_OUT = 66.9, 65.7  # max radius from the tilt axis for |x| 14.5-21.75 and 21.75-26
DOCK = dict(x0=-31.0, x1=-RIB_X0, y0=271.0, y1=SHELF_TOP, z0=81.0, z1=107.0,
            lanes=((94.7, 98.0, 2.8),    # Brio: 3.3 wide, 2.8 deep, so the cover squeezes the 3 mm cable 0.2
                   (90.0, 94.7, 3.6)),   # servo lead: 4.7 wide, 3.6 deep
            screws_z=(84.5, 103.5), screw_y=277.0, cover_t=2.0)

app = adsk.core.Application.get()
tbm = adsk.fusion.TemporaryBRepManager.get()


def P(x, y, z):
    return adsk.core.Point3D.create(x * CM, y * CM, z * CM)


def on_line(k, e):
    """(z, y) of the point on line y - z = k whose D-projection -(y+z)/sqrt2 is e."""
    s = -e * R2
    return ((s - k) / 2.0, (s + k) / 2.0)


def seat_point(x, e):
    z, y = on_line(S_SEAT * R2, e)
    return (x, y, z)


def along(p, v, t):
    return tuple(p[i] + v[i] * t for i in range(3))


D = (0.0, -1 / R2, -1 / R2)         # down the plate, towards the plug edge
X = (1.0, 0.0, 0.0)


def obox(center, ldir, wdir, length, width, height):
    obb = adsk.core.OrientedBoundingBox3D.create(P(*center), adsk.core.Vector3D.create(*ldir),
                                                 adsk.core.Vector3D.create(*wdir), length * CM, width * CM, height * CM)
    return tbm.createBox(obb)


def hex_prism(center, u, w, af, length):
    """Hexagonal prism, flats across u at +-af/2, axis u x w."""
    h = None
    for ang in (0.0, 60.0, 120.0):
        a = math.radians(ang)
        ld = tuple(math.cos(a) * u[i] + math.sin(a) * w[i] for i in range(3))
        wd = tuple(-math.sin(a) * u[i] + math.cos(a) * w[i] for i in range(3))
        b = obox(center, ld, wd, af, 2 * af, length)
        if h is None:
            h = b
        else:
            tbm.booleanOperation(h, b, adsk.fusion.BooleanTypes.IntersectionBooleanType)
    return h


def cyl(a, b, r):
    return tbm.createCylinderOrCone(P(*a), r * CM, P(*b), r * CM)


def tbox(x0, x1, y0, y1, z0, z1):
    c = P((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2)
    obb = adsk.core.OrientedBoundingBox3D.create(c, adsk.core.Vector3D.create(1, 0, 0), adsk.core.Vector3D.create(0, 1, 0),
                                                 (x1 - x0) * CM, (y1 - y0) * CM, (z1 - z0) * CM)
    return tbm.createBox(obb)


def run(_context: str):
    d = adsk.fusion.Design.cast(app.activeProduct)
    root = d.rootComponent
    for o in list(root.occurrences):
        if o.component.name.startswith('screen-board v2'):
            o.deleteMe()
    comp = root.occurrences.addNewComponent(adsk.core.Matrix3D.create()).component
    comp.name = 'screen-board v2 (print)'
    plane = comp.yZConstructionPlane
    ext_feats = comp.features.extrudeFeatures
    NEW = adsk.fusion.FeatureOperations.NewBodyFeatureOperation
    JOIN = adsk.fusion.FeatureOperations.JoinFeatureOperation
    CUT = adsk.fusion.FeatureOperations.CutFeatureOperation

    def profile(name, pts_zy):
        sk = comp.sketches.add(plane)
        sk.name = name
        lines = sk.sketchCurves.sketchLines
        ps = [sk.modelToSketchSpace(P(0.0, y, z)) for (z, y) in pts_zy]
        first = prev = None
        for i in range(len(ps)):
            a = prev.endSketchPoint if prev else ps[0]
            b = first.startSketchPoint if i == len(ps) - 1 else ps[i + 1]
            ln = lines.addByTwoPoints(a, b)
            first = first or ln
            prev = ln
        if sk.profiles.count != 1:
            raise RuntimeError('%s: %d profiles' % (name, sk.profiles.count))
        return sk.profiles.item(0)

    def extrude(prof, x0, x1, op):
        ei = ext_feats.createInput(prof, op)
        ei.startExtent = adsk.fusion.OffsetStartDefinition.create(adsk.core.ValueInput.createByReal(x0 * CM))
        ei.setOneSideExtent(adsk.fusion.DistanceExtentDefinition.create(
            adsk.core.ValueInput.createByReal((x1 - x0) * CM)), adsk.fusion.ExtentDirections.PositiveExtentDirection)
        return ext_feats.add(ei)

    # --- shelf + 45 deg plate, full width
    top_end, under_end = on_line(K_TOP, E_MID_END), on_line(K_UNDER, E_MID_END)
    bend_top = (SHELF_TOP - K_TOP, SHELF_TOP)
    bend_under = (SHELF_UNDER - K_UNDER, SHELF_UNDER)
    f = extrude(profile('v2 shelf + plate', [
        (FRONT, SHELF_TOP), bend_top, top_end, under_end, bend_under,
        (FRONT, SHELF_UNDER)]), -RIB_X1, RIB_X1, NEW)
    body = f.bodies.item(0)
    body.name = 'screen-board v2'
    bb = body.boundingBox
    if abs(bb.minPoint.x / CM + RIB_X1) > 0.01 or abs(bb.maxPoint.x / CM - RIB_X1) > 0.01:
        raise RuntimeError('extrude direction: x %.2f..%.2f' % (bb.minPoint.x / CM, bb.maxPoint.x / CM))

    # --- tab + front lip + knuckle, between the yoke arms
    extrude(profile('v2 tab + lip', [(93.2, 252.0), (96.2, 252.0), (96.2, 272.1), (FRONT, 272.1), (FRONT, SHELF_TOP),
                                     (90.2, SHELF_TOP), (90.2, 282.0), (93.2, 279.0)]), -18.3, 18.3, JOIN)

    # --- ribs on the plate back (outside of the bend)
    ear_top = on_line(K_TOP, E_EAR_END)
    k_rib = K_TOP + RIB_H * R2
    back_rib = [bend_top, (SHELF_TOP - k_rib, SHELF_TOP), on_line(k_rib, E_EAR_END), ear_top]
    for sx in (-1, 1):
        x0, x1 = sorted((sx * RIB_X0, sx * RIB_X1))
        extrude(profile('v2 back rib %+d' % sx, back_rib), x0, x1, JOIN)

    # --- corner ears under the lower bosses
    ear_pts = [top_end, ear_top, on_line(K_UNDER, E_EAR_END), under_end]
    extrude(profile('v2 ear -x', ear_pts), -RIB_X1, CX - 15.0, JOIN)
    extrude(profile('v2 ear +x', ear_pts), CX + 15.0, RIB_X1, JOIN)

    # --- bosses, holes, dock, trims: temporary solids through a base feature, then combine
    e_up, e_lo = BOARD_C - HOLE / 2, BOARD_C + HOLE / 2
    wall_hole = (E_EDGE - e_lo) - THRU_R
    assert wall_hole >= 0.6, 'hole wall to the plug edge %.2f < 0.6' % wall_hole
    upper = [seat_point(CX + sx * HOLE / 2, e_up) for sx in (-1, 1)]
    lower = [seat_point(CX + sx * HOLE / 2, e_lo) for sx in (-1, 1)]

    adds = []
    k = DOCK
    adds.append(tbox(k['x0'], k['x1'], k['y0'], k['y1'], k['z0'], k['z1']))

    cuts = [cyl(along(s, N, -0.1), along(s, N, PLATE_T + 1.0), INSERT_R) for s in upper]  # M2 inserts, from the top
    cuts += [cyl(along(s, N, -0.1), along(s, N, 25.0), THRU_R) for s in lower]            # M2 through
    cuts += [hex_prism(along(s, N, PLATE_T - NUT_DEPTH + 4.0), D, X, NUT_AF, 8.0)          # M2 nut pockets, underneath
             for s in lower]
    e_far = seat_point(0.0, E_EDGE + 30.0)                                                # past the plug edge
    cuts.append(obox(e_far, D, X, 60.0, 120.0, 100.0))
    cuts += [cyl((CX + sx * 5.0, sy, 92.0), (CX + sx * 5.0, sy, 97.5), 1.7)               # Ø3.4 tab holes
             for sx in (-1, 1) for sy in (257.0, 267.0)]
    cuts.append(tbox(CX - 9.5, CX + 9.5, 240.0, 271.5, 20.0, 70.0))                       # screwdriver window, open at the end
    cuts.append(tbox(-40.0, 40.0, SHELF_TOP, SHELF_TOP + 20.0, 0.0, 130.0))               # flat bed face
    px0, px1, pz0, pz1 = POCKET
    cuts.append(tbox(px0, px1, 282.0, SHELF_TOP + 1.0, pz0, pz1))                         # top-board pocket
    for za, zb, gd in k['lanes']:                                                         # cable lanes along y
        cuts.append(tbox(k['x0'] - 0.1, k['x0'] + gd, k['y0'] - 1.0, k['y1'] + 1.0, za, zb))
    for sz in k['screws_z']:                                                              # M2 inserts Ø3.2 x 5
        cuts.append(cyl((k['x0'] - 0.1, k['screw_y'], sz), (k['x0'] + 5.0, k['screw_y'], sz), 1.6))

    # lidar post clearance: outside the plug zone, trim to a radius about the tilt axis so the lower
    # corners never swing nearer the post than the plug stub (x within the board) already does
    def ring(xa, xb, r):
        outer = cyl((xa, TILT_Y, TILT_Z), (xb, TILT_Y, TILT_Z), 120.0)
        tbm.booleanOperation(outer, cyl((xa - 1.0, TILT_Y, TILT_Z), (xb + 1.0, TILT_Y, TILT_Z), r),
                             adsk.fusion.BooleanTypes.DifferenceBooleanType)
        return outer
    for sx in (-1, 1):
        cuts.append(ring(*sorted((sx * 14.5, sx * 21.75)), R_TRIM_IN))
        cuts.append(ring(*sorted((sx * 21.75, sx * 26.0)), R_TRIM_OUT))

    # Brio cable cover (separate print) and the HDMI board envelope (hidden, for the checks)
    cover = tbox(k['x0'] - k['cover_t'], k['x0'], k['y0'], k['y1'], k['z0'], k['z1'])
    for sz in k['screws_z']:
        tbm.booleanOperation(cover, cyl((k['x0'] - 5, k['screw_y'], sz), (k['x0'] + 1, k['screw_y'], sz), 1.2),
                             adsk.fusion.BooleanTypes.DifferenceBooleanType)
    env_t = obox(along(seat_point(CX, BOARD_C), N, -5.0), D, X, BOARD, BOARD, 10.0)      # on the outer face

    bf = comp.features.baseFeatures.add()
    bf.startEdit()
    for i, t in enumerate(adds):
        comp.bRepBodies.add(t, bf).name = 'v2 add %d' % i
    for i, t in enumerate(cuts):
        comp.bRepBodies.add(t, bf).name = 'v2 cut %d' % i
    comp.bRepBodies.add(cover, bf).name = 'Brio cable cover (v2)'
    comp.bRepBodies.add(env_t, bf).name = 'board envelope 43 (v2)'
    bf.finishEdit()

    combine = comp.features.combineFeatures
    tools_add = adsk.core.ObjectCollection.create()
    tools_cut = adsk.core.ObjectCollection.create()
    for b in comp.bRepBodies:
        if b.name.startswith('v2 add'):
            tools_add.add(b)
        elif b.name.startswith('v2 cut'):
            tools_cut.add(b)
        elif b.name.startswith('board envelope'):
            b.isLightBulbOn = False
    if tools_add.count != len(adds) or tools_cut.count != len(cuts):
        raise RuntimeError('tool bodies %d add, %d cut' % (tools_add.count, tools_cut.count))
    ci = combine.createInput(body, tools_add)
    ci.operation = JOIN
    combine.add(ci)
    ci = combine.createInput(body, tools_cut)
    ci.operation = CUT
    combine.add(ci)

    # hide the original bracket in this assembly
    for o in root.allOccurrences:
        for b in o.bRepBodies:
            if b.name.startswith('screen-board (your model'):
                b.isLightBulbOn = False

    bb = body.boundingBox
    names = [b.name for b in comp.bRepBodies]
    cv = [b for b in comp.bRepBodies if b.name.startswith('Brio cable cover')][0]
    print('screen-board v2: %.2f cm3, bbox (%.1f,%.1f,%.1f)-(%.1f,%.1f,%.1f), hole wall %.2f, faces %d'
          % (body.volume, bb.minPoint.x / CM, bb.minPoint.y / CM, bb.minPoint.z / CM, bb.maxPoint.x / CM,
             bb.maxPoint.y / CM, bb.maxPoint.z / CM, wall_hole, body.faces.count))
    print('cover %.2f cm3; bodies %s' % (cv.volume, names))
