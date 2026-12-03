"""Episodes on the 100 Hz loop (phase 5): B starts and stops, then Save or Discard.

The loop calls offer_frame() with each camera's newest JPEG and tick() with the row values; tick() emits a row on
every 1/30 s boundary (exact timestamps; a late tick fills the rows it missed, marked as repeats) and queues the
JPEGs to one writer thread (never blocking: a full queue turns the frame into a repeat). A stopped episode waits on
disk (`<dataset>/.raw/<id>/`) for Save, which runs DatasetWriter on a background thread, or Discard. A pending
episode left by a restart is offered again (restore_pending).
"""
from __future__ import annotations

import io
import json
import queue
import shutil
import threading
import time
import uuid
from enum import IntEnum
from pathlib import Path

import numpy as np

from .lerobot_writer import CAMERAS, DatasetMismatch, EpisodeData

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


class Recorder:
    def __init__(self, dataset_dir: Path, cameras: list[str], fps: int = 30, max_s: float = 300.0,
                 writer_factory=None, file_queue: int = 300, write_file=_write_file,
                 free_bytes=lambda p: shutil.disk_usage(p).free):
        self.dir = Path(dataset_dir)
        self.raw_root = self.dir / ".raw"
        self.cameras = [c for c in CAMERAS if c in cameras]
        self.fps, self.max_s = fps, max_s
        self.writer_factory = writer_factory or self._default_writer
        self.writer = None
        self.free_bytes = free_bytes
        self.state = RecState.IDLE
        self.task = ""
        self.saving = 0
        self.repeats = 0                       # frames dropped because the file writer was behind
        self.saved_total = 0
        self._info_episodes: int | None = None
        self._lock = threading.Lock()
        self._notes: list[str] = []
        self._latest: dict[str, tuple[float, bytes]] = {}
        self._fresh: dict[str, bool] = {}
        self._reset_episode()
        self._write = write_file
        self._files: queue.Queue = queue.Queue(maxsize=file_queue)
        self._saves: queue.Queue = queue.Queue()
        threading.Thread(target=self._file_loop, daemon=True).start()
        threading.Thread(target=self._save_loop, daemon=True).start()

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
        self.dir.mkdir(parents=True, exist_ok=True)
        if self.free_bytes(self.dir) < MIN_FREE_BYTES:
            return "Not recording: under 2 GB free on the robot's disk"
        if self._files.qsize() > self._files.maxsize // 2:
            return "Not recording yet: still writing the last episode's frames"
        sizes = {c: _even_size(self._latest[c][1]) for c in self.cameras}
        if self.writer is None:
            try:
                self.writer = self.writer_factory(sizes)
            except DatasetMismatch as e:
                return f"Not recording: {e}"
        self._reset_episode()
        self.ep_dir = self.raw_root / uuid.uuid4().hex[:12]
        for c in self.cameras:
            (self.ep_dir / c).mkdir(parents=True, exist_ok=True)
        (self.ep_dir / "meta.json").write_text(json.dumps({"task": task, "cameras": sizes, "fps": self.fps,
                                                           "started": time.time()}))
        self.task, self.t0, self.state = task, now, RecState.RECORDING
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
            path = self._last_path.get(c)
            if not catch_up and self._fresh.get(c):
                new = self.ep_dir / c / f"{n:06d}.jpg"
                try:
                    self._files.put_nowait((new, self._latest[c][1]))
                    path = new
                    self._fresh[c] = False
                except queue.Full:
                    self.repeats += 1
            if path is None:                   # the first row could not be queued (start() keeps the queue short)
                path = self.ep_dir / c / f"{n:06d}.jpg"
                self._files.put((path, self._latest[c][1]))
            if path == self._last_path.get(c):
                rep[CAMERAS.index(c)] = 1.0
            self._last_path[c] = path
            self._frames[c].append(path)
        self._state.append(np.asarray(state, np.float32))
        self._action.append(np.asarray(action, np.float32))
        self._ee.append(np.asarray(ee_pose, np.float32))
        self._rep.append(rep)
        self.rows += 1

    def stop(self, now: float, reason: str = "") -> None:
        if self.state != RecState.RECORDING:
            return
        self.elapsed_s = now - self.t0
        np.savez(self.ep_dir / "rows.npz", state=np.array(self._state).reshape(-1, 20),
                 action=np.array(self._action).reshape(-1, 20), ee_pose=np.array(self._ee).reshape(-1, 14),
                 frame_repeat=np.array(self._rep).reshape(-1, 3),
                 **{f"frames_{c}": np.array([str(p.relative_to(self.ep_dir)) for p in self._frames[c]])
                    for c in self.cameras})
        self.state = RecState.PENDING
        if reason and "limit" in reason:
            self._note(reason)

    def elapsed(self, now: float) -> float:
        if self.state == RecState.RECORDING:
            return now - self.t0
        return self.elapsed_s if self.state == RecState.PENDING else 0.0

    # ---- the operator's decision ----
    def save(self) -> None:
        with self._lock:
            if self.state != RecState.PENDING:
                return
            self.state = RecState.IDLE
            self.saving += 1
        self._saves.put(self.ep_dir)

    def discard(self) -> None:
        if self.state != RecState.PENDING:
            return
        self._files.join()
        shutil.rmtree(self.ep_dir, ignore_errors=True)
        self.state = RecState.IDLE
        self._note("Episode discarded")

    def restore_pending(self) -> bool:
        """An episode stopped but not decided before a restart waits for Save or Discard again."""
        if not self.raw_root.is_dir() or self.state != RecState.IDLE:
            return False
        for d in sorted(self.raw_root.iterdir()):
            if (d / "rows.npz").exists() and (d / "meta.json").exists() and not (d / "done").exists():
                meta = json.loads((d / "meta.json").read_text())
                self.ep_dir, self.task = d, meta["task"]
                self.rows = len(np.load(d / "rows.npz")["state"])
                self.elapsed_s = self.rows / self.fps
                if self.writer is None:
                    try:
                        self.writer = self.writer_factory({c: tuple(s) for c, s in meta["cameras"].items()})
                    except DatasetMismatch as e:
                        self._note(f"Pending episode cannot be saved here: {e}")
                        return False
                self.state = RecState.PENDING
                self._note(f"An unsaved episode ({self.task}, {self.elapsed_s:.0f} s) is waiting: save or discard")
                return True
        return False

    def dataset_episodes(self) -> int:
        """Episodes already in the dataset (for the headset's Recording page)."""
        if self.writer is not None:
            return self.writer.total_episodes
        if self._info_episodes is None:
            info = self.dir / "meta/info.json"
            self._info_episodes = json.loads(info.read_text())["total_episodes"] if info.exists() else 0
        return self._info_episodes

    def take_notes(self) -> list[str]:
        with self._lock:
            out, self._notes = self._notes, []
        return out

    # ---- background ----
    def _note(self, text: str) -> None:
        with self._lock:
            self._notes.append(text)

    def _reset_episode(self) -> None:
        self.rows = 0
        self.elapsed_s = 0.0
        self._state, self._action, self._ee, self._rep = [], [], [], []
        self._frames: dict[str, list[Path]] = {c: [] for c in self.cameras}
        self._last_path: dict[str, Path] = {}

    def _file_loop(self) -> None:
        while True:
            path, data = self._files.get()
            try:
                self._write(path, data)
            except Exception as e:  # noqa: BLE001  (a full disk: the save will report it)
                self._note(f"Recording: could not write a frame ({e})")
            finally:
                self._files.task_done()

    def _save_loop(self) -> None:
        while True:
            d = self._saves.get()
            self._files.join()
            try:
                ep = self._load(d)
                idx = self.writer.save_episode(ep)
                (d / "done").write_text(str(idx))
                shutil.rmtree(d, ignore_errors=True)
                with self._lock:
                    self.saved_total += 1
                self._note(f"Episode {idx} saved ({ep.task}, {len(ep.state) / self.fps:.0f} s)")
            except Exception as e:  # noqa: BLE001
                with self._lock:
                    if self.state == RecState.IDLE:
                        self.state, self.ep_dir = RecState.PENDING, d
                        self.task = json.loads((d / "meta.json").read_text())["task"]
                self._note(f"Saving failed, the episode is kept: {e}")
            finally:
                with self._lock:
                    self.saving -= 1

    def _load(self, d: Path) -> EpisodeData:
        meta = json.loads((d / "meta.json").read_text())
        z = np.load(d / "rows.npz")
        return EpisodeData(task=meta["task"], state=z["state"], action=z["action"], ee_pose=z["ee_pose"],
                           frame_repeat=z["frame_repeat"],
                           frames={c: [d / p for p in z[f"frames_{c}"]] for c in meta["cameras"]})

    def _default_writer(self, sizes: dict):
        from .lerobot_writer import DatasetWriter
        return DatasetWriter(self.dir, sizes)
