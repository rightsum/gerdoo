"""Episodes on the 100 Hz loop (phase 5): B starts and stops, then Save or Discard.

The loop calls offer_frame() with each camera's newest JPEG, tick() with the row values and poll() every tick;
tick() emits a row on every 1/30 s boundary (exact timestamps; a late tick fills the rows it missed, marked as
repeats) and queues the JPEGs to a writer thread (never blocking: a full queue turns the frame into a repeat).

Nothing slow runs on the loop (phase 5 review): the dataset is opened when the Recorder is made; stop() hands the
rows to a job thread that writes them (temp file, fsync, rename); Save (encode + dataset) and Discard (delete) run
there too. A stopped episode waits on disk (`<dataset>/.raw/<id>/`) for a decision; episodes left by a restart or
by a failed save are offered again, one at a time, whenever the recorder is idle (poll()).
"""
from __future__ import annotations

import collections
import io
import json
import os
import queue
import shutil
import threading
import time
import uuid
from enum import IntEnum
from pathlib import Path

import numpy as np

from .lerobot_writer import CAMERAS, DatasetMismatch, DatasetWriter, EpisodeData

MIN_FREE_BYTES = 2_000_000_000


class RecState(IntEnum):
    IDLE = 0
    RECORDING = 1
    PENDING = 2


def _write_file(path: Path, data: bytes) -> None:
    path.write_bytes(data)


def _even_size(jpeg: bytes) -> tuple[int, int]:
    from PIL import Image
    w, h = Image.open(io.BytesIO(jpeg)).size
    return w - w % 2, h - h % 2


def _atomic(path: Path, write) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as f:
        write(f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


class Recorder:
    def __init__(self, dataset_dir: Path, cameras: list[str], fps: int = 30, max_s: float = 300.0,
                 writer_factory=None, file_queue: int = 300, write_file=_write_file,
                 free_bytes=lambda p: shutil.disk_usage(p).free):
        self.dir = Path(dataset_dir)
        self.raw_root = self.dir / ".raw"
        self.cameras = [c for c in CAMERAS if c in cameras]
        self.fps, self.max_s = fps, max_s
        self.writer_factory = writer_factory or (lambda sizes: DatasetWriter(self.dir, sizes))
        self.free_bytes = free_bytes
        self.state = RecState.IDLE
        self.task = ""
        self.ep_dir: Path | None = None
        self.saving = 0
        self.repeats = 0                       # frames dropped because the file writer was behind
        self.saved_total = 0
        self._lock = threading.Lock()
        self._notes: list[str] = []
        self._latest: dict[str, tuple[float, bytes]] = {}
        self._fresh: dict[str, bool] = {}
        self._offers: collections.deque = collections.deque()   # episodes on disk waiting for a decision
        self._pending_frames: collections.Counter = collections.Counter()   # per episode dir, not yet written
        self._frames_done = threading.Condition(self._lock)
        self._reset_episode()
        self._write = write_file
        self._files: queue.Queue = queue.Queue(maxsize=file_queue)
        self._jobs: queue.Queue = queue.Queue()
        try:   # first use of these must not happen on the 100 Hz loop (the first B of a run)
            import pandas  # noqa: F401
            import pyarrow  # noqa: F401
            from PIL import Image, JpegImagePlugin  # noqa: F401
            Image.init()
        except ImportError:
            pass
        self.writer = None
        self._writer_sizes = DatasetWriter.cameras_of(self.dir)    # an existing dataset: open it now, off the loop
        if self._writer_sizes is not None:
            try:
                self.writer = self.writer_factory(self._writer_sizes)
            except Exception as e:  # noqa: BLE001
                self._note(f"Recording: the dataset could not be opened ({e})")
        self._scan_raw()
        threading.Thread(target=self._file_loop, daemon=True).start()
        threading.Thread(target=self._job_loop, daemon=True).start()

    # ---- the loop side (must stay cheap) ----
    def offer_frame(self, cam: str, t: float, jpeg: bytes) -> None:
        if cam in self.cameras:
            self._latest[cam] = (t, jpeg)
            self._fresh[cam] = True

    def start(self, now: float, task: str) -> str | None:
        """Start an episode; returns why not, or None."""
        if self.state != RecState.IDLE:
            return "Save or discard the last episode first" if self.state == RecState.PENDING else None
        missing = [c for c in self.cameras if c not in self._latest]
        if missing:
            return "Not recording: no picture yet from " + ", ".join(missing)
        try:
            sizes = {c: _even_size(self._latest[c][1]) for c in self.cameras}
        except Exception:  # noqa: BLE001  (a garbage frame from a camera)
            return "Not recording: a camera sent a picture that cannot be read"
        if self._writer_sizes is not None and sizes != self._writer_sizes:
            return f"Not recording: {self.dir.name} was recorded with other cameras; use another --dataset"
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            if self.free_bytes(self.dir) < MIN_FREE_BYTES:
                return "Not recording: under 2 GB free on the robot's disk"
            if self._files.qsize() > self._files.maxsize // 2:
                return "Not recording yet: still writing the last episode's frames"
            if self.writer is None:
                self.writer = self.writer_factory(sizes)   # a new dataset: no files to read yet
                self._writer_sizes = sizes
            ep_dir = self.raw_root / uuid.uuid4().hex[:12]
            for c in self.cameras:
                (ep_dir / c).mkdir(parents=True, exist_ok=True)
            meta = json.dumps({"task": task, "cameras": sizes, "fps": self.fps, "started": time.time()}).encode()
            self._jobs.put(("meta", ep_dir, meta))         # fsynced off the loop
        except DatasetMismatch as e:
            return f"Not recording: {e}"
        except OSError as e:
            return f"Not recording: {e}"
        self._reset_episode()
        with self._lock:
            self.ep_dir, self.task, self.t0, self.state = ep_dir, task, now, RecState.RECORDING
        self._fresh = {c: True for c in self.cameras}
        return None

    def tick(self, now: float, state, action, ee_pose) -> None:
        if self.state != RecState.RECORDING:
            return
        due = int(np.floor((now - self.t0) * self.fps + 1e-6)) + 1 - self.rows
        for k in range(max(0, due)):
            self._row(state, action, ee_pose, catch_up=k < due - 1)
        if now - self.t0 >= self.max_s - 1e-9:
            self.stop(now, f"Episode stopped at the {self.max_s:g} s limit: save or discard")

    def _row(self, state, action, ee_pose, catch_up: bool) -> None:
        n = self.rows
        rep = np.zeros(3, np.float32)
        for c in self.cameras:
            name = self._last_name.get(c)
            if not catch_up and self._fresh.get(c):
                new = f"{c}/{n:06d}.jpg"
                if self._queue_frame(new, self._latest[c][1]):
                    name = new
                    self._fresh[c] = False
                else:
                    self.repeats += 1
            if name is None:                   # the first row could not be queued (start() keeps the queue short)
                name = f"{c}/{n:06d}.jpg"
                self._queue_frame(name, self._latest[c][1], block=True)
            if name == self._last_name.get(c):
                rep[CAMERAS.index(c)] = 1.0
            self._last_name[c] = name
            self._frames[c].append(name)
        self._state.append(np.asarray(state, np.float32))
        self._action.append(np.asarray(action, np.float32))
        self._ee.append(np.asarray(ee_pose, np.float32))
        self._rep.append(rep)
        self.rows += 1

    def _queue_frame(self, name: str, data: bytes, block: bool = False) -> bool:
        d = self.ep_dir
        with self._lock:
            self._pending_frames[d] += 1
        try:
            self._files.put((d, name, data), block=block, timeout=0.05 if block else None)
            return True
        except queue.Full:
            with self._lock:
                self._pending_frames[d] -= 1
            return False

    def stop(self, now: float, reason: str = "") -> None:
        if self.state != RecState.RECORDING:
            return
        rows = {"state": self._state, "action": self._action, "ee": self._ee, "rep": self._rep,
                "frames": self._frames}
        self._reset_episode(keep_rows=True)
        self.elapsed_s = now - self.t0
        with self._lock:
            self.state = RecState.PENDING
        self._jobs.put(("rows", self.ep_dir, rows))      # written off the loop
        if reason and "limit" in reason:
            self._note(reason)

    def poll(self, now: float) -> None:
        """Every tick: when idle, offer the next episode waiting on disk (a restart's or a failed save's)."""
        if self.state != RecState.IDLE or not self._offers:
            return
        d = self._offers.popleft()
        try:
            meta = json.loads((d / "meta.json").read_text())
            with np.load(d / "rows.npz") as z:
                rows = len(z["state"])
        except Exception:  # noqa: BLE001  (power lost while it waited)
            self._note(f"A damaged unsaved episode was left in {d.name} (not offered)")
            return
        sizes = {c: tuple(v) for c, v in meta.get("cameras", {}).items()}
        if self._writer_sizes is not None and sizes != self._writer_sizes:
            self._note(f"An unsaved episode in {d.name} has other cameras than this dataset (not offered)")
            return
        if self.writer is None:
            try:
                self.writer = self.writer_factory(sizes)   # no dataset on disk yet: nothing to read
                self._writer_sizes = sizes
            except Exception as e:  # noqa: BLE001
                self._note(f"Recording: the dataset could not be opened ({e})")
                return
        with self._lock:
            self.ep_dir, self.task, self.rows, self.elapsed_s = d, meta.get("task", ""), rows, rows / self.fps
            self.state = RecState.PENDING
        self._note(f"An unsaved episode ({self.task}, {self.elapsed_s:.0f} s) is waiting: save or discard")

    def restore_pending(self) -> bool:
        """Offer an episode left undecided by a restart right away (the core calls this at start)."""
        self.poll(0.0)
        return self.state == RecState.PENDING

    def elapsed(self, now: float) -> float:
        if self.state == RecState.RECORDING:
            return now - self.t0
        return self.elapsed_s if self.state == RecState.PENDING else 0.0

    # ---- the operator's decision (both return at once) ----
    def save(self) -> None:
        with self._lock:
            if self.state != RecState.PENDING:
                return
            self.state = RecState.IDLE
            self.saving += 1
        self._jobs.put(("save", self.ep_dir, None))

    def discard(self) -> None:
        with self._lock:
            if self.state != RecState.PENDING:
                return
            self.state = RecState.IDLE
        self._jobs.put(("discard", self.ep_dir, None))
        self._note("Episode discarded")

    def dataset_episodes(self) -> int:
        """Episodes already in the dataset (for the headset's Recording page)."""
        return self.writer.total_episodes if self.writer is not None else 0

    def take_notes(self) -> list[str]:
        with self._lock:
            out, self._notes = self._notes, []
        return out

    # ---- internals ----
    def _note(self, text: str) -> None:
        with self._lock:
            if text not in self._notes:
                self._notes.append(text)

    def _reset_episode(self, keep_rows: bool = False) -> None:
        if not keep_rows:
            self.rows = 0
        self.elapsed_s = 0.0
        self._state, self._action, self._ee, self._rep = [], [], [], []
        self._frames: dict[str, list[str]] = {c: [] for c in self.cameras}
        self._last_name: dict[str, str] = {}

    def _scan_raw(self) -> None:
        if not self.raw_root.is_dir():
            return
        for d in sorted(self.raw_root.iterdir()):
            if (d / "rows.npz").exists() and (d / "meta.json").exists() and not (d / "done").exists():
                self._offers.append(d)

    def _file_loop(self) -> None:
        while True:
            d, name, data = self._files.get()
            try:
                self._write(d / name, data)
            except Exception as e:  # noqa: BLE001  (a full disk: the save replaces the missing frame)
                self._note(f"Recording: could not write a frame ({type(e).__name__})")
            finally:
                with self._lock:
                    self._pending_frames[d] -= 1
                    self._frames_done.notify_all()
                self._files.task_done()

    def _wait_frames(self, d: Path, timeout: float = 120.0) -> None:
        with self._lock:
            self._frames_done.wait_for(lambda: self._pending_frames[d] <= 0, timeout=timeout)
            self._pending_frames.pop(d, None)

    def _job_loop(self) -> None:
        while True:
            kind, d, payload = self._jobs.get()
            try:
                if kind == "meta":
                    _atomic(d / "meta.json", lambda f: f.write(payload))
                elif kind == "rows":
                    self._write_rows(d, payload)
                elif kind == "discard":
                    self._wait_frames(d)
                    shutil.rmtree(d, ignore_errors=True)
                elif kind == "save":
                    self._save(d)
            except Exception as e:  # noqa: BLE001
                self._note(f"Recording: {kind} failed ({e})")

    def _write_rows(self, d: Path, r: dict) -> None:
        arrays = {"state": np.array(r["state"], np.float32).reshape(-1, 20),
                  "action": np.array(r["action"], np.float32).reshape(-1, 20),
                  "ee_pose": np.array(r["ee"], np.float32).reshape(-1, 14),
                  "frame_repeat": np.array(r["rep"], np.float32).reshape(-1, 3),
                  **{f"frames_{c}": np.array(names) for c, names in r["frames"].items()}}
        _atomic(d / "rows.npz", lambda f: np.savez(f, **arrays))

    def _save(self, d: Path) -> None:
        try:
            self._wait_frames(d)
            ep = self._load(d)
            idx = self.writer.save_episode(ep)
        except Exception as e:  # noqa: BLE001
            with self._lock:
                self.saving -= 1
                self._offers.append(d)            # offered again as soon as the recorder is idle
            self._note(f"Saving failed, the episode is kept: {e}")
            return
        try:                                       # saved: cleaning up can no longer duplicate it
            (d / "done").write_text(str(idx))
            shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass
        with self._lock:
            self.saving -= 1
            self.saved_total += 1
        self._note(f"Episode {idx} saved ({ep.task}, {len(ep.state) / self.fps:.0f} s)")

    def _load(self, d: Path) -> EpisodeData:
        meta = json.loads((d / "meta.json").read_text())
        with np.load(d / "rows.npz") as z:
            return EpisodeData(task=meta["task"], state=z["state"], action=z["action"], ee_pose=z["ee_pose"],
                               frame_repeat=z["frame_repeat"],
                               frames={c: [d / str(p) for p in z[f"frames_{c}"]] for c in meta["cameras"]})
