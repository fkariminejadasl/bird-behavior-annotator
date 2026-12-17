# bird-behavior-annotator

Annotate bird accelerometer (IMU) data record by record, with a map, GPS plots
and video. A small web app that runs on your own computer.

**In development.** Done: the viewer with the map, read only (sessions 2-3).
Next: labeling; see [docs/status.md](docs/status.md).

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
terminal stops it. A dataset folder works too, in place of the CSV.

- `--port 8060`: another address, to run two apps side by side.
- `--no-browser`: do not open the browser.
- `--out` and `--classes`: as for `import`, below.

What the page shows, top to bottom:

| part | what it does |
|---|---|
| map (left) | the bird's track in the overview time. Each fix is coloured by the most common label of its burst; a dark ring: more labels; grey: none. Hover a fix: its labels as coloured blocks. Click it: the IMU window goes there. The thick line is where the bird was during the IMU window, the orange dot the cursor |
| info panel (right) | the moment at the cursor: time, fix, position, GT and pred labels |
| whole recording | the bird's whole recording, coloured by GT, else pred. The box is the time of the overview (1 day at first): drag it, or its edges |
| overview | GPS speed, altitude and activity in that time. The orange box is the IMU window: click or drag to move it |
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
| Colour (on the map) | colour the fixes by best (GT, else pred), GT or pred |
| Fit (on the map) | show the whole track |

The background maps need internet; without it the track still shows. A data
set without positions (as the goose file) has no map.

The browser remembers these settings, and where you were in each dataset.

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
- `--classes`: `gull` (default) or `goose`, the class set of the labels.
- `--force` imports again into an existing dataset folder. Label files in it
  are kept.
- `info` shows, per bird, the time range and the counts of records, fixes, GT
  and pred records; then the records per class.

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
| `dataset.json` | class set, sample rate, source file, counts |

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
