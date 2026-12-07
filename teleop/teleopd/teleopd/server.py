"""teleopd: the robot side of VR teleoperation.

TeleopCore is pure (packets in, packets out, injected time) so it can be tested in simulated time;
TeleopServer wraps it in an asyncio UDP loop at 100 Hz.
"""
from __future__ import annotations

import asyncio
import dataclasses
import json
from collections import deque
from dataclasses import dataclass

import numpy as np

from . import protocol as P
from .assist import AssistSetting, drive_assist
from .backend import RobotBackend, Targets
from .config import DriveConfig, EngageConfig, GripConfig, NeckConfig, Timing, Workspace
from .frames import Pose, mat_to_quat
from .ik import ArmIK
from .kinematics import FOLD_L, FOLD_R, Rig
from .latency import Percentiles
from .recording import RecState
from .mapping import ArmMapper, OperatorFrame, head_to_neck, squeeze_to_grip, sticks_to_drive
from .modes import ArmCmd, Inputs, Mode, ModeMachine, NeckCmd
from .test_video import DelayLine, TestPatternCamera
from .video_send import VideoSender, split_video

SIDES = ("L", "R")
DEFAULT_SETTINGS = {1: 1.0, 2: 90.0, 3: 0.40, 4: 0.60, 5: 2.0, 6: 0.30, 7: 0.0}
WRIST_NAMES = {1: "left_wrist", 2: "right_wrist"}
NOTE_REC = 40
NOTE_DRIVE = 41
DEFAULT_TASK = "Gerdoo teleoperation"
READY_POS = {"L": np.array([0.32, 0.20, 0.12]), "R": np.array([0.32, -0.20, 0.12])}
READY_DIR = np.array([1.0, 0.0, -0.9]) / np.linalg.norm([1.0, 0.0, -0.9])
NOTE_SHOW_S = 0.5
# Rings sit this much further forward and lower than the grippers do relative to the robot's camera (18 cm ahead),
# so the operator's hands start at chest height instead of the chin. The arm mapping is relative, so this only
# moves where the hands start.
RING_OFFSET = np.array([0.15, 0.0, -0.15])


@dataclass(frozen=True)
class ServerConfig:
    bind: str = "0.0.0.0"
    port: int = 47100
    app_state_port: int = 47110
    app_video_port: int = 47111
    arms: tuple = SIDES
    video_delay_s: float = 0.06
    tick_s: float = 0.01
    move_speed: float = 0.8   # rad/s while unfolding / folding
    neck_speed: float = 4.7   # rad/s (STS3215: 60 deg in 0.222 s)
    max_joint_speed_cap_dps: float | None = None
    local_port: int = 47121   # 127.0.0.1 only: robot-face's hold-to-stop / resume (GDX1)  # the real robot's first sessions: 45 deg/s whatever the menu says


class TeleopCore:
    def __init__(self, cfg: ServerConfig, backend: RobotBackend, rig: Rig, key: bytes, video: str = "none",
                 camera=None, wrist_cams: dict | None = None, lidar=None, recorder=None, tasks=None,
                 dataset: str = "", panel=None, pairing=None, robot_name: str = "Gerdoo", screen=None,
                 latency_csv=None, stopped: bool = False, log_input: bool = False):
        self.cfg, self.backend, self.rig, self.key = cfg, backend, rig, key
        self.log_input = log_input   # print what the headset sends, whenever it changes (diagnosis)
        self._input_seen = None
        self.ctrl_gap = Percentiles()   # milliseconds between accepted control packets (spec 6.12)
        self.loop_late = Percentiles()  # how late each tick ran (TeleopServer fills it)
        self._csv = None
        if latency_csv:                 # the neck's catch-up: head target vs measured pan, every tick
            self._csv = open(latency_csv, "w", buffering=1 << 16)
            self._csv.write("t,head_pan_target,neck_pan\n")
        self.screen = screen       # callable(dict): what the robot's touchscreen shows (live session, stop)
        self.stopped = stopped     # stopped on the touchscreen until released there
        self._drive_note_at = -1e9
        self.live = False
        self.pairing = pairing     # pairing_service.PairingService: a code on the robot's screen (phase 6)
        self.robot_name = robot_name
        self.pairing_out: list[tuple[bytes, tuple]] = []
        self.panel = panel         # panel.PanelProxy: the web panel's slow controls (phase 6)
        self.menu_seq = 0
        self.menu_sent: dict[str, str] = {}
        self.menu_rr = 0
        self.recorder = recorder   # recording.Recorder: B starts/stops episodes (phase 5)
        self.tasks = list(tasks) if tasks else [DEFAULT_TASK]
        self.dataset = dataset
        self.tasks_seq = 0
        if recorder is not None:
            recorder.restore_pending()   # an episode left undecided by a restart waits for Save / Discard
        self.lidar = lidar   # LidarListener (real robot); used only when the backend reports no LiDAR of its own
        self.head_cam = camera if video == "real" else None
        self.wrist_cams = (wrist_cams or {}) if video == "real" else {}
        self.wrist_next = {c: 0.0 for c in self.wrist_cams}
        self.wrist_ids = {c: 0 for c in self.wrist_cams}
        self.wrist_pending: dict = {c: None for c in self.wrist_cams}
        self.engage_cfg, self.timing, self.grip_cfg = EngageConfig(), Timing(), GripConfig()
        self.nonces = P.NonceBook()
        self.gate = P.SessionGate(self.nonces)
        st0 = backend.state()
        arms_out = any(st0.torque.get(s_, False) for s_ in SIDES)  # a restarted teleopd must not drop arms that are out
        self.machine = ModeMachine(self.engage_cfg, self.timing, Mode.HOLD if arms_out else Mode.LIMP)
        self.frame = OperatorFrame()
        self.mappers = {s: ArmMapper(Workspace()) for s in SIDES}
        self.iks = {s: ArmIK(rig.arm(s)) for s in SIDES}
        fold = {"L": FOLD_L, "R": FOLD_R}
        self.fold_q = fold
        self.ready_q = {s: self.iks[s].solve(READY_POS[s], READY_DIR, None, fold[s], max_iter=300).q for s in SIDES}
        self.head_rest = rig.head_rest()
        self.q_ik = {s: None for s in SIDES}
        self.hold_q = {s: None for s in SIDES}
        self.hold_known = {s: False for s in SIDES}
        self.last_target: dict[str, Pose | None] = {s: None for s in SIDES}
        self.clamped = {s: False for s in SIDES}
        self.grip_target = {s: self.grip_cfg.open for s in SIDES}
        self.settings = dict(DEFAULT_SETTINGS)
        self.settings_rev = 0
        self.ctrl: P.ControlPacket | None = None
        self.hello: P.ControlPacket | None = None
        self.t_ctrl = -1e9
        self.client_ip: str | None = None
        self.prev_buttons = 0
        self.pending_edges = 0
        self.session_changed = False
        self.prev_ctrl_pos = {s: None for s in SIDES}
        self.ctrl_speed = {s: 0.0 for s in SIDES}
        self.neck_target = (0.0, 0.0)
        self.neck_latched = False   # a held neck keeps the pose it had when the hold began (never chases its own sag)
        self.drive_cmd = (0.0, 0.0)
        self.prev_mode = Mode.LIMP
        self.tick_n = 0
        self.state_seq = 0
        self.lidar_seq = 0
        self.notes: deque = deque()
        self.note_shown_at: float | None = None
        self.note_counter = 0
        self.camera = TestPatternCamera() if video == "test" else None
        self.video_line = DelayLine(cfg.video_delay_s)
        self.frame_id = 0
        self.next_video_t = 0.0

    def _drive_refusal(self, o, link_ok, focused, robot_ok, rs) -> str:
        if self.stopped:
            return "Stopped on the robot: driving is off"
        if not robot_ok:
            return "Robot link lost: driving is off"
        if not link_ok:
            return "Headset link lost: driving is off"
        if not focused:
            return "Headset not focused (close the system menu): driving is off"
        if self.machine.drive_block:
            return "Let go of both sticks once (they must rest centred), then drive"
        if not o.drive_allowed:
            return f"Battery ({rs.battery.name.lower()}): driving is off"
        return "Too close to something in that direction: the 15 cm stop holds the wheels"

    # ---------- latency (spec 6.12) ----------
    def latency_line(self) -> str:
        parts = [self.ctrl_gap.text("control gap"), self.loop_late.text("tick late")]
        rtt = getattr(self.backend, "teensy_rtt", None)
        if rtt is not None:
            parts.append(rtt.text("teensy round trip"))
        return "latency: " + " · ".join(parts)

    def close(self) -> None:
        if self._csv is not None:
            self._csv.close()
            self._csv = None

    # ---------- the robot's touchscreen (robot-face over 127.0.0.1) ----------
    def on_local(self, data: bytes, now: float) -> None:
        if data == b"GDX1pair" and self.pairing is not None:   # a person tapped "Pair" on the touchscreen
            self.pairing.open_window(now)
        elif data == b"GDX1stop":
            self.stopped = True
        elif data == b"GDX1resume":
            self.stopped = False

    # ---------- packets in ----------
    def on_packet(self, data: bytes, addr, now: float) -> None:
        magic = data[:4]
        try:
            if magic in (b"GDD1", b"GDQ1"):    # pairing: no long-term key on these, the screen's code is the proof
                if self.pairing is not None:
                    dest = (addr[0], self.cfg.app_state_port)
                    if magic == b"GDD1":
                        P.unpack_discover(data)
                        self.pairing.discover(now)
                        self.pairing_out.append((P.pack_robot_hello(self.robot_name, self.cfg.port), dest))
                    else:
                        self.pairing_out.append((self.pairing.handle_request(data, now), dest))
                return
            if magic == b"GDA1":
                a = P.unpack_action(data, self.key)
                if self.panel is not None and a.session == self.gate.session and self.nonces.valid(a.nonce, now):
                    self.panel.act(a.page, a.item, a.value)
                return
            if magic == b"GDC1":
                c = P.unpack_control(data, self.key)
            elif magic == b"GDP1":
                self._on_settings(P.unpack_settings(data, self.key), now)
                return
            else:
                return
        except (P.AuthError, P.FormatError):
            return
        verdict = self.gate.accept(c, now)
        if verdict == "reject":
            if self.gate.session is None:  # a hello before any session: answer it so the app learns a nonce
                self.hello = c
                self.client_ip = addr[0]
            return
        self.client_ip = addr[0]  # replies go to the newest accepted packet's address
        if verdict == "new":
            if self.ctrl is not None:
                self.session_changed = True
                self.machine.new_session()
            for m in self.mappers.values():
                m.engaged = False
            self.prev_buttons = c.buttons
            self.pending_edges = 0
            if c.flags & P.F_HEAD:
                self.frame.recenter(c.head_pos, c.head_quat)  # the HUD and rings start in front of the operator
        else:
            self.pending_edges |= c.buttons & ~self.prev_buttons
            self.prev_buttons = c.buttons
        if self.ctrl is not None:
            self.ctrl_gap.add((now - self.t_ctrl) * 1000.0)
        self.ctrl, self.t_ctrl = c, now
        if self.log_input:
            seen = (c.flags, c.buttons, *(round(v, 1) for v in (*c.l_stick, *c.r_stick)))
            if seen != self._input_seen:
                self._input_seen = seen
                print(f"input: flags {c.flags} buttons {c.buttons} sticks L {seen[2]:+.1f},{seen[3]:+.1f} "
                      f"R {seen[4]:+.1f},{seen[5]:+.1f}", flush=True)

    def _on_settings(self, p: P.SettingsPacket, now: float) -> None:
        if p.session == self.gate.session and self.nonces.valid(p.nonce, now):
            self.settings.update(p.values)
            self.settings_rev = p.rev

    # ---------- helpers ----------
    @staticmethod
    def _ctrl_pose(c: P.ControlPacket, side: str):
        return (c.left_pos, c.left_quat) if side == "L" else (c.right_pos, c.right_quat)

    def _match(self, side: str, c: P.ControlPacket, grip) -> bool:
        p, q = self._ctrl_pose(c, side)
        cp = self.frame.pose_to_robot_aligned(p, q)
        ring = grip.tcp - self.head_rest + RING_OFFSET
        ang = np.degrees(np.arccos(np.clip(cp.R[:, 0] @ grip.approach, -1, 1)))
        return bool(np.linalg.norm(cp.p - ring) <= self.engage_cfg.tol_m and ang <= self.engage_cfg.tol_deg)

    def _note(self, now: float):
        if self.notes and self.note_shown_at is not None and now - self.note_shown_at >= NOTE_SHOW_S:
            self.notes.popleft()
            self.note_shown_at = None
        if not self.notes:
            return 0, ""
        if self.note_shown_at is None:
            self.note_shown_at = now
        return self.notes[0]

    @staticmethod
    def _lidar_sector(lidar, lo_deg: int, hi_deg: int) -> float | None:
        if lidar is None:
            return None
        idx = [i % 360 for i in range(lo_deg, hi_deg + 1)]
        vals = [lidar[i] for i in idx if lidar[i] > 0]
        return min(vals) / 1000.0 if vals else None

    # ---------- the 100 Hz tick ----------
    def tick(self, now: float) -> list[tuple[bytes, tuple]]:
        cfg, dt = self.cfg, self.cfg.tick_s
        self.tick_n += 1
        rs = self.backend.state()
        if rs.lidar_mm is None and self.lidar is not None:
            rs = dataclasses.replace(rs, lidar_mm=self.lidar.poll(now))
        c = self.ctrl
        robot_ok = getattr(self.backend, "link_ok", True)
        link_ok = (c is not None and now - self.t_ctrl <= self.timing.link_timeout and not self.session_changed
                   and robot_ok)
        self.session_changed = False
        focused = bool(c and c.flags & P.F_FOCUSED)
        head_ok = bool(c and c.flags & P.F_HEAD)
        tracked = {"L": "L" not in cfg.arms or bool(c and c.flags & P.F_LEFT),
                   "R": "R" not in cfg.arms or bool(c and c.flags & P.F_RIGHT)}
        edges, self.pending_edges = self.pending_edges, 0
        for s in SIDES:
            if c is not None:
                pos = np.array(self._ctrl_pose(c, s)[0])
                prev = self.prev_ctrl_pos[s]
                self.ctrl_speed[s] = 0.0 if prev is None else float(np.linalg.norm(pos - prev)) / dt
                self.prev_ctrl_pos[s] = pos
        grips = {s: self.rig.arm(s).fk(rs.arm_q[s]) for s in SIDES}
        match = {s: bool(c is not None and s in cfg.arms and self._match(s, c, grips[s])) for s in SIDES}
        hands_matched = c is not None and all(match[s] for s in cfg.arms)
        hands_still = all(self.ctrl_speed[s] < self.engage_cfg.still_speed for s in cfg.arms)
        goal = {Mode.UNFOLDING: self.ready_q, Mode.FOLDING: self.fold_q}.get(self.machine.mode)
        at_target = goal is not None and all(np.max(np.abs(rs.arm_q[s] - goal[s])) < 0.02 for s in cfg.arms)
        sticks = c is None or max(abs(c.l_stick[0]), abs(c.l_stick[1]), abs(c.r_stick[0]), abs(c.r_stick[1])) < 0.12
        o = self.machine.step(Inputs(
            t=now, link_ok=link_ok, focused=focused, tracked_L=tracked["L"], tracked_R=tracked["R"],
            x=bool(edges & P.B_X), a=bool(edges & P.B_A), l_click=bool(edges & P.B_LCLICK),
            r_click=bool(edges & P.B_RCLICK), sticks_centered=sticks, hands_matched=hands_matched,
            hands_still=hands_still, arms_at_target=at_target, max_servo_temp_c=rs.max_servo_temp_c,
            battery=rs.battery, fold=bool(edges & P.B_FOLD), stopped=self.stopped))
        if self.screen is not None and (link_ok != self.live or self.tick_n % 300 == 1):
            # the touchscreen shows its hold-to-stop while someone drives; repeated every 3 s because
            # robot-face forgets on a restart and a post can fail
            self.screen({"live": link_ok, "stopped": self.stopped})
        self.live = link_ok
        if o.recenter and c is not None and head_ok:
            self.frame.recenter(c.head_pos, c.head_quat)
        for n in o.notes:
            self.note_counter += 1
            self.notes.append(((n.id << 8) | (self.note_counter & 0xFF), n.text))
        entering = o.mode != self.prev_mode

        # arms
        arm_q, torque = {}, {}
        cap = np.radians(cfg.max_joint_speed_cap_dps) if cfg.max_joint_speed_cap_dps is not None else np.inf
        speed = min(np.radians(self.settings[2]), cap)
        move_speed = min(cfg.move_speed, cap)
        joint_speed = speed
        for s in SIDES:
            arm_q[s], torque[s] = None, False
            if s not in cfg.arms:
                continue
            if o.arm != ArmCmd.HOLD:
                self.hold_q[s] = None
            if o.arm == ArmCmd.LIMP:
                self.q_ik[s] = None
            elif o.arm == ArmCmd.GOTO_READY:
                torque[s], arm_q[s], joint_speed = True, self.ready_q[s], move_speed
            elif o.arm == ArmCmd.GOTO_FOLD:
                torque[s], arm_q[s], joint_speed = True, self.fold_q[s], move_speed
            elif o.arm == ArmCmd.HOLD:
                if self.hold_q[s] is None or entering or not self.hold_known[s]:
                    self.hold_q[s] = rs.arm_q[s].copy()   # re-captured until every joint has really been read
                    self.hold_known[s] = rs.known.get(s, True)
                torque[s], arm_q[s] = True, self.hold_q[s]
            elif o.arm == ArmCmd.FOLLOW and c is not None:
                p, q = self._ctrl_pose(c, s)
                m = self.mappers[s]
                if not m.engaged or (entering and o.mode == Mode.RAMPING):
                    g = grips[s]
                    m.engage(p, q, Pose(g.tcp, g.R), self.settings[1], self.frame.yaw)
                    self.q_ik[s] = rs.arm_q[s].copy()
                elif m.scale != self.settings[1] and self.last_target[s] is not None:
                    m.set_scale(self.settings[1], p, q, self.last_target[s])
                tgt, self.clamped[s] = m.target(p, q)
                self.last_target[s] = tgt
                res = self.iks[s].solve(tgt.p, tgt.R[:, 0], tgt.R[:, 2], self.q_ik[s])
                self.q_ik[s] = res.q
                squeeze = c.l_squeeze if s == "L" else c.r_squeeze
                self.grip_target[s] = squeeze_to_grip(squeeze, self.grip_cfg)
                torque[s], arm_q[s] = True, res.q
                joint_speed = max(0.15, o.gain) * speed
            if o.arm != ArmCmd.FOLLOW:
                self.mappers[s].engaged = False
                self.clamped[s] = False
        self.prev_mode = o.mode

        # neck
        nc = NeckConfig()
        if o.neck == NeckCmd.FOLLOW and c is not None and head_ok:
            self.neck_target = head_to_neck(c.head_quat, self.frame, self.neck_target, dt, nc)
            self.neck_latched = False
        elif o.neck == NeckCmd.FORWARD:
            step = nc.max_rate * dt
            self.neck_target = tuple(float(v - np.clip(v, -step, step)) for v in self.neck_target)
            self.neck_latched = False
        elif not self.neck_latched:
            self.neck_target = tuple(float(v) for v in rs.neck)
            self.neck_latched = rs.known.get("N", True)   # latch only a pose the neck really reported

        # drive
        if o.drive_allowed and c is not None and robot_ok:
            self.drive_cmd = sticks_to_drive(c.r_stick[1], c.l_stick[0], self.drive_cmd, dt,
                                             DriveConfig(max_v=self.settings[6]))
        else:
            self.drive_cmd = (0.0, 0.0)
        assist = drive_assist(self.drive_cmd[0], self.drive_cmd[1], rs.sonar_m,
                              self._lidar_sector(rs.lidar_mm, -30, 30), self._lidar_sector(rs.lidar_mm, 150, 210),
                              AssistSetting(int(round(self.settings[5]))), self.settings[6])
        if c is not None and max(abs(c.r_stick[1]), abs(c.l_stick[0])) >= DriveConfig().deadzone \
                and assist.v == 0.0 and assist.w == 0.0 and now - self._drive_note_at >= 3.0:
            self._drive_note_at = now   # a pushed stick that does not drive: say why (headset and log)
            why = self._drive_refusal(o, link_ok, focused, robot_ok, rs)
            self.note_counter += 1
            self.notes.append(((NOTE_DRIVE << 8) | (self.note_counter & 0xFF), why))
            print(f"teleopd: drive refused: {why} (sticks L {c.l_stick[0]:+.2f},{c.l_stick[1]:+.2f} "
                  f"R {c.r_stick[0]:+.2f},{c.r_stick[1]:+.2f}, flags {c.flags})", flush=True)

        self.backend.apply(Targets(arm_q=arm_q, grip=dict(self.grip_target), torque=torque, neck=self.neck_target,
                                   drive=(assist.v, assist.w), max_joint_speed=joint_speed,
                                   grip_force_cap=self.settings[3], strength=self.settings[4],
                                   neck_speed=cfg.neck_speed, rearm_arms=bool(edges & P.B_X),
                                   rearm_neck=bool(edges & P.B_A)), dt)
        if self._csv is not None:
            self._csv.write(f"{now:.4f},{self.neck_target[0]:.5f},{rs.neck[0]:.5f}\n")
        if self.recorder is not None:
            try:
                self.recorder.poll(now)
                self._record(now, edges, link_ok, rs, grips, arm_q, assist)
            except Exception as e:  # noqa: BLE001  (recording must never stop the control loop)
                self._rec_note(f"Recording error: {e}")

        out: list[tuple[bytes, tuple]] = []
        if self.pairing_out:
            out, self.pairing_out = self.pairing_out, []
        if self.client_ip is None:
            return out
        if self.tick_n % 2 == 0:
            out.append((self._state(now, rs, o, match, grips, assist), (self.client_ip, cfg.app_state_port)))
        if self.tick_n % 25 == 0 and self.panel is not None:
            try:
                m = self._menu_page()
                if m is not None:
                    out.append((P.pack_menu(m, self.key), (self.client_ip, cfg.app_state_port)))
            except Exception:  # noqa: BLE001  (the menu must never stop the control loop)
                pass
        if self.tick_n % 100 == 0 and self.recorder is not None:
            self.tasks_seq += 1
            out.append((P.pack_tasks(P.TasksPacket(self.tasks_seq, self.dataset, self.tasks), self.key),
                        (self.client_ip, cfg.app_state_port)))
        if self.tick_n % 20 == 0 and rs.lidar_mm is not None:
            self.lidar_seq += 1
            out.append((P.pack_lidar(P.LidarPacket(self.lidar_seq, int(now * 1e6), [int(v) for v in rs.lidar_mm]),
                                     self.key), (self.client_ip, cfg.app_state_port)))
        if self.head_cam is not None:
            frame = self.head_cam.read(now)
            if frame and self.recorder is not None:
                self.recorder.offer_frame("head", *frame)
            neck = self.backend.neck_at(frame[0]) if frame and hasattr(self.backend, "neck_at") else None
            if frame and neck is not None:  # untagged frames can't be pinned in the world: drop them
                self.frame_id += 1
                for frag in P.fragment_jpeg(0, self.frame_id, int(round(frame[0] * 1e6)), neck[0], neck[1], frame[1]):
                    out.append((frag, (self.client_ip, cfg.app_video_port)))
        for cam, src in self.wrist_cams.items():  # every frame to the recorder; the headset at most 15 fps each
            frame = src.read(now)
            if frame:
                self.wrist_pending[cam] = frame
                if self.recorder is not None:
                    self.recorder.offer_frame(WRIST_NAMES[cam], *frame)
            if self.wrist_pending[cam] is None or now < self.wrist_next[cam]:
                continue
            frame, self.wrist_pending[cam] = self.wrist_pending[cam], None
            if frame:
                self.wrist_next[cam] = now + 1 / 15 - 1e-6
                self.wrist_ids[cam] += 1
                for frag in P.fragment_jpeg(cam, self.wrist_ids[cam], int(round(frame[0] * 1e6)), 0.0, 0.0, frame[1]):
                    out.append((frag, (self.client_ip, cfg.app_video_port)))
        if self.camera is not None:
            if now >= self.next_video_t:
                self.next_video_t = now + 0.04
                self.frame_id += 1
                self.video_line.push(now, (self.frame_id, now, rs.neck))
            for fid, t_cap, (pan, tilt) in self.video_line.pop_ready(now):
                jpeg = self.camera.frame(fid, pan, tilt)
                if self.recorder is not None:
                    self.recorder.offer_frame("head", t_cap, jpeg)
                for frag in P.fragment_jpeg(0, fid, int(round(t_cap * 1e6)), pan, tilt, jpeg):
                    out.append((frag, (self.client_ip, cfg.app_video_port)))
        return out

    # ---------- menu pages (phase 6) ----------
    def _menu_page(self):
        """A changed page first, otherwise the next one in turn (every page at least every ~1.5 s)."""
        pages = self.panel.pages()
        if not pages:
            return None
        names = list(pages)
        blobs = {n: json.dumps(pages[n], sort_keys=True) for n in names}
        changed = [n for n in names if self.menu_sent.get(n) != blobs[n]]
        name = changed[0] if changed else names[self.menu_rr % len(names)]
        if not changed:
            self.menu_rr += 1
        self.menu_sent[name] = blobs[name]
        self.menu_seq += 1
        return P.MenuPacket(self.menu_seq, name, bool(pages[name].get("waiting")), pages[name].get("items", []))

    # ---------- recording (phase 5) ----------
    def _task_index(self) -> int:
        return int(np.clip(round(self.settings.get(7, 0.0)), 0, len(self.tasks) - 1))

    def _rec_note(self, text: str) -> None:
        self.note_counter += 1
        self.notes.append(((NOTE_REC << 8) | (self.note_counter & 0xFF), text))

    def _record(self, now, edges, link_ok, rs, grips, arm_q, assist) -> None:
        rec = self.recorder
        task = self.tasks[self._task_index()]
        if edges & P.B_B:
            if rec.state == RecState.IDLE:
                why = rec.start(now, task)
                self._rec_note(why or f"Recording: {task}")
            elif rec.state == RecState.RECORDING:
                rec.stop(now, "B")
                self._rec_note("Episode stopped: Save or Discard")
            else:
                self._rec_note("Save or discard the last episode first")
        elif rec.state == RecState.PENDING and edges & P.B_SAVE:
            rec.save()
            self._rec_note("Saving the episode")
        elif rec.state == RecState.PENDING and edges & P.B_DISCARD:
            rec.discard()
        if rec.state == RecState.RECORDING and (not link_ok or self.stopped):
            rec.stop(now, "link")
            self._rec_note("Link lost: recording stopped. Save or Discard")
        if rec.state == RecState.RECORDING:
            g = self.grip_cfg

            def g01(rad):
                return float(np.clip((g.open - rad) / (g.open - g.closed), 0, 1))

            act = {s: rs.arm_q[s] if arm_q.get(s) is None else arm_q[s] for s in SIDES}
            state = [*rs.arm_q["L"], g01(rs.grip["L"]), *rs.arm_q["R"], g01(rs.grip["R"]), *rs.neck, *rs.drive]
            action = [*act["L"], g01(self.grip_target["L"]), *act["R"], g01(self.grip_target["R"]),
                      *self.neck_target, assist.v, assist.w]
            ee = [*grips["L"].tcp, *mat_to_quat(grips["L"].R), *grips["R"].tcp, *mat_to_quat(grips["R"].R)]
            rec.tick(now, state, action, ee)
        for n in rec.take_notes():
            self._rec_note(n)

    def _state(self, now, rs, o, match, grips, assist) -> bytes:
        self.state_seq += 1
        g = self.grip_cfg
        grip01 = {s: float(np.clip((g.open - rs.grip[s]) / (g.open - g.closed), 0, 1)) for s in SIDES}
        flags = P.S_SIM if getattr(self.backend, "is_sim", False) else 0
        flags |= (P.S_LEFT_AVAIL if "L" in self.cfg.arms else 0) | (P.S_RIGHT_AVAIL if "R" in self.cfg.arms else 0)
        flags |= (P.S_X_BLOCKED if o.x_blocked else 0) | (0 if o.drive_allowed else P.S_DRIVE_BLOCKED)
        flags |= (P.S_CLAMPED_L if self.clamped["L"] else 0) | (P.S_CLAMPED_R if self.clamped["R"] else 0)
        flags |= P.S_STOPPED if self.stopped else 0
        ring = {s: [*(grips[s].tcp - self.head_rest + RING_OFFSET), *mat_to_quat(grips[s].R)] for s in SIDES}
        sonar = [0xFFFF if rs.sonar_m.get(n) is None else min(0xFFFE, int(round(rs.sonar_m[n] * 100)))
                 for n in ("FL", "FR", "BL", "BR")]
        lid_cm, lid_bearing = 0xFFFF, 0
        if rs.lidar_mm is not None and np.any(rs.lidar_mm > 0):
            arr = np.where(rs.lidar_mm > 0, rs.lidar_mm, np.iinfo(np.int32).max)
            i = int(np.argmin(arr))
            lid_cm, lid_bearing = int(arr[i] // 10), (i + 180) % 360 - 180
        note_id, note = self._note(now)
        echo = self.ctrl or self.hello
        return P.pack_state(P.StatePacket(
            seq=self.state_seq, t_robot_us=int(now * 1e6), nonce=self.nonces.issue(now),
            echo_seq=echo.seq if echo else 0, echo_t_quest_us=echo.t_quest_us if echo else 0, mode=int(o.mode),
            neck_follow=int(o.neck_follow), flags=flags, settings_rev=self.settings_rev,
            match_bits=(1 if match["L"] else 0) | (2 if match["R"] else 0),
            battery_pct=255 if rs.battery_pct is None else int(rs.battery_pct), progress=float(o.progress),
            joints=[*rs.arm_q["L"], grip01["L"], *rs.arm_q["R"], grip01["R"], rs.neck[0], rs.neck[1]],
            ring_L=ring["L"], ring_R=ring["R"], op_rest_pos=list(self.frame.rest_pos), op_rest_yaw=self.frame.yaw,
            drive_v=rs.drive[0], drive_w=rs.drive[1], drive_cap=float(assist.v_cap), sonar_cm=sonar,
            lidar_min_cm=lid_cm, lidar_min_bearing_deg=lid_bearing, assist_level=int(assist.level),
            assist_side=assist.side, battery_mode=int(rs.battery), base_x=rs.base_pose[0], base_y=rs.base_pose[1],
            base_yaw=rs.base_pose[2], note_id=note_id, note=note,
            rec_state=int(self.recorder.state) if self.recorder else 0, rec_task=self._task_index(),
            rec_saved=self.recorder.dataset_episodes() if self.recorder else 0,
            rec_seconds=self.recorder.elapsed(now) if self.recorder else 0.0,
            rec_saving=self.recorder.saving if self.recorder else 0), self.key)


class _Proto(asyncio.DatagramProtocol):
    def __init__(self, server: "TeleopServer"):
        self.server = server

    def datagram_received(self, data, addr):
        self.server.core.on_packet(data, addr, asyncio.get_running_loop().time())


class _LocalProto(asyncio.DatagramProtocol):
    def __init__(self, server: "TeleopServer"):
        self.server = server

    def datagram_received(self, data, addr):
        if addr[0] == "127.0.0.1":
            self.server.core.on_local(data, asyncio.get_running_loop().time())


class TeleopServer:
    def __init__(self, cfg: ServerConfig, backend: RobotBackend, rig: Rig, key: bytes, video: str = "none",
                 camera=None, wrist_cams: dict | None = None, lidar=None, recorder=None, tasks=None,
                 dataset: str = "", panel=None, pairing=None, screen=None, latency_csv=None, stopped=False,
                 log_input=False):
        self.cfg = cfg
        self.core = TeleopCore(cfg, backend, rig, key, video=video, camera=camera, wrist_cams=wrist_cams,
                               lidar=lidar, recorder=recorder, tasks=tasks, dataset=dataset, panel=panel,
                               pairing=pairing, screen=screen, latency_csv=latency_csv, stopped=stopped,
                               log_input=log_input)
        self.port: int | None = None
        self.local_port: int | None = None

    async def run(self, stop: asyncio.Event) -> None:
        loop = asyncio.get_running_loop()
        transport, _ = await loop.create_datagram_endpoint(lambda: _Proto(self),
                                                           local_addr=(self.cfg.bind, self.cfg.port))
        self.port = transport.get_extra_info("sockname")[1]
        local = None
        try:   # the touchscreen's stop arrives from robot-face on this machine only
            local, _ = await loop.create_datagram_endpoint(lambda: _LocalProto(self),
                                                           local_addr=("127.0.0.1", self.cfg.local_port))
            self.local_port = local.get_extra_info("sockname")[1]
        except OSError as e:
            print(f"teleopd: no touchscreen stop listener on 127.0.0.1:{self.cfg.local_port} ({e})", flush=True)
        video = VideoSender()   # video leaves paced, from its own thread and socket: a frame can't stall this loop
        next_t = loop.time()
        next_log = next_t + 10.0
        try:
            while not stop.is_set():
                now = loop.time()
                self.core.loop_late.add(max(0.0, now - next_t) * 1000.0)
                rest, frames = split_video(self.core.tick(now))
                for data, addr in rest:
                    transport.sendto(data, addr)
                for (cam, _), (frags, dest) in frames.items():
                    video.offer(cam, frags, dest)
                if now >= next_log:
                    next_log = now + 10.0
                    print(self.core.latency_line(), flush=True)
                next_t += self.cfg.tick_s
                await asyncio.sleep(max(0.0, next_t - loop.time()))
        finally:
            video.close()
            transport.close()
            self.core.close()
            if local is not None:
                local.close()
