"""Phase 6 Task 3: pairing by a one-time code on the robot's touchscreen (spec 6.9)."""
import hashlib
import hmac

import pytest

cryptography = pytest.importorskip("cryptography")
from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import padding, rsa  # noqa: E402

from teleopd import protocol as P  # noqa: E402
from teleopd.pairing_service import PairingService  # noqa: E402

KEY = bytes(range(32))


@pytest.fixture(scope="module")
def rsa_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def pem(k):
    return k.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


class Screen:
    def __init__(self):
        self.shown = []

    def __call__(self, d):
        self.shown.append(d)

    @property
    def code(self):
        return [d["pair_code"] for d in self.shown if d.get("pair_code")][-1]


def service():
    s = Screen()
    return PairingService(KEY, show=s), s


def request(code, nonce, k):
    return P.pack_pair_request(nonce, pem(k), code)


def test_discovery_only_asks_the_screen_and_a_tap_opens_a_window(rsa_key):
    """Phase 6 review C2: a broadcast from anyone on the network must not produce a code by itself."""
    svc, screen = service()
    svc.discover(0.0)
    assert screen.shown == [{"pair_request": True, "pair_request_until": pytest.approx(screen.shown[0]["pair_request_until"])}]
    assert not [d for d in screen.shown if d.get("pair_code")]
    r = P.unpack_pair_reply(svc.handle_request(request("123456", b"w" * 16, rsa_key), 1.0))
    assert r["status"] == P.PAIR_NO_WINDOW
    svc.discover(5.0)                                    # asked again within 10 s: no second prompt
    assert len(screen.shown) == 1


def test_code_shown_after_a_tap_and_key_delivered(rsa_key):
    svc, screen = service()
    svc.open_window(0.0)
    code = screen.code
    assert len(code) == 6 and code.isdigit()
    r = P.unpack_pair_reply(svc.handle_request(request(code, b"n" * 16, rsa_key), 1.0))
    assert r["status"] == P.PAIR_OK and P.verify_pair_reply(r, code, b"n" * 16)
    assert rsa_key.decrypt(r["ciphertext"], padding.PKCS1v15()) == KEY
    fp = P.key_fingerprint(pem(rsa_key))
    assert screen.shown[-1] == {"paired": True, "pair_code": None, "headset_fp": fp}   # compare with the headset


def test_a_used_code_is_gone(rsa_key):
    svc, screen = service()
    svc.open_window(0.0)
    code = screen.code
    svc.handle_request(request(code, b"a" * 16, rsa_key), 1.0)
    r = P.unpack_pair_reply(svc.handle_request(request(code, b"b" * 16, rsa_key), 2.0))
    assert r["status"] == P.PAIR_NO_WINDOW and not r["ciphertext"]


def test_five_wrong_codes_close_pairing_until_the_next_tap(rsa_key):
    """Phase 6 review C2: no automatic new code (that was unlimited guessing)."""
    svc, screen = service()
    svc.open_window(0.0)
    code = screen.code
    wrong = "000000" if code != "000000" else "111111"
    tries = []
    for i in range(5):
        r = P.unpack_pair_reply(svc.handle_request(request(wrong, bytes([i]) * 16, rsa_key), 1.0))
        assert r["status"] == P.PAIR_WRONG and not r["ciphertext"]
        tries.append(r["tries_left"])
    assert tries == [4, 3, 2, 1, 0]
    assert len([d for d in screen.shown if d.get("pair_code")]) == 1                     # no fresh code
    assert screen.shown[-1] == {"pair_code": None, "pair_failed": True}
    r = P.unpack_pair_reply(svc.handle_request(request(code, b"z" * 16, rsa_key), 2.0))
    assert r["status"] == P.PAIR_NO_WINDOW                                                 # closed
    svc.open_window(3.0)                                                                   # a person taps again
    assert len([d for d in screen.shown if d.get("pair_code")]) == 2


def test_expired_window(rsa_key):
    svc, screen = service()
    svc.open_window(0.0)
    r = P.unpack_pair_reply(svc.handle_request(request(screen.code, b"e" * 16, rsa_key), 121.0))
    assert r["status"] == P.PAIR_NO_WINDOW


def test_no_window_without_discovery(rsa_key):
    svc, _ = service()
    r = P.unpack_pair_reply(svc.handle_request(request("123456", b"x" * 16, rsa_key), 0.0))
    assert r["status"] == P.PAIR_NO_WINDOW


def test_replayed_request_is_refused(rsa_key):
    svc, screen = service()
    svc.open_window(0.0)
    code = screen.code
    wrong = "000000" if code != "000000" else "111111"
    req = request(wrong, b"r" * 16, rsa_key)
    svc.handle_request(req, 1.0)
    r = P.unpack_pair_reply(svc.handle_request(req, 1.5))
    assert r["status"] == P.PAIR_NO_WINDOW and r["tries_left"] == 0      # a seen nonce: no answer about the code


def test_a_second_tap_keeps_the_open_code(rsa_key):
    svc, screen = service()
    svc.open_window(0.0)
    code = screen.code
    svc.open_window(10.0)
    assert screen.code == code and len([d for d in screen.shown if d.get("pair_code")]) == 1


def test_fingerprint_is_four_digits():
    fp = P.key_fingerprint(b"-----BEGIN PUBLIC KEY-----\nabc\n-----END PUBLIC KEY-----\n")
    assert len(fp) == 4 and fp.isdigit()


def test_wire_formats(rsa_key):
    b = P.pack_pair_request(b"q" * 16, pem(rsa_key), "123456")
    nonce, key_pem, mac = P.unpack_pair_request(b)
    assert nonce == b"q" * 16 and key_pem == pem(rsa_key)
    assert mac == hmac.new(b"123456", b"GDQ1" + nonce + key_pem, hashlib.sha256).digest()
    hello = P.unpack_robot_hello(P.pack_robot_hello("Gerdoo", 47100))
    assert hello == ("Gerdoo", 47100)
    assert P.unpack_discover(P.pack_discover(b"d" * 16)) == b"d" * 16
    with pytest.raises(P.FormatError):
        P.unpack_pair_request(b[:-5])


def test_core_answers_discovery_and_pairing(rsa_key):
    from teleopd.kinematics import Rig
    from teleopd.server import ServerConfig, TeleopCore
    from teleopd.sim_robot import SimRobot, SimWorld
    rig = Rig.load()
    screen = Screen()
    core = TeleopCore(ServerConfig(), SimRobot(SimWorld.load(), rig), rig, KEY,
                      pairing=PairingService(KEY, show=screen), robot_name="Gerdoo")
    addr = ("192.0.2.20", 40001)
    core.on_packet(P.pack_discover(b"h" * 16), addr, 0.0)
    out = core.tick(0.01)
    hello = [(d, a) for d, a in out if d[:4] == b"GDD2"]
    assert hello and hello[0][1] == ("192.0.2.20", 47110) and P.unpack_robot_hello(hello[0][0]) == ("Gerdoo", 47100)
    assert screen.shown and screen.shown[0].get("pair_request")
    core.on_local(b"GDX1pair", 0.2)                        # a person tapped "Pair" on the touchscreen
    core.on_packet(request(screen.code, b"k" * 16, rsa_key), addr, 0.5)
    out = core.tick(0.52)
    reply = [P.unpack_pair_reply(d) for d, a in out if d[:4] == b"GDR1"]
    assert reply and reply[0]["status"] == P.PAIR_OK
    assert rsa_key.decrypt(reply[0]["ciphertext"], padding.PKCS1v15()) == KEY


def test_screen_notifier_never_blocks():
    import time

    from teleopd.pairing_service import ScreenNotifier
    calls = []

    def slow(method, path, body=None):
        time.sleep(0.3)
        calls.append((method, path, body))
        return 200, {}

    n = ScreenNotifier(http=slow)
    t0 = time.perf_counter()
    n.post({"pair_code": "123456"})
    assert time.perf_counter() - t0 < 0.01
    end = time.monotonic() + 3
    while not calls and time.monotonic() < end:
        time.sleep(0.01)
    assert calls == [("POST", "/api/vr/screen", {"pair_code": "123456"})]


def test_without_a_touchscreen_discovery_opens_the_window():
    """The simulator on the Mac has no touchscreen: the code goes to teleopd's console instead (dev only)."""
    screen = Screen()
    svc = PairingService(KEY, show=screen, auto_open=True)
    svc.discover(0.0)
    assert screen.code.isdigit()
