from dataclasses import replace

import pytest

from teleopd.config import EngageConfig, Timing
from teleopd.modes import ArmCmd, Battery, Inputs, Mode, ModeMachine, NeckCmd

BASE = Inputs(t=0.0, link_ok=True, focused=True, tracked_L=True, tracked_R=True, x=False, a=False, l_click=False,
              r_click=False, sticks_centered=True, hands_matched=False, hands_still=False, arms_at_target=False,
              max_servo_temp_c=35.0, battery=Battery.NORMAL, fold=False)


class Run:
    def __init__(self):
        self.m = ModeMachine(EngageConfig(), Timing())
        self.t = 0.0
        self.out = self.step()

    def step(self, dt=0.0, **kw):
        self.t += dt
        self.out = self.m.step(replace(BASE, t=self.t, **kw))
        return self.out

    def follow(self):
        self.step(0.01, x=True)
        self.step(0.01, arms_at_target=True)
        self.step(0.01, hands_matched=True, hands_still=True)
        self.step(1.0, hands_matched=True, hands_still=True)
        self.step(3.0)
        assert self.out.mode == Mode.FOLLOWING
        return self.out


def texts(out):
    return " | ".join(n.text for n in out.notes)


def test_starts_limp_neck_off_with_prompt():
    r = Run()
    assert r.out.mode == Mode.LIMP and r.out.arm == ArmCmd.LIMP and not r.out.neck_follow
    assert r.out.neck == NeckCmd.HOLD
    assert "Press A to let the neck follow your head" in texts(r.out)


def test_a_toggles_neck():
    r = Run()
    assert r.step(0.01, a=True).neck_follow and r.out.neck == NeckCmd.FOLLOW
    assert not r.step(0.01, a=True).neck_follow and r.out.neck == NeckCmd.HOLD


def test_x_unfolds_then_matches():
    r = Run()
    out = r.step(0.01, x=True)
    assert out.mode == Mode.UNFOLDING and out.arm == ArmCmd.GOTO_READY and out.recenter
    assert r.step(0.01, arms_at_target=True).mode == Mode.MATCHING


def test_match_needs_a_still_moment():
    r = Run()                                             # 0.7 s still (EngageConfig.still_s)
    r.step(0.01, x=True)
    r.step(0.01, arms_at_target=True)
    r.step(0.01, hands_matched=True, hands_still=True)
    assert r.step(0.6, hands_matched=True, hands_still=True).mode == Mode.MATCHING
    r.step(0.01, hands_matched=True, hands_still=False)  # a twitch resets the timer
    r.step(0.01, hands_matched=True, hands_still=True)
    assert r.step(0.65, hands_matched=True, hands_still=True).mode == Mode.MATCHING
    assert r.step(0.05, hands_matched=True, hands_still=True).mode == Mode.RAMPING


def test_ramp_three_seconds():
    r = Run()
    r.step(0.01, x=True)
    r.step(0.01, arms_at_target=True)
    r.step(0.01, hands_matched=True, hands_still=True)
    r.step(1.0, hands_matched=True, hands_still=True)
    assert r.out.mode == Mode.RAMPING and r.out.arm == ArmCmd.FOLLOW
    assert r.step(1.5).gain == pytest.approx(0.5)
    out = r.step(1.5)
    assert out.mode == Mode.FOLLOWING and out.gain == 1.0


def test_x_off_folds_then_limp():
    r = Run()
    r.follow()
    out = r.step(0.01, x=True)
    assert out.mode == Mode.FOLDING and out.arm == ArmCmd.GOTO_FOLD
    assert r.step(0.01, arms_at_target=True).mode == Mode.LIMP and r.out.arm == ArmCmd.LIMP


def test_link_loss_holds():
    r = Run()
    r.follow()
    out = r.step(0.01, link_ok=False)
    assert out.mode == Mode.HOLD and out.arm == ArmCmd.HOLD and not out.drive_allowed


def test_unfocused_holds():
    r = Run()
    r.follow()
    assert r.step(0.01, focused=False).mode == Mode.HOLD


def test_tracking_lost_holds():
    r = Run()
    r.follow()
    assert r.step(0.01, tracked_R=False).mode == Mode.HOLD


def test_folding_continues_without_link():
    r = Run()
    r.follow()
    r.step(0.01, x=True)
    assert r.step(0.01, link_ok=False).mode == Mode.FOLDING


def test_hold_folds_after_120s():
    r = Run()
    r.follow()
    r.step(0.01, link_ok=False)
    assert r.step(119.0, link_ok=False).mode == Mode.HOLD
    assert r.out.progress == pytest.approx(1.0, abs=0.02)  # seconds left
    assert r.step(1.0, link_ok=False).mode == Mode.FOLDING


def test_hold_folds_at_60C():
    r = Run()
    r.follow()
    r.step(0.01, link_ok=False)
    out = r.step(5.0, link_ok=False, max_servo_temp_c=60.0)
    assert out.mode == Mode.FOLDING and "60" in texts(out)


def test_x_from_hold_goes_to_matching():
    r = Run()
    r.follow()
    r.step(0.01, link_ok=False)
    out = r.step(1.0, x=True)
    assert out.mode == Mode.MATCHING and out.recenter


def test_emergency_hold():
    r = Run()
    r.follow()
    r.step(0.01, a=True)
    out = r.step(0.01, l_click=True, sticks_centered=False)
    assert out.mode == Mode.HOLD and "Emergency hold" in texts(out) and not out.neck_follow
    assert not r.step(0.01, sticks_centered=False).drive_allowed
    assert r.step(0.01, sticks_centered=True).drive_allowed


def test_r_click_recenters():
    r = Run()
    r.follow()
    out = r.step(0.01, r_click=True)
    assert out.recenter and out.mode == Mode.FOLLOWING


def test_low_battery_grace():
    r = Run()
    r.follow()
    r.step(0.01, a=True)
    out = r.step(0.01, battery=Battery.LOW)
    assert out.mode == Mode.FOLLOWING and "Battery low" in texts(out)
    assert out.neck == NeckCmd.FORWARD and out.drive_allowed and out.x_blocked
    assert r.step(59.8, battery=Battery.LOW).mode == Mode.FOLLOWING
    assert r.step(0.2, battery=Battery.LOW).mode == Mode.FOLDING
    assert r.step(0.01, battery=Battery.LOW, arms_at_target=True).mode == Mode.LIMP
    assert r.step(0.01, battery=Battery.LOW, x=True).mode == Mode.LIMP


def test_charging_in_place_blocks_drive():
    r = Run()
    out = r.step(0.01, battery=Battery.CHARGING_IN_PLACE)
    assert not out.drive_allowed
    assert r.step(0.01, battery=Battery.CHARGING_IN_PLACE, x=True).mode == Mode.UNFOLDING


def test_locked_modes():
    for b in (Battery.CHARGING_LOCKED, Battery.STRANDED):
        r = Run()
        assert r.step(0.01, battery=b, x=True).mode == Mode.LOCKED and r.out.arm == ArmCmd.LIMP
        r = Run()
        r.follow()
        out = r.step(0.01, battery=b)
        assert out.mode == Mode.LOCKED and out.arm == ArmCmd.HOLD and not out.drive_allowed
        assert out.neck == NeckCmd.HOLD
        assert r.step(119.0, battery=b).arm == ArmCmd.HOLD
        assert r.step(1.0, battery=b).arm == ArmCmd.LIMP


def test_unknown_battery_allows():
    r = Run()
    out = r.step(0.01, battery=Battery.UNKNOWN, x=True)
    assert out.mode == Mode.UNFOLDING and out.drive_allowed


def test_fold_request_from_hold():
    """Final review #3: the menu's Fold now must fold from any arms-out mode, never start matching."""
    r = Run()
    r.follow()
    r.step(0.01, l_click=True)
    assert r.out.mode == Mode.HOLD
    assert r.step(0.01, fold=True).mode == Mode.FOLDING
    r2 = Run()
    r2.step(0.01, x=True)
    assert r2.step(0.01, fold=True).mode == Mode.FOLDING
    r3 = Run()
    assert r3.step(0.01, fold=True).mode == Mode.LIMP  # nothing to fold


def test_x_ignored_when_unfocused():
    """Final review #8: X with the headset off does nothing."""
    r = Run()
    assert r.step(0.01, x=True, focused=False).mode == Mode.LIMP
    assert r.step(0.01, x=True, link_ok=False).mode == Mode.LIMP


def test_battery_lock_during_fold_holds_first():
    """Final review #9: a battery lock mid-fold must not drop the arms from mid-air."""
    r = Run()
    r.follow()
    r.step(0.01, x=True)
    assert r.out.mode == Mode.FOLDING
    out = r.step(0.01, battery=Battery.STRANDED)
    assert out.mode == Mode.LOCKED and out.arm == ArmCmd.HOLD
    assert r.step(120.0, battery=Battery.STRANDED).arm == ArmCmd.LIMP


def test_new_session_reset():
    r = Run()
    r.step(0.01, a=True)
    assert r.out.neck_follow
    r.m.new_session()
    out = r.step(0.01, sticks_centered=False)
    assert not out.neck_follow and not out.drive_allowed and "Press A" in texts(out)
    assert r.step(0.01).drive_allowed


def test_stopped_on_the_robot():
    """Phase 6: the touchscreen's hold-to-stop: limp at once, nothing starts, until it is released there."""
    r = Run()
    r.follow()
    out = r.step(0.01, stopped=True)
    assert out.mode == Mode.LIMP and out.arm == ArmCmd.LIMP and out.neck == NeckCmd.HOLD
    assert not out.drive_allowed and out.x_blocked and not out.neck_follow
    assert "Stopped on the robot" in texts(out)
    assert r.step(0.01, stopped=True, x=True, a=True).mode == Mode.LIMP
    assert not r.out.neck_follow and not r.out.notes                 # the note once
    out = r.step(0.01)
    assert "released" in texts(out).lower()
    assert r.step(0.01, x=True).mode == Mode.UNFOLDING                # X works again
