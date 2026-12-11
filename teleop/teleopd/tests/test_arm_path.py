import numpy as np
import pytest

from teleopd.arm_path import ArmPlanner, Ends, PlanConfig, servo_path, urdf_limits
from teleopd.collision import CollisionGuard, CollisionModel
from teleopd.kinematics import FOLD_L, FOLD_R, READY_L, READY_R, Rig

NECK = (0.0, 0.0)


@pytest.fixture(scope="module")
def rig():
    return Rig.load()


@pytest.fixture(scope="module")
def guard(rig):
    return CollisionGuard(CollisionModel.load(rig))


@pytest.fixture(scope="module")
def planner(rig, guard):
    return ArmPlanner(guard.model, urdf_limits(rig))


@pytest.fixture(scope="module")
def ready_r(rig):
    return READY_R


def walk(guard, side, path, other, speed=0.8, dt=0.02, near=0.03, ends=None):
    """The server's unfold, independently: command each waypoint through the guard, servos at one speed."""
    q, i = np.array(path[0], dtype=float), 1
    for _ in range(int(60 / dt)):
        if i >= len(path):
            return q, False
        r = guard.limit(side, q, path[i], [other], NECK, floor=None if ends is None else ends.floors)
        if r.blocked and np.max(np.abs(r.q - q)) < 1e-9:
            return q, True
        q = q + np.clip(r.q - q, -speed * dt, speed * dt)
        while i < len(path) - 1 and np.max(np.abs(q - path[i])) < near:
            i += 1
        if i == len(path) - 1 and np.max(np.abs(q - path[i])) < 1e-6:
            i += 1
    return q, False


def test_servo_path_moves_every_joint_at_one_speed():
    a, b = np.zeros(7), np.array([0.2, -0.05, 0, 0, 0, 0, 0.1])
    Q = servo_path(a, b, 0.05)
    assert np.allclose(Q[-1], b) and len(Q) == 4
    assert np.allclose(Q[0], [0.05, -0.05, 0, 0, 0, 0, 0.05])   # the short moves finish first
    assert np.all(np.max(np.abs(np.diff(np.vstack([a, Q]), axis=0)), axis=1) <= 0.05 + 1e-12)


def test_the_straight_way_out_of_the_rest_is_blocked(guard, ready_r):
    # why the planner exists: from the real rest, the guard stops a straight unfold at the arm's own parts or the body
    q, stopped = walk(guard, "R", [FOLD_R, ready_r], FOLD_L)
    assert stopped and np.max(np.abs(q - ready_r)) > 0.5


def test_plans_from_the_rest_to_ready_and_the_guard_lets_it_through(planner, guard, ready_r):
    path = planner.plan("R", FOLD_R, ready_r, [FOLD_L], NECK, seed=0)
    assert path is not None
    assert np.allclose(path[0], FOLD_R) and np.allclose(path[-1], ready_r)
    q, stopped = walk(guard, "R", path, FOLD_L, ends=Ends.of(planner.model, "R", FOLD_R, ready_r, [FOLD_L], NECK))
    assert not stopped and np.allclose(q, ready_r, atol=1e-6)


def test_the_left_arm_plans_out_of_its_rest_too(rig, planner, guard):
    ready_l = READY_L
    path = planner.plan("L", FOLD_L, ready_l, [FOLD_R], NECK, seed=0)
    assert path is not None
    q, stopped = walk(guard, "L", path, FOLD_R, ends=Ends.of(planner.model, "L", FOLD_L, ready_l, [FOLD_R], NECK))
    assert not stopped and np.allclose(q, ready_l, atol=1e-6)


def test_a_clear_move_is_one_straight_segment(planner, ready_r):
    goal = ready_r + np.array([0.1, 0.05, 0, 0, 0, 0, 0])
    path = planner.plan("R", ready_r, goal, [FOLD_L], NECK)
    assert len(path) == 2 and np.allclose(path[-1], goal)


def test_waypoints_stay_inside_the_limits(rig, guard, ready_r):
    lo, hi = urdf_limits(rig)["R"]
    lo, hi = lo.copy(), hi.copy()
    lo[0], hi[0] = -1.30, 1.30   # the right J1's calibrated range is narrower than the URDF's
    p = ArmPlanner(guard.model, {"R": (lo, hi), "L": urdf_limits(rig)["L"]})
    path = p.plan("R", FOLD_R, ready_r, [FOLD_L], NECK, seed=1)
    assert path is not None
    for w in path[1:-1]:
        assert np.all(w >= lo - 1e-9) and np.all(w <= hi + 1e-9)


def test_no_path_into_the_body(planner, ready_r):
    m = planner.model
    bad = None
    for sign in (1, -1):   # READY with the shoulder yawed until the arm is in the body, and further
        for a in np.linspace(0, 1.5, 61):
            q = ready_r.copy()
            q[0] += sign * a
            if bad is None and m.distances("R", q, [FOLD_L], NECK).min() < 0.004:
                bad = q + np.array([sign * 0.3, 0, 0, 0, 0, 0, 0])
    assert bad is not None
    small = ArmPlanner(m, planner.limits, PlanConfig(iters=200, attempts=1))
    assert small.plan("R", ready_r, bad, [FOLD_L], NECK) is None


def test_end_floors_relax_only_pairs_inside_their_margin_and_never_to_contact(planner, ready_r):
    m = planner.model
    e = Ends.of(m, "R", FOLD_R, ready_r, [FOLD_L], NECK)
    margin = m.margins["R"]
    d = m.distances("R", FOLD_R, [FOLD_L], NECK)
    inside = d < margin
    assert inside.any()                                      # the rest is folded tight
    assert np.array_equal(e.at_start[~inside], margin[~inside])
    assert np.allclose(e.at_start[inside], np.maximum(d[inside] - 0.001, d[inside] / 2))
    assert np.all(e.at_start[inside] > 0)                     # a pair at 1 mm still may not touch
    assert np.array_equal(e.at_goal, margin)                  # READY is clear
    own = np.array([b[0] == a[0] for a, b in m.pairs["R"]])
    # folding onto the rest: the real arm lies there (log 080: the upper arm 1.99 cm from the body in the model), so
    # every pair inside its margin there may close to about as close as it is there, as at a start
    # every pair inside its margin there may close to about as close as it is there, as at a start; but one with the
    # body, head, floor or other arm only if the rest keeps half its margin: a rest measured into the body is refused
    back = Ends.of(m, "R", ready_r, FOLD_R, [FOLD_L], NECK, rest=True)
    assert (~own & inside).any() and (d[~own & inside] >= margin[~own & inside] / 2).all()
    assert np.array_equal(back.at_goal[~inside], margin[~inside])
    assert np.allclose(back.at_goal[inside], np.maximum(d[inside] - 0.001, d[inside] / 2))
    q = FOLD_R.copy()
    deep = None
    for a in np.linspace(0, 0.6, 61):   # the rest swung toward the body until a pair is under half its margin
        q[0] = FOLD_R[0] + a
        dq = m.distances("R", q, [FOLD_L], NECK)
        if (dq[~own] < margin[~own] / 2).any():
            deep = q
            break
    assert deep is not None
    bad = Ends.of(m, "R", ready_r, deep, [FOLD_L], NECK, rest=True)
    under = ~own & (dq < margin / 2)
    assert np.array_equal(bad.at_goal[under], margin[under])
    # any other goal: only the arm's own pairs, so a goal inside the body's, head's or floor's margin is refused
    other = Ends.of(m, "R", ready_r, FOLD_R, [FOLD_L], NECK)
    assert np.array_equal(other.at_goal[~own], margin[~own])
    assert np.allclose(other.at_goal[own & inside], np.maximum(d[own & inside] - 0.001, d[own & inside] / 2))


def test_floors_are_relaxed_only_near_an_end(planner, ready_r):
    m = planner.model
    e = Ends.of(m, "R", FOLD_R, ready_r, [FOLD_L], NECK)
    near = PlanConfig().near_end
    assert np.array_equal(e.floor(FOLD_R), e.at_start)
    # a pair is near an end when the joints that move it are: part Rk moves with j1..jk, so the arm's own pair
    # (Ra, Rb) with joints b+1..a, any other pair with j1..ja (log 080: the upper arm reached its rest clearance from
    # the body while j4 still had 0.38 rad to go, outside a zone measured on all seven joints)
    q = FOLD_R.copy()
    q[1] += near + 0.05
    moved = np.array([int(a[1]) >= 2 > (int(b[1]) if b[0] == a[0] else 0) for a, b in m.pairs["R"]])
    assert moved.any() and (~moved).any()
    assert np.array_equal(e.floor(q)[moved], m.margins["R"][moved])
    assert np.array_equal(e.floor(q)[~moved], e.at_start[~moved])
    assert np.array_equal(e.floor(ready_r), m.margins["R"])


@pytest.mark.parametrize("way", ["unfold", "fold"])
def test_a_path_keeps_every_margin_away_from_its_ends(planner, ready_r, way):
    a, b = (FOLD_R, ready_r) if way == "unfold" else (ready_r, FOLD_R)
    m = planner.model
    path = planner.plan("R", a, b, [FOLD_L], NECK, seed=0, rest=way == "fold")
    assert path is not None
    Q = np.vstack([servo_path(p, q, 0.01) for p, q in zip(path[:-1], path[1:])])
    far = (np.max(np.abs(Q - a), axis=1) > PlanConfig().near_end) & (np.max(np.abs(Q - b), axis=1) > PlanConfig().near_end)
    assert far.any()
    D = np.stack([m.distances("R", q, [FOLD_L], NECK) for q in Q[far][::5]])
    assert (D >= m.margins["R"] - 0.001).all()   # the 0.05 rad checks leave a little between them


def test_a_hopeless_plan_gives_up_within_its_budget(planner, ready_r):
    import time
    m = planner.model
    bad = None
    for a in np.linspace(0, 1.5, 61):
        for sign in (1, -1):
            q = ready_r.copy()
            q[0] += sign * a
            if bad is None and m.distances("R", q, [FOLD_L], NECK).min() < 0.004:
                bad = q
    big = ArmPlanner(m, planner.limits, PlanConfig(iters=10**6, attempts=100, budget_s=0.5))
    t = time.monotonic()
    assert big.plan("R", ready_r, bad, [FOLD_L], NECK) is None
    assert time.monotonic() - t < 2.0


def test_folding_back_reaches_the_rest(planner, guard, ready_r):
    # the arm lies folded on itself at rest, its own parts within the 1 cm margin: near the rest the fold may close
    # them up to about as close as they are there, so it ends on the rest, not 17 degrees above it
    path = planner.plan("R", ready_r, FOLD_R, [FOLD_L], NECK, seed=0, rest=True)
    assert path is not None and np.allclose(path[-1], FOLD_R)
    q, stopped = walk(guard, "R", path, FOLD_L,
                      ends=Ends.of(planner.model, "R", ready_r, FOLD_R, [FOLD_L], NECK, rest=True))
    assert not stopped and np.allclose(q, FOLD_R, atol=1e-6)
