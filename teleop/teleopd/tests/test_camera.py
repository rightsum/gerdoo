import pytest

from teleopd import protocol as P
from teleopd.camera import FakeCameraSource, LatestFrame, find_brio
from teleopd.fake_headset import FakeHeadset
from teleopd.kinematics import Rig
from teleopd.server import ServerConfig, TeleopCore
from teleopd.sim_robot import SimRobot, SimWorld

KEY = b"\x42" * 32
ADDR = ("10.9.9.9", 50000)


class NeckBackend:
    """A SimRobot whose neck history is a known function of time: pan = t."""

    def __init__(self, robot, known=True):
        self.robot, self.known = robot, known

    def apply(self, t, dt):
        self.robot.apply(t, dt)

    def state(self):
        return self.robot.state()

    def neck_at(self, t):
        return (t, -t) if self.known else None


def run_core(backend, frames, seconds=0.3):
    rig = Rig.load()
    cam = FakeCameraSource(frames)
    core = TeleopCore(ServerConfig(), backend, rig, KEY, video="real", camera=cam)
    hs, t, out = FakeHeadset(KEY), 0.0, []
    for _ in range(int(seconds / 0.01)):
        t += 0.01
        core.on_packet(hs.control_bytes(int(t * 1e6)), ADDR, t)
        for data, addr in core.tick(t):
            if data[:4] == b"GDS1":
                hs.on_state(data)
            elif data[:4] == b"GDV1":
                out.append((t, addr, P.parse_fragment(data)))
    return out


def test_frames_tagged_with_neck_at_capture_time():
    robot = SimRobot(SimWorld.load(), Rig.load())
    jpeg = b"\xff\xd8" + bytes(3000) + b"\xff\xd9"
    out = run_core(NeckBackend(robot), [(0.05, jpeg), (0.12, jpeg)])
    firsts = [f for _, _, f in out if f.frag_idx == 0]
    assert [round(f.pan, 3) for f in firsts] == [0.05, 0.12]
    assert [round(f.tilt, 3) for f in firsts] == [-0.05, -0.12]
    assert all(addr == (ADDR[0], 47111) for _, addr, _ in out)


def test_untagged_frames_dropped():
    robot = SimRobot(SimWorld.load(), Rig.load())
    assert run_core(NeckBackend(robot, known=False), [(0.05, b"\xff\xd8xx\xff\xd9")]) == []


def test_jpeg_passed_through_unchanged():
    robot = SimRobot(SimWorld.load(), Rig.load())
    jpeg = bytes(range(256)) * 20
    out = run_core(NeckBackend(robot), [(0.05, jpeg)])
    frags = sorted((f for _, _, f in out), key=lambda f: f.frag_idx)
    assert b"".join(f.payload for f in frags) == jpeg


def test_latest_frame_keeps_only_the_newest():
    lf = LatestFrame()
    assert lf.take() is None
    lf.put(1.0, b"a")
    lf.put(2.0, b"b")
    assert lf.take() == (2.0, b"b") and lf.take() is None


def test_find_brio(tmp_path):
    (tmp_path / "usb-046d_Brio_500_X-video-index0").touch()
    (tmp_path / "usb-046d_Brio_500_X-video-index1").touch()
    assert find_brio(str(tmp_path)).endswith("video-index0")
    assert find_brio(str(tmp_path / "none")) is None


class Unplugged:
    def read(self, now=None):
        return None


def run_core_wrists(wrists, head_frames, seconds=1.0):
    rig = Rig.load()
    robot = SimRobot(SimWorld.load(), rig)
    core = TeleopCore(ServerConfig(), NeckBackend(robot), rig, KEY, video="real", camera=FakeCameraSource(head_frames),
                      wrist_cams=wrists)
    hs, t, out = FakeHeadset(KEY), 0.0, []
    for _ in range(int(seconds / 0.01)):
        t += 0.01
        core.on_packet(hs.control_bytes(int(t * 1e6)), ADDR, t)
        for data, addr in core.tick(t):
            if data[:4] == b"GDS1":
                hs.on_state(data)
            elif data[:4] == b"GDV1":
                out.append(P.parse_fragment(data))
    return out


def test_wrist_frames_capped_at_15fps():
    frames = [(0.01 * k, b"\xff\xd8" + bytes([k % 256]) * 50 + b"\xff\xd9") for k in range(1, 100)]
    out = run_core_wrists({1: FakeCameraSource(list(frames)), 2: FakeCameraSource(list(frames))}, [])
    for cam in (1, 2):
        ids = {f.frame_id for f in out if f.cam == cam}
        assert 10 <= len(ids) <= 16, (cam, len(ids))
        assert all(f.pan == 0.0 and f.tilt == 0.0 for f in out if f.cam == cam)


def test_unplugged_wrist_does_not_stop_head_video():
    out = run_core_wrists({1: Unplugged(), 2: Unplugged()}, [(0.05, b"\xff\xd8head\xff\xd9")], seconds=0.3)
    assert [f.cam for f in out] == [0]


class FlakyCap:
    """A cv2.VideoCapture stand-in: fails `fail` times, then returns frames."""

    def __init__(self, fail: int):
        self.fail, self.released = fail, False

    def isOpened(self):
        return True

    def read(self):
        import numpy as np
        if self.fail > 0:
            self.fail -= 1
            return False, None
        return True, np.frombuffer(b"\xff\xd8jpeg\xff\xd9", dtype=np.uint8)

    def release(self):
        self.released = True


def test_unplugged_camera_backs_off_and_reopens():
    """Phase 3 review I6: a failing read sleeps (no hot loop) and, after 30 in a row, the device is reopened."""
    from teleopd.camera import V4L2MjpegSource
    caps = [FlakyCap(1000), FlakyCap(0)]
    opened, sleeps = [], []

    def opener():
        opened.append(1)
        return caps[len(opened) - 1]

    src = V4L2MjpegSource("/dev/video-x", opener=opener, sleep=sleeps.append, start=False)
    for _ in range(40):
        src.step()
    assert len(opened) == 2 and caps[0].released
    assert sleeps.count(0.05) >= 30 and 1.0 in sleeps
    assert src.read() is not None


def test_head_camera_opens_at_1080p():
    """The Brio's best mode; measured 2026-12-07 at ~24 fps alongside both wrist cameras at 640x400."""
    from teleopd.camera import V4L2MjpegSource
    src = V4L2MjpegSource("/dev/video-x", opener=lambda: FlakyCap(0), sleep=lambda s: None, start=False)
    assert src.size == (1920, 1080)
