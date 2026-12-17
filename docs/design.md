# New app: annotate bird accelerometer data record by record

## Context

The current app, bird-behavior-map (`~/dev/bird-behavior-map`, Dash +
Plotly), shows one bird's GPS track on a map with the IMU burst of a clicked
fix. It cannot be used to annotate at the level of records:

- a label can only be set on a range of fixes (two fixes or more), never on
  part of a burst;
- labels per second are shown as comma-separated text in a tooltip, and a fix
  dot takes the colour of its first second only;
- the whole CSV is held in memory, with fix info repeated on every record, so
  large files must be cut by hand, and many points clutter the map;
- continuous data (brent geese: 5 min of IMU per fix) does not fit the
  "one short burst per fix" design.

Goal: a new app where one can label any stretch of records (gull bursts of
1-10 s and goose bursts of 5 min alike), see ground truth (GT) and predicted
labels (pred) side by side (both, one or none), see where it happened on a
map or aerial photo, for one bird or many, sync a video when there is one, and
open large files without cutting them.

## Recommendation in short

- **A small web app that runs on the laptop**: Python does the data work,
  the browser draws. Started with one command, opens in the browser, like
  birdapp. No server, no account, no Node.js.
- **Convert a CSV once into a "dataset folder"** of compact files (Parquet).
  The app reads only the part on screen, through DuckDB (a database engine
  inside Python, no server, fast on files larger than memory). So a 1.6 GB file
  opens without cutting it. The conversion happens by itself the first time a
  CSV is opened.
- **IMU and GPS stored apart, as the tag records them**, linked by time. Fix
  info is no longer repeated on every record.
- **Labels stored as time intervals** (bird, start, end, label), saved at once
  on every change (SQLite file in the dataset folder), with an edit history and
  undo. Export to the existing per-record CSV formats for training.
- **One time bar for everything**: map, plots and video always show the same
  moment.
- **Gaps between bursts are squeezed** in the IMU plot, so gull bursts (10 s
  of data, then minutes of nothing) sit side by side, and goose bursts simply
  look long.

## Name and users (decided)

- `bird-behavior-annotator`, in `~/dev/bird-behavior-annotator`, Python
  package `bird_behavior_annotator`.
- Used by the user and a few colleagues, each on their own computer
  (Windows, macOS, Linux). So: pip-installable like birdapp (no Node.js, no
  shell scripts, JavaScript libraries shipped inside the package), and every
  label saved with the annotator's name.

## What the screen looks like

```
+---------------------------------------------+------------------+
| MAP  [Light map | OSM | Satellite | NL aerial]| VIDEO (if any)   |
|  focus bird track, coloured fixes,           | or info panel:   |
|  current position marker, other birds        | bird, time, GT,  |
|  Birds: [focus | all]  Trail: [none..period] | pred, confidence |
+---------------------------------------------+------------------+
| NAVIGATOR: the whole recording of the bird; where data exists,   |
|  coloured by behavior; drag handles = the "period" (default 1 day)|
+------------------------------------------------------------------+
| PERIOD: GPS speed, altitude, activity over the period; a cursor  |
|  marks the detail window; click or drag to move it               |
+------------------------------------------------------------------+
| DETAIL: GT lane, pred lane (shade = confidence), IMU x y z;       |
|  default 10 s of data, gaps squeezed, burst dividers with        |
|  "+5 min 12 s, 12.5 m/s, 8 m"                                    |
+------------------------------------------------------------------+
| [1 Flap][2 ExFlap]...[0 Pecking] [Erase] [Accept pred] [Undo]    |
| Window: [3 s|10 s|30 s|2 min|10 min]  Snap: [record|1 s]  UTC/local|
+------------------------------------------------------------------+
```

## Design decisions

### Time: two nested ranges and one cursor

- **Period** (chosen on the navigator, default 1 day): what the map track and
  the speed/altitude/activity plots show. This is birdapp's time-window bar.
- **Detail window** (inside the period, default 10 s of data): what the IMU
  plot shows. At 20 Hz, 10 s is 200 records, about 7 pixels per record: wing
  beats of 3-4 Hz are clear. 30 s still shows them as texture; minutes show
  only activity (like `wTT_09-10-2024_labels.png`). Presets 3 s, 10 s, 30 s,
  2 min, 10 min; mouse wheel zooms.
- **Scrubbing**: drag the cursor in the period plot, or the window in the
  navigator, and everything follows (IMU, map marker, video). Keys: Left/Right
  half a window, Shift+Left/Right previous/next burst, Space play/pause.
- **Squeezed gaps**: in the detail plot, a gap longer than 0.5 s is drawn as a
  0.5 s space with a dashed divider and a label (gap length, speed and altitude
  of the next fix). Toggle to real time.
- IMU y axis fixed by default (-2.5 to 2.5 g, set per dataset), so amplitudes
  compare across windows; toggle to autoscale.
- All times stored in UTC; display UTC or local time (Europe/Amsterdam).

### Map

- MapLibre GL (map library drawing on the graphics card, so thousands of
  points stay smooth). Basemaps, one click to switch: light map (CARTO
  Positron, behavior colours stand out), OpenStreetMap, satellite (Esri World
  Imagery), NL aerial photos (PDOK Luchtfoto, 8-25 cm, Netherlands only; check
  the tile URL when implementing). Tiles need internet.
- **Birds**: focus bird only, or all birds. **Trail**: none (current position
  only), 1 h, 6 h, 1 day, whole period. Default: focus bird, whole period (as
  birdapp); with all birds, 1 h. Click a bird to make it the focus bird; click
  a fix to jump there.
- **Colours**: grey track line. Each fix is a dot coloured by the most common
  label of its burst; a dark ring when the burst holds more than one label;
  grey when unlabeled. Colour by: GT, pred, or GT else pred. Hover shows the
  labels of the burst as small coloured blocks, not text.
- **Where each record was** (interpolation): a record's position is
  interpolated in time between the fix before and the fix after it (linear, if
  the fixes are at most 30 min apart). There is no gyroscope, so this is the
  best guess. For the detail window the interpolated path is drawn thick,
  coloured record by record. For goose bursts this shows where foraging turned
  into walking; for gull bursts of a few seconds it stays near the fix.
- Population view: all birds at the cursor time, each dot coloured by its label
  at that moment; a Play button moves time (x60 to x3600).

### Annotation

- Drag on the detail plot (or the period plot for long stretches) to select;
  a number key or a button sets the label. Snap to records (50 ms) by default,
  or to 1 s.
- Double-click a burst: select all of it. Erase (Delete key), Accept pred
  (copy pred into GT for the selection), Undo (Ctrl+Z).
- Saved at once to `labels_<annotator>.sqlite` in the dataset folder (safe if
  the laptop shuts down). The app asks the annotator's name on first start.
  Every change also goes to an edit history table (who, when, what). A new
  annotator's file starts as a copy of the GT that came with the CSV
  (`gt.parquet`), so each file holds that person's full GT.
- Several annotators: a colleague sends their `labels_<name>.sqlite`; dropped
  into the dataset folder, it shows as an extra read-only lane, to compare.
  Export picks whose labels to write.
- GT lane and pred lane always shown when present; the pred lane fades with
  low confidence.
- Classes per dataset in a small config: gull (10 classes, the colours of
  birdapp) and goose (the 10 `GOOSE_NAMES` of
  `bird-behavior/scripts/data/prepare_brent_goose_starts.py`), with keys 1-9,
  0. More classes can be added in the config.
- Later: jump to the next disagreement (GT not equal to pred), next low
  confidence, next unlabeled.

### Video

- A `videos.csv` in the dataset folder: bird, file path, start time in UTC,
  offset in seconds. The video panel shows the frame at the cursor time; while
  playing, the cursor follows the video. Buttons nudge the offset by 0.1 s to
  align, and save it.
- Browsers play MP4 (H.264) and WebM. Other formats: convert once with ffmpeg
  (command in the README).
- No example video yet: built last, tested with any short MP4 and the goose
  data.

### Data

Words as in the Terms table of `bird-behavior/docs/descriptions.md`: record,
fix, burst, bout, segment. (birdapp's README uses "burst" for 20 records; do
not copy that.)

Dataset folder, made by `import` (DuckDB reads the CSV in a stream, so memory
stays low; writes sorted by bird and time):

| file | one row per | columns |
|---|---|---|
| `records.parquet` | record | device, t (UTC, ms), fix_t, idx, x, y, z (+ gx, gy, gz if present) |
| `fixes.parquet` | fix | device, t, lat, lon, alt, speed |
| `bursts.parquet` | burst (run of records without a gap) | device, t_start, t_end, n_records, fix_t |
| `seconds.parquet` | segment of 1 s | device, t, activity (spread of x, y, z) |
| `pred.parquet` | predicted segment | device, t_start, t_end, label, confidence, model |
| `gt.parquet` | GT bout from the CSV | device, t_start, t_end, label |
| `labels_<annotator>.sqlite` | GT interval, and edit | device, t_start, t_end, label, annotator, time |
| `dataset.json` | | class set, sample rate, y range, source file |
| `videos.csv` | video | optional |

- Inputs for the first version, the two formats already in use: the app CSV of
  birdapp (12 or 13 columns, with pred, positions, optional GT; written by
  `bird_behavior_map/make_data.py` from the database or Ornitela files) and the
  training CSV `starts.csv` (8 columns, GT, no positions). Time as
  `YYYY-MM-DD HH:MM:SS` or ISO `...T...Z`; a header line is skipped. Record
  time = fix time + idx / 20 s.
- No positions (goose `starts` file): map is empty, plots and annotation work.
- Export: labels back to the 8-column `starts.csv` format and the 12/13-column
  app format, so bird-behavior can train on them. fix_t and idx are kept, so
  the export gives back the original rows.
- Detail queries: records of one bird in a time range. Over about 20,000
  records, the server sends min and max per pixel column instead (looks the
  same, stays fast).
- Later: read Ornitela export files and the e-ecology database directly,
  reusing `bird_behavior_map/ornitela.py` and `database.py`; run the model
  (`bird_behavior_map/model.py`, `models/197_best.pth`) to fill pred.

### Tools

- Python: FastAPI (small web server), DuckDB, pyarrow, pandas; torch only as
  an optional extra for `predict`.
- Browser: plain HTML and JavaScript, no build step. MapLibre GL JS (map),
  uPlot (very fast time-series plots, with drag-to-select built in), the
  browser's own video player. The JavaScript libraries are downloaded once
  into the package, so it works with `pip install` like birdapp.
- Why not Dash again: every click goes through Python, so scrubbing, video sync
  and keyboard labeling would be slow and hard to build.
- Run: `python -m bird_behavior_annotator file.csv` (imports on first run,
  then opens `http://127.0.0.1:8050`). Also `import`, `export`, `info`.

## Repository layout

```
~/dev/bird-behavior-annotator/
  CLAUDE.md, README.md, INSTALL.md, pyproject.toml, LICENSE
  docs/design.md        this plan
  docs/status.md        done / next, updated at the end of every session
  bird_behavior_annotator/
    __main__.py         command line: import, serve, export, info
    importer.py         CSV -> dataset folder (DuckDB)
    dataset.py          queries: birds, bursts, fixes, records window,
                        downsampling, interpolated positions, population
    labels.py           GT intervals in SQLite, one file per annotator:
                        set, erase, undo, history
    export.py           labels -> starts.csv / app CSV
    classes.py          class sets: gull, goose (names, colours, keys)
    server.py           FastAPI: JSON API, static files, video files
    static/             index.html, app.css, js/*.js, vendor/ (MapLibre, uPlot)
  tests/                pytest: import, labels, export, API
  examples/             small test files
```

## Sessions (each 1-2 h, each ends working and committed)

Every session starts with: read `docs/design.md` and `docs/status.md`, do
session N, update `docs/status.md`, give the commit message.

| # | session | result | time |
|---|---|---|---|
| 0 | repo and env (done 2026-12-17, below) | repo, `CLAUDE.md`, `docs/design.md`, `docs/status.md`, env `bba` | 10 min |
| 1 | data | pyproject, packages in `bba`; `import`, `info`; tests; import of the 1.6 GB file timed | 1.5 h |
| 2 | viewer: time | server; navigator, period plot, detail IMU plot with squeezed gaps, GT/pred lanes, cursor, keys; read only | 2 h, may spill |
| 3 | viewer: map | basemaps, focus track, coloured fixes, interpolated detail path, marker, click to jump | 1.5 h |
| 4 | annotation | select, label keys, erase, accept pred, undo, autosave, export | 2 h |
| 5 | many birds | all-birds mode, trails, population at cursor time, Play | 1.5 h |
| 6 | video | `videos.csv`, video panel, sync both ways, offset nudge | 1.5 h |
| 7 | colleagues | INSTALL.md (Windows, macOS, Linux, as birdapp's), compare lane for another annotator's file, jump to disagreement / low confidence / unlabeled | 1.5 h |
| 8 | more inputs | Ornitela files and database read directly, `predict` with the model | 2 h |

After session 4 the app does the main job: annotate one bird record by record.
Sessions 5-8 can come in any order.

Session 0, done on 2026-12-17: `~/dev/bird-behavior-annotator` with
`git init` (branch `main`), this plan as `docs/design.md`, `CLAUDE.md`,
`docs/status.md`, and the conda env `bba` with Python 3.15, the newest.
DuckDB, pyarrow, pandas, numpy, pydantic-core (for FastAPI) and torch all
publish wheels for 3.15 (checked on PyPI). No GitHub repo yet; it can be added
later.

Next: start Claude Code in that folder and say "do session 1". Session 1
installs the packages into env `bba` (FastAPI, uvicorn, DuckDB, pyarrow,
pandas, pytest) and lists them in `pyproject.toml`. Set `requires-python` as
low as these packages allow, since colleagues may have an older Python.

## Test data

| file | what it tests |
|---|---|
| `~/dev/bird-behavior-map/examples/6004_gull.csv` | 13 columns, pred only, 4,300 records |
| `~/Downloads/bird/data/final/starts_gimu_behavior.csv` | GT and pred and positions, 86,760 records |
| `~/Downloads/bird/data/brent_goose_final/brent_goose_starts.csv` | goose, GT only, bursts of minutes, no positions |
| `~/Downloads/bird/data/simon/app_data.csv` | 1.6 GB, 15 Ornitela gulls, 3 months, header, ISO time: large file and population |

## Verification

- pytest: import gives the right counts of records, fixes and bursts per bird;
  import then export of `starts.csv` gives back the same rows; label set /
  erase / overlap / undo cases; API returns the records of a window, and the
  downsampled version above the limit.
- Large file: import `simon/app_data.csv`, measure time and peak memory
  (`/usr/bin/time -v`); a detail query under 100 ms.
- In the browser, per session, a short checklist (e.g. session 2: scrub with
  the cursor, IMU follows without lag; gull bursts sit side by side with
  dividers; goose data looks continuous). Claude takes a screenshot with the
  Chrome extension if available, otherwise the user looks.

## Conventions for the new repo (written in its `CLAUDE.md`)

- From `~/dev/bird-behavior/CLAUDE.md`: plain short writing, the Terms words,
  change only what was asked, the user commits (Claude gives a short commit
  message without attribution and without the characters `"`, `'`, backtick,
  `$`), full paths to python and formatters (black, isort, pyflakes).
- No Agent tool or workflows unless asked.
- Scratch files in `~/Downloads/bird/claude`.
