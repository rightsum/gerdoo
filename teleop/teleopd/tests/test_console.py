import pytest

from teleopd.console import parse_arm_state

LINE = ("ARM R STATE torque=0 speed=400 strength=300 pos=2048,2100,1990,2048,3000,2048,1500,2300 "
        "load=0,1,2,3,4,5,6,7 temp=30,31,32,33,34,35,36,37 seam=0,0,0,0,0,0,0,0 "
        "min=1100,800,900,1000,500,1200,1000,1600 max=2996,3296,3196,3096,3596,2896,3096,2496 mt=1,1,1,1,1,1,1,1")


def test_parses_a_state_line():
    s = parse_arm_state(LINE)
    assert s.side == "R" and s.torque is False
    assert s.pos == [2048, 2100, 1990, 2048, 3000, 2048, 1500, 2300]
    assert s.min[1] == 800 and s.max[7] == 2496 and s.mt == [1] * 8


def test_rejects_other_lines():
    with pytest.raises(ValueError):
        parse_arm_state("HEARTBEAT seq=12 uptime_ms=1000")
    with pytest.raises(ValueError):
        parse_arm_state(LINE.split(" min=")[0])  # truncated


def test_pick_matching_line_among_noise():
    from teleopd.console import first_arm_state
    lines = ["HEARTBEAT seq=1", "garbage", LINE, "HEARTBEAT seq=2"]
    assert first_arm_state(lines, "R").pos[0] == 2048
    with pytest.raises(ValueError):
        first_arm_state(["HEARTBEAT seq=1"], "R")


def test_unanswered_joint_marked():
    s = parse_arm_state(LINE.replace("pos=2048,", "pos=-1,", 1))
    assert s.pos[0] == -1 and not s.complete
