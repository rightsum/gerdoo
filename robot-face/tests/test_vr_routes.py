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
