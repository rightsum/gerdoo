<!-- Reference notes, extracted by reading the lerobot 0.7.0 wheel's source (Apache-2.0) on 2026-12-03; file:line refs are to that wheel. Used by teleop/teleopd/teleopd/lerobot_writer.py. -->
# LeRobot dataset v3.0: on-disk spec as written and read by lerobot 0.7.0

Source: the lerobot 0.7.0 wheel, read as text only and never run. All paths are relative to `lerobot/`.
Paths like `ds/` mean `lerobot/datasets/`. Line numbers come from that wheel.

Dependencies of the reader side (`lerobot-0.7.0.dist-info/METADATA`): **Requires-Python >=3.12**,
`datasets>=4.8,<6`, `pyarrow>=21,<30`, `pandas>=2,<3`, and `torchcodec>=0.11` on linux-aarch64 (`av>=15` is optional).
So the *loader* cannot run on the Jetson's Python 3.10. Only the independent writer runs there.

---

## 1. Directory layout, path templates, version

`ds/utils.py:92-104, 174-179`:

```python
DEFAULT_CHUNK_SIZE = 1000              # max files per chunk dir
DEFAULT_DATA_FILE_SIZE_IN_MB = 100
DEFAULT_VIDEO_FILE_SIZE_IN_MB = 200
INFO_PATH  = "meta/info.json"
STATS_PATH = "meta/stats.json"
EPISODES_DIR = "meta/episodes"; DATA_DIR = "data"; VIDEO_DIR = "videos"
CHUNK_FILE_PATTERN   = "chunk-{chunk_index:03d}/file-{file_index:03d}"
DEFAULT_TASKS_PATH   = "meta/tasks.parquet"
DEFAULT_EPISODES_PATH = "meta/episodes/" + CHUNK_FILE_PATTERN + ".parquet"
DEFAULT_DATA_PATH     = "data/"          + CHUNK_FILE_PATTERN + ".parquet"
DEFAULT_VIDEO_PATH    = "videos/{video_key}/" + CHUNK_FILE_PATTERN + ".mp4"
```

```
<root>/
  meta/info.json
  meta/stats.json                      (optional for loading, see 7)
  meta/tasks.parquet
  meta/episodes/chunk-000/file-000.parquet
  data/chunk-000/file-000.parquet ...
  videos/<video_key>/chunk-000/file-000.mp4 ...   (<video_key> = full feature name, e.g. observation.images.front)
```

- `CODEBASE_VERSION = "v3.0"` (`ds/dataset_metadata.py:64`). In info.json write `"codebase_version": "v3.0"`.
  `check_version_compatibility` (`ds/utils.py:383-421`) parses it with `packaging`:
  - a lower major version (v2.x) raises `BackwardCompatibilityError`;
  - a higher major version raises `ForwardCompatibilityError`;
  - a newer minor version only warns;
  - an unparsable string raises `InvalidVersion`.
- The actual file locations come from `info.json` `data_path` / `video_path` and the per-episode chunk/file indices (`dataset_metadata.py:312-364`).
- **How the reader finds parquet files.** It does not use the templates. `load_nested_dataset` takes `sorted(pq_dir.glob("*/*.parquet"))` and concatenates the files in that order (`ds/io_utils.py:76-83`). The same applies to `data/` and `meta/episodes/`. Consequences:
  - Every `*.parquet` file exactly two levels below `data/` is loaded, including stray files.
  - Global row order = lexicographic path order. Keep 3-digit names: file_index ≤ 999, then roll to the next chunk (`update_chunk_file_indices`, `ds/utils.py:329-335`). `file-1000` would sort before `file-101` and scramble `index`.
- **One file per episode is fine.** It applies to data and to video. Each episode row carries its own `data/chunk_index|file_index` and `videos/<k>/chunk_index|file_index`. The reader never assumes that several episodes share a file. The stock writer also opens a new file whenever it resumes (`dataset_writer.py:454-461`). For episode e use `chunk = e // 1000`, `file = e % 1000`. With one video file per episode, `from_timestamp = 0.0`.

## 2. info.json

The typed dataclass is `DatasetInfo` (`ds/utils.py:186-271`). `from_dict` keeps only known keys and logs a warning for unknown ones (`:259-271`). `to_dict` drops `tools` and `storage_format` when they are None (`:242-257`). The file is written with `json.dump(indent=4, ensure_ascii=False)` (`utils/io_utils.py:39-50`).

| key | required? | stock value / note |
|---|---|---|
| `codebase_version` | **required** (no default) | `"v3.0"` |
| `fps` | **required**, int > 0 (`:233`) | `30` |
| `features` | **required** (see 3) | dict |
| `total_episodes` | default 0, but must be exact | `#episodes`. If it is 0, `meta.episodes` is None and loading breaks (`dataset_metadata.py:222`) |
| `total_frames` | default 0, but must be exact | `sum(length)`. Used as `len(dataset)` when no episode filter is set (`dataset_reader.py:203-208`) |
| `total_tasks` | default 0, must be > 0 | `len(tasks)`. If it is 0, `tasks.parquet` is never loaded and `item["task"]` crashes (`dataset_metadata.py:221`) |
| `chunks_size` | default 1000, > 0 | `1000` |
| `data_files_size_in_mb` | default 100, > 0 | `100` |
| `video_files_size_in_mb` | default 200, > 0 | `200` |
| `data_path` | default template | `"data/chunk-{chunk_index:03d}/file-{file_index:03d}.parquet"` |
| `video_path` | default template; `null` = no videos | `"videos/{video_key}/chunk-{chunk_index:03d}/file-{file_index:03d}.mp4"` |
| `robot_type` | optional | e.g. `"gerdoo"`. Only `aggregate` checks it |
| `splits` | optional | writer sets `{"train": "0:<total_episodes>"}` (`dataset_metadata.py:678`); the reader never uses it |
| `storage_format` | optional, **omit** | `None` or `"lerobot"` selects the parquet/mp4 reader; anything else, e.g. `"lance"`, selects another backend (`ds/storage.py:35, 104-110`) |
| `tools` | optional, **omit** | chat-tool schemas; falls back to `DEFAULT_TOOLS` |

Do not write the v2.x keys `total_chunks` or `total_videos`. They are ignored with a warning. The stock key order is the dataclass order: codebase_version, fps, features, total_episodes, total_frames, total_tasks, chunks_size, data_files_size_in_mb, video_files_size_in_mb, data_path, video_path, robot_type, splits.

## 3. Feature descriptors

The writer appends the default features after the user features: `features = {**user_features, **DEFAULT_FEATURES}` (`dataset_metadata.py:844`). From `utils/constants.py:109-115`:

```python
"timestamp":     {"dtype": "float32", "shape": (1,), "names": None},
"frame_index":   {"dtype": "int64",   "shape": (1,), "names": None},
"episode_index": {"dtype": "int64",   "shape": (1,), "names": None},
"index":         {"dtype": "int64",   "shape": (1,), "names": None},
"task_index":    {"dtype": "int64",   "shape": (1,), "names": None},
```

A hand-written info.json **must list all five** because the reader builds its parquet schema from `features`. In JSON, `shape` is a list (`[1]`), which `__post_init__` turns back into a tuple (`ds/utils.py:229-231`).

**Float vector** (any length N, so 7 and 20 both work), following `utils/feature_utils.py:78-90`:

```json
"observation.state": {"dtype": "float32", "shape": [20], "names": ["j1.pos", "...", "<20 names>"]}
"action":            {"dtype": "float32", "shape": [7],  "names": ["...7 names..."]}
```

**Mapping to `datasets` types** (`get_hf_features_from_features`, `ds/feature_utils.py:41-82`):
- `shape == (1,)` becomes a **scalar** `Value(dtype)`. A 1-element feature is therefore a plain scalar column, not a list.
- `len(shape) == 1` becomes `Sequence(length=N, Value(dtype))`.
- Shapes of rank 2 to 5 become `ArrayND`. Avoid them.
- `dtype: "video"` is skipped: no parquet column.
- `dtype: "image"` becomes `datasets.Image()`, stored as embedded PNG bytes.

**Bool vector.** `{"dtype": "bool", "shape": [k]}` is valid for the loader (numpy dtype string, `Value("bool")`). Stats cast it to float64 (`compute_stats.py:65`) and items come out as `torch.bool`. However, `dataset_to_policy_features` treats every `observation.*` key as STATE and `action*` as ACTION (`utils/feature_utils.py:169-174`), and those are normalized. So store robot-facing flags such as gripper open/closed as **float32 0.0/1.0**. A bool column under some other prefix, e.g. `"meta.teleop_engaged"`, is loaded but ignored by policies.

**Feature names** must not contain `/` (`utils/feature_utils.py:34-45`), because stats are flattened with `/`. Do not use the names `language_persistent` or `language_events` (`ds/language.py:26`, `ds/dataset_reader.py:230-251`).

**Video camera feature.** `hw_to_dataset_features` (`utils/feature_utils.py:92-100`) builds the base entry. The `info` block is filled from the first episode's mp4 by `update_video_info` → `get_video_info` (`dataset_metadata.py:685-737`, `ds/video_utils.py:1216-1275`).

```json
"observation.images.front": {
  "dtype": "video",
  "shape": [480, 640, 3],
  "names": ["height", "width", "channels"],
  "info": {
    "video.height": 480, "video.width": 640,
    "video.codec": "h264",
    "video.pix_fmt": "yuv420p",
    "video.fps": 30,
    "video.channels": 3,
    "has_audio": false,
    "video.g": 2, "video.crf": 23, "video.preset": null, "video.fast_decode": 0,
    "video.video_backend": "pyav", "video.extra_options": {},
    "is_depth_map": false
  }
}
```

- **Shape order is (H, W, C).** `names[2]` must be `"channels"` (or `"channel"`) so that policies flip it to (C, H, W) (`utils/feature_utils.py:160-168`). Decoded frames come out as (C, H, W) float32 in [0, 1].
- **Where each `info` key comes from:**
  - `video.codec` is the FFmpeg `canonical_name`: `"h264"`, `"hevc"` or `"av1"` (`video_utils.py:1250`).
  - `video.fps` is an int when the rate is integral (`:1256`).
  - `video.channels` is the number of pix_fmt components (`pyav_utils.py:58-60`).
  - `has_audio` is false when there is no audio stream (`:1196`).
  - The `video.<g|crf|preset|fast_decode|video_backend|extra_options|pix_fmt>` values come from the encoder config via `setdefault` (`:1266-1271`).
  - `is_depth_map` is true only for a depth encoder (`:1273`).
- **The reader only needs `is_depth_map`** from `info`. The depth keys `video.depth_min|depth_max|shift|use_log` and `depth_unit` matter only for depth maps (`configs/video.py:323-337`, `video_utils.py:61-65`). Every other `video.*` key is informational, used by merge and re-encode tools; `features_equal_for_merge` ignores the encoder keys. Write the full set anyway, for parity.
- The legacy `video.is_depth_map` is still accepted.
- Datasets converted from v2.1 also carry `"fps": <fps>` on non-video features (`scripts/convert_dataset_v21_to_v30.py:456-460`). It is optional and ignored.

## 4. data/*.parquet

**Writer path.** `DatasetWriter._save_episode_data` (`ds/dataset_writer.py:441-506`) runs `datasets.Dataset.from_dict(ep_dict, features=hf_features)`, converts the result to an arrow table, and writes it with `pq.ParquetWriter(..., compression="snappy", use_dictionary=True)`. It uses `row_group_size = episode length`, which gives **one row group per episode** (`:487-494`).

**Columns** are exactly the non-video features, in `features` order: user features first, then `timestamp, frame_index, episode_index, index, task_index`.

| column | arrow type (as written) | value |
|---|---|---|
| vector feature, N>1 | `fixed_size_list<item: float>[N]` (`List(Value('float32'), length=N)`) | per-frame vector |
| shape-[1] numeric feature | scalar of its dtype (writer reshapes, `dataset_writer.py:301-304`) | |
| `timestamp` | `float` (float32) | `frame_index / fps` exactly (`dataset_writer.py:224-227`), **not** wall-clock time |
| `frame_index` | `int64` | 0..length-1 within the episode |
| `episode_index` | `int64` | e |
| `index` | `int64` | global row number: `total_frames_before + frame_index` (`:287`) |
| `task_index` | `int64` | row position in tasks.parquet (`:294`) |

**How the reader loads it** (`ds/dataset_reader.py:222-228`, `ds/io_utils.py:64-83`):

```python
features = get_hf_features_from_features(meta.features)   # explicit schema
Dataset.from_parquet([sorted paths], filters=<episode_index isin> or None, features=features)
hf_dataset.set_transform(hf_transform_to_torch)
```

It uses HF `datasets`. It does not use `load_dataset("lerobot")` and it does not use lance.

- Because `features` is passed explicitly, **no `"huggingface"` schema metadata is needed** in the parquet.
  - The stock writer embeds it, as a side effect of `datasets`, and that is harmless.
  - Datasets converted from v2.1 are rewritten with `pandas.to_parquet` (`convert_dataset_v21_to_v30.py:191-209`). They have pandas metadata and variable `list<float>` columns, not fixed-size ones, and they load fine.
- `datasets` casts each table to the declared schema:
  - `list<float32>` whose rows all have length N casts to `fixed_size_list[N]`.
  - A row length ≠ N fails.
  - An **extra column fails** with `CastError`.
  - A missing column is either an error or silently all-null, depending on the `datasets` version. Either way the dataset is broken.
- Safest choice: write exactly `pa.list_(pa.float32(), N)` for vectors and `pa.float32()` / `pa.int64()` for scalars.
- Column order inside the file does not matter (the cast reorders). Mirroring `features` order is cleanest.
- The `datasets` library builds an Arrow cache under `HF_DATASETS_CACHE` on first load (no network). If files are rewritten in place, their mtime must change, or the cache must be cleared.

**Invariants the reader relies on:**
- `index` must equal the global row position in sorted-file order, contiguous `0..total_frames-1`. With no episode filter, `_to_relative` is the identity and `hf_dataset[abs_idx]` is read directly (`dataset_reader.py:313-320, 503-516`).
- Episodes must be contiguous and in order.
- Row-group alignment is optional but recommended.

Minimal pyarrow schema for this robot:

```python
pa.schema([
  ("observation.state", pa.list_(pa.float32(), 20)),
  ("action",            pa.list_(pa.float32(), 20)),
  ("timestamp", pa.float32()), ("frame_index", pa.int64()), ("episode_index", pa.int64()),
  ("index", pa.int64()), ("task_index", pa.int64()),
])
# pq.write_table(tbl, path, compression="snappy", row_group_size=len(tbl))
```

## 5. meta/tasks.parquet

- **Writer.** `pd.DataFrame({"task_index": range(n)}, index=pd.Index(tasks, name="task")).to_parquet(path)` (`dataset_metadata.py:561`, `io_utils.py:179-182`). The task **string is the pandas index**, named `task`. On disk this is two columns, `task_index` int64 and `task` string, plus `b"pandas"` schema metadata with `index_columns: ["task"]`.
- **Reader.** `pd.read_parquet(path); tasks.index.name = "task"` (`io_utils.py:185-188`). Lookup is **positional**: `str(tasks.iloc[int(task_index)].name)` (`ds/utils.py:168-170`, used at `dataset_reader.py:529`).
  - Rows must therefore be ordered by `task_index` (0..n-1).
  - The index **must** be the task string.
- **Trap.** A plain pyarrow table without pandas metadata reads back with a RangeIndex, and every task becomes `"0"`, `"1"`, and so on. Do one of the following:
  - (a) use pandas exactly as the writer does (pandas is pip-installable on py3.10/aarch64), or
  - (b) attach the pandas metadata by hand:

```python
meta = {"index_columns": ["task"], "column_indexes": [],
        "columns": [{"name": "task_index", "field_name": "task_index", "pandas_type": "int64",  "numpy_type": "int64",  "metadata": None},
                    {"name": "task",       "field_name": "task",       "pandas_type": "unicode","numpy_type": "object", "metadata": None}],
        "creator": {"library": "pyarrow", "version": pa.__version__}, "pandas_version": "2.2.3"}
tbl = pa.table({"task_index": pa.array([0], pa.int64()), "task": pa.array(["pick up the cube"])})
tbl = tbl.replace_schema_metadata({b"pandas": json.dumps(meta).encode()})
```

Verify (b) once with `pd.read_parquet(p).index.tolist()` on a machine that has pandas.

## 6. meta/episodes/*.parquet

**Writer.** Episode rows are built at `dataset_metadata.py:665-671` and `572-641`. They are written with `pa.Table.from_pydict` and a snappy `ParquetWriter` (`:154-191`). A new file is started at `data_files_size_in_mb`. One file `meta/episodes/chunk-000/file-000.parquet` holding all episodes is the simplest choice.

**Columns in stock order** (one row per episode):

| column | type | needed by |
|---|---|---|
| `episode_index` | int64 | `filter_episodes`; rows are accessed **positionally**: `meta.episodes[ep_idx]` (`dataset_reader.py:304, 434`). So row i must be episode i, sorted and contiguous, with no gaps |
| `tasks` | list<string> | `make_dataset_splits` eval split (`ds/factory.py:243`); per-episode unique tasks |
| `length` | int64 | user `episode_filter`s; parity |
| `data/chunk_index`, `data/file_index` | int64 | `get_data_file_path` (`dataset_metadata.py:330-334`), used for Hub download / resume |
| `dataset_from_index`, `dataset_to_index` | int64 | **required**: `delta_timestamps` windows (`dataset_reader.py:304-311`) and `EpisodeAwareSampler` in lerobot-train (`scripts/lerobot_train.py:363-365`). `to = from + length`, consistent with `index` |
| `videos/<key>/chunk_index`, `videos/<key>/file_index` | int64 | **required** for every video key (`dataset_metadata.py:357-364`) |
| `videos/<key>/from_timestamp` | double | **required**: decode time = `from_timestamp + timestamp` (`dataset_reader.py:437`). Use `0.0` when there is one file per episode |
| `videos/<key>/to_timestamp` | double | stock writes `from + mp4 duration` (`dataset_writer.py:584-590`); the reader does not use it. Write `length/fps` |
| `stats/<feature>/<stat>` | list<double> (count: list<int64>; video: list<list<list<double>>> for (3,1,1)) | **dropped at load** (`io_utils.py:218`); used by `aggregate`/`dataset_tools` |
| `meta/episodes/chunk_index`, `meta/episodes/file_index` | int64 | resume / aggregate / dataset_tools. Points to the file this row lives in (0, 0) |

**Loading.** The episodes table is loaded with `Dataset.from_parquet` **without** explicit features (`io_utils.py:213-219`). The schema is inferred from the first file and every later file is cast to it, so **all episodes files must share an identical column set**. No HF metadata is needed: the plain arrow types (int64, double, string, list<…>) infer correctly.

`stats/` keys are `flatten_dict({"stats": ep_stats})` with `/` separators, e.g. `stats/observation.state/mean`, `stats/observation.images.front/q01`.

## 7. stats.json

- **Loading.** `load_stats` returns None if the file is missing (`io_utils.py:162-176`), and `LeRobotDataset` loads fine without it.
- **Training.** `lerobot-train` effectively requires the file:
  - `DatasetConfig.use_imagenet_stats = True` by default (`configs/default.py:49`), and `make_dataset` then calls `dataset.meta.stats.setdefault(...)` for each camera (`ds/factory.py:215-221`). That is an AttributeError when stats are None.
  - Policy normalizers read `mean`/`std` (MEAN_STD), `min`/`max` (MIN_MAX), `q01`/`q99` (QUANTILES) and `q10`/`q90` (QUANTILE10) (`processor/normalize_processor.py:353-408`).

**Structure** (`compute_stats.py:31, 56, 452-569`): `{feature: {min, max, mean, std, count, q01, q10, q50, q90, q99}}`. Stock writes it for **every** feature, including the 5 default ones.

| feature kind | shape of each stat | notes |
|---|---|---|
| vector (N,) | list of N floats | axis-0 reduction, keepdims False |
| shape-[1] scalar | `[v]` | |
| `count` | `[int]` | number of frames |
| video/image RGB | `[[[r]],[[g]],[[b]]]` i.e. (3,1,1) | per channel, **divided by 255 → 0..1** (`:562-568`); `count = [num_frames]`. Depth: (1,1,1), not rescaled |

- `std` is the population standard deviation (ddof 0).
- Stock quantiles are histogram estimates per episode (5000 bins). Across episodes they are aggregated as an envelope: min for q≤50, max for q>50 (`:607-651`). Exact numpy quantiles over the whole dataset are equally valid.
- Image stats are computed from a sample of ≥100 frames per episode, downsampled to about 150 px.
- The loader casts each leaf with `np.atleast_1d(np.array(v))` (`io_utils.py:149-159`).
- `aggregate_stats` validates shapes only when merging: count must be (1,) and keys containing "image" must be (3,1,1)/(1,1,1) (`:572-604`).

## 8. Video encoding and decoding

**Stock encoder.** `RGBEncoderConfig()` (`configs/video.py:85-111, 197-263, 277-279`):
- `vcodec="libsvtav1"`, `pix_fmt="yuv420p"`, `g=2` (GOP: a keyframe every 2 frames), `crf=30`, `preset=12`, `fast_decode=0`, giving `svtav1-params "fast-decode=0"`.
- PyAV `add_stream(vcodec, fps)` with an integer rate gives codec time_base 1/fps and a CFR stream; container option `movflags=faststart` (`video_utils.py:548-552`).
- Allowed encoder names: `h264, hevc, libsvtav1, libaom-av1, auto` plus the HW encoders (`configs/video.py:41-45`).
- For h264/hevc, lerobot passes `crf`, plus `preset` if set and `tune=fastdecode` if fast_decode is on.
- The streaming encoder sets `time_base = 1/fps` and `pts = frame_count` explicitly (`video_utils.py:871, 886`). That is the stock writer making **pts exactly i/fps**.

**Decoder** (`video_utils.py:121-169`). The default backend is torchcodec if it is importable and can load FFmpeg, else pyav (`utils/import_utils.py:91-111`).
- **torchcodec** (`:415-477`): `VideoDecoder(file, seek_mode="approximate")`, then `idx = round(ts * metadata.average_fps)`, then `get_frames_at(indices)`. It then requires `|pts_seconds - ts| <= tolerance_s`, otherwise it raises `FrameTimestampError`.
- **pyav** (`:172-289`): seeks to the keyframe at or before the first timestamp, decodes forward, takes the nearest frame, and applies the same tolerance check.
- **Codecs.** lerobot does not whitelist decode codecs; anything the FFmpeg build decodes works. **h264** is decodable everywhere. AV1 needs dav1d/libaom in that FFmpeg build. Use `yuv420p` and even W/H.
- **Timestamp mapping.** `video_time = episodes["videos/<key>/from_timestamp"] + data["timestamp"]` (`ds/utils.py:163-165`, `dataset_reader.py:437`). With one file per episode, video_time = timestamp = frame_index / fps.
- **tolerance_s** defaults to `1e-4` s (`lerobot_dataset.py:61`, `configs/train.py:168`).
- **Requirements for a hand-encoded mp4** (all enforced at `__getitem__` time):
  1. **CFR, first pts = 0, frame i at exactly i/fps.** The mp4 timescale must represent 1/fps exactly. FFmpeg's default for a 1/fps codec time base is fps×512, e.g. 15360 for 30 fps, which is fine. A 1/1000 time base fails: 33 ms vs 33.333 ms is an error of 3.3e-4 > 1e-4. Feed raw frames with `-framerate <fps>` and never pass wall-clock pts.
  2. `avg_frame_rate == fps/1`, because torchcodec maps index = round(ts × average_fps).
  3. Frame count ≥ episode length, with frame i equal to parquet row i (sync is the writer's job).
  4. Video stream = `streams.video[0]`. No audio needed.
  5. timestamp is stored as float32. Its rounding error stays below 1e-4 for episodes shorter than about 2048 s (~34 min); longer episodes risk tolerance failures. This is a further argument for per-episode files with `from_timestamp = 0`.
- **Recommended Jetson command.** Ubuntu FFmpeg 4.x has libx264 but usually not libsvtav1:

```
ffmpeg -f rawvideo -pix_fmt rgb24 -s 640x480 -framerate 30 -i - \
       -c:v libx264 -pix_fmt yuv420p -g 2 -bf 0 -crf 23 -preset veryfast \
       -movflags +faststart videos/observation.images.front/chunk-000/file-007.mp4
```

  - `-bf 0` avoids B-frame reordering and edit-list pts offsets.
  - `-g 2` mirrors lerobot, for fast random access. A larger GOP is still correct but decodes more slowly.
  - Check with `ffprobe -select_streams v:0 -show_entries stream=time_base,avg_frame_rate,nb_frames -show_entries frame=pts_time -of csv` that the first pts_time is 0 and the step is 1/fps.
  - Equivalent of the lerobot default: `-c:v libsvtav1 -pix_fmt yuv420p -g 2 -crf 30 -preset 12 -svtav1-params fast-decode=0`.

## 9. Load-time checks and network-fallback traps

`LeRobotDataset(repo_id, root=...)`, default storage format:

1. **Metadata load** (`dataset_metadata.py:137-152, 218-223`): `load_info`, then the version check, then `load_tasks` (if total_tasks > 0), then `load_episodes` (if total_episodes > 0), then `load_stats`. **Any `FileNotFoundError` here falls back to the Hub** through `get_safe_version` and `snapshot_download`, even when `root` is given. The things that can trigger it:
   - a missing `meta/info.json`;
   - a missing `tasks.parquet` while `total_tasks > 0`;
   - no `meta/episodes/*/*.parquet` while `total_episodes > 0`.
2. **Data load and the local-sufficiency check** (`dataset_reader.py:174-185, 253-278`). `try_load()` returns False, which **also falls back to the Hub** (`lerobot_dataset.py:336-343`), if:
   - `data/*/*.parquet` is missing;
   - the loaded table is empty;
   - `set(range(total_episodes))` is not a subset of the unique `episode_index` values in data;
   - the mp4 for any (episode, video_key) is missing.
3. **Recommendation:** set `HF_HUB_OFFLINE=1` when loading, so that any of these mistakes fails immediately instead of reaching the network.
4. **Schema cast** of data parquet to `features` (see 4). Extra, mis-typed or wrong-length columns raise a `datasets` cast/generation error.
5. **Language columns:** parquet columns named `language_persistent`/`language_events` that are not declared in features raise ValueError (`dataset_reader.py:230-251`).
6. **No `check_timestamps_sync` exists in 0.7.0.** Nothing checks timestamps against fps at init. Timestamp/video consistency is checked only per item at decode (see 8). `delta_timestamps`, if passed, must be multiples of 1/fps within tolerance (`ds/feature_utils.py:174-215`).
7. **Consistency the reader assumes but does not validate**, so a mismatch gives wrong data or an IndexError later:
   - `total_frames == number of data rows == Σ length`;
   - `index` is contiguous in file order;
   - `dataset_from/to_index` match `index`;
   - episodes rows are ordered by `episode_index`;
   - `task_index` < `total_tasks`, with tasks rows ordered by `task_index`;
   - the video feature `shape` matches the real H×W.
8. **Writable cache.** `LeRobotDataset` calls `root.mkdir(exist_ok=True)` and `datasets` writes an Arrow cache, so `HF_DATASETS_CACHE` must be writable.
9. **What is not checked:** `splits`, `robot_type`, `chunks_size`, the `*_size_in_mb` values (they only need to be > 0), `to_timestamp`, `length`, `meta/episodes/*` indices, video `info` encoder keys, `names` of non-camera features (the key should still be present: `meta.names` indexes `ft["names"]`), and README/dataset card.

## Per-episode recipe (episode e, length T, global offset G, fps F)

- `data/chunk-{e//1000:03d}/file-{e%1000:03d}.parquet`, T rows: user features, `timestamp=i/F` (float32), `frame_index=i`, `episode_index=e`, `index=G+i`, `task_index`.
- `videos/<key>/chunk-{e//1000:03d}/file-{e%1000:03d}.mp4` for **every** video key: T frames, CFR F, pts i/F.
- One episodes row: `episode_index=e, tasks=[…], length=T, data/chunk_index, data/file_index, dataset_from_index=G, dataset_to_index=G+T, videos/<key>/{chunk_index,file_index,from_timestamp=0.0,to_timestamp=T/F}, [stats/…], meta/episodes/chunk_index=0, meta/episodes/file_index=0`. Rewrite the single `meta/episodes/chunk-000/file-000.parquet` with all rows.
- Update `tasks.parquet` (pandas index), `info.json` totals (`total_episodes`, `total_frames=G+T`, `total_tasks`, `splits`), and `stats.json` (aggregate).
