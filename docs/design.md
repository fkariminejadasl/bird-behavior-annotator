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
1-10 s and goose bursts of 5 min alike); see three kinds of labels side by
side, any of them possibly missing: the annotation made in this app, the
ground truth that came with the data (GT, from experts or video) and the
model's predicted labels (pred); see where it happened on a map or aerial
photo, for one bird or many; sync a video when there is one; and open large
files without cutting them.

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
  info is no longer repeated on every record (only the speed, see Data).
- **Labels stored as time intervals** (bird, start, end, label), saved at once
  on every change (SQLite file in the dataset folder), with an edit history and
  undo. Export to the existing per-record CSV formats for training.
- **Three label lanes above the IMU plot**: the annotation (made in the app,
  the only one that can be edited), GT and pred, each shown when present.
- **IMU plot of 10 s by default**, adjustable by each person and remembered.
  Longer stretches (a day) only for the map track and the GPS speed and
  altitude plots, never for the IMU.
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
+-----------------------------------------------+------------------+
| MAP [Light map | OSM | Satellite | NL aerial] | VIDEO (if any)   |
|  focus bird track, coloured fixes,            | or info panel:   |
|  current position marker, other birds         | bird, time, the  |
|  Birds: [focus|all]  Trail: [none..overview]  | 3 labels, conf.  |
+-----------------------------------------------+------------------+
| NAVIGATOR: the whole recording of the bird; where data exists,   |
|  coloured by behavior; drag handles = overview (default 1 day)   |
+------------------------------------------------------------------+
| OVERVIEW: GPS speed, altitude, activity; one value per fix or    |
|  per second, no IMU; a box marks the IMU window: click or drag   |
+------------------------------------------------------------------+
| IMU WINDOW (default 10 s, adjustable): annotation lane, GT lane, |
|  pred lane (shade = confidence), IMU x y z; gaps squeezed; burst |
|  dividers with "+5 min 12 s, 12.5 m/s, 8 m"                      |
+------------------------------------------------------------------+
| [1 Flap]...[0 Pecking] [Erase] [Copy pred] [Copy GT] [Undo]      |
| IMU window: [3|5|10|20|30|60 s|type] Snap: [record|1 s] UTC/local|
+------------------------------------------------------------------+
```

## Design decisions

### Time: an IMU window, an overview, and one cursor

- **IMU window**: what the IMU plot (x, y, z) shows. Default 10 s of data:
  longer makes the three axes unreadable. At 20 Hz, 10 s is 200 records,
  about 7 pixels per record, and wing beats of 3-4 Hz are clear. Each person
  can change it: buttons 3, 5, 10, 20, 30 and 60 s, a box to type any length,
  and the mouse wheel. The choice is remembered in that person's browser.
- **Overview** (chosen on the navigator, default 1 day, adjustable): what the
  map track and the GPS speed, altitude and activity plots show. These hold
  one value per fix (activity: per second), not the IMU records, so a day
  stays readable: a gull with a fix every 5 min gives 288 points. The overview
  is for finding where to look; labeling is done in the IMU window. This is
  birdapp's time-window bar.
- A click on the navigator or the overview puts that moment in the middle of
  the IMU window (decided 2026-12-21; it was the window's left edge). The
  per-second activity is shown as "movement", with a "?" on each part of the
  page that explains it.
- **Scrubbing**: drag the box in the overview plot, or the navigator, and
  everything follows (IMU, map marker, video). Keys: Left/Right half a window,
  Shift+Left/Right previous/next burst, Space play/pause.
- **Squeezed gaps**: in the IMU plot, a gap longer than 0.5 s is drawn as a
  0.5 s space with a dashed divider and a label (gap length, speed and altitude
  of the next fix). Toggle to real time.
- IMU y axis fixed by default (-2.5 to 2.5 g, set per dataset), so amplitudes
  compare across windows; toggle to autoscale.
- All times stored in UTC; display UTC or local time (Europe/Amsterdam).

### Map

- MapLibre GL (map library drawing on the graphics card, so thousands of
  points stay smooth). Basemaps, one click to switch: light map (Esri World
  Light Gray, behavior colours stand out; data to zoom 16, enlarged beyond.
  CARTO Positron, planned first, now asks for an API key), OpenStreetMap,
  satellite (Esri World Imagery), NL aerial photos (PDOK Luchtfoto `Actueel_orthoHR`,
  8 cm, Netherlands only, to zoom 21; tile URL checked 2026-12-17). Tiles need
  internet.
- **Birds**: focus bird only, or all birds. **Trail**: none (current position
  only), 1 h, 6 h, 1 day, whole overview. Default: focus bird, whole overview (as
  birdapp); with all birds, 1 h. Click a bird to make it the focus bird; click
  a fix to jump there.
- One bird (changed 2026-12-22, asked by the user): the trail before the
  cursor in full colour, the overview's track after the cursor faded (not
  with trail none), so a click on a fix hides nothing. A 1 h to 1 day trail
  reaches before the overview's start when needed.
- **Colours**: grey track line. Each fix is a dot coloured by the most common
  label of its burst; a dark ring when the burst holds more than one label;
  grey when unlabeled. Colour by: annotation, GT, pred, or the best there is
  (annotation, else GT, else pred; the default). Hover shows the labels of the
  burst as small coloured blocks, not text.
- **Where each record was** (interpolation): a record's position is
  interpolated in time between the fix before and the fix after it (linear, if
  the fixes are at most 30 min apart; else the position of a fix at most 60 s
  away). Fixes at latitude 0 and longitude 0 are left out. There is no
  gyroscope, so this is the best guess. For the IMU window the interpolated path is drawn thick,
  coloured record by record. For goose bursts this shows where foraging turned
  into walking; for gull bursts of a few seconds it stays near the fix.
- Population view: all birds at the cursor time, each dot coloured by its label
  at that moment; a Play button moves time (x60 to x3600). The label at a
  moment is that of the bird's last fix, if at most 30 min before; the
  position is interpolated as for records, but also taken from a fix up to
  30 min away. A bird without a fix within 30 min, but with one in its trail,
  is drawn at its last fix as a white dot with a grey ring, last seen (added
  2026-12-22, asked by the user); other birds are left out. One query for
  all birds (`Dataset.population`, 25-37 ms on Simon's 15 birds).
- Play at 1x moves the cursor through the IMU data (gaps squeezed); faster, it
  moves in clock time, also between bursts, and the IMU window jumps to the
  next data when the cursor passes its end.

### Annotation

- **Three label lanes** above the IMU plot, each shown when present:
  - **annotation**: the labels made in this app by the person at the
    computer. The only lane that can be edited.
  - **GT** (ground truth): the labels that came with the data, from experts or
    video. Read only.
  - **pred**: the model's labels, one per segment (1 s), faded where the
    confidence is low. Read only.
- Drag on the IMU plot (or Shift+drag on the overview plot for long
  stretches) to select; a number key or a button sets the annotation. Snap to
  records (50 ms) by default, or to 1 s.
- Double-click a burst: select all of it. Erase (Delete key). Copy pred or
  Copy GT: copy that lane into the annotation for the selection, quick when the
  model or the old label is right; where that lane has no label, the
  annotation is left empty. Undo (Ctrl+Z), again and again.
- An annotation is stored per run of records, as the GT bouts: a label set
  over many bursts becomes one stretch per run (cut at gaps over 0.5 s and at
  new fixes), with its record count. Touching stretches with one label in one
  run are joined. Each change stores what it replaced, for undo.
- Saved at once to `labels_<annotator>.sqlite` in the dataset folder (safe if
  the laptop shuts down). The app asks the annotator's name on first start.
  The file starts empty. Every change also goes to an edit history table (who,
  when, what).
- Several annotators: a colleague sends their `labels_<name>.sqlite`; dropped
  into the dataset folder, it shows as an extra read-only lane, to compare.
- Export: choose whose annotation, and whether to fill the rest with GT
  (annotation, else GT).
- Classes per dataset in a small config: gull (10 classes, the colours of
  birdapp) and goose (the 10 `GOOSE_NAMES` of
  `bird-behavior/scripts/data/prepare_brent_goose_starts.py`), with keys 0-9:
  the class code, as in the CSV files (changed from keys 1-9, 0 on
  2026-12-21: a button "3 Soar" was written as 2 in the export, which
  confused). More classes can be added in the config.
- Later: jump to the next disagreement (annotation or GT not equal to pred), next low
  confidence, next unlabeled.

### Video

- A `videos.csv` in the dataset folder: bird, file path, start time in UTC,
  offset in seconds. The video panel shows the frame at the cursor time; while
  playing, the cursor follows the video. Buttons nudge the offset by 0.1 s to
  align, and save it.
- Browsers play MP4 (H.264) and WebM. Other formats: convert once with ffmpeg
  (command in the README).
- Built in session 6 with the spoonbill videos of Lok et al. 2023 (NIOZ,
  DOI 10.25850/nioz/7b.b.yd): their names give bird and start time, and
  `video_annotated_data.csv` gives each record's time on its video, which
  agrees with the names to the second.
- The video panel is a column between the map and the info panel, shown when
  the focus bird has videos. A video at second s shows the data at start +
  offset + s. The cursor sets the frame; a playing video (Space or Play) moves
  the cursor and the IMU window; moving the video moves the cursor; a click on
  the IMU plot pauses it there. Offset buttons -1, -0.1, +0.1, +1 s keep the
  frame and move the cursor, and save the offset at once.
- The server sends video files with Range requests (Starlette 0.39 or newer),
  so the browser can jump in them.
- Class sets can have more than 10 classes: keys 0-9, then Shift+0-9 for
  10-19, and codes left out (spoonbill: 1-17).

### Data

Words as in the Terms table of `bird-behavior/docs/descriptions.md`: record,
fix, burst, bout, segment. (birdapp's README uses "burst" for 20 records; do
not copy that.)

Dataset folder, made by `import` (DuckDB reads the CSV in a stream, so memory
stays low; writes sorted by bird and time). By default next to the CSV, named
`<CSV name>_dataset`; `--force` imports again and keeps the label files.

| file | one row per | columns |
|---|---|---|
| `records.parquet` | record | device, t (UTC), fix_t, idx, x, y, z, speed (+ gx, gy, gz later, if present) |
| `fixes.parquet` | fix | device, t, lat, lon, alt, speed |
| `bursts.parquet` | burst (all records of one fix) | device, t_start, t_end, n_records, fix_t |
| `seconds.parquet` | second with records | device, t, n_records, activity = sqrt(var x + var y + var z) |
| `pred.parquet` | run of records with one pred label and confidence (usually one segment) | device, t_start, t_end, label, confidence, n_records, fix_t, model |
| `gt.parquet` | GT bout from the CSV | device, t_start, t_end, label, n_records, fix_t |
| `labels_<annotator>.sqlite` | annotation stretch (`labels`), and change (`edits`) | labels: device, t_start, t_end, label, n_records, time; edits: id, time, annotator, action, device, t_start, t_end, label, before (JSON), undone |
| `dataset.json` | | class set, sample rate, y range, source file, counts |
| `videos.csv` | video | optional |

- Inputs for the first version, the two formats already in use: the app CSV of
  birdapp (12 or 13 columns, with pred, positions, optional GT; written by
  `bird_behavior_map/make_data.py` from the database or Ornitela files) and the
  training CSV `starts.csv` (8 columns, GT, no positions). Time as
  `YYYY-MM-DD HH:MM:SS` or ISO `...T...Z`; a header line is skipped; a
  header naming the speed in km/h (`gps_km_h`) has it divided by 3.6. Record
  time = fix time + idx / 20 s; in file order instead where a record of the
  fix has no index or idx 0 comes twice (Simon's file counts each segment
  from 0).
- Speed is kept per record as well as per fix: the goose `starts` file
  changes it within a fix (per segment), and the export must give it back.
- A row repeated exactly is kept once and counted (Simon's file repeats 2.5
  million of its 13.9 million rows).
- t_end = last record + 50 ms. GT bouts and pred runs end where the label or
  the fix changes, or at a gap over 0.5 s (shorter holes come from rounding).
- No positions (goose `starts` file): map is empty, plots and annotation work.
- Export: the annotation (or annotation, else GT) in the label column of the
  8-column `starts.csv` format and the GT column of the 12/13-column app
  format, so bird-behavior can train on them. fix_t and idx are kept, so
  the export gives back the original rows (checked on the three test files).
  Each record takes the run that starts last at or before it, of its own fix
  (GT, pred) or bird (annotation): one row per record, also where bursts
  overlap.
- IMU window queries: records of one bird in a time range. Over about 20,000
  records, the server sends min and max per pixel column instead (looks the
  same, stays fast).
- Ornitela export files are read directly (`ornitela.py`, done before
  session 8, for the geese with positions): raw counts (divided by the tag's
  counts per g, measured as bird-behavior's `acc_calibrate` scale_only, or
  given) and calibrated exports; x and y swapped; a burst takes the GPS fix
  nearest its first record within 5 s, else its own start as a fix without
  position; seconds the tag wrote 1 s late are corrected; GT labels from a
  CSV by tag and time (x, y, z pick the record where a time is written
  twice). All records are kept, not cut to segments of 20.
- Later: read the e-ecology database directly, reusing
  `bird_behavior_map/database.py`; run the model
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
    labels.py           annotation intervals in SQLite, one file per annotator:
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
| 2 | viewer: time | server; navigator, overview plot, IMU plot (10 s default, adjustable) with squeezed gaps, annotation/GT/pred lanes, cursor, keys; read only | 2 h, may spill |
| 3 | viewer: map | basemaps, focus track, coloured fixes, interpolated path of the IMU window, marker, click to jump | 1.5 h |
| 4 | annotation | select, label keys, erase, copy pred / copy GT, undo, autosave, export | 2 h |
| 5 | many birds | all-birds mode, trails, population at cursor time, Play | 1.5 h |
| 6 | video | `videos.csv`, video panel, sync both ways, offset nudge | 1.5 h |
| 7 | colleagues | INSTALL.md (Windows, macOS, Linux, as birdapp's), compare lane for another annotator's file, jump to disagreement / low confidence / unlabeled | 1.5 h |
| 8 | more inputs | database read directly, `predict` with the model (Ornitela files: done before) | 2 h |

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
| `examples/6004_gull.csv` (from bird-behavior-map) | 13 columns, pred only, 4,300 records |
| `~/Downloads/bird/data/final/starts_gimu_behavior.csv` | GT and pred and positions, 86,760 records |
| `~/Downloads/bird/data/brent_goose_final/brent_goose_starts.csv` | goose, GT only, bursts of minutes, no positions |
| `~/Downloads/bird/data/brent_goose/ACC_correct/*.csv` with `brent_goose_final/brent_goose_segments_v2.csv` (set clean) | Ornitela raw exports of 3 geese, 1,333,052 records, positions and altitude; 56,300 clean GT records |
| `~/Downloads/bird/data/simon/app_data.csv` | 1.6 GB, 15 Ornitela gulls, 3 months, header, ISO time: size and speed only (a poor file: repeated rows, records without index, lat 0 lon 0) |

## Verification

- pytest: import gives the right counts of records, fixes and bursts per bird;
  import then export of `starts.csv` gives back the same rows; label set /
  erase / overlap / undo cases; API returns the records of a window, and the
  downsampled version above the limit.
- Large file: import `simon/app_data.csv`, measure time and peak memory
  (`/usr/bin/time -v`); an IMU window query under 100 ms.
- In the browser, per session, a short checklist (e.g. session 2: scrub with
  the cursor, IMU follows without lag; gull bursts sit side by side with
  dividers; goose data looks continuous). Claude checks with headless Chrome:
  screenshots, and the page's self-test (`?selftest` at the end of the
  address: it presses keys and buttons and reports in the console; run by
  `tests/test_browser.py`). Then the user looks.

## Conventions for the new repo (written in its `CLAUDE.md`)

- From `~/dev/bird-behavior/CLAUDE.md`: plain short writing, the Terms words,
  change only what was asked, the user commits (Claude gives a short commit
  message without attribution and without the characters `"`, `'`, backtick,
  `$`), full paths to python and formatters (black, isort, pyflakes).
- No Agent tool or workflows unless asked.
- Scratch files in `~/Downloads/bba/claude`.
