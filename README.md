# bird-behavior-annotator

Annotate bird accelerometer (IMU) data record by record, with a map, GPS plots
and video. A small web app that runs on your own computer.

**In development.** Done: turning a CSV into a dataset folder, and `info`.
The app itself comes next; see [docs/status.md](docs/status.md).

## Install

Python 3.10 or newer. In the repository folder:

```bash
pip install .
```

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
