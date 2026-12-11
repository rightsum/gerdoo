import pytest

from teleopd.config import GEARS, DriveConfig
from teleopd.gears import GearShift


def click(g, hi=0.95, lo=0.0):
    g.update(hi)
    g.update(lo)


def test_gear_table():
    assert [(x.max_v, x.max_w) for x in GEARS] == [(0.20, 0.8), (0.33, 1.2), (0.45, 1.6)]
    assert DriveConfig().max_v == GEARS[0].max_v and DriveConfig().max_w == GEARS[0].max_w


def test_starts_in_gear_1_and_a_click_cycles_1_2_3_1():
    g = GearShift()
    assert g.gear == 1
    seen = []
    for _ in range(4):
        click(g)
        seen.append(g.gear)
    assert seen == [2, 3, 1, 2]


def test_a_held_squeeze_shifts_once():
    g = GearShift()
    assert g.update(0.9) is True
    for _ in range(50):
        assert g.update(1.0) is False
    assert g.gear == 2


def test_rearms_only_below_0_3():
    g = GearShift()
    g.update(0.9)
    g.update(0.5)          # half released: not re-armed
    g.update(0.9)
    assert g.gear == 2
    g.update(0.29)
    g.update(0.81)
    assert g.gear == 3


def test_does_not_shift_below_0_8():
    g = GearShift()
    g.update(0.79)
    g.update(0.0)
    assert g.gear == 1


def test_reset_goes_to_gear_1_and_a_squeeze_held_through_it_does_not_shift():
    g = GearShift()
    click(g)
    g.update(1.0)          # squeezing when the new session starts
    g.reset()
    assert g.gear == 1
    assert g.update(1.0) is False and g.gear == 1
    g.update(0.0)
    click(g)
    assert g.gear == 2


def test_set_from_the_menu():
    g = GearShift()
    assert g.set(3) is True and g.gear == 3
    assert g.set(3) is False
    with pytest.raises(ValueError):
        g.set(4)
    assert g.limits() == GEARS[2]
