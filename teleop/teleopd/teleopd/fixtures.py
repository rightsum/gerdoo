"""Golden packets shared with the Godot tests (teleop/fixtures). Regenerate: python -m teleopd fixtures."""
from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from . import protocol as P

FIXTURE_DIR = Path(__file__).resolve().parents[2] / "fixtures"
KEY = b"\x11" * 32


def sample_control() -> P.ControlPacket:
    return P.ControlPacket(session=0x1234ABCD, seq=77, nonce=0xCAFEF00D, t_quest_us=123456789012, flags=0b1111,
                           buttons=P.B_X | P.B_B | P.B_RCLICK, head_pos=[0.01, 1.62, -0.05],
                           head_quat=[0.0, 0.2588190451, 0.0, 0.9659258263], left_pos=[-0.2, 1.1, -0.3],
                           left_quat=[0.1, 0.0, 0.0, 0.99498743710662], right_pos=[0.2, 1.05, -0.35],
                           right_quat=[0.0, 0.0, 0.0, 1.0], l_squeeze=0.25, r_squeeze=1.0, l_trigger=0.0,
                           r_trigger=0.75, l_stick=[-0.5, 0.0], r_stick=[0.0, 0.9])


def sample_state() -> P.StatePacket:
    return P.StatePacket(seq=501, t_robot_us=987654321, nonce=0xCAFEF00D, echo_seq=77, echo_t_quest_us=123456789012,
                         mode=4, neck_follow=1, flags=P.S_LEFT_AVAIL | P.S_RIGHT_AVAIL | P.S_SIM, settings_rev=3,
                         match_bits=3, battery_pct=94, progress=0.5,
                         joints=[round(0.1 * i - 0.9, 3) for i in range(18)],
                         ring_L=[0.3, 0.2, -0.18, 0.0, 0.0, 0.0, 1.0], ring_R=[0.3, -0.2, -0.18, 0.0, 0.0, 0.0, 1.0],
                         op_rest_pos=[0.0, 1.6, 0.0], op_rest_yaw=0.25, drive_v=0.1, drive_w=-0.2, drive_cap=0.22,
                         sonar_cm=[18, 120, 85, 0xFFFF], lidar_min_cm=42, lidar_min_bearing_deg=35, assist_level=2,
                         assist_side=1, battery_mode=1, base_x=1.25, base_y=-0.5, base_yaw=0.785, note_id=9,
                         note="Left hand · matched", rec_state=1, rec_task=2, rec_saved=17, rec_seconds=12.5,
                         rec_saving=1)


def sample_tasks() -> P.TasksPacket:
    return P.TasksPacket(seq=4, dataset="gerdoo-sim", tasks=["pick up the cube", "open the drawer", "wipe the table"])


def sample_menu() -> P.MenuPacket:
    return P.MenuPacket(seq=11, page="Lights", waiting=False, items=[
        {"id": 1, "kind": "toggle", "label": "Automatic", "value": 0},
        {"id": 2, "kind": "slider", "label": "Level", "min": 0, "max": 100, "step": 5, "value": 40},
        {"id": 3, "kind": "buttons", "label": "Look", "options": ["auto", "idle"], "value": 1},
        {"id": 4, "kind": "text", "label": "Motor pack", "value": "12.1 V · 86 %"}])


def sample_action() -> P.ActionPacket:
    return P.ActionPacket(session=0x1234ABCD, seq=6, nonce=0xCAFEF00D, page="Lights", item=2, value=70.0)


PAIR_CODE, PAIR_NONCE = "123456", bytes(range(16))


def _pairing_fixtures(out: Path, blobs: dict) -> None:
    """A TEST-ONLY RSA key (never used anywhere else) and pairing packets for the GDScript tests. The key and the
    reply (RSA padding is random) are made once and then reused, so the fixtures stay byte-stable."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    src_key, src_reply = FIXTURE_DIR / "pair_test_key.pem", FIXTURE_DIR / "pair_reply.bin"
    if src_key.exists():
        key_pem = src_key.read_bytes()
        priv = serialization.load_pem_private_key(key_pem, password=None)
    else:
        priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        key_pem = priv.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption())
    pub_pem = priv.public_key().public_bytes(serialization.Encoding.PEM,
                                             serialization.PublicFormat.SubjectPublicKeyInfo)
    reply = src_reply.read_bytes() if src_reply.exists() else P.pack_pair_reply(
        P.PAIR_OK, 0, PAIR_NONCE, priv.public_key().encrypt(KEY, padding.PKCS1v15()), PAIR_CODE)
    (Path(out) / "pair_test_key.pem").write_bytes(key_pem)
    blobs["pair_request"] = (P.pack_pair_request(PAIR_NONCE, pub_pem, PAIR_CODE),
                             {"code": PAIR_CODE, "nonce_hex": PAIR_NONCE.hex(), "pub_pem": pub_pem.decode(),
                              "fingerprint": P.key_fingerprint(pub_pem)})
    blobs["pair_reply"] = (reply, {"code": PAIR_CODE, "nonce_hex": PAIR_NONCE.hex(), "key_hex": KEY.hex()})
    blobs["robot_hello"] = (P.pack_robot_hello("Gerdoo", 47100), {"name": "Gerdoo", "port": 47100})


def write_fixtures(out: Path = FIXTURE_DIR) -> None:
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    c, s = sample_control(), sample_state()
    lidar = P.LidarPacket(seq=12, t_us=555, ranges_mm=[(i * 37) % 4000 for i in range(360)])
    settings = P.SettingsPacket(session=0x1234ABCD, seq=5, nonce=0xCAFEF00D, rev=3,
                                values={1: 1.0, 2: 90.0, 3: 0.4, 4: 0.6, 5: 2.0, 6: 0.3})
    frag = P.fragment_jpeg(0, 42, 123456, 0.25, -0.125, bytes(range(40)))[0]
    blobs = {
        "control": (P.pack_control(c, KEY), asdict(c)),
        "state": (P.pack_state(s, KEY), asdict(s)),
        "lidar": (P.pack_lidar(lidar, KEY), asdict(lidar)),
        "settings": (P.pack_settings(settings, KEY),
                     {**asdict(settings), "values": {str(k): v for k, v in settings.values.items()}}),
        "tasks": (P.pack_tasks(sample_tasks(), KEY), asdict(sample_tasks())),
        "menu": (P.pack_menu(sample_menu(), KEY), asdict(sample_menu())),
        "action": (P.pack_action(sample_action(), KEY), asdict(sample_action())),
        "video": (frag, {"cam": 0, "frag_idx": 0, "frag_count": 1, "frame_id": 42, "t_capture_us": 123456,
                         "pan": 0.25, "tilt": -0.125, "payload_len": 40}),
    }
    _pairing_fixtures(out, blobs)
    for name, (blob, fields) in blobs.items():
        (out / f"{name}.bin").write_bytes(blob)
        (out / f"{name}.json").write_text(json.dumps(fields, indent=1, ensure_ascii=False) + "\n")
    (out / "key.hex").write_text(KEY.hex() + "\n")
    import numpy as np
    from .kinematics import Rig
    rig, rng, fk = Rig.load(), np.random.default_rng(5), []
    for i in range(10):
        side = "L" if i % 2 == 0 else "R"
        arm = rig.arm(side)
        q = rng.uniform(arm.lower, arm.upper)
        fk.append({"side": side, "q": [round(float(v), 6) for v in q],
                   "tcp": [round(float(v), 6) for v in arm.fk(np.round(q, 6)).tcp]})
    (out / "fk.json").write_text(json.dumps(fk, indent=1) + "\n")
    from . import teensy_proto as TP
    payload = bytes(range(1, 40)) + b"\x00\x00ab" + bytes(range(200, 256))
    (out / "teensy_wrap.payload.bin").write_bytes(payload)
    (out / "teensy_wrap.bin").write_bytes(TP.wrap(payload))
    targets = TP.TargetsFrame(seq=513, flags=TP.TF_TORQUE_R | TP.TF_NECK, goals=[2048 + 10 * i - 90 for i in range(18)],
                              arm_speed=1500, grip_speed=800, neck_speed=2000, arm_torque=600, grip_torque=400,
                              drive_v=-150, drive_w=300)
    (out / "teensy_targets.bin").write_bytes(targets.pack())
    from .test_video import TestPatternCamera
    (out / "tiny_frame.jpg").write_bytes(TestPatternCamera(size=(64, 36)).frame(1, 0.0, 0.0))
