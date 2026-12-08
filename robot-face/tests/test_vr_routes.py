"""Routes teleopd (VR teleop) uses on localhost: mood/colour without a session, the face option lists."""
import pytest

pytest.importorskip("flask")
import app as robot_app  # noqa: E402

CFG = {"moods": [{"id": "happy"}, {"id": "calm"}], "colors": ["cyan", "amber"], "secret_key": "x",
       "password_hash": "set"}


@pytest.fixture
def client(monkeypatch, tmp_path):
    robot_app.app.config["TESTING"] = True
    monkeypatch.setattr(robot_app, "load_config", lambda: CFG)
    monkeypatch.setattr(robot_app, "STATE_FILE", str(tmp_path / "state.json"))
    with robot_app.app.test_client() as c:
        yield c


def test_localhost_sets_mood_without_a_session(client):
    r = client.post("/api/state", json={"mood": "calm", "color": "amber"}, environ_base={"REMOTE_ADDR": "127.0.0.1"})
    assert r.status_code == 200 and r.get_json()["mood"] == "calm" and r.get_json()["color"] == "amber"


def test_the_lan_still_needs_a_session(client):
    r = client.post("/api/state", json={"mood": "calm"}, environ_base={"REMOTE_ADDR": "192.0.2.7"})
    assert r.status_code == 401


def test_face_options_are_the_public_lists(client):
    r = client.get("/api/face/options", environ_base={"REMOTE_ADDR": "192.0.2.7"})
    assert r.status_code == 200
    body = r.get_json()
    assert body == {"moods": ["happy", "calm"], "colors": ["cyan", "amber"]}
    assert "password_hash" not in r.get_data(as_text=True) and "secret" not in r.get_data(as_text=True)


def test_vr_screen_is_localhost_only_and_reaches_the_face(client):
    r = client.post("/api/vr/screen", json={"pair_code": "123456", "pair_until": 9e9},
                    environ_base={"REMOTE_ADDR": "192.0.2.7"})
    assert r.status_code == 403
    r = client.post("/api/vr/screen", json={"pair_code": "123456", "pair_until": 9e9},
                    environ_base={"REMOTE_ADDR": "127.0.0.1"})
    assert r.status_code == 200
    assert client.get("/api/state").get_json()["vr"]["pair_code"] == "123456"
    client.post("/api/vr/screen", json={"paired": True, "pair_code": None}, environ_base={"REMOTE_ADDR": "127.0.0.1"})
    vr = client.get("/api/state").get_json()["vr"]
    assert vr["pair_code"] is None and vr["paired"] is True and vr["paired_at"] > 0


def test_vr_screen_ignores_unknown_keys(client):
    client.post("/api/vr/screen", json={"pair_code": "654321", "evil": "<script>"},
                environ_base={"REMOTE_ADDR": "127.0.0.1"})
    assert "evil" not in client.get("/api/state").get_json()["vr"]


@pytest.fixture
def stop_client(client, monkeypatch):
    import socket
    import teensy
    sent = []
    monkeypatch.setattr(teensy, "send", lambda cmd, expect, timeout=1.5: sent.append(cmd) or f"{cmd}: done")
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(("127.0.0.1", 0))
    rx.settimeout(1.0)
    monkeypatch.setattr(robot_app, "VR_CONTROL_PORT", rx.getsockname()[1])
    client._sent, client._rx = sent, rx
    yield client
    rx.close()


def test_hold_to_stop_stops_the_teensy_and_tells_teleopd(stop_client):
    c = stop_client
    assert c.post("/api/vr/stop", environ_base={"REMOTE_ADDR": "192.0.2.7"}).status_code == 403
    r = c.post("/api/vr/stop", environ_base={"REMOTE_ADDR": "127.0.0.1"})
    assert r.status_code == 200 and c._sent == ["RT STOP"]
    assert c._rx.recv(64) == b"GDX1stop"
    assert c.get("/api/state").get_json()["vr"]["stopped"] is True
    r = c.post("/api/vr/resume", environ_base={"REMOTE_ADDR": "127.0.0.1"})
    assert r.status_code == 200 and c._sent == ["RT STOP", "RT RESUME"]
    assert c._rx.recv(64) == b"GDX1resume"
    assert c.get("/api/state").get_json()["vr"]["stopped"] is False


def test_stop_without_a_teensy_still_tells_teleopd(client, monkeypatch):
    import socket
    import teensy

    def none(*a, **k):
        raise teensy.TeensyError("Teensy not connected")
    monkeypatch.setattr(teensy, "send", none)
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(("127.0.0.1", 0))
    rx.settimeout(1.0)
    monkeypatch.setattr(robot_app, "VR_CONTROL_PORT", rx.getsockname()[1])
    r = client.post("/api/vr/stop", environ_base={"REMOTE_ADDR": "127.0.0.1"})
    assert r.status_code == 503 and rx.recv(64) == b"GDX1stop"
    rx.close()


def test_the_lan_never_sees_vr_state(client):
    """Phase 6 review C1: the pairing code reached any LAN client through /api/state and the SSE stream."""
    import queue
    client.post("/api/vr/screen", json={"pair_code": "424242", "pair_until": 9e9},
                environ_base={"REMOTE_ADDR": "127.0.0.1"})
    assert "vr" not in client.get("/api/state", environ_base={"REMOTE_ADDR": "192.0.2.66"}).get_json()
    lan, kiosk = queue.Queue(), queue.Queue()
    lan.local, kiosk.local = False, True
    with robot_app._sub_lock:
        robot_app._subscribers.update({lan, kiosk})
    try:
        robot_app.broadcast({"mood": "calm", "vr": {"pair_code": "424242"}})
        assert "vr" not in lan.get_nowait() and kiosk.get_nowait()["vr"]["pair_code"] == "424242"
    finally:
        with robot_app._sub_lock:
            robot_app._subscribers.difference_update({lan, kiosk})
    assert "vr" in robot_app.sse_prime(local=True) and "vr" not in robot_app.sse_prime(local=False)


def test_tap_to_pair_tells_teleopd(client, monkeypatch):
    import socket
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(("127.0.0.1", 0))
    rx.settimeout(1.0)
    monkeypatch.setattr(robot_app, "VR_CONTROL_PORT", rx.getsockname()[1])
    assert client.post("/api/vr/pair", environ_base={"REMOTE_ADDR": "192.0.2.66"}).status_code == 403
    assert client.post("/api/vr/pair", environ_base={"REMOTE_ADDR": "127.0.0.1"}).status_code == 200
    assert rx.recv(64) == b"GDX1pair"
    rx.close()
    client.post("/api/vr/screen", json={"pair_request": True, "headset_fp": "4821", "pair_failed": False},
                environ_base={"REMOTE_ADDR": "127.0.0.1"})
    vr = client.get("/api/state").get_json()["vr"]
    assert vr["pair_request"] is True and vr["headset_fp"] == "4821"


def test_a_failed_release_stays_stopped(client, monkeypatch):
    """Phase 6 review I3: if RT RESUME gets no answer the Teensy is still latched: keep showing the stop."""
    import socket
    import teensy
    monkeypatch.setattr(teensy, "send", lambda cmd, expect, timeout=1.5: None)
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(("127.0.0.1", 0))
    rx.settimeout(0.3)
    monkeypatch.setattr(robot_app, "VR_CONTROL_PORT", rx.getsockname()[1])
    client.post("/api/vr/stop", environ_base={"REMOTE_ADDR": "127.0.0.1"})
    assert rx.recv(64) == b"GDX1stop"
    r = client.post("/api/vr/resume", environ_base={"REMOTE_ADDR": "127.0.0.1"})
    assert r.status_code == 503
    assert client.get("/api/state").get_json()["vr"]["stopped"] is True
    with pytest.raises(socket.timeout):
        rx.recv(64)                                       # teleopd is not told to resume
    rx.close()


def test_vr_status_reads_the_teensy_latch(client, monkeypatch):
    import teensy
    monkeypatch.setattr(teensy, "send", lambda cmd, expect, timeout=1.5:
                        "RT active=0 latched=1 holding=0 frames_ok=5 bad=0 ignored=3 torque=0 loop_max_us=900")
    assert client.get("/api/vr/status", environ_base={"REMOTE_ADDR": "192.0.2.66"}).status_code == 403
    r = client.get("/api/vr/status", environ_base={"REMOTE_ADDR": "127.0.0.1"}).get_json()
    assert r["latched"] is True
