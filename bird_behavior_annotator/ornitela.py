"""Read Ornitela tag files: CSV exports with GPS rows and accelerometer rows.

Two kinds, told apart by their columns:

    raw         acc_x, acc_y, acc_z in counts, UTC_timestamp to the ms; a burst
                runs from a SEN_ACC_20Hz_START row to the next
    calibrated  x_g, y_g, z_g in g, UTC_datetime to the s; rows SENSORS; a
                burst is the rows of one tag in one second

The rules of bird-behavior (docs/methods.md, Ornitela data, and
scripts/data/prepare_brent_goose_data.py), with some changes for annotation:

- Raw counts to g: one scale per tag, the median length of the acceleration
  at still moments (behavior/data.py::acc_calibrate, scale_only), or a scale
  given with --scale.
- x and y are swapped, to the UvA-BiTS axes the models learned.
- GPS fixes with a position (not latitude 0 and longitude 0); speed from km/h
  to m/s; altitude above sea level.
- Each burst takes the GPS fix nearest its first record, at most 5 s away, and
  its records belong to that fix. (The goose tags fix 2.05 s before a burst;
  bird-behavior allows 2 s, for the calibrated files.) A burst without such a
  fix keeps its own start as fix, without a position, instead of being
  dropped.
- Record times: raw, as the tag wrote them (a missing record shows as a step of
  100 ms or more); calibrated, the second + 50 ms per record.
- Raw: the tag's clock sometimes writes the second late. Its milliseconds
  start again at 0, the second does not go up: the time steps back by 880 or
  950 ms, and ahead by about 1 s some records later (139 times in the 2025
  goose tags). Those records get 1 s more: time_tag is what the tag wrote.
- All records are kept: bursts are not cut to whole segments of 20 records.
- GT labels (optional): a CSV with device_id, time_utc and label (class names
  or codes), matched to the records by tag and time, to the ms. Where the tag
  wrote a time twice, its x, y and z columns, if there, pick the record.
"""

import csv
from pathlib import Path

import numpy as np
import pandas as pd

FIX_TOLERANCE_MS = 5000
STATIC_WINDOW = 40  # records: 2 s at 20 Hz, as bird-behavior
STATIC_QUANTILE = 0.10

# Checked in this order: a calibrated export can have the raw counts too
KINDS = {
    "calibrated": {
        "time": "UTC_datetime",
        "alt": "Altitude_m",
        "speed": "speed_km_h",
        "xyz": ["x_g", "y_g", "z_g"],
    },
    "raw": {
        "time": "UTC_timestamp",
        "alt": "MSL_altitude_m",
        "speed": "speed_km/h",
        "xyz": ["acc_x", "acc_y", "acc_z"],
    },
}


def header(path: Path) -> list[str]:
    with open(path, newline="", encoding="utf-8-sig") as f:
        return [c.strip() for c in next(csv.reader(f), [])]


def kind_of(path: Path) -> str | None:
    """raw or calibrated for an Ornitela export; None for another CSV."""
    h = set(header(path))
    if "datatype" not in h or "device_id" not in h:
        return None
    for kind, cols in KINDS.items():
        if set(cols["xyz"]) <= h and cols["time"] in h:
            return kind
    return None


def still_scale(x, y, z) -> float:
    """Counts per g: the median length of the acceleration where the tag is
    still (bird-behavior acc_calibrate, scale_only, at 20 Hz). x, y, z in time
    order."""
    x, y, z = (np.asarray(v, dtype=np.float64) for v in (x, y, z))
    m = np.sqrt(x**2 + y**2 + z**2)
    jerk = np.concatenate([[np.nan], np.abs(np.diff(m))])
    half = STATIC_WINDOW // 2
    sd_m = pd.Series(m).rolling(STATIC_WINDOW).std().shift(-half).to_numpy()
    sd_j = pd.Series(jerk).rolling(STATIC_WINDOW).std().shift(-half).to_numpy()
    if not np.isfinite(sd_m).any() or not np.isfinite(sd_j).any():
        return float(np.nanmedian(m))
    still = (sd_m <= np.nanquantile(sd_m, STATIC_QUANTILE)) & (
        sd_j <= np.nanquantile(sd_j, STATIC_QUANTILE)
    )
    still &= np.isfinite(m)
    return float(np.median(m[still])) if still.any() else float(np.nanmedian(m))


def read(con, files, tmp: Path, classes, log, scales=None, gt=None, gt_filter=None):
    """Write tmp/all.parquet, the records as the CSV importer makes them, and
    tmp/gps.parquet, the fixes. Returns what to put in dataset.json."""
    from bird_behavior_annotator.importer import STEP_MS, sql_str

    files = [Path(f).resolve() for f in files]
    kinds = {kind_of(f) for f in files}
    if len(kinds) != 1 or None in kinds:
        raise ValueError("give Ornitela exports of one kind (raw or calibrated)")
    kind = kinds.pop()
    cols = KINDS[kind]
    names = set(header(files[0]))

    def num(column, alias):
        if column not in names:
            return f"NULL::DOUBLE AS {alias}"
        return f'TRY_CAST("{column}" AS DOUBLE) AS {alias}'

    listed = "[" + ", ".join(sql_str(f) for f in files) + "]"
    raw = tmp / "raw.parquet"
    log(f"Reading {len(files)} Ornitela file(s), {kind} ...")
    con.execute(f"""COPY (
        SELECT TRY_CAST(device_id AS BIGINT) AS device,
            TRY_CAST(replace(replace(trim("{cols['time']}"), 'T', ' '), 'Z', '')
                AS TIMESTAMP) AS time,
            trim(datatype) AS datatype,
            {num('Latitude', 'lat')}, {num('Longitude', 'lon')},
            {num(cols['alt'], 'alt')}, {num(cols['speed'], 'kmh')},
            {num(cols['xyz'][0], 'ax')}, {num(cols['xyz'][1], 'ay')},
            {num(cols['xyz'][2], 'az')}
        FROM read_csv({listed}, header = true, union_by_name = true,
                      all_varchar = true)
        ) TO {sql_str(raw)} (FORMAT parquet)""")
    con.execute(f"""CREATE VIEW raw AS SELECT *, file_row_number AS row
        FROM read_parquet({sql_str(raw)}, file_row_number = true)
        WHERE device IS NOT NULL AND time IS NOT NULL""")
    (rows,) = con.execute(
        f"SELECT count(*) FROM read_parquet({sql_str(raw)})"
    ).fetchone()

    # GPS fixes with a position, one per tag and time
    con.execute("""CREATE TABLE gps AS
        SELECT DISTINCT ON (device, time) device, time AS t, lat, lon, alt,
            kmh / 3.6 AS speed
        FROM raw
        WHERE datatype = 'GPS' AND lat IS NOT NULL AND lon IS NOT NULL
            AND NOT (lat = 0 AND lon = 0)
        ORDER BY device, time""")

    # Records, their burst, place in it, and time
    if kind == "raw":
        burst = """sum(CASE WHEN datatype LIKE '%START' THEN 1 ELSE 0 END)
            OVER (PARTITION BY device ORDER BY row ROWS UNBOUNDED PRECEDING)"""
    else:
        burst = "epoch(date_trunc('second', time))"
    con.execute(f"""CREATE TABLE acc AS
        WITH a AS (
            SELECT *, {burst} AS burst FROM raw
            WHERE datatype LIKE 'SEN_ACC%' OR datatype = 'SENSORS'
        ), b AS (
            SELECT *, row_number() OVER (PARTITION BY device, burst ORDER BY row) - 1
                AS idx
            FROM a
        )
        SELECT device, row, burst, idx, ax, ay, az,
            {'time' if kind == 'raw' else f'time + to_milliseconds({STEP_MS} * idx)'}
                AS t
        FROM b""")
    con.execute("ALTER TABLE acc ADD COLUMN time_tag TIMESTAMP")
    con.execute("UPDATE acc SET time_tag = t")
    if kind == "raw":
        late = _late_seconds(con)
        if late:
            log(f"{late:,} records: the tag wrote their second 1 s late; corrected")

    # One scale per tag: given, measured (raw counts), or 1 (already in g)
    devices = [d for (d,) in con.execute("SELECT DISTINCT device FROM acc").fetchall()]
    used = {}
    for device in sorted(devices):
        if scales and device in scales:
            used[device] = float(scales[device])
        elif kind == "raw":
            d = con.execute(
                "SELECT ax, ay, az FROM acc WHERE device = ? ORDER BY t, row", [device]
            ).fetchnumpy()
            used[device] = still_scale(d["ax"], d["ay"], d["az"])
            log(f"Tag {device}: 1 g = {used[device]:.1f} counts (still moments)")
        else:
            used[device] = 1.0
    con.register(
        "scales", pd.DataFrame({"device": list(used), "scale": list(used.values())})
    )

    gt_info = _gt_labels(con, gt, gt_filter, classes, log)
    # Each label row goes to the record of its tag and time. Where the tag wrote
    # a time twice (a late second), and the GT file has x, y and z, to the
    # record with the closest values
    con.execute("""CREATE TABLE gt_pick AS
        WITH c AS (
            SELECT a.row, l.lid, l.label, abs(a.ay / s.scale - l.gx)
                + abs(a.ax / s.scale - l.gy) + abs(a.az / s.scale - l.gz) AS d
            FROM acc a JOIN scales s USING (device)
            JOIN gt_rows l ON l.device = a.device AND l.t = a.time_tag
        ), k AS (
            SELECT * FROM c
            QUALIFY d IS NULL OR row_number() OVER (PARTITION BY lid ORDER BY d) = 1
        )
        SELECT row, any_value(label) AS label FROM k GROUP BY row""")
    every = tmp / "all.parquet"
    log("Matching bursts to GPS fixes, sorting the records ...")
    con.execute(f"""COPY (
        WITH bs AS (
            SELECT device, burst, min(t) AS b_t FROM acc GROUP BY device, burst
        ), p AS (
            SELECT bs.*, g.t AS before FROM bs ASOF LEFT JOIN gps g
                ON bs.device = g.device AND bs.b_t >= g.t
        ), n AS (
            SELECT p.*, g.t AS after FROM p ASOF LEFT JOIN gps g
                ON p.device = g.device AND p.b_t <= g.t
        ), f AS (
            SELECT device, burst, b_t, CASE
                WHEN before IS NOT NULL AND (after IS NULL OR b_t - before <= after - b_t)
                THEN before ELSE after END AS near
            FROM n
        ), m AS (
            SELECT device, burst, b_t, CASE
                WHEN abs(epoch_ms(near) - epoch_ms(b_t)) <= {FIX_TOLERANCE_MS}
                THEN near END AS fix
            FROM f
        )
        SELECT a.device, a.t, coalesce(m.fix, m.b_t) AS fix_t, a.idx,
            l.label AS gt,
            a.ay / s.scale AS x, a.ax / s.scale AS y, a.az / s.scale AS z,
            g.speed, NULL::BIGINT AS pred, NULL::DOUBLE AS conf,
            g.lat, g.lon, g.alt, a.row
        FROM acc a
        JOIN m USING (device, burst)
        JOIN scales s USING (device)
        LEFT JOIN gps g ON g.device = a.device AND g.t = m.fix
        LEFT JOIN gt_pick l USING (row)
        ORDER BY a.device, a.t, a.row
        ) TO {sql_str(every)} (FORMAT parquet)""")
    raw.unlink()
    counts = con.execute(f"""
        SELECT count(*), count(DISTINCT (device, fix_t)),
            count(DISTINCT (device, fix_t)) FILTER (WHERE lat IS NULL),
            count(gt)
        FROM read_parquet({sql_str(every)})""").fetchone()
    log(
        f"{counts[0]:,} records in {counts[1]:,} bursts, {counts[2]:,} of them without"
        f" a GPS fix within {FIX_TOLERANCE_MS / 1000:g} s"
    )
    if gt:
        gt_info["records_labeled"] = counts[3]
        log(f"GT: {counts[3]:,} records labeled")
    # The fixes: every GPS fix, and the start of each burst without one
    fixes = f"""
        SELECT device, t, lat, lon, alt, speed FROM gps
        UNION ALL
        SELECT DISTINCT device, fix_t AS t, NULL, NULL, NULL, NULL
        FROM read_parquet({sql_str(every)}) WHERE lat IS NULL
        ORDER BY device, t"""
    source = {
        "kind": f"ornitela {kind}",
        "files": [str(f) for f in files],
        "columns": 13,  # as the birdapp format with altitude, for the export
        "header": True,
        "speed_unit": "km/h",
        "scales": {str(d): round(s, 2) for d, s in used.items()},
        "fix_tolerance_s": FIX_TOLERANCE_MS / 1000,
    }
    if gt:
        source["gt"] = gt_info
    return every, fixes, {"rows": rows, "rows_skipped": 0, "rows_repeated": 0}, source


def _late_seconds(con) -> int:
    """Add 1 s to records whose second the tag wrote late: from a step back in
    time, inside a burst, to the next step ahead of more than 0.5 s."""
    d = con.execute(
        "SELECT device, burst, row, epoch_ms(t) AS t FROM acc ORDER BY device, row"
    ).fetchnumpy()
    t = d["t"].astype(np.int64)
    same = np.r_[
        False,
        (d["device"][1:] == d["device"][:-1]) & (d["burst"][1:] == d["burst"][:-1]),
    ]
    step = np.r_[0, np.diff(t)]
    late = np.zeros(len(t), dtype=bool)
    for i in np.flatnonzero(same & (step < 0)):
        k = i + 1
        while k < len(t) and same[k] and 0 <= step[k] <= 500:
            k += 1
        late[i:k] = True
    if not late.any():
        return 0
    rows = pd.DataFrame({"row": d["row"][late]})
    con.register("late_rows", rows)
    con.execute(
        "UPDATE acc SET t = t + INTERVAL 1 SECOND"
        " WHERE row IN (SELECT row FROM late_rows)"
    )
    return int(late.sum())


def _gt_labels(con, gt, gt_filter, classes, log) -> dict:
    """Make the table gt_rows of the GT label rows: lid (row number), device,
    t, label (code), gx, gy, gz (NULL when the file has no x, y, z). Without a
    GT file, empty."""
    from bird_behavior_annotator.importer import sql_str

    con.execute("""CREATE TABLE gt_rows (lid BIGINT, device BIGINT, t TIMESTAMP,
        label BIGINT, gx DOUBLE, gy DOUBLE, gz DOUBLE)""")
    if not gt:
        return {}
    gt = Path(gt).resolve()
    names = set(header(gt))
    device = next((c for c in ["device_id", "device"] if c in names), None)
    time = next((c for c in ["time_utc", "time", "UTC_timestamp"] if c in names), None)
    if not device or not time or "label" not in names:
        raise ValueError(
            f"{gt}: the GT file needs columns device_id, time_utc and label;"
            f" it has {sorted(names)}"
        )
    where = ""
    if gt_filter:
        column, _, value = gt_filter.partition("=")
        if column not in names:
            raise ValueError(f"--gt-filter: no column {column} in {gt}")
        where = f'WHERE "{column}" = {sql_str(value)}'
    xyz = ", ".join(
        (
            f'TRY_CAST("{c}" AS DOUBLE) AS g{c}'
            if {"x", "y", "z"} <= names
            else f"NULL AS g{c}"
        )
        for c in "xyz"
    )
    con.execute(f"""CREATE TABLE gt_raw AS
        SELECT CAST("{device}" AS BIGINT) AS device,
            CAST(replace(replace(trim("{time}"), 'T', ' '), 'Z', '') AS TIMESTAMP) AS t,
            trim(label) AS label, {xyz}
        FROM read_csv({sql_str(gt)}, header = true, all_varchar = true) {where}""")
    found = [x for (x,) in con.execute("SELECT DISTINCT label FROM gt_raw").fetchall()]
    codes = {name: code for code, name in enumerate(classes.names) if name}
    codes.update({str(c): c for c in codes.values()})
    unknown = sorted(set(found) - set(codes))
    if unknown:
        raise ValueError(
            f"GT labels not in the class set {classes.name}: {unknown}."
            " Choose another --classes, or add them in classes.py"
        )
    con.register(
        "gt_codes", pd.DataFrame({"label": list(codes), "code": list(codes.values())})
    )
    (n,) = con.execute("SELECT count(*) FROM gt_raw").fetchone()
    log(
        f"GT: {n:,} labeled records in {gt.name}{' (' + gt_filter + ')' if gt_filter else ''}"
    )
    con.execute("""INSERT INTO gt_rows
        SELECT row_number() OVER (), device, t, code, gx, gy, gz
        FROM gt_raw JOIN gt_codes USING (label)""")
    return {"file": str(gt), "filter": gt_filter, "rows": n}
