"""Convert a CSV of IMU records, once, into a dataset folder of Parquet files.

The CSV has one row per record, in one of the two formats already in use:

    8 columns (starts.csv): device, date_time, index, gt_label, x, y, z, speed
    12 or 13 (birdapp):     the 8, then pred_label, confidence, latitude,
                            longitude [, altitude]

- date_time is the fix time in UTC, YYYY-MM-DD HH:MM:SS or ISO
  (2025-05-01T00:02:30Z). x, y, z in g, speed in m/s.
- A label of -1 means none. An index of -1, or empty, means none.
- A header line is skipped. If it names the speed in km/h (gps_km_h), the speed
  is divided by 3.6.
- Rows without a device or a time are skipped, and counted. A row repeated
  exactly (every column the same) is kept once, and counted: Simon's
  app_data.csv repeats 2.5 million of its 13.9 million rows.

Record time = fix time + index / 20 s. If a record of a fix has no index, or the
index starts at 0 more than once (it counts each segment of 20 records from 0),
the records of that fix are counted in file order instead.

The dataset folder, every file sorted by bird (device) and time:

    records.parquet  record: device, t, fix_t, idx, x, y, z, speed
    fixes.parquet    fix: device, t, lat, lon, alt, speed
    bursts.parquet   burst, all records of one fix:
                     device, t_start, t_end, n_records, fix_t
    seconds.parquet  second with records: device, t, n_records, activity
    gt.parquet       GT bout: device, t_start, t_end, label, n_records, fix_t
    pred.parquet     run of records with one pred label and confidence (one
                     segment, or more): device, t_start, t_end, label,
                     confidence, n_records, fix_t, model
    dataset.json     class set, sample rate, y range, source file, counts

- t_end is the last record's time + 50 ms, so 20 records last 1 s.
- A GT bout or pred run ends where the label or the fix changes, or at a gap:
  the next record more than 0.5 s later. (Shorter holes come from rounding,
  as in the goose file, where the index jumps by 2 now and then.)
- speed is kept per record too: in the goose file it changes within a fix.
- activity is the spread of x, y and z in that second:
  sqrt(var(x) + var(y) + var(z)), in g.
- The values are those of the CSV: latitude 0 and longitude 0 are kept.

DuckDB reads the CSV in a stream and spills to disk, so memory stays low.
"""

import json
import os
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

import duckdb

from bird_behavior_annotator import __version__, ornitela
from bird_behavior_annotator.classes import CLASS_SETS

SAMPLE_RATE = 20  # records per second
STEP_MS = 1000 // SAMPLE_RATE  # 50 ms from one record to the next
GAP_MS = 500  # a longer step from one record to the next is a gap
Y_RANGE = [-2.5, 2.5]  # g, the IMU y axis by default
FORMAT = 2  # version of the dataset folder layout (2: fix_t in gt and pred)
# DuckDB's memory cap; it spills to disk beyond. The 1.6 GB test CSV imports in
# 15 s on 24 threads (23 s with 1GB), 34 s on 4 threads (33 s with 1GB).
MEMORY_LIMIT = "2GB"

# CSV columns in order, with their DuckDB types
COLUMNS = [
    ("device", "BIGINT"),
    ("date_time", "VARCHAR"),
    ("idx", "BIGINT"),
    ("gt", "BIGINT"),
    ("x", "DOUBLE"),
    ("y", "DOUBLE"),
    ("z", "DOUBLE"),
    ("speed", "DOUBLE"),
    ("pred", "BIGINT"),
    ("conf", "DOUBLE"),
    ("lat", "DOUBLE"),
    ("lon", "DOUBLE"),
    ("alt", "DOUBLE"),
]
DATA_FILES = ["records", "fixes", "bursts", "seconds", "gt", "pred"]
TMP_DIR = ".import"  # inside the dataset folder, removed after the import


def sql_str(value) -> str:
    """A path or text as an SQL string literal."""
    return "'" + str(value).replace("'", "''") + "'"


def default_folder(csv_path: Path) -> Path:
    """The dataset folder of a CSV: next to it, <name>_dataset."""
    csv_path = Path(csv_path)
    return csv_path.with_name(f"{csv_path.stem}_dataset")


def _is_int(text: str) -> bool:
    try:
        int(text)
    except ValueError:
        return False
    return True


def sniff(csv_path: Path) -> dict:
    """Number of columns, header or not, and speed unit, from the first line."""
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        fields = [s.strip() for s in f.readline().strip().split(",")]
    n = len(fields)
    if n not in (8, 12, 13):
        raise ValueError(
            f"{csv_path}: expected 8, 12 or 13 columns, found {n} in the first line"
        )
    header = not _is_int(fields[0])
    km_h = header and "km" in fields[7].lower()
    return {
        "columns": n,
        "header": header,
        "speed_unit": "km/h" if km_h else "m/s",
    }


def _runs(src: str, label: str, keys: list[str], extra: str) -> str:
    """SQL: runs of records of one fix with the same keys and no gap."""
    changed = " OR ".join(
        f"lag({k}) OVER w IS DISTINCT FROM {k}" for k in keys + ["fix_t"]
    )
    return f"""
        WITH s AS (
            SELECT device, t, row, fix_t, {", ".join(keys)},
                CASE WHEN {changed}
                    OR t - lag(t) OVER w > INTERVAL {GAP_MS} MILLISECOND
                THEN 1 ELSE 0 END AS new
            FROM {src}
            WINDOW w AS (PARTITION BY device ORDER BY t, row)
        ), r AS (
            SELECT *, sum(new) OVER (
                PARTITION BY device ORDER BY t, row ROWS UNBOUNDED PRECEDING
            ) AS run
            FROM s
        )
        SELECT device, min(t) AS t_start,
            max(t) + INTERVAL {STEP_MS} MILLISECOND AS t_end,
            any_value({label}) AS label, {extra}count(*) AS n_records,
            any_value(fix_t) AS fix_t
        FROM r WHERE {label} >= 0
        GROUP BY device, run
        ORDER BY device, t_start
    """


def _read_csv(con, csv_path: Path, source: dict, tmp: Path, log):
    """Write tmp/all.parquet, the records sorted by bird and time. Returns its
    path, the fixes query (None: from the records), and counts of the rows."""
    columns = COLUMNS[: source["columns"]]
    types = ", ".join(f"{sql_str(c)}: {sql_str(t)}" for c, t in columns)
    read = (
        f"read_csv({sql_str(csv_path)}, header = {source['header']}, delim = ',',"
        f" auto_detect = false, columns = {{{types}}})"
    )
    raw = tmp / "raw.parquet"
    log("Reading the CSV ...")
    con.execute(f"COPY (SELECT * FROM {read}) TO {sql_str(raw)} (FORMAT parquet)")

    # Columns missing from the CSV are empty (NULL)
    present = {c for c, _ in columns}

    def column(name, sql_type):
        if name not in present:
            return f"NULL::{sql_type} AS {name}"
        if name == "speed" and source["speed_unit"] == "km/h":
            return "speed / 3.6 AS speed"
        return name

    select = ", ".join(column(c, t) for c, t in COLUMNS)
    # row: the file order, as DuckDB writes the rows in the order it reads them
    con.execute(f"""CREATE VIEW raw AS
        SELECT {select}, file_row_number AS row
        FROM read_parquet({sql_str(raw)}, file_row_number = true)""")
    rows, skipped = con.execute(
        "SELECT count(*), count(*) FILTER (WHERE device IS NULL OR date_time IS NULL)"
        " FROM raw"
    ).fetchone()
    every_column = ", ".join(c for c, _ in COLUMNS)

    log("Sorting the records by bird and time ...")
    every = tmp / "all.parquet"
    con.execute(f"""COPY (
        WITH u AS (
            SELECT * FROM raw WHERE device IS NOT NULL AND date_time IS NOT NULL
            -- a row repeated exactly is kept once
            QUALIFY row_number() OVER (
                PARTITION BY {every_column} ORDER BY row) = 1
        ), a AS (
            SELECT *, CASE WHEN idx >= 0 THEN idx END AS idx_ok,
                CAST(replace(replace(trim(date_time), 'T', ' '), 'Z', '')
                     AS TIMESTAMP) AS fix_t
            FROM u
        ), b AS (
            -- pos: place in the fix, in file order. by_idx: the fix's records
            -- all have an index, and 0 at most once
            SELECT *, row_number() OVER (
                PARTITION BY device, fix_t ORDER BY row) - 1 AS pos,
                bool_and(idx_ok IS NOT NULL) OVER w
                AND sum(CASE WHEN idx_ok = 0 THEN 1 ELSE 0 END) OVER w <= 1
                AS by_idx
            FROM a WINDOW w AS (PARTITION BY device, fix_t)
        )
        SELECT device,
            fix_t + to_milliseconds(
                {STEP_MS} * CASE WHEN by_idx THEN idx_ok ELSE pos END
            ) AS t,
            fix_t, idx, gt, x, y, z, speed, pred, conf, lat, lon, alt, row
        FROM b ORDER BY device, t, row
        ) TO {sql_str(every)} (FORMAT parquet)""")
    raw.unlink()
    (kept,) = con.execute(f"SELECT count(*) FROM {sql_str(every)}").fetchone()
    counts = {
        "rows": rows,
        "rows_skipped": skipped,
        "rows_repeated": rows - skipped - kept,
    }
    return every, None, counts


def _write(con, every: Path, fixes: str | None, tmp: Path, log) -> None:
    """Write the data files into tmp from the sorted records (all.parquet);
    the fixes from the records, or from a query of their own."""
    con.execute(f"CREATE VIEW every AS SELECT * FROM read_parquet({sql_str(every)})")
    queries = {
        "records": "SELECT device, t, fix_t, idx, x, y, z, speed FROM every",
        "fixes": """
            SELECT device, fix_t AS t, first(lat ORDER BY row) AS lat,
                first(lon ORDER BY row) AS lon, first(alt ORDER BY row) AS alt,
                first(speed ORDER BY row) AS speed
            FROM every GROUP BY device, fix_t ORDER BY device, t""",
        "bursts": f"""
            SELECT device, min(t) AS t_start,
                max(t) + INTERVAL {STEP_MS} MILLISECOND AS t_end,
                count(*) AS n_records, fix_t
            FROM every GROUP BY device, fix_t ORDER BY device, t_start""",
        "seconds": """
            SELECT device, date_trunc('second', t) AS t, count(*) AS n_records,
                sqrt(var_pop(x) + var_pop(y) + var_pop(z)) AS activity
            FROM every GROUP BY device, date_trunc('second', t)
            ORDER BY device, t""",
        "gt": _runs("every", "gt", ["gt"], ""),
        "pred": _runs(
            "every",
            "pred",
            ["pred", "conf"],
            "any_value(conf) AS confidence, ",
        ),
    }
    if fixes is not None:
        queries["fixes"] = fixes
    for name, query in queries.items():
        log(f"Writing {name}.parquet ...")
        if name == "pred":
            query = f"SELECT *, 'csv' AS model FROM ({query})"
        con.execute(
            f"COPY ({query}) TO {sql_str(tmp / f'{name}.parquet')}"
            " (FORMAT parquet, COMPRESSION zstd)"
        )


def _counts(con, folder: Path) -> dict:
    def one(sql):
        return con.execute(sql).fetchone()[0]

    def f(name):
        return sql_str(folder / f"{name}.parquet")

    return {
        "birds": one(f"SELECT count(DISTINCT device) FROM {f('bursts')}"),
        "records": one(f"SELECT count(*) FROM {f('records')}"),
        "fixes": one(f"SELECT count(*) FROM {f('fixes')}"),
        "fixes_with_position": one(
            f"SELECT count(*) FROM {f('fixes')}"
            " WHERE lat IS NOT NULL AND lon IS NOT NULL AND NOT (lat = 0 AND lon = 0)"
        ),
        "bursts": one(f"SELECT count(*) FROM {f('bursts')}"),
        "seconds": one(f"SELECT count(*) FROM {f('seconds')}"),
        "gt_bouts": one(f"SELECT count(*) FROM {f('gt')}"),
        "gt_records": one(f"SELECT coalesce(sum(n_records), 0) FROM {f('gt')}"),
        "pred_runs": one(f"SELECT count(*) FROM {f('pred')}"),
        "pred_records": one(f"SELECT coalesce(sum(n_records), 0) FROM {f('pred')}"),
    }


def _utc(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )


def import_csv(
    csv_path,
    folder: Path | None = None,
    classes: str = "gull",
    force: bool = False,
    log=print,
    scales: dict | None = None,
    gt: Path | None = None,
    gt_filter: str | None = None,
) -> dict:
    """Convert a CSV, or Ornitela tag files (one path or a list), into a dataset
    folder. Returns the content of dataset.json.

    An existing dataset is imported again only with force; its label files and
    any other file not written here are kept. For Ornitela files: scales,
    {device: counts per g}, and the GT labels (gt, gt_filter): see ornitela.py.
    """
    paths = [
        Path(p).resolve()
        for p in (csv_path if isinstance(csv_path, list) else [csv_path])
    ]
    csv_path = paths[0]
    ornitela_kind = ornitela.kind_of(csv_path)
    if len(paths) > 1 and not ornitela_kind:
        raise ValueError(
            "several files: only Ornitela tag files can be imported together"
        )
    if len(paths) > 1 and not folder:
        raise ValueError("several files: give the dataset folder with --out")
    if (scales or gt) and not ornitela_kind:
        raise ValueError("--scale and --gt are for Ornitela tag files")
    folder = Path(folder) if folder else default_folder(csv_path)
    if classes not in CLASS_SETS:
        raise ValueError(f"unknown class set {classes}; known: {sorted(CLASS_SETS)}")
    if (folder / "dataset.json").exists() and not force:
        raise FileExistsError(
            f"{folder} holds a dataset already. To import again, give --force"
            " (label files are kept)."
        )
    if not ornitela_kind:
        source = sniff(csv_path)
        if source["speed_unit"] == "km/h":
            log("The header gives the speed in km/h: divided by 3.6, to m/s.")
    start = time.time()
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / TMP_DIR
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    try:
        con = duckdb.connect()
        con.execute(f"SET temp_directory = {sql_str(tmp / 'duckdb')}")
        con.execute(f"SET memory_limit = {sql_str(MEMORY_LIMIT)}")
        con.execute("SET preserve_insertion_order = true")
        if ornitela_kind:
            every, fixes, rows, source = ornitela.read(
                con, paths, tmp, CLASS_SETS[classes], log, scales, gt, gt_filter
            )
        else:
            every, fixes, rows = _read_csv(con, csv_path, source, tmp, log)
        _write(con, every, fixes, tmp, log)
        counts = {**rows, **_counts(con, tmp)}
        con.close()
        stat = csv_path.stat()
        meta = {
            "format": FORMAT,
            "app_version": __version__,
            "classes": classes,
            "sample_rate": SAMPLE_RATE,
            "y_range": Y_RANGE,
            "source": {
                "path": str(csv_path),
                "size": stat.st_size,
                "modified": _utc(stat.st_mtime),
                **source,
            },
            "imported": _utc(time.time()),
            "import_seconds": round(time.time() - start, 1),
            "counts": counts,
        }
        (tmp / "dataset.json").write_text(json.dumps(meta, indent=2) + "\n")
        # Move into place; dataset.json last, so it marks a whole dataset
        for name in DATA_FILES:
            os.replace(tmp / f"{name}.parquet", folder / f"{name}.parquet")
        os.replace(tmp / "dataset.json", folder / "dataset.json")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    c = counts
    log(
        f"Done in {meta['import_seconds']:g} s: {c['records']:,} records,"
        f" {c['fixes']:,} fixes ({c['fixes_with_position']:,} with a position),"
        f" {c['birds']} bird(s), {c['gt_bouts']:,} GT bouts, {c['pred_runs']:,}"
        f" pred runs, in {folder}"
    )
    if c["rows_skipped"]:
        log(f"{c['rows_skipped']:,} rows skipped: no device or no time.")
    if c["rows_repeated"]:
        log(f"{c['rows_repeated']:,} rows repeated exactly: each kept once.")
    return meta
