"""Phase 5 Task 1: our LeRobot v3.0 writer (format: docs/superpowers/specs/2026-12-03-lerobot-v3-format-notes.md)."""
import json
import os
import shutil
import subprocess

import numpy as np
import pytest

pa = pytest.importorskip("pyarrow")
pq = pytest.importorskip("pyarrow.parquet")
pd = pytest.importorskip("pandas")
from PIL import Image  # noqa: E402

from teleopd.lerobot_writer import (  # noqa: E402
    CAMERA_KEYS, STATE_NAMES, DatasetMismatch, DatasetWriter, EpisodeData, episode_paths)

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
CAMS = {"head": (64, 48), "right_wrist": (32, 20)}


def jpegs(tmp_path, cam, n, size, repeat_every=0):
    """n JPEG paths for one camera; with repeat_every k, every k-th row repeats the previous file."""
    out, d = [], tmp_path / "raw" / cam
    d.mkdir(parents=True, exist_ok=True)
    for i in range(n):
        if repeat_every and i % repeat_every == repeat_every - 1 and out:
            out.append(out[-1])
            continue
        p = d / f"{i:06d}.jpg"
        Image.new("RGB", size, (i * 9 % 256, 120, 200 - i * 5 % 200)).save(p, quality=80)
        out.append(p)
    return out


def episode(tmp_path, n=20, task="pick up the cube", repeat_every=0):
    rng = np.random.default_rng(n)
    return EpisodeData(task=task, state=rng.normal(size=(n, 20)).astype(np.float32),
                       action=rng.normal(size=(n, 20)).astype(np.float32),
                       ee_pose=rng.normal(size=(n, 14)).astype(np.float32),
                       frame_repeat=np.zeros((n, 3), np.float32),
                       frames={c: jpegs(tmp_path / task.replace(" ", "_") / str(n), c, n, s, repeat_every)
                               for c, s in CAMS.items()})


def test_new_dataset_layout_and_info(tmp_path):
    w = DatasetWriter(tmp_path / "ds", CAMS)
    assert w.save_episode(episode(tmp_path)) == 0
    root = tmp_path / "ds"
    info = json.loads((root / "meta/info.json").read_text())
    assert info["codebase_version"] == "v3.0" and info["fps"] == 30
    assert info["total_episodes"] == 1 and info["total_frames"] == 20 and info["total_tasks"] == 1
    f = info["features"]
    assert f["observation.state"] == {"dtype": "float32", "shape": [20], "names": STATE_NAMES}
    assert f["ee_pose"]["shape"] == [14] and f["frame_repeat"]["shape"] == [3]
    for k in ("timestamp", "frame_index", "episode_index", "index", "task_index"):
        assert f[k]["shape"] == [1]
    head = f[CAMERA_KEYS["head"]]
    assert head["dtype"] == "video" and head["shape"] == [48, 64, 3]
    assert head["names"] == ["height", "width", "channels"] and head["info"]["is_depth_map"] is False
    assert CAMERA_KEYS["left_wrist"] not in f
    assert (root / "data/chunk-000/file-000.parquet").exists()
    assert (root / "videos/observation.images.head/chunk-000/file-000.mp4").exists()
    assert (root / "meta/episodes/chunk-000/file-000.parquet").exists() and (root / "meta/stats.json").exists()


def test_data_parquet_schema_and_rows(tmp_path):
    w = DatasetWriter(tmp_path / "ds", CAMS)
    w.save_episode(episode(tmp_path, 20))
    w.save_episode(episode(tmp_path, 15))
    t1 = pq.read_table(tmp_path / "ds/data/chunk-000/file-001.parquet")
    assert t1.schema.field("observation.state").type == pa.list_(pa.float32(), 20)
    assert t1.schema.field("timestamp").type == pa.float32()
    assert t1.schema.field("index").type == pa.int64()
    assert "observation.images.head" not in t1.schema.names
    d = t1.to_pydict()
    assert d["index"] == list(range(20, 35)) and d["episode_index"] == [1] * 15
    assert d["frame_index"] == list(range(15))
    assert np.allclose(d["timestamp"], np.arange(15, dtype=np.float32) / 30, atol=0)


def test_tasks_parquet_index_is_the_task_string(tmp_path):
    w = DatasetWriter(tmp_path / "ds", CAMS)
    w.save_episode(episode(tmp_path, 10, "pick up the cube"))
    w.save_episode(episode(tmp_path, 10, "open the drawer"))
    w.save_episode(episode(tmp_path, 12, "pick up the cube"))
    t = pd.read_parquet(tmp_path / "ds/meta/tasks.parquet")
    assert t.index.tolist() == ["pick up the cube", "open the drawer"]
    assert t["task_index"].tolist() == [0, 1]
    d = pq.read_table(tmp_path / "ds/data/chunk-000/file-002.parquet").to_pydict()
    assert set(d["task_index"]) == {0}


def test_episodes_rows(tmp_path):
    w = DatasetWriter(tmp_path / "ds", CAMS)
    w.save_episode(episode(tmp_path, 20))
    w.save_episode(episode(tmp_path, 15, "open the drawer"))
    e = pq.read_table(tmp_path / "ds/meta/episodes/chunk-000/file-000.parquet").to_pydict()
    assert e["episode_index"] == [0, 1] and e["length"] == [20, 15]
    assert e["dataset_from_index"] == [0, 20] and e["dataset_to_index"] == [20, 35]
    assert e["tasks"] == [["pick up the cube"], ["open the drawer"]]
    assert e["videos/observation.images.head/file_index"] == [0, 1]
    assert e["videos/observation.images.head/from_timestamp"] == [0.0, 0.0]
    assert e["videos/observation.images.head/to_timestamp"] == pytest.approx([20 / 30, 15 / 30])
    assert e["data/file_index"] == [0, 1] and e["meta/episodes/file_index"] == [0, 0]


def ffprobe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames", "-show_entries",
                          "stream=nb_read_frames,avg_frame_rate,width,height,codec_name:frame=pts_time",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_video_is_cfr_and_has_one_frame_per_row(tmp_path):
    w = DatasetWriter(tmp_path / "ds", CAMS)
    w.save_episode(episode(tmp_path, 25, repeat_every=4))   # the Brio's repeats
    p = ffprobe(tmp_path / "ds/videos/observation.images.right_wrist/chunk-000/file-000.mp4")
    s = p["streams"][0]
    assert s["codec_name"] == "h264" and s["avg_frame_rate"] == "30/1" and int(s["nb_read_frames"]) == 25
    assert (s["width"], s["height"]) == (32, 20)
    pts = [float(f["pts_time"]) for f in p["frames"]]
    assert pts[0] == 0.0 and np.allclose(np.diff(pts), 1 / 30, atol=1e-4)


def test_stats_shapes(tmp_path):
    w = DatasetWriter(tmp_path / "ds", CAMS)
    w.save_episode(episode(tmp_path, 20))
    w.save_episode(episode(tmp_path, 15))
    st = json.loads((tmp_path / "ds/meta/stats.json").read_text())
    keys = {"min", "max", "mean", "std", "count", "q01", "q10", "q50", "q90", "q99"}
    assert set(st["observation.state"]) == keys and len(st["observation.state"]["mean"]) == 20
    assert st["observation.state"]["count"] == [35] and st["timestamp"]["count"] == [35]
    img = np.array(st[CAMERA_KEYS["head"]]["mean"])
    assert img.shape == (3, 1, 1) and 0.0 <= img.min() <= img.max() <= 1.0
    both = np.concatenate([pq.read_table(tmp_path / f"ds/data/chunk-000/file-00{k}.parquet")
                           .column("observation.state").to_numpy(zero_copy_only=False).tolist() for k in (0, 1)])
    both = np.array(both.tolist())
    assert np.allclose(st["observation.state"]["mean"], both.mean(0), atol=1e-5)
    assert np.allclose(st["observation.state"]["std"], both.std(0), atol=1e-5)


def test_failed_encode_leaves_metadata_untouched(tmp_path):
    w = DatasetWriter(tmp_path / "ds", CAMS)
    w.save_episode(episode(tmp_path, 10))
    before = {p: p.read_bytes() for p in (tmp_path / "ds/meta").rglob("*") if p.is_file()}
    bad = tmp_path / "bad-ffmpeg"
    bad.write_text("#!/bin/sh\necho 'No space left on device' >&2\nexit 1\n")
    bad.chmod(0o755)
    w2 = DatasetWriter(tmp_path / "ds", CAMS, ffmpeg=str(bad))
    with pytest.raises(RuntimeError, match="No space left"):
        w2.save_episode(episode(tmp_path, 12))
    after = {p: p.read_bytes() for p in (tmp_path / "ds/meta").rglob("*") if p.is_file()}
    assert after == before
    assert not (tmp_path / "ds/data/chunk-000/file-001.parquet").exists()
    assert not list((tmp_path / "ds/videos").rglob("file-001.mp4"))
    assert not [p for p in (tmp_path / "ds").rglob("*") if ".tmp" in p.name]


def test_reopen_continues_indices(tmp_path):
    DatasetWriter(tmp_path / "ds", CAMS).save_episode(episode(tmp_path, 10))
    w = DatasetWriter(tmp_path / "ds", CAMS)          # teleopd restarted
    assert w.total_episodes == 1 and w.total_frames == 10
    assert w.save_episode(episode(tmp_path, 7)) == 1
    d = pq.read_table(tmp_path / "ds/data/chunk-000/file-001.parquet").to_pydict()
    assert d["index"][0] == 10


def test_chunk_rolls_after_1000():
    assert episode_paths(999)[0] == "data/chunk-000/file-999.parquet"
    assert episode_paths(1000)[0] == "data/chunk-001/file-000.parquet"
    assert episode_paths(1000)[1]("observation.images.head") == \
        "videos/observation.images.head/chunk-001/file-000.mp4"


def test_mismatched_features_refused(tmp_path):
    DatasetWriter(tmp_path / "ds", CAMS).save_episode(episode(tmp_path, 10))
    with pytest.raises(DatasetMismatch):
        DatasetWriter(tmp_path / "ds", {"head": (64, 48)})


def test_loads_with_lerobot(tmp_path):
    """Run with an interpreter that has lerobot 0.7.0 (phase 5 Task 5); skipped otherwise."""
    lr = pytest.importorskip("lerobot.datasets.lerobot_dataset")
    os.environ["HF_HUB_OFFLINE"] = "1"
    w = DatasetWriter(tmp_path / "ds", CAMS)
    ep0, ep1 = episode(tmp_path, 20), episode(tmp_path, 15, "open the drawer")
    w.save_episode(ep0)
    w.save_episode(ep1)
    ds = lr.LeRobotDataset("local/gerdoo-test", root=tmp_path / "ds")
    assert len(ds) == 35 and ds.meta.total_episodes == 2
    item = ds[25]
    assert np.allclose(item["observation.state"].numpy(), ep1.state[5], atol=1e-6)
    assert tuple(item["observation.images.head"].shape) == (3, 48, 64)
    assert item["task"] == "open the drawer"


def test_failed_metadata_step_does_not_duplicate(tmp_path, monkeypatch):
    """Review I2: a failure while writing the metadata leaves memory and disk at the last committed episode."""
    w = DatasetWriter(tmp_path / "ds", CAMS)
    w.save_episode(episode(tmp_path, 10))
    real = DatasetWriter._write_meta
    calls = {"n": 0}

    def flaky(self, *a, **kw):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("No space left on device")
        return real(self, *a, **kw)

    monkeypatch.setattr(DatasetWriter, "_write_meta", flaky)
    ep = episode(tmp_path, 12)
    with pytest.raises(OSError):
        w.save_episode(ep)
    assert w.total_episodes == 1
    assert w.save_episode(ep) == 1
    info = json.loads((tmp_path / "ds/meta/info.json").read_text())
    assert info["total_episodes"] == 2 and info["total_frames"] == 22


def test_bad_frames_are_replaced_and_marked(tmp_path):
    """Review I3: a truncated or missing JPEG never makes an episode unsaveable."""
    ep = episode(tmp_path, 12)
    head = ep.frames["head"]
    head[4].write_bytes(head[4].read_bytes()[:40])          # truncated
    head[7] = head[7].with_name("missing.jpg")              # never written
    w = DatasetWriter(tmp_path / "ds", CAMS)
    assert w.save_episode(ep) == 0
    d = pq.read_table(tmp_path / "ds/data/chunk-000/file-000.parquet").to_pydict()
    rep = np.array(d["frame_repeat"])
    assert rep[4][0] == 1.0 and rep[7][0] == 1.0 and rep[5][0] == 0.0
    p = ffprobe(tmp_path / "ds/videos/observation.images.head/chunk-000/file-000.mp4")
    assert int(p["streams"][0]["nb_read_frames"]) == 12
