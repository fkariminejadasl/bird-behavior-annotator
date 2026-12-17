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

## Next

- Session 2, viewer: time. See the session table in `docs/design.md`.

## Open points

- On GitHub: fkariminejadasl/bird-behavior-annotator, branch main.
- No example video yet (needed for session 6).
- The PDOK aerial photo tile URL is to be checked in session 3.
- Tested only on Python 3.15 with the newest packages. On Python 3.10, pip
  takes older versions (the newest need 3.11 or 3.12).
- Simon's `app_data.csv` is a poor file (decided 2026-12-17): it is used only
  to test size and speed, and its faults are not handled further. As found:
  2,483,223 rows repeated exactly (kept once); one record per burst without
  an index, 472,967 times in a second of its own just before the burst, so
  it shows as a 1-record burst; 116 bursts overlap the next one.
- Fixes at latitude 0 and longitude 0 (664 in Simon's file) are kept in the
  dataset; the map (session 3) must skip them.
- Goose file: 6,199 GT bouts, most of 20-80 records; that is what the file
  holds (gaps over 0.5 s between them).
