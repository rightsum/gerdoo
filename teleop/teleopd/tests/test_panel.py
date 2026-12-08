"""Phase 6 Task 1: the web panel's slow controls, proxied to Flask on localhost, never on the 100 Hz loop."""
import threading
import time

from teleopd.panel import PAGES, PanelProxy

FLASK = {
    "/api/state": {"mood": "calm", "color": "cyan", "updated": 1.0},
    "/api/face/options": {"moods": ["happy", "calm", "sleepy"], "colors": ["cyan", "amber"]},
    "/api/light": {"mode": "manual", "level": 0.4, "duty": 100, "duty_max": 4095},
    "/api/reactor": {"mode": "idle", "running": True, "look": "idle"},
    "/api/voice/status": {"voice": "idle", "detail": "", "enabled": True, "language": "en"},
    "/api/audio": {"percent": 55},
    "/api/battery": {"main_battery": {"voltage": 12.1, "percent": 86}, "jetson_battery": {"voltage": 8.0, "percent": 70}},
}


class FakeFlask:
    def __init__(self, delay=0.0, down=False):
        self.calls, self.delay, self.down = [], delay, down
        self.lock = threading.Lock()

    def __call__(self, method, path, body=None):
        time.sleep(self.delay)
        with self.lock:
            self.calls.append((method, path, body))
        if self.down:
            raise OSError("connection refused")
        return 200, FLASK.get(path, {})


def wait(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while not cond() and time.monotonic() < end:
        time.sleep(0.01)
    return cond()


def item(page, label):
    return next(i for i in page if i["label"] == label)


def test_pages_from_flask():
    p = PanelProxy(http=FakeFlask(), poll_s=0.05)
    assert wait(lambda: all(pg["items"] for pg in p.pages().values()))   # the first poll fills pages one by one
    pages = p.pages()
    assert set(pages) == set(PAGES)
    mood = item(pages["Face & mood"]["items"], "Mood")
    assert mood["kind"] == "buttons" and mood["options"] == ["happy", "calm", "sleepy"] and mood["value"] == 1
    lvl = item(pages["Lights"]["items"], "Level")
    assert lvl["kind"] == "slider" and lvl["value"] == 40 and item(pages["Lights"]["items"], "Automatic")["value"] == 0
    assert item(pages["Voice"]["items"], "Language")["options"] == ["auto", "fa", "en"]
    assert item(pages["Audio"]["items"], "Volume")["value"] == 55
    assert "86 %" in item(pages["Battery"]["items"], "Motor pack")["value"]
    assert not pages["Lights"]["waiting"]
    p.close()


def test_actions_map_to_flask_routes():
    f = FakeFlask()
    p = PanelProxy(http=f, poll_s=0.05)
    assert wait(lambda: all(pg["items"] for pg in p.pages().values()))
    mood = item(p.pages()["Face & mood"]["items"], "Mood")["id"]
    p.act("Face & mood", mood, 2.0)
    p.act("Lights", item(p.pages()["Lights"]["items"], "Level")["id"], 70.0)
    p.act("Reactor screen", item(p.pages()["Reactor screen"]["items"], "Look")["id"], 0.0)
    p.act("Voice", item(p.pages()["Voice"]["items"], "Voice")["id"], 0.0)
    p.act("Audio", item(p.pages()["Audio"]["items"], "Volume")["id"], 30.0)
    want = [("POST", "/api/state", {"mood": "sleepy"}), ("POST", "/api/light", {"level": 70}),
            ("POST", "/api/reactor", {"look": "auto"}), ("POST", "/api/voice/enabled", {"enabled": False}),
            ("POST", "/api/audio", {"percent": 30})]
    assert wait(lambda: all(w in f.calls for w in want))
    p.close()


def test_act_never_waits_for_flask():
    """Review Focus 1: the audio route can take seconds; act() returns at once and the loop keeps its pace."""
    f = FakeFlask(delay=0.5)
    p = PanelProxy(http=f, poll_s=0.05)
    t0 = time.perf_counter()
    for k in range(20):
        p.act("Audio", 1, float(k))
    assert time.perf_counter() - t0 < 0.01
    assert wait(lambda: ("POST", "/api/audio", {"percent": 19}) in f.calls, timeout=10)
    posts = [c for c in f.calls if c[1] == "/api/audio" and c[0] == "POST"]
    assert len(posts) < 5                       # a dragged slider coalesces to the newest value
    p.close()


def test_flask_down_keeps_last_values_and_says_waiting():
    f = FakeFlask()
    p = PanelProxy(http=f, poll_s=0.05, stale_s=0.3)
    assert wait(lambda: p.pages()["Audio"]["items"])
    f.down = True
    assert wait(lambda: p.pages()["Audio"]["waiting"], timeout=3)
    assert item(p.pages()["Audio"]["items"], "Volume")["value"] == 55
    p.close()


def test_unknown_page_or_item_is_ignored():
    f = FakeFlask()
    p = PanelProxy(http=f, poll_s=0.05)
    p.act("Nope", 1, 1.0)
    p.act("Audio", 99, 1.0)
    time.sleep(0.2)
    assert not [c for c in f.calls if c[0] == "POST"]
    p.close()


def test_battery_nulls_before_the_first_reading():
    """Phase 6 review I1: the battery bridge writes null voltage/percent until its first reading."""
    flask = dict(FLASK)
    flask["/api/battery"] = {"main_battery": {"voltage": None, "percent": None}, "jetson_battery": None}

    def http(method, path, body=None):
        return 200, flask.get(path, {})
    p = PanelProxy(http=http, poll_s=0.05)
    assert wait(lambda: p.pages()["Battery"]["items"])
    assert item(p.pages()["Battery"]["items"], "Motor pack")["value"] == "unknown"
    p.close()
