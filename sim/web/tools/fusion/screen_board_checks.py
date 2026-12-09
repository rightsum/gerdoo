"""Checks for the screen-board bracket in the `neck-v1` Fusion design (log 074).

Run through the Fusion MCP `script` tool (readOnly) with `neck-v1` active. It prints one line per
check, `PASS|FAIL <name> <value>`, then `SUMMARY <n_fail>`.

BRACKET selects the part by body-name prefix:
  'screen-board v2'           the new part (default)
  'screen-board (your model'  the user's original, for the baseline

Frame: neck-v1, mm, Y up, front +z. Tilt axis along x through (y 236, z 94.5), +tilt = face up.
Pan axis vertical through (x 0, z 95).
"""
import math

import adsk.core
import adsk.fusion

BRACKET = 'screen-board v2'
ORIGINAL_BRACKET_MARGIN = 13.0  # mm, the original bracket alone (2026-12-09), for the report

CM = 0.1                                   # mm -> cm (API units)
BOARD = 43.0                               # HDMI board, measured by the user
HOLE_PITCH = 39.0
INSET = (BOARD - HOLE_PITCH) / 2           # 2.25
ENV_H = 10.0                               # board + parts, from its back face
STUB_L = 12.0                              # plug and cable stub past the rear edge
N = (0.0, -math.sqrt(0.5), math.sqrt(0.5))  # board side of the 45 deg plate (down-forward)
D = (0.0, -math.sqrt(0.5), -math.sqrt(0.5))  # along the plate, towards its free (rear) end
TILT_O = (0.0, 236.0, 94.5)
PAN_O = (0.0, 0.0, 95.0)
TILTS = (-15.0, -7.5, 0.0, 15.0, 30.0)
PAN_TILTS = (-15.0, 0.0, 15.0, 30.0)
PANS = tuple(range(-90, 91, 10))
POST_R = 12.0                              # lidar holder post, Ø24 on (x 0, z 0)
POST_Y = (171.0, 319.0)
TOL_CM3 = 0.001
PLUG_HALF = 14.5                           # plug zone, either side of the board centre (bosses sit outside it)
PLUG_CLEAR = 3.5                           # nothing of the bracket within this of the rear edge, in the plug zone
TAB_TOOL_R, BOARD_TOOL_R = 3.0, 2.5        # screwdriver / hex-key shafts
POCKET = (-19.6, 19.4, 71.2, 91.2, 282.0, 283.0)  # the original's top-board pocket: x0 x1 z0 z1 floor top
CABLE = (-29.7, 96.35, 1.5)                # Brio cable in its dock lane: x, z, radius; runs along y
SERVO_LANE = (-31.0, -27.4, 90.0, 94.7)    # servo-lead lane: x0 x1 z0 z1 (4.7 x 3.6)
M2_INSERT_R, M2_THRU_R = 1.6, 1.2          # Ø3.2 insert, Ø2.4 clearance (the board's holes are M2)
ORIG_FACE = -153.30                        # the original plate's outer face (N-offset): the board lay on it
M2_NUT_AF, M2_NUT_T = 4.0, 1.6             # M2 hex nut
NUT_POCKET_D = 2.0                         # pocket floor to the plate back
SCREW_L = 8                                # M2x8 from the board's top through the plate into the nut
PCB_T = 1.6
X = (1.0, 0.0, 0.0)

app = adsk.core.Application.get()
tbm = adsk.fusion.TemporaryBRepManager.get()
fails = []


def P(x, y, z):
    return adsk.core.Point3D.create(x * CM, y * CM, z * CM)


def V(x, y, z):
    return adsk.core.Vector3D.create(x, y, z)


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def report(name, ok, value):
    print('%s %s %s' % ('PASS' if ok else 'FAIL', name, value))
    if not ok:
        fails.append(name)


def bodies_by_prefix(root):
    out = {}
    for o in root.allOccurrences:
        for b in o.bRepBodies:
            out[b.name] = b
    return out


def find(bodies, prefix):
    hits = [b for n, b in bodies.items() if n.startswith(prefix)]
    if len(hits) != 1:
        raise RuntimeError('expected one body starting %r, found %d' % (prefix, len(hits)))
    return hits[0]


def copy(b):
    return tbm.copy(b)


def overlap_cm3(a, b):
    """Volume of a ∩ b (temporary copies, the inputs are untouched)."""
    ba, bb = a.boundingBox, b.boundingBox
    if not ba.intersects(bb):
        return 0.0
    t = tbm.copy(a)
    tbm.booleanOperation(t, tbm.copy(b), adsk.fusion.BooleanTypes.IntersectionBooleanType)
    return t.volume if t.faces.count else 0.0


def rot(angle_deg, axis, origin):
    m = adsk.core.Matrix3D.create()
    m.setToRotation(math.radians(angle_deg), V(*axis), P(*origin))
    return m


def moved(body, tilt, pan=0.0):
    t = tbm.copy(body)
    m = rot(tilt, (-1.0, 0.0, 0.0), TILT_O)      # +tilt = face up
    if pan:
        m.transformBy(rot(pan, (0.0, 1.0, 0.0), PAN_O))
    tbm.transform(t, m)
    return t


def mm(p):
    return (p.x / CM, p.y / CM, p.z / CM)


def box(center, ldir, wdir, length, width, height):
    obb = adsk.core.OrientedBoundingBox3D.create(P(*center), V(*ldir), V(*wdir), length * CM, width * CM, height * CM)
    return tbm.createBox(obb)


def rod(start, direction, length, r):
    end = tuple(start[i] + direction[i] * length for i in range(3))
    return tbm.createCylinderOrCone(P(*start), r * CM, P(*end), r * CM)


def board_holes(br):
    """The board screw holes, parallel to N, as (centre, seat_offset_along_N, radii).

    Hole faces (Ø2.2-Ø4.6) are grouped by position, so an insert hole and the through hole below it count once;
    the seat is the hole end nearest the board, which lies on the plate's outer (-N) face."""
    holes = []
    for f in br.faces:
        g = f.geometry
        if g.objectType != adsk.core.Cylinder.classType():
            continue
        a = (g.axis.x, g.axis.y, g.axis.z)
        r = g.radius / CM
        if abs(abs(dot(a, N)) - 1.0) > 1e-3 or not (1.1 < r < 2.3):
            continue
        c = mm(g.origin)   # on the axis: x and the D-position are what the pitch needs
        circles = [e.geometry for e in f.edges if e.geometry.objectType == adsk.core.Circle3D.classType()]
        if circles:   # hole ends: exact, from the circle centres
            ext = min(dot(mm(g2.center), N) for g2 in circles)
        else:
            ext = min(dot(mm(v.geometry), N) for v in f.vertices)
        for h in holes:
            if abs(h[0][0] - c[0]) < 0.3 and abs(dot(h[0], D) - dot(c, D)) < 0.3:
                h[1] = min(h[1], ext)
                h[2].append(round(r, 2))
                break
        else:
            holes.append([c, ext, [round(r, 2)]])
    return [tuple(h) for h in holes]


def hex_prism(center, u, w, af, length):
    """Hexagonal prism, flats across u at +-af/2, axis u x w."""
    h = None
    for ang in (0.0, 60.0, 120.0):
        a = math.radians(ang)
        ld = tuple(math.cos(a) * u[i] + math.sin(a) * w[i] for i in range(3))
        wd = tuple(-math.sin(a) * u[i] + math.cos(a) * w[i] for i in range(3))
        b = box(center, ld, wd, af, 2 * af, length)
        if h is None:
            h = b
        else:
            tbm.booleanOperation(h, b, adsk.fusion.BooleanTypes.IntersectionBooleanType)
    return h


def run(_context: str):
    d = adsk.fusion.Design.cast(app.activeProduct)
    bodies = bodies_by_prefix(d.rootComponent)
    br = find(bodies, BRACKET)
    head_parts = [find(bodies, p) for p in ('screen (your model', 'neck head yoke', 'Logitech Brio')]
    pan_group = [find(bodies, p) for p in ('STS3215 tilt', 'neck arm', 'pan horn')]
    static = [find(bodies, p) for p in ('neck pan base', 'neck pan clamp', 'STS3215 pan', 'lidar holder v2',
                                         'RPLIDAR C1', '3rd floor')]
    covers = [b for n, b in bodies.items() if n.startswith('Brio cable cover')]
    print('bracket:', br.name, '%.2f cm3' % br.volume, '| cover:', ['%.2f cm3' % c.volume for c in covers])

    # --- top-board pocket: same place and depth as the original
    x0, x1, z0, z1, floor, top = POCKET
    IN = adsk.fusion.PointContainment.PointInsidePointContainment
    def inside(x, y, z):
        return br.pointContainment(P(x, y, z)) == IN
    empty = all(not inside(x, (floor + top) / 2, z) for x in (x0 + 0.1, 0.0, x1 - 0.1) for z in (z0 + 0.1, 81.2, z1 - 0.1))
    floor_ok = all(inside(x, floor - 0.1, z) for x in (x0 + 0.1, 0.0, x1 - 0.1) for z in (z0 + 0.1, 81.2, z1 - 0.1))
    open_top = not inside(0.0, top + 0.1, 81.2) and not inside(0.0, floor + 0.1, 81.2)
    rim = all(inside(x, (floor + top) / 2, z) for x, z in ((x0 - 0.2, 81.2), (x1 + 0.2, 81.2), (0.0, z0 - 0.2), (0.0, z1 + 0.2)))
    report('top_board_pocket', empty and floor_ok and open_top and rim,
           'empty %s, floor %s, open %s, rim %s' % (empty, floor_ok, open_top, rim))

    # --- no fins under the shelf (the user's call: nothing that holds nothing); the cable dock is the only block
    fins = [(sx * 23.75, 276.0, 75.0) for sx in (-1, 1)] + [(23.75, 276.0, z) for z in (90.0, 104.0)]
    hits = [p for p in fins if inside(*p)]
    report('no_shelf_fins', not hits, hits or 'none')

    # --- the top floor (shelf top, y = top) is flat: no openings but the pocket
    tops = [f for f in br.faces if f.geometry.objectType == adsk.core.Plane.classType()
            and abs(abs(f.geometry.normal.y) - 1) < 1e-6 and abs(f.pointOnFace.y / CM - top) < 0.01]
    inner = sum(f.loops.count - 1 for f in tops)
    report('top_floor_flat', inner == 1, '%d top face(s), %d opening(s) (want 1: the pocket)' % (len(tops), inner))

    # --- interface: 4 x Ø3.4 along z on the 10 x 10 square
    want = [(sx, sy) for sx in (-5.0, 5.0) for sy in (257.0, 267.0)]
    got = []
    for f in br.faces:
        g = f.geometry
        if g.objectType == adsk.core.Cylinder.classType() and abs(g.radius / CM - 1.7) < 0.02 and abs(abs(g.axis.z) - 1) < 1e-3:
            c = mm(f.centroid)
            got.append((c[0], c[1]))
    ok = all(any(abs(g[0] - w[0]) < 0.15 and abs(g[1] - w[1]) < 0.15 for g in got) for w in want)
    report('interface_holes', ok, sorted((round(a, 1), round(b, 1)) for a, b in got))

    # --- clamped tab thickness: the body's extent along z at (0, 262), between the four screws
    runs, inside, z = [], None, 80.0
    while z <= 115.0:
        isin = br.pointContainment(P(0.0, 262.0, z)) == adsk.fusion.PointContainment.PointInsidePointContainment
        if isin and inside is None:
            inside = z
        if not isin and inside is not None:
            runs.append((round(inside, 2), round(z - 0.05, 2)))
            inside = None
        z += 0.05
    ok = len(runs) == 1 and abs(runs[0][0] - 93.2) < 0.08 and abs(runs[0][1] - 96.2) < 0.08
    report('tab_clamped_thickness', ok, runs)

    # --- board holes: 4 x M2 on 39 x 39; the top two take inserts (Ø3.2), the two at the plug end a nut (Ø2.4)
    holes = board_holes(br)
    if len(holes) != 4:
        report('board_holes_39', False, 'found %d holes' % len(holes))
        print('SUMMARY', len(fails))
        return
    cs = [h[0] for h in holes]
    along = sorted(dot(c, D) for c in cs)
    xs = sorted(c[0] for c in cs)
    pitch_d = (along[2] + along[3]) / 2 - (along[0] + along[1]) / 2
    pitch_x = (xs[2] + xs[3]) / 2 - (xs[0] + xs[1]) / 2
    report('board_holes_39', abs(pitch_d - HOLE_PITCH) < 0.1 and abs(pitch_x - HOLE_PITCH) < 0.1,
           'x %.2f along %.2f' % (pitch_x, pitch_d))
    mid_d = sum(dot(c, D) for c in cs) / 4
    up = [h for h in holes if dot(h[0], D) < mid_d]
    lo = [h for h in holes if dot(h[0], D) > mid_d]
    report('board_holes_m2', len(up) == 2 and len(lo) == 2 and all(set(h[2]) == {M2_INSERT_R} for h in up)
           and all(set(h[2]) == {M2_THRU_R} for h in lo),
           'top %s, plug end %s' % ([h[2] for h in up], [h[2] for h in lo]))

    # --- board frame: it lies on the plate's outer face (-N side), parts outwards; plus the plug stub
    seat = min(h[1] for h in holes)
    cen = tuple(sum(c[i] for c in cs) / 4 for i in range(3))
    cen_seat = tuple(cen[i] + N[i] * (seat - dot(cen, N)) for i in range(3))

    def pcb_at(lift, dd):
        c = tuple(cen_seat[i] - N[i] * (PCB_T / 2 + lift) + D[i] * dd for i in range(3))
        return box(c, D, X, BOARD, BOARD, PCB_T)
    env = box(tuple(cen_seat[i] - N[i] * ENV_H / 2 for i in range(3)), D, X, BOARD, BOARD, ENV_H)
    stub_c = tuple(cen_seat[i] - N[i] * ENV_H / 2 + D[i] * (BOARD / 2 + STUB_L / 2) for i in range(3))
    stub = box(stub_c, D, X, STUB_L, BOARD, ENV_H)

    # --- the board lies flat on the plate's outer face, as on the original: nothing pokes into it, and it rests
    touch = 1e-6
    fits = overlap_cm3(pcb_at(0.0, 0.0), br) < TOL_CM3
    rests = overlap_cm3(pcb_at(-0.1, 0.0), br) > touch
    on_original = abs(seat - ORIG_FACE) < 0.05
    report('board_flat_on_top', fits and rests and on_original,
           'fits %s, rests on the plate %s, face at N %.2f (original %.2f)' % (fits, rests, seat, ORIG_FACE))

    # --- plug zone: nothing of the bracket within PLUG_CLEAR of the rear edge, between the bosses
    rear_edge = dot(cen, D) + BOARD / 2
    plate_end = max(dot(mm(v.geometry), D) for v in br.vertices if abs(v.geometry.x / CM - cen[0]) < PLUG_HALF)
    zone_c = tuple(cen_seat[i] + D[i] * (BOARD / 2 - PLUG_CLEAR + 10.0) for i in range(3))
    zone = box(zone_c, D, (1.0, 0.0, 0.0), 20.0, 2 * PLUG_HALF, 40.0)
    v = overlap_cm3(zone, br)
    report('plug_edge_overhang', v < TOL_CM3, 'plate end %.2f mm short of the rear edge, zone overlap %.4f cm3'
           % (rear_edge - plate_end, v))

    # --- the user's call: the tail ends at the board's plug edge; nothing of the bracket past it, full width
    tail_c = tuple(cen_seat[i] + D[i] * (BOARD / 2 + 30.0) for i in range(3))
    tail = box(tail_c, D, (1.0, 0.0, 0.0), 60.0, 120.0, 100.0)
    v = overlap_cm3(tail, br)
    far = max(dot(mm(vx.geometry), D) for vx in br.vertices) - rear_edge
    report('tail_ends_at_board_edge', v < TOL_CM3, 'past the plug edge %.4f cm3, furthest vertex %+.2f mm' % (v, far))

    # --- plug-end nut pockets: an M2 nut fits, can't turn or slide out the open end, goes in from underneath,
    #     and an M2x8 from the board's top passes right through it (nuts pressed in before mounting)
    nut_rows, nut_ok = [], len(lo) == 2
    for c, _, _ in lo:
        def at(t, dx=0.0):
            return (c[0] + dx, *[c[i] + N[i] * (t - dot(c, N)) for i in (1, 2)])
        t, was_in, floor = seat + 0.5, True, None
        while t < seat + 20.0:
            now_in = br.pointContainment(P(*at(t, 1.7))) == IN
            if was_in and not now_in:
                floor = t
                break
            was_in, t = now_in, t + 0.05
        if floor is None:
            nut_ok = False
            nut_rows.append('no pocket at x %.1f' % c[0])
            continue
        nc = at(floor + 0.05 + M2_NUT_T / 2)
        nut = hex_prism(nc, D, X, M2_NUT_AF, M2_NUT_T)
        fits = overlap_cm3(nut, br) < TOL_CM3
        c30, s30 = math.cos(math.radians(30)), math.sin(math.radians(30))
        u30 = tuple(c30 * D[i] + s30 * X[i] for i in range(3))
        w30 = tuple(-s30 * D[i] + c30 * X[i] for i in range(3))
        touch = 1e-6                               # any contact (0.001 mm3): the walls are small but there
        locked = overlap_cm3(hex_prism(nc, u30, w30, M2_NUT_AF, M2_NUT_T), br) > touch
        slid = tuple(nc[i] + D[i] * 0.5 for i in range(3))
        held = overlap_cm3(hex_prism(slid, D, X, M2_NUT_AF, M2_NUT_T), br) > touch
        outer = floor + 0.05 + M2_NUT_T
        drop = hex_prism(at(outer + 10.0), D, X, M2_NUT_AF, 20.0)       # the nut's way in, from underneath
        tweezers = rod(at(floor + NUT_POCKET_D + 0.1), N, 20.0, 2.5)
        free = max(overlap_cm3(drop, br), overlap_cm3(tweezers, br)) < TOL_CM3   # pressed in before mounting
        tip = (seat - PCB_T + SCREW_L) - outer      # past the nut's outer face
        ok = fits and locked and held and free and 0.3 <= tip
        nut_ok = nut_ok and ok
        nut_rows.append('x %+.1f: fits %s, locked %s, held %s, reach %s, M2x%d tip %.1f past the nut, floor %.1f in'
                        % (c[0], fits, locked, held, free, SCREW_L, tip, floor - seat))
    report('lower_nut_pockets', nut_ok, nut_rows)

    report('board_env_clear_of_bracket', overlap_cm3(env, br) < TOL_CM3, '%.4f cm3' % overlap_cm3(env, br))

    # --- at rest, against the rest of the head
    worst = max(overlap_cm3(m, h) for m in [br, env] + covers for h in head_parts)
    report('no_overlap_rest', worst < TOL_CM3, '%.4f cm3' % worst)

    # --- tilt sweep against the pan group (tilt servo, arm, pan horn)
    hits = []
    for t in TILTS:
        for name, m in [('bracket', br), ('board', env), ('stub', stub)] + [('cover', c) for c in covers]:
            mv = moved(m, t)
            for s in pan_group:
                v = overlap_cm3(mv, s)
                if v >= TOL_CM3:
                    hits.append('%s@tilt%+g vs %s %.3f' % (name, t, s.name[:20], v))
    report('tilt_sweep', not hits, hits[:6] if hits else 'clear at %s' % (TILTS,))

    # --- pan x tilt sweep against everything fixed, and the lidar margin
    hits = []
    margin = {'bracket': 1e9, 'board': 1e9, 'stub': 1e9, 'cover': 1e9}
    for t in PAN_TILTS:
        for p in PANS:
            for name, m in [('bracket', br), ('board', env), ('stub', stub)] + [('cover', c) for c in covers]:
                mv = moved(m, t, p)
                for s in static:
                    v = overlap_cm3(mv, s)
                    if v >= TOL_CM3:
                        hits.append('%s@tilt%+g pan%+d vs %s %.3f' % (name, t, p, s.name[:16], v))
                for vtx in mv.vertices:
                    q = mm(vtx.geometry)
                    if POST_Y[0] <= q[1] <= POST_Y[1]:
                        margin[name] = min(margin[name], math.hypot(q[0], q[2]) - POST_R)
    report('pan_sweep', not hits, hits[:6] if hits else 'clear')
    # the board and its plug sit where they did on the original, so they set the distance to the lidar post;
    # the bracket (and cover) must never be nearer than they are
    own = min(margin['bracket'], margin['cover'])
    ok = own >= min(margin['board'], margin['stub'])
    report('lidar_margin', ok, 'bracket %.1f, cover %.1f, board %.1f, plug stub %.1f mm (original bracket %.1f)'
           % (margin['bracket'], margin['cover'], margin['board'], margin['stub'], ORIGINAL_BRACKET_MARGIN))

    # --- screwdriver lines
    blocked = []
    for sx in (-5.0, 5.0):
        for sy in (257.0, 267.0):
            v = overlap_cm3(rod((sx, sy, 89.1), (0.0, 0.0, -1.0), 60.0, TAB_TOOL_R), br)
            if v >= TOL_CM3:
                blocked.append((sx, sy, round(v, 3)))
    report('tab_screw_access', not blocked, blocked or 'all 4 clear for 60 mm')

    blocked, free = [], []
    face = seat - PCB_T
    out = tuple(-n for n in N)
    for c in cs:
        need = 40.0
        start = tuple(c[i] + N[i] * (face - dot(c, N)) for i in range(3))
        length = 0.0
        while length < 60.0:   # free straight length from the board's top face, 1 mm steps
            r = rod(start, out, length + 1.0, BOARD_TOOL_R)
            if any(overlap_cm3(r, s) >= TOL_CM3 for s in [br] + head_parts):
                break
            length += 1.0
        free.append('(%.0f,%.0f) %.0f mm' % (c[1], c[2], length))
        if length < need:
            blocked.append('(%.0f,%.0f) %.0f < %.0f' % (c[1], c[2], length, need))
    report('board_screw_access', not blocked, blocked or free)

    # --- Brio cable: free in the dock groove, and straight down past the yoke to the tilt axis height
    cx, cz, cr = CABLE
    in_dock = rod((cx, 284.0, cz), (0.0, -1.0, 0.0), 13.0, cr)
    down = rod((cx, 270.0, cz), (0.0, -1.0, 0.0), 34.0, cr)
    v1 = overlap_cm3(in_dock, br)
    v2 = max(overlap_cm3(down, s) for s in [br] + head_parts)
    held = bool(covers) and overlap_cm3(in_dock, covers[0]) > 0.0
    lx0, lx1, lz0, lz1 = SERVO_LANE
    lane = box(((lx0 + lx1) / 2, 277.0, (lz0 + lz1) / 2), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
               lx1 - lx0 - 0.1, 13.0, lz1 - lz0 - 0.1)
    lane_down = box(((lx0 + lx1) / 2, 253.0, (lz0 + lz1) / 2), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
                    lx1 - lx0 - 0.1, 34.0, lz1 - lz0 - 0.1)
    v3 = overlap_cm3(lane, br) + sum(overlap_cm3(lane, c) for c in covers)
    v4 = max(overlap_cm3(lane_down, s) for s in [br] + head_parts)
    report('brio_cable_dock', v1 < TOL_CM3 and v2 < TOL_CM3 and held,
           'groove %.4f, below %.4f cm3, cover squeezes %s' % (v1, v2, held))
    report('servo_lead_lane', v3 < TOL_CM3 and v4 < TOL_CM3,
           '4.7 x 3.6 lane free %.4f, below %.4f cm3' % (v3, v4))

    print('SUMMARY', len(fails))
