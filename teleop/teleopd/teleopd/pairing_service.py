"""Pairing a headset by a one-time code on the robot's own touchscreen (spec 6.9).

An unpaired headset broadcasts GDD1; teleopd opens a window: a fresh 6-digit code, shown on the touchscreen for
120 s. The headset sends GDQ1 (its RSA public key with an HMAC under the code); teleopd answers GDR1 with the
long-term key RSA-encrypted to that public key and an HMAC under the code, so the headset knows the answer came from
the robot that showed the code. 5 wrong codes make a new code; a used or expired code is gone; a request nonce is
accepted once.

Residual risk (ledgered): an attacker on the LAN who blocks the headset's request and brute-forces the code from it
could pair instead; the touchscreen then says "Headset paired" while the real headset reports a failure.
"""
from __future__ import annotations

import hmac
import secrets
import time

from . import protocol as P

WINDOW_S = 120.0
TRIES = 5


class PairingService:
    def __init__(self, key: bytes, show=lambda d: None, clock=time.monotonic, wall=time.time):
        self.key, self.show, self.clock, self.wall = key, show, clock, wall
        self.code: str | None = None
        self.until = -1.0
        self.tries = 0
        self.seen: set[bytes] = set()

    def _new_code(self, now: float) -> None:
        self.code = f"{secrets.randbelow(10 ** 6):06d}"
        self.until, self.tries = now + WINDOW_S, TRIES
        self.show({"pair_code": self.code, "pair_until": self.wall() + WINDOW_S})

    def _open(self, now: float) -> bool:
        return self.code is not None and now < self.until

    def discover(self, now: float) -> None:
        if not self._open(now):
            self._new_code(now)

    def handle_request(self, packet: bytes, now: float) -> bytes:
        nonce, pem, mac = P.unpack_pair_request(packet)
        if nonce in self.seen or not self._open(now):
            return P.pack_pair_reply(P.PAIR_NO_WINDOW, 0, nonce)
        self.seen.add(nonce)
        if not hmac.compare_digest(mac, P._code_mac(self.code, b"GDQ1" + nonce + pem)):
            self.tries -= 1
            left = self.tries
            if self.tries <= 0:
                self._new_code(now)
            return P.pack_pair_reply(P.PAIR_WRONG, max(0, left), nonce)
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import padding
        try:
            pub = serialization.load_pem_public_key(pem)
            ct = pub.encrypt(self.key, padding.PKCS1v15())
        except (ValueError, TypeError):
            return P.pack_pair_reply(P.PAIR_WRONG, max(0, self.tries), nonce)
        code = self.code
        self.code, self.until = None, -1.0
        self.show({"paired": True, "pair_code": None})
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
