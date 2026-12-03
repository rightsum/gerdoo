"""The web panel's slow controls in the headset (spec 6.8): face and mood, lights, reactor screen, voice, audio,
battery. teleopd talks to the robot-face Flask backend on localhost from one worker thread (some routes take
seconds: audio, voice), never from the 100 Hz loop, and describes each menu page to the app as data.

A page is {"items": [...], "waiting": bool}; an item is {"id", "kind": "buttons"|"slider"|"toggle"|"text", "label",
"value", "options"?, "min"?, "max"?, "step"?}. Item ids are fixed per page.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request

PAGES = ["Face & mood", "Lights", "Reactor screen", "Voice", "Audio", "Battery"]
LOOKS = ["auto", "idle", "listening", "thinking", "speaking", "charging", "low", "boot"]
LANGUAGES = ["auto", "fa", "en"]
ROUTES = {"Face & mood": ["/api/state", "/api/face/options"], "Lights": ["/api/light"],
          "Reactor screen": ["/api/reactor"], "Voice": ["/api/voice/status"], "Audio": ["/api/audio"],
          "Battery": ["/api/battery"]}


def urllib_http(base: str, timeout: float = 25.0):
    def call(method: str, path: str, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"} if data else {})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, {}
    return call


class PanelProxy:
    def __init__(self, base: str = "http://127.0.0.1:8080", http=None, poll_s: float = 2.0, stale_s: float = 6.0):
        self.http = http or urllib_http(base)
        self.poll_s, self.stale_s = poll_s, stale_s
        self._lock = threading.Lock()
        self._cache: dict[str, dict] = {}
        self._ok_at: dict[str, float] = {}
        self._failed: set[str] = set()
        self._pending: dict[tuple, float] = {}
        self._wake = threading.Event()
        self._running = True
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    # ---- the loop side: never blocks ----
    def act(self, page: str, item_id: int, value: float) -> None:
        if page not in PAGES:
            return
        with self._lock:
            self._pending.pop((page, item_id), None)       # a dragged slider: only its newest value is sent
            self._pending[(page, item_id)] = float(value)
        self._wake.set()

    def pages(self) -> dict:
        with self._lock:
            c = dict(self._cache)
            now = time.monotonic()
            waiting = {p: any(r in self._failed or now - self._ok_at.get(r, -1e9) > self.stale_s for r in ROUTES[p])
                       for p in PAGES}
        out = {}
        for p in PAGES:
            try:
                items = self._items(p, c)
            except Exception:  # noqa: BLE001  (an odd reply from Flask: that page waits, nothing else breaks)
                items, waiting[p] = [], True
            out[p] = {"items": items, "waiting": waiting[p]}
        return out

    def close(self) -> None:
        self._running = False
        self._wake.set()

    # ---- pages from the cached Flask replies ----
    @staticmethod
    def _items(page: str, c: dict) -> list:
        if page == "Face & mood":
            st, opt = c.get("/api/state"), c.get("/api/face/options")
            if not st or not opt:
                return []
            moods, colors = opt.get("moods", []), opt.get("colors", [])
            return [{"id": 1, "kind": "buttons", "label": "Mood", "options": moods,
                     "value": moods.index(st.get("mood")) if st.get("mood") in moods else -1},
                    {"id": 2, "kind": "buttons", "label": "Eye colour", "options": colors,
                     "value": colors.index(st.get("color")) if st.get("color") in colors else -1}]
        if page == "Lights":
            li = c.get("/api/light")
            if not li:
                return []
            auto = li.get("mode") == "auto"
            level = li.get("level")
            return [{"id": 1, "kind": "toggle", "label": "Automatic", "value": 1 if auto else 0},
                    {"id": 2, "kind": "slider", "label": "Level", "min": 0, "max": 100, "step": 5,
                     "value": round((level or 0) * 100)}]
        if page == "Reactor screen":
            re_ = c.get("/api/reactor")
            if not re_:
                return []
            look = re_.get("mode") or re_.get("look")
            return [{"id": 1, "kind": "buttons", "label": "Look", "options": LOOKS,
                     "value": LOOKS.index(look) if look in LOOKS else -1},
                    {"id": 2, "kind": "text", "label": "Screen", "value": "running" if re_.get("running") else "off"}]
        if page == "Voice":
            v = c.get("/api/voice/status")
            if not v:
                return []
            lang = v.get("language")
            return [{"id": 1, "kind": "toggle", "label": "Voice", "value": 1 if v.get("enabled") else 0},
                    {"id": 2, "kind": "buttons", "label": "Language", "options": LANGUAGES,
                     "value": LANGUAGES.index(lang) if lang in LANGUAGES else -1},
                    {"id": 3, "kind": "text", "label": "Now", "value": " · ".join(
                        x for x in (v.get("voice"), v.get("detail")) if x)}]
        if page == "Audio":
            a = c.get("/api/audio")
            if not a:
                return []
            return [{"id": 1, "kind": "slider", "label": "Volume", "min": 0, "max": 100, "step": 5,
                     "value": int(a.get("percent") or 0)}]
        if page == "Battery":
            b = c.get("/api/battery")
            if not b:
                return []

            def line(x):
                v = x.get("voltage") if isinstance(x, dict) else None
                pct = x.get("percent") if isinstance(x, dict) else None
                if not isinstance(v, (int, float)) or not isinstance(pct, (int, float)):
                    return "unknown"       # the bridge writes nulls until its first reading
                return f"{v:.1f} V · {pct:.0f} %"
            return [{"id": 1, "kind": "text", "label": "Motor pack", "value": line(b.get("main_battery"))},
                    {"id": 2, "kind": "text", "label": "Jetson", "value": line(b.get("jetson_battery"))}]
        return []

    def _request(self, page: str, item_id: int, value: float):
        """The Flask call for one menu action, or None for an unknown item."""
        c = self._cache
        if page == "Face & mood":
            opt = c.get("/api/face/options") or {}
            key, lst = ("mood", opt.get("moods", [])) if item_id == 1 else ("color", opt.get("colors", []))
            if item_id in (1, 2) and 0 <= int(value) < len(lst):
                return "/api/state", {key: lst[int(value)]}
        elif page == "Lights" and item_id == 1:
            level = (c.get("/api/light") or {}).get("level")
            return "/api/light", ({"mode": "auto"} if value >= 0.5 else {"level": round((level or 0.5) * 100)})
        elif page == "Lights" and item_id == 2:
            return "/api/light", {"level": int(max(0, min(100, round(value))))}
        elif page == "Reactor screen" and item_id == 1 and 0 <= int(value) < len(LOOKS):
            return "/api/reactor", {"look": LOOKS[int(value)]}
        elif page == "Voice" and item_id == 1:
            return "/api/voice/enabled", {"enabled": value >= 0.5}
        elif page == "Voice" and item_id == 2 and 0 <= int(value) < len(LANGUAGES):
            return "/api/voice/language", {"language": LANGUAGES[int(value)]}
        elif page == "Audio" and item_id == 1:
            return "/api/audio", {"percent": int(max(0, min(100, round(value))))}
        return None

    # ---- the worker ----
    def _get(self, path: str) -> None:
        try:
            status, body = self.http("GET", path)
        except Exception:  # noqa: BLE001  (Flask restarting or not running)
            status, body = 0, None
        with self._lock:
            if status == 200 and isinstance(body, dict):
                self._cache[path] = body
                self._ok_at[path] = time.monotonic()
                self._failed.discard(path)
            else:
                self._failed.add(path)

    def _loop(self) -> None:
        next_poll = 0.0
        while self._running:
            job = None
            with self._lock:
                if self._pending:
                    key = next(iter(self._pending))
                    job = (key, self._pending.pop(key))
            if job:
                (page, item_id), value = job
                with self._lock:
                    req = self._request(page, item_id, value)
                if req:
                    try:
                        self.http("POST", req[0], req[1])
                    except Exception:  # noqa: BLE001
                        pass
                    for path in ROUTES[page]:
                        self._get(path)
                continue
            if time.monotonic() >= next_poll:
                for paths in ROUTES.values():
                    for path in paths:
                        if self._pending or not self._running:
                            break
                        self._get(path)
                next_poll = time.monotonic() + self.poll_s
            self._wake.wait(0.05)
            self._wake.clear()
