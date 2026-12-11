import math
import struct
from pathlib import Path

import numpy as np
import pytest

from teleopd import protocol as P
from teleopd.fixtures import FIXTURE_DIR, KEY, sample_control, sample_state, write_fixtures

K = KEY


def test_control_roundtrip_and_size():
    c = sample_control()
    b = P.pack_control(c, K)
    assert len(b) == 160 and b[:4] == b"GDC1"
    back = P.unpack_control(b, K)
    assert back.seq == c.seq and back.buttons == c.buttons
    assert np.allclose(back.left_pos, c.left_pos) and np.allclose(back.r_stick, c.r_stick)


def test_state_roundtrip():
    s = sample_state()
    back = P.unpack_state(P.pack_state(s, K), K)
    assert back.note == s.note and back.mode == s.mode and np.allclose(back.joints, s.joints, atol=1e-6)
    assert back.sonar_cm == s.sonar_cm and back.lidar_min_bearing_deg == s.lidar_min_bearing_deg


def test_state_offsets():
    s = sample_state()
    b = P.pack_state(s, K)
    assert b[:4] == b"GDS1"
    assert struct.unpack_from("<I", b, 20)[0] == s.echo_seq
    assert b[32] == s.mode and b[33] == s.neck_follow
    assert struct.unpack_from("<H", b, 36)[0] == s.settings_rev
    assert math.isclose(struct.unpack_from("<f", b, 44)[0], s.joints[0], rel_tol=1e-6)
    assert math.isclose(struct.unpack_from("<f", b, 116)[0], s.ring_L[0], rel_tol=1e-6)
    assert math.isclose(struct.unpack_from("<f", b, 184)[0], s.op_rest_yaw, rel_tol=1e-6)
    assert struct.unpack_from("<4H", b, 200) == tuple(s.sonar_cm)
    assert b[212] == s.assist_level and b[214] == s.battery_mode
    assert b[215] == len(s.note.encode())
    assert math.isclose(struct.unpack_from("<f", b, 224)[0], s.base_yaw, rel_tol=1e-6)
    assert struct.unpack_from("<H", b, 228)[0] == s.note_id
    assert b[230] == s.rec_state and b[231] == s.rec_task and struct.unpack_from("<H", b, 232)[0] == s.rec_saved
    assert math.isclose(struct.unpack_from("<f", b, 234)[0], s.rec_seconds, rel_tol=1e-6) and b[238] == s.rec_saving
    assert b[239:239 + b[215]].decode() == s.note
    assert len(b) == 239 + b[215] + 16


def test_bad_hmac_raises():
    b = bytearray(P.pack_control(sample_control(), K))
    b[40] ^= 1
    with pytest.raises(P.AuthError):
        P.unpack_control(bytes(b), K)
    with pytest.raises(P.AuthError):
        P.unpack_control(P.pack_control(sample_control(), K), b"\x22" * 32)


def test_bad_magic_or_length():
    with pytest.raises(P.FormatError):
        P.unpack_control(b"XXXX" + b"\0" * 156, K)
    with pytest.raises(P.FormatError):
        P.unpack_state(b"GDS1", K)


def test_nonfinite_pose_rejected():
    c = sample_control()
    c.left_pos = [float("nan"), 0.0, 0.0]
    with pytest.raises(P.FormatError):
        P.unpack_control(P.pack_control(c, K), K)


def test_out_of_order_dropped():
    nonces = P.NonceBook()
    n = nonces.issue(0.0)
    gate = P.SessionGate(nonces)
    c = sample_control()
    c.nonce = n
    c.seq = 10
    assert gate.accept(c, 0.1) == "new"
    c.seq = 9
    assert gate.accept(c, 0.1) == "reject"
    c.seq = 10
    assert gate.accept(c, 0.1) == "reject"
    c.seq = 11
    assert gate.accept(c, 0.1) == "accept"


def test_stale_nonce_not_accepted_as_new_session():
    nonces = P.NonceBook(window_s=5.0)
    n = nonces.issue(0.0)
    gate = P.SessionGate(nonces)
    c = sample_control()
    c.nonce = n
    assert gate.accept(c, 6.0) == "reject"
    c.nonce = 12345
    assert gate.accept(c, 0.5) == "reject"


def test_nonce_rotates_each_second():
    nb = P.NonceBook()
    a = nb.issue(0.0)
    assert nb.issue(0.5) == a
    b = nb.issue(1.01)
    assert b != a and nb.valid(a, 1.5) and nb.valid(b, 1.5) and not nb.valid(a, 5.5)


def test_lidar_roundtrip():
    r = list(range(0, 3600, 10))
    b = P.pack_lidar(P.LidarPacket(seq=3, t_us=99, ranges_mm=r), K)
    back = P.unpack_lidar(b, K)
    assert back.ranges_mm == r and len(b) == 4 + 4 + 8 + 2 + 720 + 16


def test_settings_roundtrip():
    s = P.SettingsPacket(session=7, seq=2, nonce=5, rev=4, values={1: 0.5, 5: 2.0})
    back = P.unpack_settings(P.pack_settings(s, K), K)
    assert back.rev == 4 and back.values == {1: 0.5, 5: 2.0}


def test_fragment_reassembly_sizes():
    jpeg = bytes(range(256)) * 1200  # 307 kB
    frags = P.fragment_jpeg(0, 42, 123456, 0.1, -0.2, jpeg)
    assert all(len(f) <= 1232 for f in frags)
    parsed = [P.parse_fragment(f) for f in frags]
    assert {p.frag_count for p in parsed} == {len(frags)}
    assert b"".join(p.payload for p in sorted(parsed, key=lambda p: p.frag_idx)) == jpeg
    assert math.isclose(parsed[0].tilt, -0.2, rel_tol=1e-6) and parsed[0].frame_id == 42


def test_fixtures_stable(tmp_path):
    write_fixtures(tmp_path)
    for f in sorted(Path(FIXTURE_DIR).glob("*")):
        assert (tmp_path / f.name).read_bytes() == f.read_bytes(), f.name


def test_state_carries_recording():
    s = sample_state()
    back = P.unpack_state(P.pack_state(s, K), K)
    assert (back.rec_state, back.rec_task, back.rec_saved, back.rec_saving) == (1, 2, 17, 1)
    assert back.rec_seconds == pytest.approx(12.5)


def test_tasks_roundtrip_and_limits():
    t = P.TasksPacket(seq=3, dataset="gerdoo-robot", tasks=["pick up the cube", "ö" * 60] + [f"t{i}" for i in range(40)])
    back = P.unpack_tasks(P.pack_tasks(t, K), K)
    assert back.seq == 3 and back.dataset == "gerdoo-robot" and back.tasks[0] == "pick up the cube"
    assert len(back.tasks) == 32 and len(back.tasks[1].encode()) <= 80   # cut on a character, never mid-UTF-8
    with pytest.raises(P.AuthError):
        P.unpack_tasks(P.pack_tasks(t, K)[:-1] + b"x", K)


def test_recording_bits_and_task_setting():
    assert P.B_SAVE == 512 and P.B_DISCARD == 1024
    assert P.SETTING_RANGES[7] == (0.0, 31.0)


def test_menu_page_roundtrip_and_limits():
    items = [{"id": 1, "kind": "buttons", "label": "Mood", "options": ["happy", "calm"], "value": 1}]
    m = P.MenuPacket(seq=9, page="Face & mood", waiting=True, items=items)
    back = P.unpack_menu(P.pack_menu(m, K), K)
    assert (back.seq, back.page, back.waiting, back.items) == (9, "Face & mood", True, items)
    big = [{"id": i, "kind": "text", "label": "x" * 60, "value": "y" * 60} for i in range(40)]
    b = P.pack_menu(P.MenuPacket(seq=1, page="Battery", items=big), K)
    assert len(b) <= 1300 and 0 < len(P.unpack_menu(b, K).items) < 40     # trailing items dropped to fit
    with pytest.raises(P.AuthError):
        P.unpack_menu(b[:-1] + bytes([b[-1] ^ 1]), K)


def test_menu_action_roundtrip():
    a = P.ActionPacket(session=7, seq=3, nonce=0xCAFEF00D, page="Audio", item=1, value=42.0)
    back = P.unpack_action(P.pack_action(a, K), K)
    assert (back.session, back.seq, back.nonce, back.page, back.item, back.value) == (7, 3, 0xCAFEF00D, "Audio", 1, 42.0)


def test_gear_bits():
    assert (P.B_GEAR1, P.B_GEAR2, P.B_GEAR3) == (2048, 4096, 8192)
    assert P.gear_flags(3) == 0x300 and P.gear_flags(1) == 0x100
    assert P.state_gear(P.gear_flags(2) | P.S_STOPPED | P.S_SIM) == 2
    assert P.state_gear(P.S_STOPPED) == 0   # an older teleopd: no gear known
    assert 6 not in P.SETTING_RANGES          # the Max speed setting is gone: the gear sets the speed
