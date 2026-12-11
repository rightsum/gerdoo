"""Temperature and humidity: the Teensy's CLIMATE line, the logger that keeps it, and the /api/climate routes."""

import csv
import datetime
import json

import pytest

import teensy

GOOD = "CLIMATE temp_c=21.4 rh=48.3 age_ms=812 ok=120 fail=2 last=ok"
NEVER = "CLIMATE temp_c=none rh=none age_ms=none ok=0 fail=3 last=no_reply"
NEGATIVE = "CLIMATE temp_c=-10.1 rh=40.0 age_ms=0 ok=1 fail=0 last=ok"


# ---- parsing ----

def test_parses_a_reading():
    s = teensy.parse_climate(GOOD)
    assert s == {"temp_c": 21.4, "humidity": 48.3, "age_s": 0.812, "ok": 120, "fail": 2, "last": "ok"}


def test_parses_below_zero():
    assert teensy.parse_climate(NEGATIVE)["temp_c"] == -10.1


def test_no_reading_yet_is_none_not_zero():
    s = teensy.parse_climate(NEVER)
    assert s["temp_c"] is None and s["humidity"] is None and s["age_s"] is None
    assert s["fail"] == 3 and s["last"] == "no_reply"


def test_other_lines_are_not_climate():
    assert teensy.parse_climate("HEARTBEAT seq=1 temp_c=45.0") is None
    assert teensy.parse_climate(None) is None


def test_climate_state_asks_the_console(monkeypatch):
    sent = []

    def fake_send(cmd, expect, timeout=1.5):
        sent.append(cmd)
        assert expect(GOOD) and not expect("HEARTBEAT seq=1")
        return GOOD

    monkeypatch.setattr(teensy, "send", fake_send)
    state, line = teensy.climate_state()
    assert sent == ["CLIMATE"] and state["temp_c"] == 21.4 and line == GOOD


def test_no_reply_is_an_error(monkeypatch):
    monkeypatch.setattr(teensy, "send", lambda cmd, expect, timeout=1.5: None)
    with pytest.raises(teensy.TeensyError):
        teensy.climate_state()


# ---- the logger ----

import climate  # noqa: E402

T0 = datetime.datetime(2026, 12, 10, 14, 0, 0).timestamp()   # local time, like the files


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def reading(temp=21.4, rh=48.3, age_s=0.8, last="ok"):
    return {"temp_c": temp, "humidity": rh, "age_s": age_s, "ok": 5, "fail": 0, "last": last}


def make_log(tmp_path, results, clock):
    """results: what each read returns, in order; an Exception instance is raised instead."""
    it = iter(results)

    def read():
        r = next(it)
        if isinstance(r, Exception):
            raise r
        return r, "CLIMATE ..."

    return climate.ClimateLog(read=read, data_dir=tmp_path / "data", status_file=tmp_path / "status.json",
                              clock=clock)


def rows(path):
    with open(path) as f:
        return list(csv.DictReader(f))


def test_a_poll_keeps_the_latest_and_writes_the_status_file(tmp_path):
    clock = Clock(T0)
    log = make_log(tmp_path, [reading()], clock)
    latest = log.poll_once()
    assert latest["temp_c"] == 21.4 and latest["humidity"] == 48.3
    assert latest["fresh"] is True and latest["error"] is None
    assert latest["measured_at"] == pytest.approx(T0 - 0.8)
    assert log.latest() == latest
    assert json.loads((tmp_path / "status.json").read_text()) == latest


def test_one_csv_row_a_minute_in_a_file_per_day(tmp_path):
    clock = Clock(T0)
    log = make_log(tmp_path, [reading(21.0), reading(21.5), reading(22.0)], clock)
    log.poll_once()                      # 14:00:00 -> row
    clock.t += 10
    log.poll_once()                      # 14:00:10 -> too soon
    clock.t += 50
    log.poll_once()                      # 14:01:00 -> row
    r = rows(tmp_path / "data" / "2026-12-10.csv")
    assert [x["temp_c"] for x in r] == ["21.0", "22.0"]
    assert set(r[0]) == {"time", "epoch", "temp_c", "humidity"}
    assert r[0]["time"].startswith("2026-12-10T13:59:59")   # when it was measured: 0.8 s before the poll


def test_a_stale_reading_is_kept_but_not_logged(tmp_path):
    clock = Clock(T0)
    log = make_log(tmp_path, [reading(age_s=45.0)], clock)
    latest = log.poll_once()
    assert latest["fresh"] is False and latest["temp_c"] == 21.4
    assert not (tmp_path / "data" / "2026-12-10.csv").exists()


def test_no_reading_yet_logs_nothing(tmp_path):
    clock = Clock(T0)
    log = make_log(tmp_path, [reading(None, None, None, "no_reply")], clock)
    latest = log.poll_once()
    assert latest["fresh"] is False and latest["last"] == "no_reply"
    assert not (tmp_path / "data").exists() or not any((tmp_path / "data").iterdir())


def test_a_teensy_error_keeps_the_last_reading_and_says_why(tmp_path):
    clock = Clock(T0)
    log = make_log(tmp_path, [reading(), teensy.TeensyError("no reply from the Teensy")], clock)
    log.poll_once()
    clock.t += 10
    latest = log.poll_once()
    assert latest["error"] == "no reply from the Teensy"
    assert latest["temp_c"] == 21.4 and latest["fresh"] is False   # the old value, no longer fresh
    assert latest["updated"] == T0 + 10


def test_history_reads_back_across_midnight(tmp_path):
    data = tmp_path / "data"
    late = datetime.datetime(2026, 12, 9, 23, 59, 0).timestamp()
    climate.append_row(data, late, 20.0, 50.0)
    climate.append_row(data, late + 120, 20.5, 51.0)          # 00:01 on the 10th: the next file
    climate.append_row(data, late + 7200, 21.0, 52.0)
    got = climate.read_history(data, since=late - 1, until=late + 3600)
    assert [(g["temp_c"], g["humidity"]) for g in got] == [(20.0, 50.0), (20.5, 51.0)]
    assert got[0]["epoch"] == pytest.approx(late)
    assert (data / "2026-12-09.csv").exists() and (data / "2026-12-10.csv").exists()


def test_history_skips_a_damaged_line(tmp_path):
    data = tmp_path / "data"
    climate.append_row(data, T0, 20.0, 50.0)
    with open(data / "2026-12-10.csv", "a") as f:
        f.write("garbage,line\n")
    climate.append_row(data, T0 + 60, 20.5, 50.5)
    assert len(climate.read_history(data, since=T0 - 1, until=T0 + 100)) == 2


def test_history_of_nothing_is_empty(tmp_path):
    assert climate.read_history(tmp_path / "nothing", since=T0 - 3600, until=T0) == []


# ---- routes ----

pytest.importorskip("flask")
import app as robot_app  # noqa: E402


@pytest.fixture
def client(monkeypatch, tmp_path):
    robot_app.app.config["TESTING"] = True
    monkeypatch.setattr(robot_app, "load_config", lambda: {"moods": [], "secret_key": "x"})
    monkeypatch.setattr(teensy, "send", lambda cmd, expect, timeout=1.5: GOOD if cmd == "CLIMATE" else None)
    log = climate.ClimateLog(data_dir=tmp_path / "data", status_file=tmp_path / "status.json")
    monkeypatch.setattr(robot_app, "climate_log", log)
    with robot_app.app.test_client() as c:
        yield c, log


def test_latest_reads_now_when_nothing_was_polled_yet(client):
    c, _ = client
    r = c.get("/api/climate")
    assert r.status_code == 200
    body = r.get_json()
    assert body["temp_c"] == 21.4 and body["humidity"] == 48.3 and body["fresh"] is True


def test_history_route(client):
    c, log = client
    now = datetime.datetime.now().timestamp()
    climate.append_row(log.data_dir, now - 7200, 19.0, 55.0)    # two hours ago
    climate.append_row(log.data_dir, now - 600, 20.0, 50.0)     # ten minutes ago
    body = c.get("/api/climate/history?hours=1").get_json()
    assert body["hours"] == 1 and [x["temp_c"] for x in body["rows"]] == [20.0]
    assert len(c.get("/api/climate/history").get_json()["rows"]) == 2   # default: 24 h


@pytest.mark.parametrize("bad", ["0", "-1", "abc", "100000"])
def test_history_route_refuses_odd_hours(client, bad):
    c, _ = client
    assert c.get(f"/api/climate/history?hours={bad}").status_code == 400
