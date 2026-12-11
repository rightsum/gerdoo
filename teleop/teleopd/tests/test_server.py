import asyncio
import dataclasses
import socket

import numpy as np
import pytest

from teleopd import protocol as P
from teleopd.config import GripConfig
from teleopd.fake_headset import FakeHeadset
from teleopd.kinematics import Rig
from teleopd.modes import Mode
from teleopd.server import ServerConfig, TeleopCore, TeleopServer
from teleopd.sim_robot import SimRobot, SimWorld

OPEN = GripConfig().open   # where a released trigger opens the gripper

KEY = b"\x42" * 32
ADDR = ("10.9.9.9", 50000)


@pytest.fixture(scope="module")
def rig():
    return Rig.load()


@pytest.fixture(scope="module")
def world():
    return SimWorld.load()


class Sim:
    """Drives a TeleopCore in simulated time with a FakeHeadset that answers every state packet."""

    def __init__(self, rig, world, start=None, video="none", hs=None):
        self.robot = SimRobot(world, rig, start=start)
        self.core = TeleopCore(ServerConfig(), self.robot, rig, KEY, video=video)
        self.hs = hs or FakeHeadset(KEY)
        self.t = 0.0
        self.sending = True
        self.video = []
        self.lidar = []
        self.tasks = []
        self.neck_log = {}

    def run(self, seconds: float):
        for _ in range(int(round(seconds / 0.01))):
            self.t += 0.01
            if self.sending:
                self.core.on_packet(self.hs.control_bytes(int(self.t * 1e6)), ADDR, self.t)
            self.neck_log[round(self.t, 2)] = self.robot.state().neck[0]
            for data, (ip, port) in self.core.tick(self.t):
                assert ip == ADDR[0]
                if data[:4] == b"GDS1":
                    self.hs.on_state(data)
                elif data[:4] == b"GDV1":
                    self.video.append((self.t, P.parse_fragment(data)))
                elif data[:4] == b"GDL1":
                    self.lidar.append(P.unpack_lidar(data, KEY))
                elif data[:4] == b"GDT1":
                    self.tasks.append(P.unpack_tasks(data, KEY))
        return self.hs.last

    def press(self, bit, hold_s=0.05):
        self.hs.hold(bit)
        self.run(hold_s)
        self.hs.hold(bit, False)
        self.run(0.02)

    def engage(self):
        self.run(0.1)
        self.press(P.B_X)
        for _ in range(150):
            if self.run(0.1).mode == Mode.MATCHING:
                break
        assert self.hs.last.mode == Mode.MATCHING
        self.hs.place_on_rings()
        self.run(0.2)
        self.hs.place_on_rings()  # the rings settle while the arms finish holding
        self.run(1.2)
        assert self.hs.last.mode == Mode.RAMPING, self.hs.last.mode
        self.run(3.1)
        assert self.hs.last.mode == Mode.FOLLOWING


def test_hello_gets_state_without_motion(rig, world):
    s = Sim(rig, world)
    q0 = s.robot.state().arm_q["R"].copy()
    st = s.run(0.5)
    assert st is not None and st.mode == Mode.LIMP and st.nonce != 0
    assert np.allclose(s.robot.state().arm_q["R"], q0)
    assert st.flags & P.S_SIM


def test_unauthenticated_gets_nothing(rig, world):
    s = Sim(rig, world, hs=FakeHeadset(b"\x01" * 32))
    for i in range(20):
        s.core.on_packet(s.hs.control_bytes(i), ADDR, i * 0.01)
        assert s.core.tick(i * 0.01) == []


def test_neck_follows_after_a(rig, world):
    s = Sim(rig, world)
    s.run(0.2)
    s.hs.look(20)
    s.run(0.3)
    assert abs(s.robot.state().neck[0]) < 1e-6  # neck-follow is off at connect
    s.press(P.B_A)
    s.run(0.5)
    assert s.robot.state().neck[0] == pytest.approx(np.radians(20), abs=0.01)


def test_full_engage_and_follow(rig, world):
    s = Sim(rig, world)
    s.engage()
    before = rig.arm("R").fk(s.robot.state().arm_q["R"]).tcp
    s.hs.move("R", [0, 0, -0.05])  # 5 cm along Godot -Z = forward
    s.run(1.0)
    after = rig.arm("R").fk(s.robot.state().arm_q["R"]).tcp
    assert after - before == pytest.approx([0.05, 0.0, 0.0], abs=0.006)


def test_trigger_closes_gripper_and_release_opens_it(rig, world):
    s = Sim(rig, world)
    s.engage()
    s.hs.c.r_trigger = 1.0
    s.run(1.0)
    assert s.robot.state().grip["R"] == pytest.approx(0.6, abs=0.01)
    assert s.hs.last.joints[15] == pytest.approx(1.0, abs=0.01)
    assert s.robot.state().grip["L"] == pytest.approx(OPEN, abs=0.01)
    s.hs.c.r_trigger = 0.0
    s.run(1.0)
    assert s.robot.state().grip["R"] == pytest.approx(OPEN, abs=0.01)


def test_squeeze_no_longer_moves_the_gripper(rig, world):
    s = Sim(rig, world)
    s.engage()
    s.hs.c.l_squeeze = s.hs.c.r_squeeze = 1.0
    s.run(1.0)
    assert s.robot.state().grip["L"] == pytest.approx(OPEN, abs=0.01)
    assert s.robot.state().grip["R"] == pytest.approx(OPEN, abs=0.01)


def test_right_trigger_clicking_the_menu_keeps_the_right_grip(rig, world):
    s = Sim(rig, world)
    s.engage()
    s.hs.c.flags |= P.F_POINTING
    s.hs.c.r_trigger = s.hs.c.l_trigger = 1.0
    s.run(1.0)
    assert s.robot.state().grip["R"] == pytest.approx(OPEN, abs=0.01)   # the click is the menu's
    assert s.robot.state().grip["L"] == pytest.approx(0.6, abs=0.01)   # the left hand is not pointing


def test_grip_force_drops_while_holding(rig, world):
    s = Sim(rig, world)
    s.engage()
    seen = []
    apply = s.robot.apply
    s.robot.apply = lambda t, dt: (seen.append((t.grip_force_cap, t.grip_speed)), apply(t, dt))[1]
    s.hs.c.r_trigger = 1.0
    s.run(0.2)
    assert seen[-1][0] == pytest.approx(0.40)   # closing: the menu's grip force
    assert seen[-1][1] >= 2.5                   # the servo may move as fast as the ramp asks
    s.run(1.5)
    assert seen[-1][0] == pytest.approx(0.25)   # closed and settled: hold force


def test_silence_holds(rig, world):
    s = Sim(rig, world)
    s.engage()
    s.sending = False
    s.run(0.25)
    assert s.core.machine.mode == Mode.HOLD


def test_new_session_mid_follow_holds(rig, world):
    s = Sim(rig, world)
    s.engage()
    nonce = s.hs.c.nonce
    s.hs = FakeHeadset(KEY, session=0x5E55)
    s.hs.c.nonce = nonce
    s.run(0.1)
    assert s.hs.last.mode == Mode.HOLD


def test_out_of_order_packet_ignored(rig, world):
    s = Sim(rig, world)
    s.run(0.2)
    s.hs.c.buttons = P.B_X
    old = s.hs.control_bytes(1)  # an X press that arrives late
    s.hs.c.buttons = 0
    s.run(0.2)
    s.core.on_packet(old, ADDR, s.t)  # stale seq: refused, so no button edges from it
    assert s.core.pending_edges == 0


def test_drive_assist_end_to_end(rig, world):
    s = Sim(rig, world, start=(2.05, 0.0, -np.pi / 2))  # facing the crate's side, sonar 0.705 m from its face
    s.hs.c.r_stick = [0.0, 1.0]
    levels = []
    for _ in range(80):
        levels.append(s.run(0.1).assist_level)
    assert 2 in levels and levels[-1] >= 2
    y = s.robot.state().base_pose[1]
    gap = y - (-0.825) - 0.12      # sonar 0.12 m ahead of the centre
    # the stop line is 15 cm + 0.3 s of travel; the assist's slow-down brings it in at ~0.05 m/s: 15-17 cm
    assert 0.145 <= gap <= 0.175, gap
    assert s.robot.state().drive[0] == 0.0


def test_video_tags_capture_angles(rig, world):
    s = Sim(rig, world, video="test")
    s.run(0.2)
    s.press(P.B_A)
    s.hs.look(40)
    s.run(1.0)
    pans = s.neck_log
    checked = 0
    for t_rx, f in s.video:
        t_cap = round(f.t_capture_us / 1e6, 2)
        if t_cap in pans and f.frag_idx == 0:
            assert f.pan == pytest.approx(pans[t_cap], abs=1e-6)
            assert t_rx - t_cap >= 0.06 - 1e-6
            checked += 1
    assert checked >= 10


def test_settings_applied_and_echoed(rig, world):
    s = Sim(rig, world)
    s.run(0.2)
    p = P.SettingsPacket(session=s.hs.c.session, seq=1, nonce=s.hs.c.nonce, rev=7, values={1: 0.5, 5: 1.0})
    s.core.on_packet(P.pack_settings(p, KEY), ADDR, s.t)
    st = s.run(0.1)
    assert st.settings_rev == 7 and s.core.settings[1] == 0.5


@pytest.mark.slow
def test_real_udp_roundtrip(rig, world):
    async def main():
        app = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        app.bind(("127.0.0.1", 0))
        app.setblocking(False)
        cfg = ServerConfig(bind="127.0.0.1", port=0, app_state_port=app.getsockname()[1])
        server = TeleopServer(cfg, SimRobot(world, rig), rig, KEY)
        stop = asyncio.Event()
        task = asyncio.create_task(server.run(stop))
        while server.port is None:
            await asyncio.sleep(0.01)
        hs = FakeHeadset(KEY)
        loop = asyncio.get_running_loop()
        got = None
        for i in range(50):
            app.sendto(hs.control_bytes(i), ("127.0.0.1", server.port))
            await asyncio.sleep(0.02)
            try:
                while True:
                    data = app.recv(4096)
                    if data[:4] == b"GDS1":
                        got = hs.on_state(data)
            except BlockingIOError:
                pass
        stop.set()
        await task
        app.close()
        return got

    st = asyncio.run(main())
    assert st is not None and st.mode == Mode.LIMP and st.echo_seq > 0


@pytest.mark.slow
def test_real_udp_video_leaves_on_its_own_socket(rig, world):
    """Video goes out from the paced sender's socket, never from the 100 Hz loop's (1080p stalled the loop on the
    robot, 2026-12-07), and whole frames still arrive."""
    async def main():
        app = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        app.bind(("127.0.0.1", 0))
        app.setblocking(False)
        vid = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        vid.bind(("127.0.0.1", 0))
        vid.setblocking(False)
        cfg = ServerConfig(bind="127.0.0.1", port=0, app_state_port=app.getsockname()[1],
                           app_video_port=vid.getsockname()[1], video_delay_s=0.0)
        server = TeleopServer(cfg, SimRobot(world, rig), rig, KEY, video="test")
        stop = asyncio.Event()
        task = asyncio.create_task(server.run(stop))
        while server.port is None:
            await asyncio.sleep(0.01)
        hs = FakeHeadset(KEY)
        frags, sources = [], set()
        for i in range(60):
            app.sendto(hs.control_bytes(i), ("127.0.0.1", server.port))
            await asyncio.sleep(0.02)
            try:
                while True:
                    data = app.recv(4096)
                    if data[:4] == b"GDS1":
                        hs.on_state(data)
            except BlockingIOError:
                pass
            try:
                while True:
                    data, src = vid.recvfrom(4096)
                    frags.append(P.parse_fragment(data))
                    sources.add(src[1])
            except BlockingIOError:
                pass
        stop.set()
        await task
        app.close()
        vid.close()
        return server.port, frags, sources

    port, frags, sources = asyncio.run(main())
    assert frags and port not in sources
    by_frame = {}
    for f in frags:
        by_frame.setdefault(f.frame_id, set()).add(f.frag_idx)
    assert any(len(v) == f.frag_count for f in frags for k, v in by_frame.items() if k == f.frame_id)


def test_new_session_recenters_on_first_packet(rig, world):
    s = Sim(rig, world)
    s.hs.c.head_pos = [0.3, 1.5, -0.2]
    s.hs.look(30)
    st = s.run(0.3)
    assert st.op_rest_pos == pytest.approx([0.3, 1.5, -0.2], abs=1e-6)
    assert st.op_rest_yaw == pytest.approx(np.radians(30), abs=1e-4)


def test_rings_carry_comfort_offset(rig, world):
    from teleopd.server import RING_OFFSET
    s = Sim(rig, world)
    st = s.run(0.2)
    tcp = rig.arm("R").fk(s.robot.state().arm_q["R"]).tcp
    assert st.ring_R[:3] == pytest.approx(list(tcp - rig.head_rest() + RING_OFFSET), abs=1e-5)
    assert RING_OFFSET[0] > 0 and RING_OFFSET[2] < 0  # further forward and lower than the robot's own geometry


def test_new_session_resets_neck_follow(rig, world):
    """Final review #1: neck-follow must be off at every connect, even after a previous session turned it on."""
    s = Sim(rig, world)
    s.run(0.2)
    s.press(P.B_A)
    assert s.hs.last.neck_follow == 1
    nonce = s.hs.c.nonce
    s.hs = FakeHeadset(KEY, session=0x5E55)
    s.hs.c.nonce = nonce
    s.hs.look(60)
    st = s.run(0.6)
    assert st.neck_follow == 0
    assert abs(s.robot.state().neck[0]) < 0.02


def test_retired_session_rejected(rig, world):
    """Final review #2: a late packet from a replaced session must not take the gate back."""
    s = Sim(rig, world)
    s.run(0.2)
    old = FakeHeadset(KEY, session=s.hs.c.session)
    old.c = P.ControlPacket(**vars(s.hs.c))
    nonce = s.hs.c.nonce
    s.hs = FakeHeadset(KEY, session=0x5E55)
    s.hs.c.nonce = nonce
    s.run(0.2)
    old.c.seq += 1000
    old.c.nonce = s.hs.c.nonce
    s.core.on_packet(old.control_bytes(1), ADDR, s.t)
    assert s.core.gate.session == 0x5E55


def test_client_ip_not_hijacked_by_replay(rig, world):
    """Final review #11: replies go to the address of the newest accepted packet only."""
    s = Sim(rig, world)
    s.run(0.2)
    replay = s.hs.control_bytes(1)
    s.run(0.1)
    s.core.on_packet(replay, ("10.6.6.6", 40000), s.t)  # stale seq, other address
    assert s.core.client_ip == ADDR[0]


def test_head_untracked_holds_neck(rig, world):
    """Final review #7: a packet without head tracking must not steer the neck or recentre."""
    s = Sim(rig, world)
    s.run(0.2)
    s.press(P.B_A)
    s.hs.look(20)
    s.run(0.5)
    pan = s.robot.state().neck[0]
    s.hs.c.flags &= ~P.F_HEAD
    s.hs.c.head_quat = [0.0, 0.0, 0.0, 1.0]
    s.run(0.5)
    assert s.robot.state().neck[0] == pytest.approx(pan, abs=0.01)


def test_starts_in_hold_when_arms_have_torque(rig, world):
    """Phase 2 Review Focus 2: a restarted teleopd must not drop arms that are out."""
    s = Sim(rig, world)
    s.robot.torque = {"L": True, "R": True}
    s.robot.q["R"] = s.robot.q["R"] + 0.3
    held = s.robot.q["R"].copy()
    core = TeleopCore(ServerConfig(), s.robot, rig, KEY)
    s.core = core
    st = s.run(0.3)
    assert st.mode == Mode.HOLD
    assert s.robot.torque["R"] and np.allclose(s.robot.q["R"], held, atol=1e-6)


class LinkyBackend:
    """A SimRobot whose robot link can be cut."""

    def __init__(self, robot):
        self.robot, self.link_ok, self.last_targets = robot, True, None

    def apply(self, t, dt):
        self.last_targets = t
        self.robot.apply(t, dt)

    def state(self):
        return self.robot.state()


def test_robot_link_loss_holds_and_stops(rig, world):
    s = Sim(rig, world)
    s.engage()
    b = LinkyBackend(s.robot)
    s.core.backend = b
    s.hs.c.r_stick = [0.0, 1.0]
    s.run(0.2)
    b.link_ok = False
    s.run(0.05)
    assert s.core.machine.mode == Mode.HOLD
    assert b.last_targets.drive == (0.0, 0.0)


def test_x_press_sends_rearm(rig, world):
    s = Sim(rig, world)
    b = LinkyBackend(s.robot)
    s.core.backend = b
    s.run(0.2)
    arms, neck = [], []
    s.hs.hold(P.B_X)
    for _ in range(5):
        s.run(0.01)
        arms.append(b.last_targets.rearm_arms)
        neck.append(b.last_targets.rearm_neck)
    assert any(arms) and not any(neck)


def test_speed_cap_overrides_the_menu(rig, world):
    """Phase 3 Review Focus 4: a menu speed of 270 deg/s still yields the 45 deg/s cap on the real robot."""
    s = Sim(rig, world)
    s.core = TeleopCore(ServerConfig(max_joint_speed_cap_dps=45.0), s.robot, rig, KEY)
    b = LinkyBackend(s.robot)
    s.core.backend = b
    s.run(0.2)
    p = P.SettingsPacket(session=s.hs.c.session, seq=1, nonce=s.hs.c.nonce, rev=2, values={2: 270.0})
    s.core.on_packet(P.pack_settings(p, KEY), ADDR, s.t)
    s.engage()
    speeds = []
    for _ in range(20):
        s.run(0.01)
        speeds.append(b.last_targets.max_joint_speed)
    assert max(speeds) <= np.radians(45.0) + 1e-9
    assert s.core.settings[2] == 270.0


def test_neck_hold_target_is_latched(rig, world):
    """Phase 2 review I5: a held neck keeps one target; it must not chase its own sag."""
    s = Sim(rig, world)
    b = LinkyBackend(s.robot)
    s.core.backend = b
    s.run(0.2)
    first = b.last_targets.neck
    s.robot.neck = s.robot.neck + 0.05      # the head sags a little
    s.run(0.2)
    assert b.last_targets.neck == first


def test_neck_hold_while_head_untracked_is_latched(rig, world):
    """Phase 2 review I5: following with the head untracked holds one pose too."""
    s = Sim(rig, world)
    b = LinkyBackend(s.robot)
    s.core.backend = b
    s.run(0.2)
    s.press(P.B_A)
    s.run(0.2)
    assert s.hs.last.neck_follow == 1
    s.hs.c.flags &= ~P.F_HEAD
    s.run(0.05)
    first = b.last_targets.neck
    s.robot.neck = s.robot.neck + 0.05
    s.run(0.2)
    assert b.last_targets.neck == first


def test_zero_speed_cap_is_a_cap_not_none(rig, world):
    """Phase 3 review I7: a cap of 0 must not mean "no cap"."""
    s = Sim(rig, world)
    s.core = TeleopCore(ServerConfig(max_joint_speed_cap_dps=0.0), s.robot, rig, KEY)
    b = LinkyBackend(s.robot)
    s.core.backend = b
    s.run(0.2)
    assert b.last_targets.max_joint_speed <= 1e-9


class UnreadBackend(LinkyBackend):
    """The real robot right after start: arms out and torqued, but one joint has not answered yet."""

    def __init__(self, robot):
        super().__init__(robot)
        self.known = False
        self.real = None

    def state(self):
        import dataclasses
        st = self.robot.state()
        if self.real is None:
            self.real = st.arm_q["R"].copy() + 0.3
        q = dict(st.arm_q)
        q["R"] = self.real if self.known else st.arm_q["R"]       # unknown: a made-up (fold-like) value
        return dataclasses.replace(st, arm_q=q, torque={"L": False, "R": True}, neck=(0.25, 0.0) if self.known
                                   else (0.0, 0.0), known={"L": True, "R": self.known, "N": self.known})


def test_hold_waits_for_every_joint_to_be_read(rig, world):
    """Phase 4 review I6: HOLD and the neck latch capture only poses the robot actually reported."""
    s = Sim(rig, world)
    b = UnreadBackend(s.robot)
    s.core = TeleopCore(ServerConfig(), b, rig, KEY)
    s.run(0.1)
    assert s.core.machine.mode == Mode.HOLD
    b.known = True
    s.run(0.1)
    assert np.allclose(b.last_targets.arm_q["R"], b.real)
    assert b.last_targets.neck == pytest.approx((0.25, 0.0))



class RecWriter:
    def __init__(self):
        self.saved = []
        self.total_episodes = 0

    def save_episode(self, ep):
        self.saved.append(ep)
        self.total_episodes += 1
        return self.total_episodes - 1


def rec_sim(rig, world, tmp_path, backend=None):
    from teleopd.recording import Recorder
    s = Sim(rig, world, video="test")
    w = RecWriter()
    rec = Recorder(tmp_path / "ds", ["head"], writer_factory=lambda cams: w)
    s.core = TeleopCore(ServerConfig(), backend or s.robot, rig, KEY, video="test", recorder=rec,
                        tasks=["pick up the cube", "open the drawer"], dataset="gerdoo-sim")
    return s, rec, w


def wait_until(cond, s, seconds=5.0):
    for _ in range(int(seconds / 0.05)):
        if cond():
            return True
        s.run(0.05)
    return cond()


def test_b_starts_and_stops_an_episode(rig, world, tmp_path):
    s, rec, w = rec_sim(rig, world, tmp_path)
    s.run(0.3)
    s.press(P.B_B)
    s.run(0.5)
    assert s.hs.last.rec_state == 1 and s.hs.last.rec_seconds > 0.4
    s.press(P.B_B)
    s.run(0.05)
    assert s.hs.last.rec_state == 2
    s.press(P.B_B)                                   # B while waiting: only a reminder
    assert s.hs.last.rec_state == 2


def test_save_and_discard_bits(rig, world, tmp_path):
    s, rec, w = rec_sim(rig, world, tmp_path)
    s.run(0.3)
    s.press(P.B_B)
    s.run(0.4)
    s.press(P.B_B)
    s.press(P.B_SAVE)
    assert wait_until(lambda: w.saved and s.hs.last.rec_saving == 0, s)
    assert s.hs.last.rec_state == 0 and s.hs.last.rec_saved == 1
    s.press(P.B_B)
    s.run(0.3)
    s.press(P.B_B)
    s.press(P.B_DISCARD)
    assert s.hs.last.rec_state == 0 and len(w.saved) == 1
    assert wait_until(lambda: not list((tmp_path / "ds/.raw").iterdir()), s)   # deleted off the loop


def test_episode_stops_when_the_headset_goes(rig, world, tmp_path):
    s, rec, w = rec_sim(rig, world, tmp_path)
    s.run(0.3)
    s.press(P.B_B)
    s.run(0.3)
    s.sending = False
    s.run(0.5)
    from teleopd.recording import RecState
    assert rec.state == RecState.PENDING


def test_episode_stops_on_robot_link_loss(rig, world, tmp_path):
    s0 = Sim(rig, world)
    b = LinkyBackend(s0.robot)
    s, rec, w = rec_sim(rig, world, tmp_path, backend=b)
    s.robot = s0.robot
    s.run(0.3)
    s.press(P.B_B)
    s.run(0.3)
    b.link_ok = False
    s.run(0.1)
    assert s.hs.last.rec_state == 2


def test_row_contents(rig, world, tmp_path):
    s, rec, w = rec_sim(rig, world, tmp_path)
    s.run(0.3)
    s.press(P.B_A)                                   # the neck follows: action neck = the commanded target
    s.hs.look(20.0)
    s.press(P.B_B)
    s.run(0.6)
    s.press(P.B_B)
    s.press(P.B_SAVE)
    assert wait_until(lambda: w.saved, s)
    ep = w.saved[0]
    assert ep.task == "pick up the cube" and ep.state.shape[1] == 20 and ep.action.shape[1] == 20
    assert ep.ee_pose.shape[1] == 14
    assert np.allclose(np.linalg.norm(ep.ee_pose[:, 3:7], axis=1), 1.0, atol=1e-4)
    assert 0.0 <= ep.state[:, 7].min() and ep.state[:, 15].max() <= 1.0          # grippers 0..1
    assert ep.action[-1, 16] > 0.1                                               # commanded pan toward the look
    assert len(ep.frames["head"]) == len(ep.state)


def test_task_list_packet(rig, world, tmp_path):
    s, rec, w = rec_sim(rig, world, tmp_path)
    s.run(1.2)
    assert s.tasks and s.tasks[-1].tasks == ["pick up the cube", "open the drawer"]
    assert s.tasks[-1].dataset == "gerdoo-sim"
    p = P.SettingsPacket(session=s.hs.c.session, seq=1, nonce=s.hs.c.nonce, rev=2, values={7: 1.0})
    s.core.on_packet(P.pack_settings(p, KEY), ADDR, s.t)
    s.run(0.1)
    assert s.hs.last.rec_task == 1
    s.press(P.B_B)
    assert rec.task == "open the drawer"


def test_a_pending_episode_is_offered_after_a_restart(rig, world, tmp_path):
    s, rec, w = rec_sim(rig, world, tmp_path)
    s.run(0.3)
    s.press(P.B_B)
    s.run(0.3)
    s.press(P.B_B)                                     # stopped, then teleopd restarts before Save/Discard
    s2, rec2, w2 = rec_sim(rig, world, tmp_path)
    s2.run(0.3)
    assert s2.hs.last.rec_state == 2


class FakePanel:
    def __init__(self):
        self.acts = []

    def act(self, page, item, value):
        self.acts.append((page, item, value))

    def pages(self):
        return {"Audio": {"items": [{"id": 1, "kind": "slider", "label": "Volume", "value": 55, "min": 0,
                                     "max": 100, "step": 5}], "waiting": False},
                "Battery": {"items": [], "waiting": True}}


def test_menu_pages_and_actions_go_through_the_panel(rig, world):
    s = Sim(rig, world)
    panel = FakePanel()
    s.core = TeleopCore(ServerConfig(), s.robot, rig, KEY, panel=panel)
    menus = []
    orig = s.run

    def run(seconds):
        for _ in range(int(round(seconds / 0.01))):
            s.t += 0.01
            s.core.on_packet(s.hs.control_bytes(int(s.t * 1e6)), ADDR, s.t)
            for data, _addr in s.core.tick(s.t):
                if data[:4] == b"GDS1":
                    s.hs.on_state(data)
                elif data[:4] == b"GDM1":
                    menus.append(P.unpack_menu(data, KEY))
    s.run = run
    s.run(1.0)
    assert {m.page for m in menus} == {"Audio", "Battery"}
    a = P.ActionPacket(session=s.hs.c.session, seq=1, nonce=s.hs.c.nonce, page="Audio", item=1, value=30.0)
    s.core.on_packet(P.pack_action(a, KEY), ADDR, s.t)
    assert panel.acts == [("Audio", 1, 30.0)]
    stale = P.ActionPacket(session=s.hs.c.session ^ 1, seq=2, nonce=s.hs.c.nonce, page="Audio", item=1, value=0.0)
    s.core.on_packet(P.pack_action(stale, KEY), ADDR, s.t)
    assert len(panel.acts) == 1                       # another session's action is ignored
    assert orig


def test_a_recorder_error_never_stops_the_loop(rig, world, tmp_path):
    """Review I4: an exception inside recording becomes a note; the 100 Hz loop goes on."""
    s, rec, w = rec_sim(rig, world, tmp_path)

    def boom(*a, **kw):
        raise OSError("disk on fire")
    rec.start = boom
    s.run(0.3)
    s.press(P.B_B)
    s.run(0.2)
    assert s.hs.last is not None and s.hs.last.rec_state == 0


def test_stop_on_the_robot_ends_vr_control(rig, world):
    """Phase 6: Flask's hold-to-stop tells teleopd over localhost (GDX1); the headset sees the stop."""
    s = Sim(rig, world)
    shown = []
    s.core = TeleopCore(ServerConfig(), s.robot, rig, KEY, screen=shown.append)
    s.run(0.3)
    assert {"live": True, "stopped": False} in shown                 # the touchscreen offers the stop
    s.press(P.B_A)
    s.core.on_local(b"GDX1stop", s.t)
    s.run(0.1)
    st = s.hs.last
    assert st.flags & P.S_STOPPED and st.mode == int(Mode.LIMP) and st.neck_follow == 0
    s.press(P.B_X)
    assert s.hs.last.mode == int(Mode.LIMP)                          # refused while stopped
    s.core.on_local(b"GDX1resume", s.t)
    s.run(0.1)
    assert not s.hs.last.flags & P.S_STOPPED
    s.press(P.B_X)
    assert s.hs.last.mode != int(Mode.LIMP)
    s.core.on_local(b"garbage", s.t)                                 # anything else is ignored


def test_server_listens_for_the_stop_on_localhost(rig, world):
    async def main():
        srv = TeleopServer(ServerConfig(bind="127.0.0.1", port=0, local_port=0), SimRobot(world, rig), rig, KEY)
        stop = asyncio.Event()
        task = asyncio.create_task(srv.run(stop))
        while srv.local_port is None:
            await asyncio.sleep(0.01)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.sendto(b"GDX1stop", ("127.0.0.1", srv.local_port))
        s.close()
        for _ in range(50):
            if srv.core.stopped:
                break
            await asyncio.sleep(0.01)
        stop.set()
        await task
        return srv.core.stopped
    assert asyncio.run(main())


def test_a_menu_page_error_never_stops_the_loop(rig, world):
    """Phase 6 review I1: whatever the panel proxy does, the 100 Hz tick goes on."""
    class Broken(FakePanel):
        def pages(self):
            raise TypeError("unsupported format string passed to NoneType.__format__")
    s = Sim(rig, world)
    s.core = TeleopCore(ServerConfig(), s.robot, rig, KEY, panel=Broken())
    s.run(1.0)
    assert s.hs.last is not None


def test_screen_state_is_reposted(rig, world):
    """Phase 6 review I3: robot-face forgets on restart and posts can fail; teleopd repeats live/stopped."""
    s = Sim(rig, world)
    shown = []
    s.core = TeleopCore(ServerConfig(), s.robot, rig, KEY, screen=shown.append)
    s.run(10.0)
    posts = [d for d in shown if "live" in d and "stopped" in d]
    assert len(posts) >= 3 and posts[-1] == {"live": True, "stopped": False}


def test_core_can_start_stopped(rig, world):
    s = Sim(rig, world)
    s.core = TeleopCore(ServerConfig(), s.robot, rig, KEY, stopped=True)
    s.run(0.3)
    assert s.hs.last.flags & P.S_STOPPED and s.hs.last.mode == int(Mode.LIMP)


def _to_matching(s):
    s.run(0.1)
    s.press(P.B_X)
    for _ in range(60):
        if s.run(0.1).mode == Mode.MATCHING:
            return
    raise AssertionError("never reached MATCHING")


def test_rings_match_within_a_hand_width(rig, world):
    """In the headset 3 cm and 15 deg was too precise to find; the mapping is relative, so 6 cm / 30 deg is safe."""
    s = Sim(rig, world)
    _to_matching(s)
    s.hs.place_on_rings()
    s.hs.move("L", [0.04, -0.03, 0.02])            # about 5 cm off
    s.hs.move("R", [-0.03, 0.03, -0.03])
    for side in ("left_quat", "right_quat"):     # and about 30 degrees of wrist twist
        q = np.array(getattr(s.hs.c, side))
        tw = np.array([0.0, 0.0, np.sin(np.radians(15)), np.cos(np.radians(15))])
        x1, y1, z1, w1 = q
        x2, y2, z2, w2 = tw
        setattr(s.hs.c, side, [w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2, w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
                               w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2, w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2])
    s.run(0.2)
    assert s.hs.last.match_bits == 3


def test_a_pushed_stick_that_does_not_drive_says_why(rig, world):
    """In the headset the sticks seemed dead: when a pushed stick does not drive, the operator is told why."""
    s = Sim(rig, world)
    s.run(0.3)
    s.hs.c.flags &= ~P.F_FOCUSED                     # e.g. the headset's system menu has focus
    s.hs.c.r_stick = [0.0, 1.0]
    notes = set()
    for _ in range(40):
        s.run(0.1)
        notes.add(s.hs.last.note)
    assert any("not focused" in n.lower() for n in notes), notes


def test_log_input_prints_what_the_headset_sends(rig, world, capsys):
    s = Sim(rig, world)
    s.core = TeleopCore(ServerConfig(), s.robot, rig, KEY, log_input=True)
    s.run(0.2)
    s.hs.c.r_stick = [0.0, 0.8]
    s.run(0.3)
    out = capsys.readouterr().out
    assert "input:" in out and "R +0.0,+0.8" in out


def test_driving_is_logged_for_the_veer_check(rig, world, tmp_path):
    import csv
    s = Sim(rig, world)
    s.core = TeleopCore(ServerConfig(drive_log_dir=str(tmp_path)), s.robot, rig, KEY)
    s.run(0.3)
    s.hs.c.r_stick = [0.0, 1.0]
    s.run(1.0)
    s.core.close()
    rows = [r for f in tmp_path.glob("*.csv") for r in csv.DictReader(f.open())]
    assert len(rows) > 50
    assert max(float(r["cmd_v"]) for r in rows) > 0.15
    assert max(float(r["meas_v"]) for r in rows) > 0.15


def squeeze_click(s, value=1.0):
    s.hs.c.r_squeeze = value
    s.run(0.05)
    s.hs.c.r_squeeze = 0.0
    s.run(0.05)


def gear(s):
    return P.state_gear(s.hs.last.flags)


def test_right_squeeze_cycles_the_gear_and_the_state_reports_it(rig, world):
    s = Sim(rig, world)
    s.run(0.2)
    assert gear(s) == 1
    seen = []
    for _ in range(3):
        squeeze_click(s)
        seen.append(gear(s))
    assert seen == [2, 3, 1]
    squeeze_click(s, 0.7)        # a half squeeze is not a click
    assert gear(s) == 1


def test_left_squeeze_does_not_shift(rig, world):
    s = Sim(rig, world)
    s.run(0.2)
    s.hs.c.l_squeeze = 1.0
    s.run(0.1)
    s.hs.c.l_squeeze = 0.0
    s.run(0.1)
    assert gear(s) == 1


def test_a_stick_resting_off_centre_neither_drives_nor_blocks_driving(rig, world):
    # the right stick rests at +0.12..+0.16 (logs 079, 080): with a 0.12 deadzone it crept, or kept "let go of both
    # sticks" up, so the wheels were set aside. At rest it must read as centred and drive nothing.
    s = Sim(rig, world)
    s.hs.c.r_stick = [0.0, 0.16]
    s.run(1.0)
    assert s.core.drive_cmd == pytest.approx((0.0, 0.0))
    s.hs.c.r_stick = [0.0, 1.0]
    s.run(1.0)
    assert s.core.drive_cmd[0] > 0.1


def test_the_gear_sets_the_drive_limits(rig, world):
    s = Sim(rig, world)
    s.run(0.2)
    s.hs.c.r_stick = [0.0, 1.0]
    s.run(1.0)
    assert s.core.drive_cmd[0] == pytest.approx(0.20)
    s.hs.c.r_stick = [0.0, 0.0]
    s.run(1.0)
    squeeze_click(s)
    squeeze_click(s)
    assert gear(s) == 3
    s.hs.c.r_stick = [0.0, 1.0]
    s.run(1.2)
    assert s.core.drive_cmd[0] == pytest.approx(0.45)
    s.hs.c.r_stick = [0.0, 0.0]
    s.hs.c.l_stick = [-1.0, 0.0]
    s.run(1.2)
    assert s.core.drive_cmd[1] == pytest.approx(1.6)


def test_a_new_session_starts_in_gear_1(rig, world):
    s = Sim(rig, world)
    s.run(0.2)
    squeeze_click(s)
    assert gear(s) == 2
    nonce = s.hs.c.nonce
    s.hs = FakeHeadset(KEY, session=0x5E55)   # the app restarted
    s.hs.c.nonce = nonce
    s.hs.c.r_squeeze = 1.0                    # squeezing as it connects: not a click
    s.run(0.2)
    assert gear(s) == 1


def test_the_menu_sets_a_gear(rig, world):
    s = Sim(rig, world)
    s.run(0.2)
    s.press(P.B_GEAR3)
    assert gear(s) == 3
    s.press(P.B_GEAR1)
    assert gear(s) == 1


def _swing_into_body(rig, core):
    """READY with the right shoulder yawed until the model says the arm is in the body, and a bit further."""
    m = core.guard.model
    for sign in (1, -1):
        for a in np.linspace(0, 1.5, 61):
            q = core.ready_q["R"].copy()
            q[0] += sign * a
            if m.distances("R", q, [core.ready_q["L"]], (0.0, 0.0)).min() < 0.004:
                q[0] += sign * 0.3
                return q
    raise AssertionError("no j1 swing from READY reaches the body")


def _notes(s, seconds):
    seen = []
    for _ in range(int(round(seconds / 0.05))):
        st = s.run(0.05)
        if st.note and st.note not in seen:
            seen.append(st.note)
    return st, seen


def test_no_way_to_ready_says_so_and_holds(rig, world):
    s = Sim(rig, world)
    start = s.robot.state().arm_q["R"].copy()
    s.core.ready_q["R"] = _swing_into_body(rig, s.core)
    s.run(0.1)
    s.press(P.B_X)
    st, notes = _notes(s, 6.0)
    assert any(n.startswith("No clear way to READY") for n in notes), notes
    assert np.max(np.abs(s.robot.state().arm_q["R"] - start)) < 0.02   # it never set off
    assert st.mode == Mode.MATCHING   # the unfold gives up where the arm is: the rings can take it from there


def test_unfold_from_the_rest_goes_around_the_body(rig, world):
    s = Sim(rig, world)
    s.run(0.1)
    s.press(P.B_X)
    for _ in range(150):
        if s.run(0.1).mode == Mode.MATCHING:
            break
    assert s.hs.last.mode == Mode.MATCHING
    assert s.core.guard_stops == 0   # the planned way, not the straight one the guard stops (test_arm_path)
    for side in "LR":
        assert np.max(np.abs(s.robot.state().arm_q[side] - s.core.ready_q[side])) < 0.03


def test_fold_goes_back_to_the_rest_then_limp(rig, world):
    s = Sim(rig, world)
    s.engage()
    s.press(P.B_FOLD)
    for _ in range(150):
        if s.run(0.1).mode == Mode.LIMP:
            break
    assert s.hs.last.mode == Mode.LIMP
    for side in "LR":   # all the way onto the rest before it lets go: no drop
        assert np.max(np.abs(s.robot.state().arm_q[side] - s.core.fold_q[side])) < 0.03


def _quick_planner(core, rig):
    from teleopd.arm_path import ArmPlanner, PlanConfig, urdf_limits
    core.planner = ArmPlanner(core.guard.model, urdf_limits(rig), PlanConfig(iters=150, attempts=1))


def test_a_fold_with_no_way_back_holds_then_lets_go_after_a_while(rig, world):
    s = Sim(rig, world)
    s.engage()
    _quick_planner(s.core, rig)
    s.core.fold_q["R"] = _swing_into_body(rig, s.core)
    s.press(P.B_FOLD)
    st, notes = _notes(s, 6.0)
    assert any(n.startswith("No clear way to the rest") for n in notes), notes
    assert st.mode == Mode.FOLDING and s.robot.state().torque["R"]   # held: going limp out there would drop it
    st, notes = _notes(s, s.core.cfg.fold_give_up_s)
    assert st.mode == Mode.LIMP   # nobody may be there (a hot-servo or unattended fold): not held for ever
    assert any(n.startswith("Fold stuck") for n in notes), notes


def test_a_sagging_arm_still_unfolds_and_folds(rig, world):
    # the real servos may settle a few degrees short of a pose under the arm's weight: neither the waypoints nor
    # the goal may wait for 0.03 rad on every joint (review, log 079)
    class Sag:
        def __init__(self, robot):
            self.robot = robot

        def __getattr__(self, name):
            return getattr(self.robot, name)

        def state(self):
            st = self.robot.state()
            q = dict(st.arm_q)
            q["R"] = q["R"] - np.array([0, 0.06, 0, 0, 0, 0, 0]) * (1.0 if st.torque.get("R") else 0.0)
            return dataclasses.replace(st, arm_q=q)

    s = Sim(rig, world)
    s.core = TeleopCore(ServerConfig(), Sag(s.robot), rig, KEY)
    s.run(0.1)
    s.press(P.B_X)
    for _ in range(200):
        if s.run(0.1).mode == Mode.MATCHING:
            break
    assert s.hs.last.mode == Mode.MATCHING
    s.press(P.B_FOLD)
    for _ in range(200):
        if s.run(0.1).mode == Mode.LIMP:
            break
    assert s.hs.last.mode == Mode.LIMP


def test_ready_inside_the_floor_margin_is_refused_not_hung(rig, world):
    # READY nudged until the gripper is under 1 cm off the floor: no plan goes there, and the unfold does not hang
    s = Sim(rig, world)
    s.core.ready_q["R"] = s.core.ready_q["R"] + np.array([0, 0, 0.45, 0, 0, 0, 0])   # the gripper 5 mm off the floor
    _quick_planner(s.core, rig)
    m = s.core.guard.model
    floor_pairs = [i for i, n in enumerate(m.pair_names("R")) if n.endswith("/ floor")]
    assert m.distances("R", s.core.ready_q["R"], [s.core.ready_q["L"]], (0, 0))[floor_pairs].min() < 0.01
    start = s.robot.state().arm_q["R"].copy()
    s.run(0.1)
    s.press(P.B_X)
    st, notes = _notes(s, 8.0)
    assert "No clear way to READY for the right arm" in notes, notes
    assert st.mode == Mode.MATCHING and np.max(np.abs(s.robot.state().arm_q["R"] - start)) < 0.02


def test_aborting_an_unfold_does_not_wait_for_its_plans(rig, world):
    import os
    import time
    s = Sim(rig, world)
    s.core.plan_in_background()
    s.core.plan_pool.submit(os.getpid).result(timeout=30)
    s.run(0.1)
    s.press(P.B_X)
    old = s.core.plan_pool
    jobs = [s.core.route[side].job for side in "LR"]
    assert not all(j.done() for j in jobs)
    s.press(P.B_X)   # X again while unfolding: fold. Its plans go to a fresh worker, not behind the unwanted ones
    assert s.core.plan_pool is not old
    end = time.monotonic() + 30
    while time.monotonic() < end and s.hs.last.mode != Mode.LIMP:
        s.run(0.05)
    assert s.hs.last.mode == Mode.LIMP
    s.core.close()


def test_the_server_plans_in_the_background(rig, world):
    import time
    s = Sim(rig, world)
    s.core.plan_in_background()
    start = s.robot.state().arm_q["R"].copy()
    s.run(0.1)
    s.press(P.B_X)
    slowest, held = 0.0, True
    end = time.monotonic() + 30
    while time.monotonic() < end and s.hs.last.mode != Mode.MATCHING:
        t0 = time.monotonic()
        s.run(0.01)
        slowest = max(slowest, time.monotonic() - t0)
        r = s.core.route["R"]
        if r is not None and r.path is None and np.max(np.abs(s.robot.state().arm_q["R"] - r.hold)) > 0.02:
            held = False
        time.sleep(0.002)
    assert s.hs.last.mode == Mode.MATCHING
    assert held                    # the arm waits for its plan
    assert slowest < 0.25          # and the tick never waits for it


def test_normal_unfold_is_not_blocked(rig, world):
    s = Sim(rig, world)
    s.run(0.1)
    s.press(P.B_X)
    for _ in range(60):
        if s.run(0.1).mode == Mode.MATCHING:
            break
    assert s.hs.last.mode == Mode.MATCHING
    assert not (s.hs.last.flags & (P.S_CLAMPED_L | P.S_CLAMPED_R))


def test_the_planner_keeps_to_the_robots_calibrated_ranges(rig, world):
    class Narrow:
        def __init__(self, robot):
            self.robot = robot

        def __getattr__(self, name):
            return getattr(self.robot, name)

        def arm_limits(self, side):
            return (np.full(7, -1.3), np.full(7, 1.3)) if side == "R" else None

    s = Sim(rig, world)
    core = TeleopCore(ServerConfig(), Narrow(s.robot), rig, KEY)
    lo, hi = core.planner.limits["R"]
    urdf = [rig.by_name[f"R_j{k}"] for k in range(1, 8)]
    assert np.allclose(lo, np.maximum(-1.3, [j.lower + 0.05 for j in urdf]))
    assert np.allclose(hi, np.minimum(1.3, [j.upper - 0.05 for j in urdf]))
    assert np.allclose(core.planner.limits["L"][0], [j.lower + 0.05 for j in (rig.by_name[f"L_j{k}"] for k in range(1, 8))])


def test_a_crashed_planner_worker_says_so_and_the_next_unfold_works(rig, world):
    import os
    s = Sim(rig, world)
    s.core.plan_in_background()
    s.core.plan_pool.submit(os.getpid).result(timeout=30)   # the worker is a separate process
    assert s.core.plan_pool.submit(os.getpid).result() != os.getpid()
    for p in list(s.core.plan_pool._processes.values()):
        p.kill()
        p.join()
    start = {side: q.copy() for side, q in s.robot.state().arm_q.items()}
    s.run(0.1)
    s.press(P.B_X)
    st, notes = _notes(s, 3.0)
    failed = [side for side, word in (("L", "left"), ("R", "right"))
              if f"No clear way to READY for the {word} arm" in notes]
    assert failed, notes                       # whichever arm asked the dead worker says so
    for side in failed:                        # and stays where it was
        assert np.max(np.abs(s.robot.state().arm_q[side] - start[side])) < 0.02
    import time
    s.press(P.B_FOLD)   # then fold, and unfold again: both arms plan on the new worker
    end = time.monotonic() + 60
    while time.monotonic() < end and s.hs.last.mode != Mode.LIMP:
        s.run(0.05)
    s.press(P.B_X)
    while time.monotonic() < end and s.hs.last.mode != Mode.MATCHING:
        s.run(0.05)
    assert s.hs.last.mode == Mode.MATCHING
    for side in "LR":
        assert np.max(np.abs(s.robot.state().arm_q[side] - s.core.ready_q[side])) < 0.03


def test_closing_the_core_stops_the_planner_worker(rig, world):
    import os
    s = Sim(rig, world)
    s.core.plan_in_background()
    pool = s.core.plan_pool
    pool.submit(os.getpid).result(timeout=30)
    procs = list(pool._processes.values())
    s.core.close()
    for p in procs:
        p.join(timeout=10)
        assert not p.is_alive()


def test_an_arm_resting_still_before_x_still_unfolds(rig, world):
    # on the robot the arm sat still at rest for 20 s before X, and the unfold gave up at once (log 079): the
    # "no progress" clocks start with the move, not when the arm last moved
    s = Sim(rig, world)
    s.core = TeleopCore(ServerConfig(unfold_give_up_s=2.0), s.robot, rig, KEY)
    s.run(3.0)
    s.press(P.B_X)
    st, notes = _notes(s, 8.0)
    assert not any(n.startswith("Unfold stopped short") for n in notes), notes
    assert np.max(np.abs(s.robot.state().arm_q["R"] - s.core.ready_q["R"])) < 0.03


def test_a_fold_after_a_long_hold_folds_instead_of_dropping_the_arm(rig, world):
    s = Sim(rig, world)
    s.core = TeleopCore(ServerConfig(fold_give_up_s=3.0), s.robot, rig, KEY)
    s.engage()
    s.run(4.0)   # held still out at READY for longer than the fold's give-up time
    s.press(P.B_FOLD)
    for _ in range(150):
        if s.run(0.1).mode == Mode.LIMP:
            break
    assert s.hs.last.mode == Mode.LIMP
    assert np.max(np.abs(s.robot.state().arm_q["R"] - s.core.fold_q["R"])) < 0.03   # on the rest, not dropped


def test_following_is_logged_and_the_report_finds_the_hands_way(rig, world, tmp_path):
    from teleopd.arm_log import follow_report
    import time as _time
    s = Sim(rig, world)
    s.core = TeleopCore(ServerConfig(arm_log_dir=str(tmp_path)), s.robot, rig, KEY)
    t0 = _time.time()
    s.engage()
    for _ in range(5):
        s.hs.move("R", [0, 0, -0.01])  # 1 cm along Godot -Z = forward, each tenth of a second
        s.run(0.1)
    s.run(1.0)
    s.core.close()
    r = follow_report(tmp_path, t0 - 1)["R"]
    assert r["moves"] >= 1
    assert all(m["hand_meas_cos"] > 0.9 for m in r["by_move"]), r


@pytest.mark.parametrize("d_godot", [[0, 0, -0.08], [-0.08, 0, 0], [0, 0.08, 0], [0.06, -0.06, 0]],
                         ids=["forward", "left", "up", "right-down"])
def test_a_slow_arm_still_goes_the_hands_way(rig, world, d_godot):
    # on the robot at a 20 deg/s cap the arm went "a different way from my hand" (log 079): the hand outran the
    # arm, every joint ran at the servo speed in its own direction, and the gripper left the hand's line
    s = Sim(rig, world)
    s.core = TeleopCore(ServerConfig(max_joint_speed_cap_dps=20.0), s.robot, rig, KEY)
    s.engage()
    fk = rig.arm("R").fk
    t0 = fk(s.robot.state().arm_q["R"]).tcp
    want = np.array([-d_godot[2], -d_godot[0], d_godot[1]])   # Godot (x right, y up, -z fwd) to robot (x fwd, y left)
    want /= np.linalg.norm(want)
    worst = 1.0
    for k in range(160):   # 8 s: 8 cm can take ~1 rad on several joints, at 20 deg/s
        if k < 8:
            s.hs.move("R", list(np.array(d_godot) / 8))   # the hand: 8 cm in 0.4 s, far faster than the arm
        s.run(0.05)
        d = fk(s.robot.state().arm_q["R"]).tcp - t0
        along = d @ want
        if along > 0.01:
            worst = min(worst, along / np.linalg.norm(d))   # cos of the gripper's way so far with the hand's
    assert along > 0.05, along   # forward from READY ends at ~6 cm: the reach with the gripper's angle kept
    assert worst > 0.95, worst


@pytest.mark.parametrize("side", ["R", "L"])
def test_at_ready_the_wrist_camera_is_upright(rig, side):
    # READY gave the IK no "up", so the right wrist camera ended 132 deg from upright: the operator's wrist view
    # upside down, and every turn of the hand looked wrong in it (log 080)
    from teleopd.collision import CollisionModel
    core = TeleopCore(ServerConfig(), SimRobot(SimWorld.load(), rig), rig, KEY)
    cam = rig.data["wrist_camera"][side]
    R, _ = CollisionModel.load(rig).chains[side].frames(core.ready_q[side][None])
    fwd, up = R[0, 6] @ np.array(cam["forward"]), R[0, 6] @ np.array(cam["up"])
    roll = np.degrees(np.arctan2(-np.cross(fwd, up)[2], up[2]))
    assert abs(roll) < 10, roll
    assert fwd[0] > 0.6 and fwd[2] < -0.4   # still looking forward and down at the work in front
    core.close()
