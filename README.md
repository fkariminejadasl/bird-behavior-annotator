# bird-behavior-annotator

Annotate bird accelerometer (IMU) data record by record, with a map, GPS plots
and video. A small web app that runs on your own computer.

**In development.** Done: the viewer with the map, labeling with export, many
birds at once, video (sessions 1-6), and Ornitela tag files read directly.
Next: for colleagues; see [docs/status.md](docs/status.md).

## Install

Python 3.10 or newer. In the repository folder:

```bash
pip install .
```

## Run the app

```bash
python -m bird_behavior_annotator data.csv
```

The first time, this converts the CSV into a dataset folder (see below); then
it opens the app in the browser, at `http://127.0.0.1:8050`. Ctrl+C in the
terminal stops it within a second or two ("The app stopped."), also while a
video is open; the same port can be used again at once. A dataset folder
works too, in place of the CSV.

- `--port 8060`: another address, to run two apps side by side.
- `--no-browser`: do not open the browser.
- `--out` and `--classes`: as for `import`, below.

What the page shows, top to bottom. Each part has a **?** button that
explains it.

| part | what it does |
|---|---|
| map (left) | the bird's track in the overview time. Each fix is coloured by the most common label of its burst; a dark ring: more labels; grey: none. Hover a fix: its labels as coloured blocks. Click it: the IMU window goes there. The thick line is where the bird was during the IMU window, the orange dot the cursor |
| info panel (right) | the moment at the cursor: time, fix, position, your label, GT and pred labels |
| whole recording | the bird's whole recording, coloured by your label, else GT, else pred; grey: no label; light: no records. The blue box is the time of the overview (1 day at first). Click: the box and the IMU window go there, the IMU plot centred on the click. Drag the box, or its edges; the mouse wheel over it makes it longer or shorter |
| overview | in the box's time: GPS speed, altitude (if the CSV has it) and movement: how much the acceleration changes within each second (the spread of x, y, z, in g), near 0 at rest, high when flapping or walking. The orange box is the IMU window. Click or drag: the IMU plot centred there |
| IMU window | x, y, z of 10 s of data, with the annotation, GT and pred lanes above (pred paler where the confidence is low). Gaps between bursts are drawn as 0.5 s, with a dashed line: time to the next burst, its speed and altitude |

| key or control | action |
|---|---|
| Left, Right | half a window back, on |
| Shift+Left, Shift+Right | previous, next burst |
| Space or Play | the cursor moves at clock speed |
| click the IMU plot | puts the cursor there |
| mouse wheel on the IMU plot, or 3-60 s buttons, or type | window length |
| Gaps squeezed / Real time | gaps drawn as 0.5 s, or in clock time |
| y fixed / y auto | y axis -2.5 to 2.5 g, or fit to the window |
| UTC / Local | times in UTC or Dutch time |
| Light, OSM, Satellite, NL aerial (on the map) | the background map. NL aerial: 8 cm aerial photos, Netherlands only |
| Colour (on the map) | colour the fixes by best (your label, else GT, else pred), annotation, GT or pred |
| Fit (on the map) | show the whole track; with all birds, all of them |
| one bird / all birds (on the map) | all birds: each bird where it was at the cursor time, coloured by the label of its last fix (if at most 30 min before); the focus bird has a black ring. Click a bird: it becomes the focus bird |
| Trail (on the map) | how much of each track to show, up to the cursor: none, 1 h, 6 h, 1 day (also before the overview's start), or the whole overview (also after the cursor). At first: the whole overview for one bird, 1 h for all birds |
| 1x, x60, x600, x3600 (next to Play) | play speed. 1x: the IMU data at clock speed. Faster: clock time, 60 to 3600 times faster; with all birds, the whole group moves on the map, and the IMU window follows |

The background maps need internet; without it the track still shows. A data
set without positions (as `brent_goose_starts.csv`) has no map; the goose tag
files have positions (see Import Ornitela tag files).

The browser remembers these settings, and where you were in each dataset.

## Label

The first time, the app asks your name. Your labels go to
`labels_<name>.sqlite` in the dataset folder, saved at each change, with a
history of every change (who, when, what).

1. Select records: drag over them in the IMU plot. Double-click: the whole
   burst. Shift+drag in the overview: a long stretch, many bursts at once.
   Snap `record` (default) selects whole records, `1 s` whole seconds.
2. Press a number key (0-9, as on the buttons of the Label bar), or click a
   button. The annotation lane shows the label. The number is the class code
   that goes into the export, as in the imported CSV: 2 is Soar.

| key or button | action |
|---|---|
| 0-9 | label the selection |
| Shift+0-9 | codes 10-19, for class sets with more classes (spoonbill) |
| Delete, Erase | erase the labels in the selection |
| G, Copy GT | the GT labels become yours in the selection (unlabeled where GT has none) |
| P, Copy pred | the same with the pred labels |
| Ctrl+Z, Undo | take back the last change; again for the one before |
| Esc | no selection |

A label is stored per run of records: it stops at a gap over 0.5 s and where
a new fix starts, as the GT bouts.

## Video

Put a `videos.csv` in the dataset folder, one row per video:

```
bird,file,start,offset
763,/home/me/videos/movie763_20130817_16535900.mp4,2013-08-17 16:53:59.00,0
```

| column | value |
|---|---|
| bird | the device |
| file | the video file: a full path, or one from the dataset folder |
| start | when the video starts, in the clock of the data (UTC), `YYYY-MM-DD HH:MM:SS[.ff]` |
| offset | seconds that line the video up with the data; 0 to start with |

When the bird at the cursor has a video at that time, it shows next to the
map, at the frame of the cursor time.

- Move the cursor (click, keys): the video goes to that moment.
- Space or Play: the video plays, and the cursor and the IMU plot follow it.
  Moving the video yourself moves the cursor too.
- -1 s, -0.1 s, +0.1 s, +1 s: move the video against the data until they
  agree (a flap you see at the flap in the IMU data). The offset is saved in
  `videos.csv` at each click.
- The buttons under the video list the bird's videos: click one to go there.

Browsers play MP4 (H.264) and WebM. Convert other videos once, with
[ffmpeg](https://ffmpeg.org): `ffmpeg -i in.avi -c:v libx264 -crf 23 -c:a aac
-movflags +faststart out.mp4`.

## Export

**Export...** in the Label bar, or on the command line:

```bash
python -m bird_behavior_annotator export data_dataset --annotator fatemeh --fill-gt
```

One row per record of the imported CSV, without header, your label in the
label column (-1: none):

- `--format starts` (default): 8 columns, as `starts.csv`, for training;
  `--format app`: 12 or 13 columns, as the CSV of bird-behavior-map.
- `--fill-gt`: where you did not label, the GT label.
- `--only-labeled`: leave out the rows without a label.
- `--out FILE`; by default `export_<name>_<format>.csv` in the dataset folder.
  `--annotator` is not needed when there is one label file.

Without your labels and with `--fill-gt`, the export gives back the rows of
the imported CSV (numbers with 6 decimals, speed in m/s).

## Import a CSV

```bash
python -m bird_behavior_annotator import data.csv
python -m bird_behavior_annotator import brent_goose_starts.csv --classes goose
python -m bird_behavior_annotator info data_dataset
```

- `import` converts the CSV once into a dataset folder, by default next to the
  CSV and named `data_dataset`; `--out` puts it elsewhere. The CSV is not
  changed. A 1.6 GB CSV takes 15-35 s, by the number of processor cores, and
  at most 2.3 GB of memory.
- `--classes`: `gull` (default), `goose` or `spoonbill`, the class set of the
  labels. Spoonbill: the codes of Lok et al. 2023 (1-16) and beg (17).
- `--force` imports again into an existing dataset folder. Label files in it
  are kept.
- `info` shows, per bird, the time range and the counts of records, fixes, GT
  and pred records; then the records per class.

## Import Ornitela tag files

The CSV exports of Ornitela tags are read as they are, one or more files at
once (several files need `--out`):

```bash
python -m bird_behavior_annotator import ACC_correct/*.csv --out ds_goose_tags \
    --classes goose --gt brent_goose_segments_v2.csv --gt-filter set=clean
```

| export | told apart by | x, y, z | burst |
|---|---|---|---|
| raw | `acc_x`, `UTC_timestamp` (ms) | counts, divided by the tag's counts per g | `SEN_ACC_20Hz_START` to the next start |
| calibrated | `x_g`, `UTC_datetime` (s) | g | the `SENSORS` rows of one second |

- x and y are swapped, to the axes the models learned (x = Ornitela y), as in
  bird-behavior.
- Counts per g: measured per tag from its still moments (as bird-behavior's
  calibration: 1044.0, 962.7 and 961.4 for the three geese), or given with
  `--scale 370389=962.7`.
- GPS fixes: those with a position (not 0, 0); speed km/h to m/s; altitude
  above sea level. A burst belongs to the fix nearest its first record, at
  most 5 s away; without one, it gets its own start as fix, without a
  position.
- Raw records keep the times the tag wrote. Where the tag wrote the second
  1 s late (the time steps back 880 or 950 ms, then on by about 1 s), the
  records get 1 s more: 1,668 records in the goose tags.
- `--gt FILE`: GT labels, a CSV with `device_id`, `time_utc` (ms) and `label`
  (class names or codes), matched to the records by tag and time. Where the
  tag wrote a time twice, the `x`, `y`, `z` columns, if there, pick the
  record. `--gt-filter COLUMN=VALUE` keeps only some rows, as `set=clean`.

## Input CSV

One row per record. A header line is allowed and skipped.

| column | value |
|---|---|
| 1 | device (the bird's tag) |
| 2 | fix time, UTC: `2013-05-28 10:02:50` or `2025-05-01T00:02:31Z` |
| 3 | index: the record's number in the fix, from 0 (-1 or empty: none) |
| 4 | GT label (ground truth), -1 for none |
| 5, 6, 7 | x, y, z, in g |
| 8 | GPS speed of the fix, m/s (km/h if the header says `km_h`) |
| 9, 10 | pred label (the model's) and its confidence, -1 for none |
| 11, 12 | latitude, longitude |
| 13 | altitude, m |

Columns 1-8 are the training file `starts.csv` of bird-behavior; 1-12 or 1-13
the CSV of bird-behavior-map. Record time = fix time + index / 20 s. Where the
index is missing, or starts at 0 more than once in a fix, the records are
taken in file order. A row repeated exactly is kept once.

## Dataset folder

| file | one row per |
|---|---|
| `records.parquet` | record: time, x, y, z, speed |
| `fixes.parquet` | fix: time, latitude, longitude, altitude, speed |
| `bursts.parquet` | burst (all records of one fix): first and last time |
| `seconds.parquet` | second with records: activity (spread of x, y, z) |
| `gt.parquet` | GT bout: start, end, label |
| `pred.parquet` | run of records with one pred label and confidence |
| `dataset.json` | class set, sample rate, source file(s), counts |
| `labels_<name>.sqlite` | your labels and their history (made by the app) |

Parquet is a compact table file; pandas reads it with `pd.read_parquet`. The
exact columns are in `bird_behavior_annotator/importer.py`.

## JavaScript libraries

Shipped in `bird_behavior_annotator/static/vendor/`, so no internet is needed:

| library | version | licence |
|---|---|---|
| [uPlot](https://github.com/leeoniya/uPlot) (plots) | 1.6.32 | MIT, in `vendor/uplot/LICENSE` |
| [MapLibre GL JS](https://github.com/maplibre/maplibre-gl-js) (map) | 6.22.0 | BSD-3-Clause, in `vendor/maplibre/LICENSE.txt` |

Background maps, from free tile services: Esri World Light Gray and World
Imagery, OpenStreetMap, PDOK Luchtfoto. Their credits show on the map.

## For developers

`pytest` runs all tests. With Chrome installed, `tests/test_browser.py` opens
the page in headless Chrome with `?selftest` at the end of the address: the
page presses keys and buttons itself and reports in the browser console
(`static/js/selftest.js`).
