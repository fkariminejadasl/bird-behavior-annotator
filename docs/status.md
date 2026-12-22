# Status

## Done

- Session 0 (2026-12-17): the repo with `git init` (branch `main`), the design
  in `docs/design.md`, `CLAUDE.md`, this file, `.gitignore`, and the conda
  env `bba` with Python 3.15.3 and no packages yet.
- Design changed after review: three label lanes (annotation, editable; GT
  and pred, read only), and the IMU window is 10 s by default, adjustable per
  person; the 1-day overview is only for the map track and GPS plots.
- Session 1 (2026-12-17), data:
  - `pyproject.toml`; in env `bba`: duckdb 2.0.1, pyarrow 26.0.1, pandas
    3.1.2, fastapi 0.168.1, uvicorn 0.58.0; pytest, black, isort, pyflakes
    (the `test` extra). `requires-python >= 3.10`, as birdapp.
  - `python -m bird_behavior_annotator import` and `info`; `README.md`.
  - 16 tests. Counts per bird and per burst as pandas finds them in the CSV,
    and the CSV rows rebuilt from the dataset folder equal the CSV rows, for
    the first three test files: the import loses nothing.
  - Design changes (in `docs/design.md`, Data): speed kept per record too (the
    goose file changes it within a fix); a burst is all records of one fix;
    rows repeated exactly are kept once; bouts and pred runs end at a gap over
    0.5 s.

Imports (24 cores; DuckDB capped at 2 GB):

| test file | CSV rows | records | fixes | GT bouts | pred runs | time |
|---|---|---|---|---|---|---|
| `6004_gull.csv` | 4,300 | 4,300 | 93 | 0 | 215 | 0.1 s |
| `starts_gimu_behavior.csv` | 86,760 | 86,760 | 1,822 | 1,955 | 4,338 | 0.4 s |
| `brent_goose_starts.csv` | 334,840 | 334,840 | 31 | 6,199 | 0 | 0.6 s |
| `simon/app_data.csv`, 1.6 GB | 13,925,131 | 11,441,908 | 1,017,209 | 0 | 1,017,207 | 15 s |

- `app_data.csv`: peak memory 2.3 GB (`/usr/bin/time -v`); on 4 threads 34 s.
  Dataset folder 122 MB. A 10 s IMU window query: median 11 ms, slowest 15 ms
  over 199 random windows; the first query 96 ms (reads the file layout).

- Session 2 (2026-12-17), viewer, read only:
  - `python -m bird_behavior_annotator data.csv` imports on the first run,
    then serves the page at `http://127.0.0.1:8050` and opens the browser.
    `server.py` (FastAPI), queries in `dataset.py`, the page in `static/`
    with uPlot 1.6.32 (MIT) in `static/vendor/uplot/`.
  - On the page: bird choice; navigator (whole recording, box = overview,
    1 day at first); overview (speed, altitude if the CSV has it, activity;
    box = IMU window, click or drag); IMU window (10 s, buttons 3-60 s, typed,
    mouse wheel; gaps squeezed to 0.5 s or real time; y fixed or auto;
    annotation, GT and pred lanes; dividers with gap, speed, altitude);
    cursor and info panel; keys Left/Right, Shift+Left/Right, Space (play);
    UTC or Dutch time. Settings and the last place kept in the browser.
  - 24 tests. New: window, seek, bursts, overview, navigator, downsampling
    above 20,000 records, the server, the run command, and the page in
    headless Chrome (`?selftest`: 15 checks of keys, buttons and mouse).
    Checked on the four test files, with screenshots.
  - Large file, bird 243365 (124k fixes): a 10 s window 62-73 ms (it spans
    6 h of clock time), overview of the whole 3 months 35 ms, navigator 26 ms.

- Session 3 (2026-12-17), map:
  - MapLibre GL JS 6.22.0 (BSD-3-Clause) in `static/vendor/maplibre/`.
  - The focus bird's track over the overview time; each fix coloured by
    the most common label of its burst, a dark ring for more than one label,
    grey for none; colour by best (GT, else pred), GT or pred. Hover: the
    burst's labels as coloured blocks. Click a fix: the IMU window goes there.
  - The IMU window's path: each record's position, interpolated between fixes
    (`Dataset.positions`), drawn thick and coloured by label; the cursor as an
    orange dot, which the map follows. Info panel: the position at the cursor.
  - Basemaps: Light (Esri World Light Gray), OSM, Satellite (Esri), NL aerial
    (PDOK, URL checked). CARTO Positron, planned, now needs an API key.
  - No positions (goose): the map says so. No WebGL: the map says so.
  - 26 tests; the browser self-test now also clicks a fix on the map,
    reads a hover, switches colour and basemap (headless Chrome with
    software WebGL). Screenshots checked on the four test files.

- Session 4 (2026-12-21), annotation:
  - `labels.py`: `labels_<name>.sqlite` per annotator, with `labels` (one row
    per run of records with one label) and `edits` (the history; each change
    stores what it replaced, so undo goes back one change at a time).
  - On the page: the name asked once (kept in the browser, shown in the
    header, can be changed); select by drag on the IMU plot (whole records,
    or whole seconds), double-click (the burst), Shift+drag on the overview
    (a long stretch); label keys 0-9 and buttons with the class colours;
    Delete, G (copy GT), P (copy pred), Ctrl+Z, Esc; a status line says what
    was saved. The annotation lane, info panel, navigator and map show the
    labels; the map can colour by annotation.
  - `export.py` and `python -m bird_behavior_annotator export`, and an Export
    button: starts (8 columns) or app (12-13) format, fill with GT, only
    labeled rows. Without labels and with fill, it gives back the rows of the
    imported CSV (checked on the three test files).
  - Dataset layout version 2: GT and pred runs know their fix (`fix_t`), so
    the export matches each record to one run, also where bursts overlap.
    A version 1 folder says to import again with `--force`.
  - 41 tests (new: labels, export, the server's labeling calls; the browser
    self-test now drags, labels, undoes, copies pred or GT, erases, exports).
  - Large file, bird 243365: labeling 10 s or a whole day (2,037 records,
    194 runs) 21-22 ms; undo 22 ms; map track of 3 months with labels 118 ms;
    export of all 11,441,908 records 11 s, at most 2.4 GB of memory.
  - After the user's test (2026-12-21): the label keys are now the class
    codes, 0-9 (they were 1-9, 0: the button "3 Soar" was written as 2 in
    the export, which looked wrong); the info panel shows code and name. The
    overview's time labels show seconds when it spans minutes (all read
    "00:00" before). A navigator box only a few pixels wide (1 day of a
    2-year recording) is moved when grabbed, no longer shrunk by mistake;
    the mouse wheel over the navigator makes the box longer or shorter.

- Session 5 (2026-12-21), many birds:
  - Map: one bird or all birds. All birds: each bird where it was at the
    cursor time, coloured by the label of its last fix (if at most 30 min
    before), the focus bird with a black ring, each with its trail; hover a
    bird for its number and label, click it to make it the focus bird; Fit
    shows them all.
  - Trail: none, 1 h, 6 h, 1 day or the whole overview, kept per mode (at
    first: whole overview for one bird, 1 h for all birds).
  - Play speed 1x (the IMU data, as before), x60, x600, x3600 (clock time;
    the map moves, the IMU window follows). The info panel says when the
    cursor is between bursts.
  - `Dataset.population` and `/api/population`; `fix_labels` now serves the
    track of one bird and the fixes of all birds.
  - 42 tests; the browser self-test now switches to all birds, changes the
    trail, plays at x3600 and clicks another bird. On Simon's file: 15 birds
    at the cursor time, x3600 moved the cursor 88 min in 1.5 s, a click on
    another bird made it the focus bird.

- Before session 6 (2026-12-21), after the user's questions:
  - A click on the navigator or the overview centres the IMU window on that
    moment (`center` in `/api/window`); before, it was the window's start.
  - "activity" is called "movement" on the page; a colour legend for the
    navigator and the overview; a "?" on each part opens an explanation
    (`static/js/help.js`).
  - Spoonbill videos: the dataset is Lok et al., NIOZ, DOI
    10.25850/nioz/7b.b.yd, CC-BY: 10 videos, 3.6 GB (bird and start-end time
    in each name). The link in bird-behavior `docs/descriptions.md`
    (doi.nioz.nl/dataset/7bbyd) is wrong. Downloaded the two smallest, bird
    763 on 2013-08-17 (62.9 and 72.1 MB, H.264, 720x404, 433 s and 511 s), to
    `~/Downloads/bird/data/spoonbill/videos/`. `video_annotated_data.csv`
    holds these birds and dates, with each record's time on its video.
  - Data with GPS height (13 columns): `final/starts_gimu_behavior2.csv`
    (= `starts_gimu_behavior.csv` + altitude; `..3.csv` is the same file) and
    in `simon/`: `simon_merged*.csv`, `rose_*.csv`. Imported to the scratch
    folder as `ds_starts_alt` and `ds_simon_alt` (from `simon_merged2.csv`:
    13,192,980 records, 541,885 fixes, no repeated rows, no fix at 0, 0: a
    cleaner file for the same 15 gulls than `app_data.csv`).
  - 43 tests.

- Session 6 (2026-12-22), video:
  - `videos.py` and `videos.csv` (bird, file, start, offset); `/api/videos`,
    `/video/<id>` (Range requests, so the browser can jump), and saving the
    offset; `static/js/video.js`, the video panel.
  - The cursor sets the frame; Space or Play plays the video and the cursor
    and IMU window follow; moving the video moves the cursor; -1/-0.1/+0.1/+1
    s move the video against the data and save the offset.
  - A spoonbill class set (codes 1-17, keys 1-9 and Shift+0-7); class sets
    may leave codes out and go past 9.
  - The overview keeps the cursor in view (it kept the window's start, which
    can be days earlier when a gap is squeezed); the info panel says "between
    bursts" in a gap.
  - Spoonbill test data: `video_annotated_data.csv` (Lok et al., 690 fixes, 5
    birds) turned into the 8-column format in the scratch folder
    (`spoonbill/spoonbill_video_8col.csv`) and imported as `ds_spoonbill`,
    with a `videos.csv` for the two downloaded videos of bird 763.
  - 47 tests (new: videos.csv, MP4 length, offset, Range; the browser
    self-test on the spoonbill video: frame at the cursor, offset buttons,
    the cursor following the video and a played video).
  - `pyproject.toml`: `starlette>=0.39`, for the Range requests.

- Ornitela tag files (2026-12-22, brought forward from session 8, for the
  geese with positions and altitude; the user chose the clean label set as
  GT):
  - `ornitela.py`: raw (counts) and calibrated (g) exports, one or more files;
    `import FILE ... --out`, `--scale DEVICE=COUNTS`, `--gt FILE`,
    `--gt-filter COLUMN=VALUE`; `info` lists the files, scales and GT file.
  - Goose class 10, Sitting (Shift+0): a clean label.
  - The three goose tags (`ds_goose_tags` in the scratch folder): 1,333,052
    records (all ACC rows), 3,377 bursts, 3,383 fixes (3,343 with a
    position; 40 bursts have no GPS fix within 5 s), import 2 s. Counts per
    g 1044.0, 962.6 and 961.4 (bird-behavior: 1044.0, 962.7, 961.4). GT:
    56,300 records, each label as many as in the clean set; x, y, z equal to
    the segments file within 0.000002 g.
  - The tags write the second 1 s late now and then (139 times, 1,668
    records in the 2025 tags): corrected. In the segments file 216 clean
    and 570 transition records sit at such a written time, in 31 and 84
    segments; there the file's order by time mixes the two seconds.
  - The self-test finds a labeled burst when the start has none; it waits for
    the video with requests to the app (the headless clock ran ahead of the
    loading, so the video check failed now and then); the offset check works
    from any offset.
  - 56 tests (new: Ornitela raw and calibrated, late seconds, scales, GT by
    time and by x, y, z, several files, the command line, the three geese).

- Stopping the app (2026-12-22, reported by the user: Ctrl+C did nothing,
  or the next start said the port was in use):
  - A browser showing a video keeps its download open; uvicorn waited for it
    without end, and with Python 3.12 or newer a second Ctrl+C hung too. Now
    it waits at most 1 s (`STOP_WAIT_S`), hides the error of the cut
    download, and prints "The app stopped."
  - The port check refused a port for up to a minute after a stop, while the
    closed connections waited (TIME_WAIT). It now reuses the port as
    uvicorn does (`SO_REUSEADDR`; not on Windows).
  - 58 tests (new: the port after a stop; Ctrl+C with a video download open,
    then a start on the same port). Both fail on the old code.

- Map trail of one bird (2026-12-22, reported by the user: the 1-day trail
  looked short, and grew only after a click in the navigator): the map had
  the fixes of the overview only, so a trail reached back no further than
  the overview's start (2.4 h, at the cursor's usual place). The map now
  also fetches the trail's length before the overview, and again when the
  trail changes. Self-test check: 327 fixes drawn of 327 in the day (before:
  29); Simon's and the geese's data.
  - Then, asked by the user: one bird, the overview's track after the
    cursor is drawn faded (a click on a fix hides nothing); all birds, a
    bird with a fix in its trail but none within 30 min is drawn at its
    last fix as last seen (white dot, grey ring). README has a new section,
    The map, with all its rules; the map's ? help says the same.
  - Self-test: faded fixes 385 of 385 after the cursor; no trail, no track;
    last seen at the last fix 2 h after a bird's last record; the
    last-seen rule on every bird drawn; hover a last-seen bird. Server test:
    last seen and left out. Headless Chrome draws the map late: the
    self-test now draws it itself (`map.redraw()`) before it clicks or
    hovers, which also steadies the older click-a-fix check.
  - Positions of records, checked: between two fixes at most 30 min apart
    for 100% of Simon's records (5 birds checked), 97.8% of the geese's and
    87.7% of the starts file's; no position for 2.0% of the geese's (bursts
    without a fix within 5 s).

## Next

- Session 7, colleagues: INSTALL.md (Windows, macOS, Linux), a read-only lane
  for another annotator's file, jump to the next disagreement, low confidence
  or unlabeled. Session 8: the database read directly, `predict` with the
  model.
- First: the user's questions about the app.

## Open points

- On GitHub: fkariminejadasl/bird-behavior-annotator, branch main.
- Tested only on Python 3.15 with the newest packages. On Python 3.10, pip
  takes older versions (the newest need 3.11 or 3.12).
- Simon's `app_data.csv` is a poor file (decided 2026-12-17): it is used only
  to test size and speed, and its faults are not handled further. As found:
  2,483,223 rows repeated exactly (kept once); one record per burst without
  an index, 472,967 times in a second of its own just before the burst, so
  it shows as a 1-record burst; 116 bursts overlap the next one.
- Fixes at latitude 0 and longitude 0 (664 in Simon's file) are kept in the
  dataset, and left out of the map and of the positions.
- The importer takes columns by position: a CSV with a header in another
  order (as Lok's `video_annotated_data.csv`, 12 columns) would be read
  wrongly as the birdapp format. Converted by hand for now.
- Dataset folders made before 2026-12-21 (layout 1) must be imported again,
  with `--force`; label files are kept. All in the scratch folder are done.
- Headless Chrome runs no animation frames, so the self-test cannot drive
  uPlot's own drag; it hands the drag range to the page instead. A real drag
  is to be tried by hand.
- Map: a track over 3 months of the busiest bird of Simon's file is 124k
  fixes, 6.3 MB, 0.5 s from the server. Fine now; thin it out if it gets slow.
- Map tiles are free services, used without a key: Esri (light, satellite),
  OpenStreetMap, PDOK. They may change their terms, as CARTO did.
- The page was checked in Chrome only (headless). Firefox, Safari and Edge
  are to be tried by the user and colleagues.
- Goose file: 6,199 GT bouts, most of 20-80 records; that is what the file
  holds (gaps over 0.5 s between them).
- Stopping was checked on Linux only; on Windows, Ctrl+C and ports behave
  differently, to try with colleagues.
- The self-test is made for headless Chrome's fast clock. Run at real speed,
  one check failed once: after a click the cursor was 282 ms from the
  clicked moment. Not looked into.
- Ornitela: the fix tolerance (5 s) and the late-second rule were set on the
  three goose tags; other tags may need other values. Calibrated exports were
  tried on one small file (bird-behavior-map's example).
- Ornitela export: the date_time column is the fix time and the index runs
  over the whole burst (up to 11,004 records), so bursts are not cut into
  segments of 20 records as bird-behavior's training files are.
