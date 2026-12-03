"""A small LeRobot dataset v3.0 writer (pyarrow + pandas + the ffmpeg CLI), for the Jetson where lerobot itself
(Python >= 3.12, torch) does not run. Layout and rules: docs/superpowers/specs/2026-12-03-lerobot-v3-format-notes.md.

One data file and one video file per episode (file index = episode index within its chunk of 1000), so videos start
at timestamp 0. A save writes media first (to temp names), then the metadata, info.json last, each with os.replace:
a failure before that leaves the dataset as it was.
"""
from __future__ import annotations

import dataclasses
import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np

FPS = 30
CHUNK = 1000
STATE_NAMES = ([f"L_j{k}" for k in range(1, 8)] + ["L_grip"] + [f"R_j{k}" for k in range(1, 8)] + ["R_grip"]
               + ["neck_pan", "neck_tilt", "base_v", "base_w"])
EE_NAMES = [f"{s}_{c}" for s in ("L", "R") for c in ("x", "y", "z", "qx", "qy", "qz", "qw")]
CAMERAS = ["head", "left_wrist", "right_wrist"]
CAMERA_KEYS = {c: f"observation.images.{c}" for c in CAMERAS}
DEFAULT_FEATURES = {k: {"dtype": d, "shape": [1], "names": None} for k, d in (
    ("timestamp", "float32"), ("frame_index", "int64"), ("episode_index", "int64"), ("index", "int64"),
    ("task_index", "int64"))}
QUANTILES = (0.01, 0.10, 0.50, 0.90, 0.99)
STAT_KEYS = ("min", "max", "mean", "std", "count", "q01", "q10", "q50", "q90", "q99")
DATA_PATH = "data/chunk-{chunk_index:03d}/file-{file_index:03d}.parquet"
VIDEO_PATH = "videos/{video_key}/chunk-{chunk_index:03d}/file-{file_index:03d}.mp4"
X264 = ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-g", "2", "-bf", "0", "-crf", "23", "-preset", "veryfast"]


class FrameCountError(RuntimeError):
    """ffmpeg made fewer frames than rows: a frame it could not decode."""


class DatasetMismatch(Exception):
    """The dataset on disk was made with other features (another camera set): record into another dataset."""


@dataclass
class EpisodeData:
    task: str
    state: np.ndarray          # (T, 20) float32
    action: np.ndarray         # (T, 20)
    ee_pose: np.ndarray        # (T, 14)
    frame_repeat: np.ndarray   # (T, 3)
    frames: dict               # camera -> list of T JPEG paths (a repeat lists the previous file again)


def episode_paths(ep: int):
    """(data path, video path for a key) of episode ep."""
    c, f = ep // CHUNK, ep % CHUNK
    return DATA_PATH.format(chunk_index=c, file_index=f), \
        lambda key: VIDEO_PATH.format(video_key=key, chunk_index=c, file_index=f)


def make_features(cameras: dict) -> dict:
    """cameras: name -> (width, height), both even."""
    f = {"observation.state": {"dtype": "float32", "shape": [20], "names": STATE_NAMES},
         "action": {"dtype": "float32", "shape": [20], "names": STATE_NAMES},
         "ee_pose": {"dtype": "float32", "shape": [14], "names": EE_NAMES},
         "frame_repeat": {"dtype": "float32", "shape": [3], "names": CAMERAS}}
    for cam in CAMERAS:
        if cam not in cameras:
            continue
        w, h = cameras[cam]
        if w % 2 or h % 2:
            raise ValueError(f"{cam}: video width and height must be even, got {w}x{h}")
        f[CAMERA_KEYS[cam]] = {
            "dtype": "video", "shape": [h, w, 3], "names": ["height", "width", "channels"],
            "info": {"video.height": h, "video.width": w, "video.codec": "h264", "video.pix_fmt": "yuv420p",
                     "video.fps": FPS, "video.channels": 3, "has_audio": False, "video.g": 2, "video.crf": 23,
                     "video.preset": "veryfast", "video.fast_decode": 0, "video.video_backend": "pyav",
                     "video.extra_options": {}, "is_depth_map": False}}
    return {**f, **DEFAULT_FEATURES}


def _comparable(features: dict) -> dict:
    return {k: {kk: vv for kk, vv in v.items() if kk != "info"} for k, v in features.items()}


def _vector_stats(x: np.ndarray) -> dict:
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 1:
        x = x[:, None]
    q = np.quantile(x, QUANTILES, axis=0)
    return {"min": x.min(0), "max": x.max(0), "mean": x.mean(0), "std": x.std(0), "count": np.array([len(x)]),
            **{k: q[i] for i, k in enumerate(("q01", "q10", "q50", "q90", "q99"))}}


def _jpeg_ok(path) -> bool:
    """Cheap check of a camera JPEG: present, starts with SOI, ends (allowing padding) with EOI."""
    try:
        with open(path, "rb") as f:
            head = f.read(2)
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 64))
            tail = f.read()
    except OSError:
        return False
    return size > 4 and head == b"\xff\xd8" and b"\xff\xd9" in tail


def _jpeg_decodes(path) -> bool:
    from PIL import Image
    try:
        with Image.open(path) as im:
            im.load()
        return True
    except Exception:  # noqa: BLE001
        return False


def _clean_frames(paths: list, repeat_col: np.ndarray, check=_jpeg_ok) -> list:
    """Each bad frame (missing, truncated, undecodable) becomes the previous good one and is marked a repeat."""
    ok = {p: check(p) for p in dict.fromkeys(paths)}
    good = [p for p in paths if ok[p]]
    if not good:
        raise ValueError("no readable frame")
    out, last = [], good[0]
    for i, p in enumerate(paths):
        if ok[p]:
            last = p
        else:
            repeat_col[i] = 1.0
        out.append(last)
    return out


def _image_stats(paths: list) -> dict:
    """Per channel, 0..1, shape (3,1,1), from at most 100 frames shrunk to about 150 px."""
    from PIL import Image
    unique = list(dict.fromkeys(paths))
    pick = [unique[i] for i in np.linspace(0, len(unique) - 1, min(100, len(unique))).round().astype(int)]
    px = []
    for p in pick:
        try:
            im = Image.open(p).convert("RGB")
        except Exception:  # noqa: BLE001  (frames were checked; a late surprise only drops it from the sample)
            continue
        im.thumbnail((150, 150))
        px.append(np.asarray(im, dtype=np.float64).reshape(-1, 3) / 255.0)
    s = _vector_stats(np.concatenate(px))
    out = {k: v.reshape(3, 1, 1) for k, v in s.items() if k != "count"}
    out["count"] = np.array([len(paths)])
    return out


def _aggregate(per_episode: list[dict]) -> dict:
    """lerobot's aggregation: count-weighted mean and pooled std, min/max, quantiles as an envelope."""
    counts = np.array([float(s["count"][0]) for s in per_episode])
    n = counts.sum()
    w = (counts / n).reshape((-1,) + (1,) * np.asarray(per_episode[0]["mean"]).ndim)
    means = np.stack([np.asarray(s["mean"]) for s in per_episode])
    stds = np.stack([np.asarray(s["std"]) for s in per_episode])
    mean = (w * means).sum(0)
    var = (w * (stds ** 2 + (means - mean) ** 2)).sum(0)
    out = {"min": np.min([s["min"] for s in per_episode], axis=0), "max": np.max([s["max"] for s in per_episode], axis=0),
           "mean": mean, "std": np.sqrt(var), "count": np.array([int(n)])}
    for k in ("q01", "q10", "q50"):
        out[k] = np.min([s[k] for s in per_episode], axis=0)
    for k in ("q90", "q99"):
        out[k] = np.max([s[k] for s in per_episode], axis=0)
    return out


def _tolist(d: dict) -> dict:
    return {k: (v.tolist() if isinstance(v, np.ndarray) else v) for k, v in d.items()}


def _replace(tmp: Path, final: Path) -> None:
    final.parent.mkdir(parents=True, exist_ok=True)
    os.replace(tmp, final)


class DatasetWriter:
    def __init__(self, root: Path, cameras: dict, fps: int = FPS, robot_type: str = "gerdoo", ffmpeg: str = "ffmpeg"):
        import pyarrow  # noqa: F401  (fail early: pip install pyarrow pandas)
        self.root, self.fps, self.robot_type, self.ffmpeg = Path(root), fps, robot_type, ffmpeg
        self.cameras = {c: tuple(cameras[c]) for c in CAMERAS if c in cameras}
        self.features = make_features(self.cameras)
        self.info_path = self.root / "meta/info.json"
        self.episodes: list[dict] = []
        self.tasks: list[str] = []
        if self.info_path.exists():
            info = json.loads(self.info_path.read_text())
            if _comparable(info["features"]) != _comparable(self.features) or info["fps"] != fps:
                raise DatasetMismatch(f"{self.root} was recorded with other features (cameras); use another dataset")
            self._load(info)

    @staticmethod
    def cameras_of(root: Path) -> dict | None:
        """The camera sizes an existing dataset was made with (None when there is no dataset yet)."""
        info = Path(root) / "meta/info.json"
        if not info.exists():
            return None
        feats = json.loads(info.read_text())["features"]
        return {c: (feats[k]["shape"][1], feats[k]["shape"][0]) for c, k in CAMERA_KEYS.items() if k in feats}

    @property
    def total_episodes(self) -> int:
        return len(self.episodes)

    @property
    def total_frames(self) -> int:
        return sum(e["length"] for e in self.episodes)

    def _load(self, info: dict) -> None:
        import pandas as pd
        import pyarrow.parquet as pq
        n = info["total_episodes"]
        rows = pq.read_table(self.root / "meta/episodes/chunk-000/file-000.parquet").to_pylist()
        self.episodes = rows[:n]   # rows past info's total come from a save that did not finish
        self.tasks = pd.read_parquet(self.root / "meta/tasks.parquet").index.tolist()[:info["total_tasks"]]

    # ---- one episode ----
    def save_episode(self, ep: EpisodeData) -> int:
        T = len(ep.state)
        if not (len(ep.action) == len(ep.ee_pose) == len(ep.frame_repeat) == T) or T == 0:
            raise ValueError("an episode needs T > 0 rows in every array")
        for cam in self.cameras:
            if len(ep.frames.get(cam, [])) != T:
                raise ValueError(f"{cam}: {len(ep.frames.get(cam, []))} frames for {T} rows")
        idx, start = self.total_episodes, self.total_frames
        data_rel, video_rel = episode_paths(idx)
        task_index = self.tasks.index(ep.task) if ep.task in self.tasks else len(self.tasks)
        repeat = np.array(ep.frame_repeat, dtype=np.float32, copy=True)
        frames = {}
        for cam in self.cameras:
            try:
                frames[cam] = _clean_frames(ep.frames[cam], repeat[:, CAMERAS.index(cam)])
            except ValueError as e:
                raise ValueError(f"{cam}: {e}") from None
        ep = dataclasses.replace(ep, frames=frames, frame_repeat=repeat)
        tmp: list[tuple[Path, Path]] = []
        try:
            for cam in self.cameras:
                final = self.root / video_rel(CAMERA_KEYS[cam])
                t = final.with_name(final.stem + ".tmp.mp4")
                t.parent.mkdir(parents=True, exist_ok=True)
                tmp.append((t, final))
                try:
                    self._encode(ep.frames[cam], self.cameras[cam], t, T)
                except FrameCountError:   # a frame ffmpeg could not decode: check each one properly, once
                    ep.frames[cam] = _clean_frames(ep.frames[cam], repeat[:, CAMERAS.index(cam)], _jpeg_decodes)
                    self._encode(ep.frames[cam], self.cameras[cam], t, T)
            final = self.root / data_rel
            t = final.with_name(final.stem + ".tmp.parquet")
            t.parent.mkdir(parents=True, exist_ok=True)
            tmp.append((t, final))
            self._write_data(ep, idx, start, task_index, t)
            stats = self._episode_stats(ep, idx, start, task_index)
        except BaseException:
            for t, _ in tmp:
                t.unlink(missing_ok=True)
            raise
        for t, final in tmp:
            _replace(t, final)
        tasks = self.tasks + ([ep.task] if task_index == len(self.tasks) else [])
        episodes = self.episodes + [self._episode_row(idx, ep.task, T, start, stats)]
        self._write_meta(episodes, tasks)     # info.json last; memory follows only once it is on disk
        self.tasks, self.episodes = tasks, episodes
        return idx

    def _encode(self, paths: list, size: tuple, out: Path, T: int) -> None:
        w, h = size
        cmd = [self.ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "image2pipe", "-c:v", "mjpeg",
               "-framerate", str(self.fps), "-i", "-", "-vf", f"scale={w}:{h}", *X264, "-r", str(self.fps),
               "-movflags", "+faststart", str(out)]
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            for path in paths:
                p.stdin.write(Path(path).read_bytes())
            p.stdin.close()
        except BrokenPipeError:
            pass
        except BaseException:
            p.kill()
            p.wait()
            raise
        err = p.stderr.read().decode(errors="replace")
        if p.wait() != 0:
            raise RuntimeError(f"ffmpeg failed for {out.name}: {err.strip()[-300:]}")
        n = self._count_frames(out)
        if n is not None and n != T:
            raise FrameCountError(f"{out.name}: {n} video frames for {T} rows")

    def _count_frames(self, path: Path) -> int | None:
        probe = shutil.which("ffprobe") or (str(Path(self.ffmpeg).with_name("ffprobe"))
                                            if Path(self.ffmpeg).with_name("ffprobe").exists() else None)
        if probe is None:
            return None
        r = subprocess.run([probe, "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                            "stream=nb_read_packets", "-of", "csv=p=0", str(path)], capture_output=True, text=True)
        return int(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip().isdigit() else None

    def _columns(self, ep: EpisodeData, idx: int, start: int, task_index: int) -> dict:
        T = len(ep.state)
        return {"observation.state": np.asarray(ep.state, np.float32), "action": np.asarray(ep.action, np.float32),
                "ee_pose": np.asarray(ep.ee_pose, np.float32), "frame_repeat": np.asarray(ep.frame_repeat, np.float32),
                "timestamp": (np.arange(T) / self.fps).astype(np.float32), "frame_index": np.arange(T, dtype=np.int64),
                "episode_index": np.full(T, idx, np.int64), "index": np.arange(start, start + T, dtype=np.int64),
                "task_index": np.full(T, task_index, np.int64)}

    def _write_data(self, ep: EpisodeData, idx: int, start: int, task_index: int, out: Path) -> None:
        import pyarrow as pa
        import pyarrow.parquet as pq
        arrays, fields = [], []
        for k, v in self._columns(ep, idx, start, task_index).items():
            if v.ndim == 2:
                typ = pa.list_(pa.float32(), v.shape[1])
                arrays.append(pa.FixedSizeListArray.from_arrays(pa.array(v.reshape(-1), pa.float32()), v.shape[1]))
            else:
                typ = pa.float32() if v.dtype == np.float32 else pa.int64()
                arrays.append(pa.array(v, typ))
            fields.append(pa.field(k, typ))
        table = pa.Table.from_arrays(arrays, schema=pa.schema(fields))
        pq.write_table(table, out, compression="snappy", row_group_size=len(table))

    def _episode_stats(self, ep: EpisodeData, idx: int, start: int, task_index: int) -> dict:
        st = {k: _vector_stats(v) for k, v in self._columns(ep, idx, start, task_index).items()}
        for cam in self.cameras:
            st[CAMERA_KEYS[cam]] = _image_stats(ep.frames[cam])
        return st

    def _episode_row(self, idx: int, task: str, T: int, start: int, stats: dict) -> dict:
        c, f = idx // CHUNK, idx % CHUNK
        row = {"episode_index": idx, "tasks": [task], "length": T, "data/chunk_index": c, "data/file_index": f,
               "dataset_from_index": start, "dataset_to_index": start + T}
        for cam in self.cameras:
            k = CAMERA_KEYS[cam]
            row.update({f"videos/{k}/chunk_index": c, f"videos/{k}/file_index": f,
                        f"videos/{k}/from_timestamp": 0.0, f"videos/{k}/to_timestamp": T / self.fps})
        for feat, s in stats.items():
            for k in STAT_KEYS:
                row[f"stats/{feat}/{k}"] = np.asarray(s[k]).tolist()
        row["meta/episodes/chunk_index"] = 0
        row["meta/episodes/file_index"] = 0
        return row

    def _stats_of(self, row: dict, feat: str) -> dict:
        return {k: np.asarray(row[f"stats/{feat}/{k}"], dtype=np.float64) for k in STAT_KEYS}

    def _write_meta(self, episodes: list, tasks: list) -> None:
        import pandas as pd
        import pyarrow as pa
        import pyarrow.parquet as pq
        meta = self.root / "meta"
        ep_final = meta / "episodes/chunk-000/file-000.parquet"
        ep_final.parent.mkdir(parents=True, exist_ok=True)
        t = ep_final.with_name("file-000.tmp.parquet")
        pq.write_table(pa.Table.from_pylist(episodes), t, compression="snappy")
        _replace(t, ep_final)
        t = meta / "tasks.tmp.parquet"
        pd.DataFrame({"task_index": range(len(tasks))},
                     index=pd.Index(tasks, name="task")).to_parquet(t)
        _replace(t, meta / "tasks.parquet")
        feats = [k for k, v in self.features.items()]
        stats = {f: _tolist(_aggregate([self._stats_of(r, f) for r in episodes])) for f in feats}
        t = meta / "stats.tmp.json"
        t.write_text(json.dumps(stats, indent=4))
        _replace(t, meta / "stats.json")
        info = {"codebase_version": "v3.0", "fps": self.fps, "features": self.features,
                "total_episodes": len(episodes), "total_frames": sum(e["length"] for e in episodes),
                "total_tasks": len(tasks), "chunks_size": CHUNK, "data_files_size_in_mb": 100,
                "video_files_size_in_mb": 200, "data_path": DATA_PATH, "video_path": VIDEO_PATH,
                "robot_type": self.robot_type, "splits": {"train": f"0:{len(episodes)}"}}
        t = meta / "info.tmp.json"
        t.write_text(json.dumps(info, indent=4, ensure_ascii=False))
        _replace(t, self.info_path)
