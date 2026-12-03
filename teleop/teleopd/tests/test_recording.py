"""Phase 5 Task 2: episodes on the 100 Hz loop — 30 fps rows, newest JPEG per camera, Save/Discard."""
import io
import json
import shutil
import threading
import time

import numpy as np
import pytest
from PIL import Image

from teleopd.recording import RecState, Recorder

pytest.importorskip("pyarrow")
CAMS = ["head", "right_wrist"]


def jpeg(size=(64, 48), shade=0):
    b = io.BytesIO()
    Image.new("RGB", size, (shade % 256, 100, 150)).save(b, "JPEG")
    return b.getvalue()


def vec(n, v=0.0):
    return np.full(n, v, np.float32)


def feed(rec, t, cams=CAMS, shade=0):
    for c in cams:
        rec.offer_frame(c, t, jpeg((64, 48) if c == "head" else (32, 20), shade))


def record(rec, t0, seconds, cams=CAMS, every_cam=1):
    """100 Hz ticks from t0 for `seconds`; cameras deliver a frame every `every_cam` ticks."""
    n = int(round(seconds * 100))
    for k in range(n):
        t = t0 + k * 0.01
        if k % every_cam == 0:
            feed(rec, t, cams, k)
        rec.tick(t, vec(20, k), vec(20, -k), vec(14, 0.5))
    return t0 + n * 0.01


class FakeWriter:
    def __init__(self, fail=None, delay=0.0):
        self.saved, self.fail, self.delay = [], fail, delay

    def save_episode(self, ep):
        time.sleep(self.delay)
        if self.fail:
            raise RuntimeError(self.fail)
        self.files_existed = all(p.exists() for c in ep.frames for p in ep.frames[c])
        self.saved.append(ep)
        return len(self.saved) - 1


def make(tmp_path, writer=None, **kw):
    return Recorder(tmp_path / "ds", CAMS, writer_factory=lambda cams: writer or FakeWriter(), **kw)


def wait(cond, timeout=10.0):
    end = time.monotonic() + timeout
    while not cond() and time.monotonic() < end:
        time.sleep(0.01)
    return cond()


def test_rows_at_30fps_with_exact_timestamps(tmp_path):
    rec = make(tmp_path)
    feed(rec, 0.0)
    assert rec.start(0.0, "pick up the cube") is None and rec.state == RecState.RECORDING
    record(rec, 0.0, 1.0)
    assert rec.rows == 30
    rec.stop(1.0, "B")
    assert rec.state == RecState.PENDING


def test_quiet_camera_repeats_and_is_marked(tmp_path):
    w = FakeWriter()
    rec = make(tmp_path, w)
    feed(rec, 0.0)
    rec.start(0.0, "t")
    t = record(rec, 0.0, 0.5)
    t = record(rec, t, 0.5, cams=["right_wrist"])     # the head camera goes quiet
    rec.stop(t, "B")
    rec.save()
    assert wait(lambda: w.saved)
    ep = w.saved[0]
    assert len(ep.state) == 30 and all(len(ep.frames[c]) == 30 for c in CAMS)
    assert ep.frame_repeat[-1].tolist() == [1.0, 0.0, 0.0]          # head repeated, wrist fresh
    assert ep.frames["head"][-1] == ep.frames["head"][15]           # the 0.49 s frame, repeated since


def test_late_tick_fills_missed_rows(tmp_path):
    w = FakeWriter()
    rec = make(tmp_path, w)
    feed(rec, 0.0)
    rec.start(0.0, "t")
    rec.tick(0.0, vec(20, 1), vec(20), vec(14))
    feed(rec, 0.2)
    rec.tick(0.2, vec(20, 2), vec(20), vec(14))                     # the loop was late by 200 ms
    rec.stop(0.21, "B")
    rec.save()
    assert wait(lambda: w.saved)
    ep = w.saved[0]
    assert len(ep.state) == 7                                        # rows at 0, 1/30 ... 6/30
    assert ep.frame_repeat[1:6][:, [0, 2]].min() == 1.0 and ep.frame_repeat[6].tolist() == [0.0, 0.0, 0.0]


def test_full_queue_marks_repeat_not_stall(tmp_path):
    gate = threading.Event()

    def slow_write(path, data):
        gate.wait(5.0)
        path.write_bytes(data)

    rec = make(tmp_path, file_queue=4, write_file=slow_write)
    feed(rec, 0.0)
    rec.start(0.0, "t")
    worst = 0.0
    for k in range(60):
        feed(rec, k * 0.01, shade=k)
        t0 = time.perf_counter()
        rec.tick(k * 0.01, vec(20), vec(20), vec(14))
        worst = max(worst, time.perf_counter() - t0)
    assert worst < 0.002
    assert rec.repeats > 0
    gate.set()


def test_max_length_stops_and_pends(tmp_path):
    rec = make(tmp_path, max_s=0.5)
    feed(rec, 0.0)
    rec.start(0.0, "t")
    record(rec, 0.0, 1.0)
    assert rec.state == RecState.PENDING and rec.rows == 16
    assert any("5" in n or "0.5" in n or "limit" in n for n in rec.take_notes())


def test_discard_removes_raw(tmp_path):
    rec = make(tmp_path)
    feed(rec, 0.0)
    rec.start(0.0, "t")
    record(rec, 0.0, 0.3)
    rec.stop(0.3, "B")
    raw = list((tmp_path / "ds/.raw").iterdir())
    assert len(raw) == 1
    rec.discard()
    assert rec.state == RecState.IDLE
    assert wait(lambda: not raw[0].exists())                         # deleted off the loop


def test_save_goes_to_the_dataset_in_background(tmp_path):
    w = FakeWriter(delay=0.3)
    rec = make(tmp_path, w)
    feed(rec, 0.0)
    rec.start(0.0, "pick up the cube")
    record(rec, 0.0, 0.3)
    rec.stop(0.3, "B")
    t0 = time.perf_counter()
    rec.save()
    assert time.perf_counter() - t0 < 0.05 and rec.state == RecState.IDLE and rec.saving == 1
    assert wait(lambda: rec.saving == 0)
    ep = w.saved[0]
    assert ep.task == "pick up the cube" and len(ep.state) == 9
    assert ep.state[0][0] == 0.0 and ep.action[3][0] == -ep.state[3][0]
    assert w.files_existed                                           # every JPEG was on disk when it was saved
    assert not list((tmp_path / "ds/.raw").iterdir())                # the raw copy is gone once saved


def test_failed_save_returns_to_pending(tmp_path):
    rec = make(tmp_path, FakeWriter(fail="No space left on device"))
    feed(rec, 0.0)
    rec.start(0.0, "t")
    record(rec, 0.0, 0.2)
    rec.stop(0.2, "B")
    rec.save()
    assert wait(lambda: rec.saving == 0)
    rec.poll(0.3)                                                     # offered again once idle
    assert rec.state == RecState.PENDING
    assert any("No space" in n for n in rec.take_notes())
    assert len(list((tmp_path / "ds/.raw").iterdir())) == 1


def test_pending_episode_survives_a_restart(tmp_path):
    w = FakeWriter()
    rec = make(tmp_path, w)
    feed(rec, 0.0)
    rec.start(0.0, "open the drawer")
    record(rec, 0.0, 0.3)
    rec.stop(0.3, "headset gone")
    assert wait(lambda: (rec.ep_dir / "rows.npz").exists())          # written off the loop
    rec2 = make(tmp_path, w)                                          # teleopd restarted
    assert rec2.restore_pending() and rec2.state == RecState.PENDING and rec2.task == "open the drawer"
    rec2.save()
    assert wait(lambda: w.saved)
    assert len(w.saved[0].state) == 9


def test_refuses_without_a_picture(tmp_path):
    rec = make(tmp_path)
    feed(rec, 0.0, cams=["head"])
    msg = rec.start(0.0, "t")
    assert msg and "right_wrist" in msg and rec.state == RecState.IDLE


def test_refuses_when_the_disk_is_nearly_full(tmp_path):
    rec = make(tmp_path, free_bytes=lambda p: 1_000_000_000)
    feed(rec, 0.0)
    msg = rec.start(0.0, "t")
    assert msg and "disk" in msg.lower() and rec.state == RecState.IDLE
    assert json and shutil


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_real_writer_end_to_end(tmp_path):
    rec = Recorder(tmp_path / "ds", CAMS)
    feed(rec, 0.0)
    assert rec.start(0.0, "pick up the cube") is None
    t = record(rec, 0.0, 0.5)
    rec.stop(t, "B")
    rec.save()
    assert wait(lambda: rec.saving == 0 and rec.saved_total == 1)
    info = json.loads((tmp_path / "ds/meta/info.json").read_text())
    assert info["total_episodes"] == 1 and info["total_frames"] == 15
    assert info["features"]["observation.images.head"]["shape"] == [48, 64, 3]


# ---- phase 5 review fixes ----

@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_start_stop_discard_never_stall_the_loop(tmp_path):
    """Review C1: the first B of a run, stop of a 300 s episode and discard all return in a few ms."""
    first = Recorder(tmp_path / "ds", CAMS)
    feed(first, 0.0)
    first.start(0.0, "t")
    record(first, 0.0, 0.2)
    first.stop(0.2, "B")
    first.save()
    assert wait(lambda: first.saving == 0 and first.saved_total == 1)
    rec = Recorder(tmp_path / "ds", CAMS)                  # a fresh teleopd run, the dataset exists
    feed(rec, 0.0)
    t0 = time.perf_counter()
    assert rec.start(0.0, "t") is None
    assert time.perf_counter() - t0 < 0.02
    for k in range(9000):                                  # 300 s of rows (frames repeat: no file writes)
        rec._row(vec(20, k), vec(20), vec(14), catch_up=True)
    t0 = time.perf_counter()
    rec.stop(300.0, "B")
    assert time.perf_counter() - t0 < 0.02
    t0 = time.perf_counter()
    rec.discard()
    assert time.perf_counter() - t0 < 0.02
    assert wait(lambda: not list((tmp_path / "ds/.raw").iterdir()))


def test_garbage_frame_at_start_is_a_refusal_not_a_crash(tmp_path):
    rec = make(tmp_path)
    for c in CAMS:
        rec.offer_frame(c, 0.0, b"not a jpeg at all")
    msg = rec.start(0.0, "t")
    assert msg and rec.state == RecState.IDLE


def test_damaged_pending_episode_is_skipped(tmp_path):
    rec = make(tmp_path)
    feed(rec, 0.0)
    rec.start(0.0, "t")
    record(rec, 0.0, 0.2)
    rec.stop(0.2, "B")
    assert wait(lambda: (rec.ep_dir / "rows.npz").exists())
    (rec.ep_dir / "rows.npz").write_bytes(b"")             # power lost while it waited
    rec2 = make(tmp_path)                                   # must not raise
    rec2.poll(0.0)
    assert rec2.state == RecState.IDLE
    assert any("damaged" in n.lower() for n in rec2.take_notes())


def test_a_failed_save_is_offered_again_after_the_next_episode(tmp_path):
    w = FakeWriter(fail="No space left on device")
    rec = make(tmp_path, w)
    feed(rec, 0.0)
    rec.start(0.0, "first")
    t = record(rec, 0.0, 0.2)
    rec.stop(t, "B")
    rec.save()
    feed(rec, t)
    rec.start(t, "second")                                  # the operator goes straight on
    assert wait(lambda: rec.saving == 0)
    t = record(rec, t, 0.2)
    w.fail = None
    rec.stop(t, "B")
    rec.save()
    assert wait(lambda: len(w.saved) == 1)
    rec.poll(t)
    assert rec.state == RecState.PENDING and rec.task == "first"


def test_first_b_into_a_new_dataset_is_quick_in_a_fresh_process(tmp_path):
    """Phase 6 review I2: imports and the dataset happen when the Recorder is made, not on the first B."""
    import subprocess
    import sys
    code = f"""
import io, time
from PIL import Image
from teleopd.recording import Recorder
rec = Recorder({str(tmp_path / 'new-ds')!r}, ["head"])
b = io.BytesIO(); Image.new("RGB", (64, 48)).save(b, "JPEG")
rec.offer_frame("head", 0.0, b.getvalue())
t0 = time.perf_counter(); msg = rec.start(0.0, "t"); dt = time.perf_counter() - t0
print(msg, round(dt * 1000, 1))
"""
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60, cwd=".")
    msg, ms = out.stdout.split()
    assert msg == "None" and float(ms) < 20.0, out.stdout + out.stderr
