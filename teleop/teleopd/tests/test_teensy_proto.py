import random

import pytest

from teleopd import teensy_proto as T

VECTORS = [
    (b"\x00", b"\x01\x01"),
    (b"\x00\x00", b"\x01\x01\x01"),
    (b"\x00\x11\x00", b"\x01\x02\x11\x01"),
    (b"\x11\x22\x00\x33", b"\x03\x11\x22\x02\x33"),
    (b"\x11\x22\x33\x44", b"\x05\x11\x22\x33\x44"),
    (b"\x11\x00\x00\x00", b"\x02\x11\x01\x01\x01"),
    (bytes(range(1, 255)), b"\xff" + bytes(range(1, 255))),
    (bytes(range(0, 255)), b"\x01\xff" + bytes(range(1, 255))),
    (bytes(range(1, 256)), b"\xff" + bytes(range(1, 255)) + b"\x02\xff"),
]


def test_crc16_ccitt_check_value():
    assert T.crc16_ccitt(b"123456789") == 0x29B1


@pytest.mark.parametrize("raw,enc", VECTORS)
def test_cobs_vectors(raw, enc):
    assert T.cobs_encode(raw) == enc
    assert T.cobs_decode(enc) == raw


def test_roundtrip_random():
    rng = random.Random(3)
    for n in range(1, 300):
        p = bytes(rng.randrange(256) for _ in range(n))
        f = T.wrap(p)
        assert f[-1] == 0 and 0 not in f[:-1]
        assert T.unwrap(f[:-1]) == p


def test_corrupt_rejected():
    f = bytearray(T.wrap(b"hello teensy"))
    f[3] ^= 0x40
    with pytest.raises(T.FrameError):
        T.unwrap(bytes(f[:-1]))


def test_deframer_splits_and_joins():
    a, b = T.wrap(b"first"), T.wrap(b"second")
    d = T.Deframer()
    assert d.feed(a + b[:4]) == [b"first"]
    assert d.feed(b[4:]) == [b"second"]
    assert d.feed(b"\x05\x01\x02\x00") == [] and d.errors == 1  # garbage frame counted, not delivered


SAMPLE_GOALS = [2048 + 10 * i - 90 for i in range(18)]


def sample_targets():
    return T.TargetsFrame(seq=513, flags=T.TF_TORQUE_R | T.TF_NECK, goals=SAMPLE_GOALS, arm_speed=1500,
                          grip_speed=800, neck_speed=2000, arm_torque=600, grip_torque=400, drive_v=-150,
                          drive_w=300)


def test_targets_layout():
    b = sample_targets().pack()
    assert len(b) == 54 and b[0] == 0x01
    assert int.from_bytes(b[1:3], "little") == 513 and b[3] == 0b0101
    assert int.from_bytes(b[4:6], "little", signed=True) == SAMPLE_GOALS[0]
    assert int.from_bytes(b[50:52], "little", signed=True) == -150
    assert T.TargetsFrame.parse(b) == sample_targets()


def test_state_roundtrip_and_size():
    s = T.StateFrame(seq=7, echo=513, flags=T.SF_ACTIVE | T.SF_TORQUE_R | T.SF_NECK_TORQUE,
                     present=[2000 + i if i != 3 else T.NO_REPLY for i in range(18)], enc=[123456, -654321],
                     sonar_cm=[18, 120, 0xFFFF, 85], load=[i - 9 for i in range(18)], temp=[30 + i for i in range(18)],
                     volt_dv=121)
    b = s.pack()
    assert len(b) == 96 and b[0] == 0x81
    assert T.StateFrame.parse(b) == s


def test_parse_rejects_wrong_type_or_size():
    with pytest.raises(T.FrameError):
        T.TargetsFrame.parse(b"\x81" + bytes(53))
    with pytest.raises(T.FrameError):
        T.StateFrame.parse(b"\x81" + bytes(10))


def test_cpp_state_fixture_parses():
    from pathlib import Path
    p = Path(__file__).resolve().parents[3] / "teensy_microros" / "build" / "teensy_state_cpp.bin"
    if not p.exists():
        pytest.skip("run `make -C teensy_microros host-test` first")
    s = T.StateFrame.parse(p.read_bytes())
    assert s.seq == 7 and s.echo == 513 and s.present[3] == T.NO_REPLY and s.present[4] == 2004
    assert s.enc == [123456, -654321] and s.sonar_cm == [18, 120, 0xFFFF, 85] and s.load[0] == -9 and s.volt_dv == 121
    assert s.flags2 == T.DF_STOPPED
