"""Pairing a headset by a one-time code on the robot's own touchscreen (spec 6.9).

An unpaired headset broadcasts GDD1; teleopd answers GDD2 and asks the touchscreen to show "A VR headset wants to
pair: tap here" (a broadcast alone never produces a code). A person's tap (robot-face -> GDX1pair on localhost)
opens a window: a fresh 6-digit code for 120 s. The headset sends GDQ1 (its RSA public key with an HMAC under the
code); teleopd answers GDR1 with the long-term key RSA-encrypted to that key and an HMAC under the code. 5 wrong
codes close the window until the next tap (no automatic new code: that would be unlimited guessing); a used or
expired code is gone; a request nonce is accepted once per window. On success the screen shows a 4-digit
fingerprint of the headset's key; the headset shows its own, so the person can compare (a stranger on the network
that intercepted the request would show a different number on one side).
"""
from __future__ import annotations

import hmac
import secrets
import time

from . import protocol as P

WINDOW_S = 120.0
TRIES = 5
PROMPT_EVERY_S = 10.0
PROMPT_S = 60.0


class PairingService:
    def __init__(self, key: bytes, show=lambda d: None, clock=time.monotonic, wall=time.time,
                 auto_open: bool = False):
        self.key, self.show, self.clock, self.wall = key, show, clock, wall
        self.auto_open = auto_open   # no touchscreen (the simulator): a discovery opens the window itself
        self.code: str | None = None
        self.until = -1.0
        self.tries = 0
        self.seen: set[bytes] = set()
        self._prompted = -1e9
        try:   # the first use must not import on the 100 Hz loop
            from cryptography.hazmat.primitives import serialization  # noqa: F401
            from cryptography.hazmat.primitives.asymmetric import padding  # noqa: F401
        except ImportError:
            pass

    def _open(self, now: float) -> bool:
        return self.code is not None and now < self.until

    def discover(self, now: float) -> None:
        """A headset is looking: ask the touchscreen to offer "tap to pair" (at most every 10 s)."""
        if self.auto_open:
            self.open_window(now)
            return
        if self._open(now) or now - self._prompted < PROMPT_EVERY_S:
            return
        self._prompted = now
        self.show({"pair_request": True, "pair_request_until": self.wall() + PROMPT_S})

    def open_window(self, now: float) -> None:
        """A person tapped "Pair" on the robot's screen."""
        if self._open(now):
            return
        self.code = f"{secrets.randbelow(10 ** 6):06d}"
        self.until, self.tries, self.seen = now + WINDOW_S, TRIES, set()
        self.show({"pair_code": self.code, "pair_until": self.wall() + WINDOW_S, "pair_request": False,
                   "pair_failed": False})

    def _close(self) -> None:
        self.code, self.until = None, -1.0

    def handle_request(self, packet: bytes, now: float) -> bytes:
        nonce, pem, mac = P.unpack_pair_request(packet)
        if nonce in self.seen or not self._open(now):
            return P.pack_pair_reply(P.PAIR_NO_WINDOW, 0, nonce)
        self.seen.add(nonce)
        if not hmac.compare_digest(mac, P._code_mac(self.code, b"GDQ1" + nonce + pem)):
            self.tries -= 1
            left = self.tries
            if self.tries <= 0:
                self._close()
                self.show({"pair_code": None, "pair_failed": True})
            return P.pack_pair_reply(P.PAIR_WRONG, max(0, left), nonce)
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import padding
        try:
            pub = serialization.load_pem_public_key(pem)
            ct = pub.encrypt(self.key, padding.PKCS1v15())
        except (ValueError, TypeError):
            return P.pack_pair_reply(P.PAIR_WRONG, max(0, self.tries), nonce)
        code = self.code
        self._close()
        self.show({"paired": True, "pair_code": None, "headset_fp": P.key_fingerprint(pem)})
        return P.pack_pair_reply(P.PAIR_OK, 0, nonce, ct, code)


class ScreenNotifier:
    """Tells the robot's touchscreen (robot-face, POST /api/vr/screen on localhost) what to show, from a worker
    thread: the 100 Hz loop never waits on Flask."""

    def __init__(self, base: str = "http://127.0.0.1:8080", http=None):
        import queue
        import threading

        from .panel import urllib_http
        self.http = http or urllib_http(base, timeout=3.0)
        self._q: queue.Queue = queue.Queue(maxsize=50)
        threading.Thread(target=self._loop, daemon=True).start()

    def post(self, d: dict) -> None:
        try:
            self._q.put_nowait(d)
        except Exception:  # noqa: BLE001  (a full queue: the screen misses one update)
            pass

    def _loop(self) -> None:
        while True:
            d = self._q.get()
            try:
                self.http("POST", "/api/vr/screen", d)
            except Exception:  # noqa: BLE001  (Flask down: the code is also in teleopd's log)
                pass
