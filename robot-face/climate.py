"""
Temperature and humidity from the DHT22 on the Teensy (pin 19), kept where anything can use it later.

The Teensy reads the sensor every 2.5 s without blocking and answers CLIMATE on its console
(teensy_microros/climate.ino). robot-face owns that console (teensy.py), so the logger lives here, in a thread:

  * every POLL_S it asks the Teensy and keeps the answer in memory: GET /api/climate;
  * it writes the same dict to STATUS_FILE, as battery_bridge does with battery_status.json, so other services
    (teleopd, the voice agent) can read it without HTTP;
  * once a minute, while the reading is fresh, it appends a row to a CSV per day in DATA_DIR, which survives
    reboots: GET /api/climate/history?hours=24 reads them back.

The console, not micro-ROS: the firmware publishes /teensy/air_temperature and /teensy/humidity too, but it does
not connect to the micro-ROS agent while teleopd's realtime link runs, and teleopd always runs.
"""

import csv
import datetime
import json
import os
import threading
import time

import teensy

STATUS_FILE = "/tmp/climate_status.json"
DATA_DIR = os.path.expanduser("~/gerdoo-data/climate")
POLL_S = 10          # the Teensy reads every 2.5 s; 10 s is plenty for a room or a robot body
RETRY_S = 60         # after a failed poll (Teensy gone, older firmware): don't hold the console every 10 s
LOG_EVERY_S = 60     # one CSV row a minute: about 1,440 a day, ~60 kB
FRESH_S = 10         # a reading older than this (the sensor stopped answering) is not logged
FIELDS = ("time", "epoch", "temp_c", "humidity")


def _day_file(data_dir, when):
    return os.path.join(str(data_dir), datetime.date.fromtimestamp(when).isoformat() + ".csv")


def append_row(data_dir, when, temp_c, humidity):
    """Add one reading to the CSV for its (local) day, creating the file with a header the first time."""
    os.makedirs(str(data_dir), exist_ok=True)
    path = _day_file(data_dir, when)
    new = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(FIELDS)
        stamp = datetime.datetime.fromtimestamp(when).astimezone().isoformat(timespec="seconds")
        w.writerow([stamp, f"{when:.1f}", f"{temp_c:.1f}", f"{humidity:.1f}"])


def read_history(data_dir, since, until=None):
    """Readings with since <= epoch <= until, oldest first: [{"epoch", "temp_c", "humidity"}]."""
    until = time.time() if until is None else until
    out = []
    day = datetime.date.fromtimestamp(since)
    last = datetime.date.fromtimestamp(until)
    while day <= last:
        path = os.path.join(str(data_dir), day.isoformat() + ".csv")
        day += datetime.timedelta(days=1)
        if not os.path.exists(path):
            continue
        with open(path, newline="") as f:
            for row in csv.DictReader(f):
                try:
                    epoch = float(row["epoch"])
                    item = {"epoch": epoch, "temp_c": float(row["temp_c"]), "humidity": float(row["humidity"])}
                except (KeyError, TypeError, ValueError):
                    continue                     # a damaged line (power cut mid-write): skip it
                if since <= epoch <= until:
                    out.append(item)
    out.sort(key=lambda r: r["epoch"])
    return out


class ClimateLog:
    """Polls the Teensy, keeps the latest reading, writes the status file and the daily CSVs."""

    def __init__(self, read=None, data_dir=DATA_DIR, status_file=STATUS_FILE, clock=time.time):
        self.read = read or teensy.climate_state
        self.data_dir = data_dir
        self.status_file = status_file
        self.clock = clock
        self._latest = None
        self._last_row_at = None
        self._lock = threading.Lock()
        self._thread = None

    def latest(self):
        with self._lock:
            return dict(self._latest) if self._latest is not None else None

    def poll_once(self):
        now = self.clock()
        try:
            state, _ = self.read()
        except (teensy.TeensyError, OSError) as e:
            with self._lock:
                latest = dict(self._latest) if self._latest is not None else {
                    "temp_c": None, "humidity": None, "measured_at": None, "ok": None, "fail": None, "last": None}
                measured = latest.get("measured_at")
                latest.update(age_s=None if measured is None else round(now - measured, 1),
                              fresh=False, error=str(e), updated=now)
                self._latest = latest
            self._write_status(latest)
            return dict(latest)

        age = state["age_s"]
        latest = {
            "temp_c": state["temp_c"], "humidity": state["humidity"], "age_s": age,
            "measured_at": None if age is None else now - age,
            "fresh": state["temp_c"] is not None and age is not None and age <= FRESH_S,
            "ok": state["ok"], "fail": state["fail"], "last": state["last"],
            "error": None, "updated": now,
        }
        with self._lock:
            self._latest = latest
            due = latest["fresh"] and (self._last_row_at is None or now - self._last_row_at >= LOG_EVERY_S)
            if due:
                self._last_row_at = now
        if due:
            append_row(self.data_dir, latest["measured_at"], latest["temp_c"], latest["humidity"])
        self._write_status(latest)
        return dict(latest)

    def _write_status(self, latest):
        tmp = str(self.status_file) + ".tmp"
        with open(tmp, "w") as f:
            json.dump(latest, f)
        os.replace(tmp, str(self.status_file))

    def start(self):
        """Poll in a daemon thread for the life of the process."""
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="climate", daemon=True)
            self._thread.start()

    def _run(self):
        while True:
            try:
                failed = self.poll_once()["error"] is not None
            except Exception as e:                # never let the logger die quietly
                print(f"climate: poll failed: {e!r}", flush=True)
                failed = True
            time.sleep(RETRY_S if failed else POLL_S)
