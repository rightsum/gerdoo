# VR Teleop Phase 5 (Recording, LeRobot v3.0) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every teleoperated session can become training data: B starts and stops an episode, Save or Discard in
the headset, and saved episodes land in a LeRobot v3.0 dataset on the Jetson that `LeRobotDataset` loads.

**Architecture:** teleopd samples a 30 fps row (measured state, commanded action, gripper poses) on its 100 Hz tick
and hands each camera's newest JPEG to a writer thread (no encoding in the loop). On Save, a background thread
encodes the episode's videos with ffmpeg and appends the episode to the dataset with our own small v3.0 writer
(pyarrow + pandas + ffmpeg; lerobot itself needs Python ≥ 3.12 and torch, the Jetson has 3.10). The app shows REC,
the Save/Discard choice and Menu › Recording.

**Tech Stack:** teleopd (Python 3.10+, numpy, pyarrow, pandas, Pillow, ffmpeg CLI), the Godot app.

**Spec:** `docs/superpowers/specs/2026-12-03-vr-teleop-quest-native-design.md` (2.6, 6.0, 6.7, 8). Format reference:
`docs/superpowers/specs/2026-12-03-lerobot-v3-format-notes.md` (read from the lerobot 0.7.0 source).

## Global Constraints

- Code and tests only: no deploys, no flashing; local commits on `feat/vr-teleop`, privacy scan first.
- LeRobot dataset **v3.0** as lerobot 0.7.0 reads it, **30 fps**, one data file and one video file per episode
  (`file_index` = episode index within its chunk, chunk = episode // 1000), `from_timestamp` 0.
- `observation.state` float32[20], `action` float32[20], names in this order: `L_j1..L_j7, L_grip, R_j1..R_j7,
  R_grip, neck_pan, neck_tilt, base_v, base_w` (radians, grippers 0–1 with 1 = closed, m/s, rad/s).
- Extras outside `observation.*` / `action*` (lerobot policies take every `observation.*` key as state):
  `ee_pose` float32[14] (`L_x, L_y, L_z, L_qx, L_qy, L_qz, L_qw`, the same for R; metres, robot base frame) and
  `frame_repeat` float32[3] (head, left_wrist, right_wrist: 1.0 when that camera had no new frame for this row).
- Cameras: `observation.images.head`, `observation.images.left_wrist`, `observation.images.right_wrist`, only those
  teleopd has; video `libx264 -pix_fmt yuv420p -g 2 -bf 0 -crf 23`, CFR 30, pts i/30, even width/height.
- Datasets live in `~/gerdoo-data/lerobot/<dataset>/` on the robot (`--record-root`, `--dataset`, default
  `gerdoo-robot` or `gerdoo-sim`); raw episodes in `<dataset>/.raw/`. The Mac gets them with rsync (README).
- Task text: one task per line in `~/.config/gerdoo/tasks.txt` (`--tasks-file`); Menu › Recording picks one
  (setting 7 = task index). Typing tasks in the headset is phase 6.
- Episode at most 300 s (then it stops and waits for Save/Discard). Recording never blocks the 100 Hz loop.

## Review Focus

1. **A camera goes quiet mid-episode** (unplugged, the Brio's 25 fps): rows keep exact 1/30 s timestamps, the frame
   repeats and is marked, every video has exactly as many frames as the data has rows. Tests in Tasks 1 and 2.
2. **Save fails half way** (ffmpeg error, disk full): the dataset's metadata is unchanged and still loads, the raw
   episode stays on disk and is offered again. Test in Task 1.
3. **The headset or the robot link drops mid-episode, or teleopd restarts with an episode pending:** the episode
   stops and waits for a decision; a pending episode on disk is offered at the next start. Tests in Tasks 2 and 3.
4. **Episode indices across restarts and many episodes:** `index`, `dataset_from/to_index`, totals and chunk paths
   stay contiguous (also past episode 1000). Test in Task 1.
5. **A slow disk:** the loop's per-tick recording work stays bounded; frames the writer cannot keep up with become
   repeats, never a stall. Test in Task 2.

---

### Task 1: LeRobot v3.0 writer

**Files:** Create `teleop/teleopd/teleopd/lerobot_writer.py`, `teleop/teleopd/tests/test_lerobot_writer.py`.

**Interfaces (produces):**
- `STATE_NAMES: list[str]` (20), `EE_NAMES` (14), `CAMERA_KEYS = {"head": "observation.images.head", ...}`.
- `@dataclass EpisodeData(task: str, state: np.ndarray (T,20), action: np.ndarray (T,20), ee_pose: (T,14),
  frame_repeat: (T,3), frames: dict[str, list[Path]])` — `frames[cam][i]` is the JPEG for row i (repeats allowed).
- `class DatasetWriter(root: Path, cameras: dict[str, tuple[int, int]], fps: int = 30, robot_type: str = "gerdoo")`
  creates the dataset or opens it (raises `DatasetMismatch` when the features differ);
  `save_episode(ep) -> int` (the new episode index); `total_episodes`, `total_frames`.
- Order inside `save_episode`: encode videos into temp files, check frame counts with ffprobe, write the data
  parquet to a temp file, then move media into place and rewrite `meta/episodes/chunk-000/file-000.parquet`,
  `meta/tasks.parquet` (pandas, task string as the index), `meta/stats.json`, `meta/info.json` last, each with
  `os.replace`. Any exception before the metadata step leaves no new files.
- Stats per feature incl. the five defaults: `min, max, mean, std (ddof 0), count, q01, q10, q50, q90, q99`
  over all frames; video stats (3,1,1) in 0..1 from ≤ 100 frames per episode downsampled to ~150 px.

- [ ] Write failing tests: `test_new_dataset_layout_and_info` (paths, `codebase_version` "v3.0", fps 30, totals,
  features incl. defaults and video `names` ["height","width","channels"]); `test_data_parquet_schema_and_rows`
  (`fixed_size_list<float>[20]`, int64 indices, `timestamp == frame_index/30` as float32, `index` contiguous across
  two episodes); `test_tasks_parquet_index_is_the_task_string` (`pd.read_parquet(...).index.tolist()`);
  `test_episodes_rows` (from/to index, video from/to timestamps, `tasks` list, row i = episode i);
  `test_video_is_cfr_and_has_one_frame_per_row` (ffprobe: avg_frame_rate 30/1, nb_frames == T, first pts 0,
  repeats included); `test_stats_shapes`; `test_failed_encode_leaves_metadata_untouched` (ffmpeg on PATH replaced by
  a failing script: `save_episode` raises, `info.json` and the episodes file unchanged, no stray media);
  `test_reopen_continues_indices` and `test_chunk_rolls_after_1000` (fake large `total_episodes` in info);
  `test_mismatched_features_refused`; `test_loads_with_lerobot` (skipped unless `lerobot` imports; run with
  `HF_HUB_OFFLINE=1`; checks `len`, `item["observation.state"]`, a decoded frame's shape and `item["task"]`).
- [ ] RED; implement; GREEN; add `pyarrow`, `pandas` to the venv instructions and `deploy/install_teleopd.sh`
  (plus `ffmpeg` in its apt list). Commit.

### Task 2: Recorder (episode state, 30 fps sampling, frame store)

**Files:** Create `teleop/teleopd/teleopd/recording.py`, `teleop/teleopd/tests/test_recording.py`.

**Interfaces (produces):**
- `class RecState(IntEnum): IDLE = 0, RECORDING = 1, PENDING = 2` and `saving: int` (episodes still encoding).
- `Recorder(dataset_dir: Path, cameras: list[str], fps=30, max_s=300.0, writer=None, file_queue=300)`:
  `start(now, task) -> str | None` (refusal text: a camera with no picture yet, a dataset with other cameras, under
  2 GB free); `offer_frame(cam, t, jpeg)`; `tick(now, state, action, ee_pose)` (emits every due 1/30 s row; a late
  tick fills the missed rows with the latest values, marked repeat); `stop(now, reason)`; `save()`; `discard()`;
  `elapsed(now)`; `restore_pending() -> bool` (a `.raw/<id>/` with `rows.npz` and no `done` marker = PENDING).
- Raw episode: `.raw/<id>/meta.json` (task, cameras, fps, started), `<cam>/<n:06d>.jpg` written by one daemon
  thread from a bounded queue (full: the row reuses that camera's previous file and is marked repeat), `rows.npz`
  at stop. `save()` runs `DatasetWriter.save_episode` on a background thread, then deletes the raw directory;
  on failure it keeps it and the episode returns to PENDING with the error as a note.
- [ ] Failing tests: `test_rows_at_30fps_with_exact_timestamps` (100 Hz ticks for 1 s → 30 rows);
  `test_quiet_camera_repeats_and_is_marked`; `test_late_tick_fills_missed_rows`; `test_full_queue_marks_repeat_not_stall`
  (a writer that blocks: `tick` stays under 2 ms); `test_max_length_stops_and_pends`; `test_discard_removes_raw`;
  `test_save_goes_to_the_dataset_in_background`; `test_failed_save_returns_to_pending`;
  `test_pending_episode_survives_a_restart`; `test_refuses_without_a_picture`. RED → GREEN; commit.

### Task 3: Core, protocol, CLI

**Files:** Modify `teleopd/protocol.py`, `teleopd/server.py`, `teleopd/__main__.py`, `teleopd/fixtures.py`,
`teleop/fixtures/*`; tests in `test_protocol.py`, `test_server.py`, `test_cli.py`.

**Interfaces:**
- Control buttons `B_SAVE = 512`, `B_DISCARD = 1024` (not physical, like `B_FOLD`).
- State packet gains, at the end: `rec_state` u8, `rec_task` u8, `rec_saved` u16 (episodes in the dataset),
  `rec_seconds` f32, `rec_saving` u8. New packet `GDT1` (HMAC like the others), sent once a second while a session
  is live: `seq`, the dataset name and the task list (UTF-8, length-prefixed, at most 32 tasks of 80 bytes).
- Setting 7 = task index (0..31), default 0.
- Core: reads every camera every tick into a newest-frame slot (the headset still gets head frames as now and
  wrist frames at ≤ 15 fps) and offers each new frame to the recorder; B (edge) starts or stops; B while PENDING
  only shows a note; `B_SAVE` / `B_DISCARD` while PENDING decide; the episode stops on headset session loss, robot
  link loss or the 300 s cap. Each row: state = measured (grippers 0–1, base v/w from `rs.drive`), action = the
  targets sent this tick (an arm with no target: its measured value), ee_pose = FK of the measured joints.
- CLI `serve`: `--record-root` (default `~/gerdoo-data/lerobot`), `--dataset`, `--tasks-file`, `--no-record`.
- [ ] Failing tests: golden packets regenerated and matched in both languages (Task 4 checks GDScript);
  `test_b_starts_and_stops_an_episode`, `test_save_and_discard_bits`, `test_episode_stops_when_the_headset_goes`,
  `test_episode_stops_on_robot_link_loss`, `test_row_contents` (state/action/ee_pose layout), `test_task_list_packet`,
  `test_cli_record_flags`. RED → GREEN; commit.

### Task 4: The app

**Files:** Modify `teleop/quest-app/net/protocol.gd`, `net/settings.gd`, `hud/hud_model.gd`, `hud/hud.gd`,
`hud/menu.gd`, `main.gd`; tests `tests/test_protocol.gd`, `tests/test_hud_model.gd`, `tests/test_menu.gd`.

- B no longer shows "later"; it is sent as before.
- HUD: a red `REC m:ss` pill while recording, `Saving n` while encodes run; when PENDING a small panel under the
  head view: "Save episode (task)" / "Discard", pointer + trigger, which sets `B_SAVE` / `B_DISCARD` for 5 frames.
- Menu › Recording: dataset name, episodes saved, the task list as selectable rows (setting 7), and a line on how
  to edit tasks (`tasks.txt` on the robot).
- [ ] Failing tests: protocol parses the new state fields and `GDT1` from the golden fixtures; pills for each
  recording state; the pending panel's buttons set the bits; the menu builds one row per task and selects index 7.
  RED → GREEN; commit.

### Task 5: Verify against lerobot, docs, log

- [ ] One-off check on the Mac (15 GB free: install, run, delete): a Python 3.12 venv in the scratchpad,
  `uv pip install --no-cache "lerobot[dataset]==0.7.0"`, write a 2-episode dataset with test video
  (`serve --sim --video test` driven by `FakeHeadset`, or the Task 1 fixture), run `test_loads_with_lerobot` with
  that interpreter and `HF_HUB_OFFLINE=1`; ledger the result and the venv size; delete the venv.
- [ ] README "Recording" (B, Save/Discard, tasks.txt, where datasets live, `rsync -a robot:gerdoo-data/lerobot/ ...`,
  loading with `LeRobotDataset(repo_id, root=...)`), log entry. Commit.
