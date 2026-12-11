from teleopd.calibration import Calibration, JointCal
from teleopd.fake_teensy import FakeTeensy
from teleopd.neck_range import NeckRange, measure
from teleopd.real_robot import RealRobot

CAL = Calibration([JointCal(21, "neck_pan", 2049, -1, 1503, 2595), JointCal(22, "neck_tilt", 985, 1, 745, 1333)])


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def setup(torque_n=True):
    clock = Clock()
    fake = FakeTeensy(neck_limits={21: (1503, 2595), 22: (745, 1333)}, start=2048, torque={"N": torque_n})
    fake.pos[22] = 985.0
    robot = RealRobot(fake, CAL, arms=(), neck=False, clock=clock)
    return clock, fake, robot


def drive(clock, fake, robot, rng, seconds, moves=None):
    """Run measure() with the fake's clock; `moves` maps a time to the hand moving a servo there."""
    moves = dict(moves or {})

    def sleep(dt):
        for t in [t for t in moves if t <= clock.t]:
            sid, pos = moves.pop(t)
            fake.pos[sid] = float(pos)
        fake.advance(dt)
        clock.t += dt

    lines = []
    measure(robot, rng, seconds, clock=clock, sleep=sleep, report=lines.append, every=0.5)
    return lines


def test_the_neck_goes_limp_and_its_extremes_are_kept():
    # log 080: the head was pushed down to 732 and the sides swept by hand while the logger ran
    clock, fake, robot = setup()
    rng = NeckRange()
    lines = drive(clock, fake, robot, rng, 3.0, {1.0: (22, 732), 1.5: (21, 1039), 2.0: (21, 3064), 2.5: (22, 1094)})
    assert fake.torque["N"] is False
    assert rng.tilt == (732, 1094) and rng.pan == (1039, 3064)
    assert lines and all("neck torque off" in line for line in lines)


def test_the_report_turns_the_extremes_into_degrees_from_the_centre():
    rng = NeckRange(pan=(1039, 3064), tilt=(732, 1094))
    text = "\n".join(rng.summary(CAL))
    assert "down 22.2" in text and "up 9.6" in text          # tilt: 985 - 732 = 253 steps, 1094 - 985 = 109
    assert "robot's left 88.8" in text and "robot's right 89.2" in text   # pan sign -1: a lower reading is the left


def test_suggested_limits_stay_a_margin_inside_what_the_hand_reached():
    rng = NeckRange(pan=(1039, 3064), tilt=(732, 1094))
    cmds = rng.suggest(CAL, margin_deg=1.0)
    assert "NECK RANGE tilt 743 1083" in cmds
    assert "NECK RANGE pan 1050 3053" in cmds
    assert any(c.startswith("cal-set neck_tilt --id 22 --center 985 --sign 1 --lo 743 --hi 1083") for c in cmds)


def test_no_readings_no_suggestion():
    assert NeckRange().suggest(CAL) == []


def test_the_command_says_so_when_the_teensy_never_answered(tmp_path, capsys):
    from teleopd.__main__ import main
    assert main(["neck-range", "--teensy", str(tmp_path / "no-such-port"), "--seconds", "0.05"]) == 1
    assert "no neck readings" in capsys.readouterr().out
