import time

import numpy as np
import pytest

from teleopd.collision import CollisionConfig, CollisionGuard, CollisionModel
from teleopd.kinematics import FOLD_L, FOLD_R, READY_L, READY_R, Rig

SIDE_WORD = {"L": "left", "R": "right"}
NECK = (0.0, 0.0)
CONTACT = 0.004   # m: the maps hold unsigned distance, so touching reads as about 0, never below


@pytest.fixture(scope="module")
def rig():
    return Rig.load()


@pytest.fixture(scope="module")
def model(rig):
    return CollisionModel.load(rig)


@pytest.fixture(scope="module")
def ready(rig):
    return {"L": READY_L, "R": READY_R}


def worst(model, side, q, other_q, neck=NECK):
    d = model.distances(side, q, [other_q], neck)
    k = int(np.argmin(d))
    return float(d[k]), model.pair_names(side)[k]


def into_body(model, ready, side="R"):
    """A goal that swings the arm from READY into the robot itself: shoulder yaw (j1), both ways, first contact."""
    other = ready["L" if side == "R" else "R"]
    for sign in (1, -1):
        for a in np.linspace(0, 1.5, 61):
            q = ready[side].copy()
            q[0] += sign * a
            if worst(model, side, q, other)[0] < CONTACT:
                q[0] += sign * 0.3
                return q
    raise AssertionError("no j1 swing from READY reaches the body in the model")


def walk(guard, side, start, goal, other, steps=400):
    """A servo that reaches every command: measured = last command."""
    q, blocked = start.copy(), False
    for _ in range(steps):
        r = guard.limit(side, q, goal, [other], NECK)
        blocked |= r.blocked
        if np.allclose(r.q, q):
            break
        q = r.q
    return q, blocked


def test_the_rest_touches_nothing_but_itself(model):
    # at rest the arm lies folded on itself (wrist on shoulder 1 mm in the model): only its own parts may touch
    for side, q, other in (("R", FOLD_R, FOLD_L), ("L", FOLD_L, FOLD_R)):
        d = model.distances(side, q, [other], NECK)
        names = model.pair_names(side)
        own = np.array([n.split(" / ")[1].startswith(SIDE_WORD[side]) for n in names])
        assert d[~own].min() > CONTACT, [n for n, x, o in zip(names, d, own) if not o and x <= CONTACT]


def test_the_wrist_camera_is_in_the_model(model, rig):
    from teleopd.collision import _Chain
    cam = rig.data["wrist_camera"]["R"]
    R, t = model.chains["R"].frames(FOLD_R[None])
    p = R[0, 6] @ np.array(cam["xyz"]) + t[0, 6]          # the camera point, base_link
    g = model.parts["R7"]
    local = R[0, 6].T @ (p - t[0, 6])
    assert g.grid.lookup(local[None])[0] < 0.01           # the gripper part's surface is right at the camera


def test_folded_arms_are_not_blocked(model):
    g = CollisionGuard(model)
    r = g.limit("R", FOLD_R, FOLD_R, [FOLD_L], NECK)
    assert not r.blocked and np.allclose(r.q, FOLD_R)


def test_model_sees_a_swing_into_the_body(model, ready):
    goal = into_body(model, ready)
    d, name = worst(model, "R", goal, ready["L"])
    assert d < CONTACT, name


def test_guard_stops_the_swing_short_of_the_body(model, ready):
    cfg = CollisionConfig()
    g = CollisionGuard(model, cfg)
    goal = into_body(model, ready)
    q, blocked = walk(g, "R", ready["R"], goal, ready["L"])
    assert blocked
    assert abs(q[0] - ready["R"][0]) > 0.05                  # it moved toward the goal before it stopped
    d = model.distances("R", q, [ready["L"]], NECK)
    body = [i for i, n in enumerate(model.pair_names("R")) if n.endswith("/ body")]
    assert d[body].min() >= cfg.margin - 0.002


def test_a_slow_push_never_creeps_into_the_body(model, ready):
    # a hand easing the arm in: each check closes less than 1 mm. A pair inside its margin may not get any closer
    # than it is, so the arm stops at the margin; it must not ratchet in a little on every check (review, log 079)
    g = CollisionGuard(model)
    goal = into_body(model, ready)
    q = ready["R"].copy()
    step = (goal - q) / np.max(np.abs(goal - q)) * 0.002   # 0.1 rad/s, checked at 50 Hz
    worst_gap = np.inf
    for _ in range(800):
        q = g.limit("R", q, q + step, [ready["L"]], NECK).q
        worst_gap = min(worst_gap, (model.distances("R", q, [ready["L"]], NECK) - model.margins["R"]).min())
    assert worst_gap >= -0.002


def test_moving_away_from_a_too_close_start_is_allowed(model, ready):
    cfg = CollisionConfig()
    g = CollisionGuard(model, cfg)
    goal = into_body(model, ready)
    close = ready["R"].copy()
    for a in np.linspace(0, 1, 201):   # the first pose inside the margin on the way in
        close = ready["R"] + a * (goal - ready["R"])
        d = model.distances("R", close, [ready["L"]], NECK)
        if (d < model.margins["R"]).any():
            break
    r = g.limit("R", close, ready["R"], [ready["L"]], NECK)
    assert not r.blocked and not np.allclose(r.q, close)


def test_other_arm_and_head_are_checked(model, ready):
    names = model.pair_names("R")
    assert any("left" in n for n in names)
    assert any("head" in n for n in names)
    d_ready = model.distances("R", ready["R"], [ready["L"]], NECK)
    d_fold = model.distances("R", ready["R"], [FOLD_L], NECK)
    left = [i for i, n in enumerate(names) if "left" in n]
    assert not np.allclose(d_ready[left], d_fold[left])   # the other arm's pose matters
    head = [i for i, n in enumerate(names) if "head" in n]
    d_pan = model.distances("R", ready["R"], [ready["L"]], (0.8, 0.3))
    assert not np.allclose(d_ready[head], d_pan[head])   # the head moves with the neck


def test_a_command_never_runs_far_ahead_of_the_arm(model, ready):
    cfg = CollisionConfig()
    r = CollisionGuard(model, cfg).limit("R", FOLD_R, ready["R"], [FOLD_L], NECK)
    assert np.max(np.abs(r.q - FOLD_R)) <= cfg.lead + 1e-9


def test_a_check_is_fast(model, ready):
    g = CollisionGuard(model)
    q0, q1 = ready["R"], ready["R"] + 0.3
    g.limit("R", q0, q1, [ready["L"]], NECK)
    n = 50
    t = time.perf_counter()
    for _ in range(n):
        g.limit("R", q0, q1, [ready["L"]], NECK)
    assert (time.perf_counter() - t) / n < 0.003   # the Mac; the Jetson is ~3x slower and the tick is 10 ms


def test_batched_fk_matches_the_rig(model, rig, ready):
    for side in "LR":
        R, t = model.chains[side].frames(np.stack([ready[side], FOLD_R if side == "R" else FOLD_L]))
        for i, q in enumerate((ready[side], FOLD_R if side == "R" else FOLD_L)):
            T = rig.arm(side).fk(q).tcp_link_T
            assert np.allclose(R[i, 6], T[:3, :3], atol=1e-9) and np.allclose(t[i, 6], T[:3, 3], atol=1e-9)


def test_collision_check_prints_the_closest_parts(monkeypatch, capsys, tmp_path):
    import io
    import json
    import urllib.request

    from teleopd import __main__ as cli
    from teleopd import calibration

    monkeypatch.setattr(calibration, "CAL_PATH", tmp_path / "none.json")   # no calibration: the fold is assumed

    def fake(url, timeout=3):
        return io.BytesIO(json.dumps({"pos": [2048] * 8}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake)
    assert cli.main(["collision-check", "--side", "R", "--seconds", "0.1"]) == 0
    out = capsys.readouterr().out
    assert "cm" in out and "right" in out
