"""Read a dataset folder, the files of importer.py, with DuckDB.

Only the part asked for is read from the Parquet files, so a large dataset
opens at once. Times go in and out as milliseconds since 1970-01-01 UTC, as
the browser counts them.

The IMU window holds a number of seconds of data, not of clock time: a gap (the
next record more than 0.5 s later) is drawn as 0.5 s, so short bursts minutes
apart sit side by side. Its x axis, "display seconds", counts from the first
record of the window.
"""

import json
import math
from datetime import timezone
from pathlib import Path

import duckdb
import numpy as np

from bird_behavior_annotator.classes import CLASS_SETS
from bird_behavior_annotator.importer import (
    DATA_FILES,
    FORMAT,
    GAP_MS,
    MEMORY_LIMIT,
    sql_str,
)

VALID_POSITION = "lat IS NOT NULL AND lon IS NOT NULL AND NOT (lat = 0 AND lon = 0)"
MAX_POINTS = 20_000  # more records in a window: min and max per bucket instead
BUCKETS = 2_000  # buckets of a downsampled window
FIRST_SPAN_MS = 60_000  # clock time read first to fill a window; grows x8
INTERP_MS = 30 * 60_000  # fixes further apart: no position in between
NEAR_MS = 60_000  # else a record takes the position of a fix this near
LABEL_SETS = ["gt", "pred"]
# The annotation, registered from labels.Labels.frame() as ann_ms (times in ms)
ANN = """(SELECT device, epoch_ms(t_start) AS t_start, epoch_ms(t_end) AS t_end,
    label, n_records FROM ann_ms)"""


def to_ms(dt) -> int:
    """A naive UTC datetime as milliseconds since 1970."""
    return int(dt.replace(tzinfo=timezone.utc).timestamp() * 1000)


def _list(a) -> list:
    """A numpy array as a JSON-ready list, NaN as None."""
    if a.dtype.kind == "f":
        return [None if v != v else v for v in a.tolist()]
    return a.tolist()


def interpolate(ft, flat, flon, t, near=INTERP_MS) -> tuple[np.ndarray, np.ndarray]:
    """Positions at times t (ms) from fixes (times ft, sorted, and positions):
    linear between the fix before and the fix after if at most 30 min apart;
    else the position of a fix at most `near` ms away; else NaN."""
    t = np.asarray(t, dtype=np.int64)
    ft, flat, flon = np.asarray(ft), np.asarray(flat), np.asarray(flon)
    lat = np.full(len(t), np.nan)
    lon = np.full(len(t), np.nan)
    if not len(ft) or not len(t):
        return lat, lon
    i = np.searchsorted(ft, t, side="right") - 1  # the fix at or before
    a = np.clip(i, 0, len(ft) - 1)
    b = np.clip(i + 1, 0, len(ft) - 1)  # the fix after
    has_a, has_b = i >= 0, i + 1 < len(ft)
    both = has_a & has_b & (ft[b] - ft[a] <= INTERP_MS)
    f = np.where(both, (t - ft[a]) / np.maximum(ft[b] - ft[a], 1), 0.0)
    lat = np.where(both, flat[a] + f * (flat[b] - flat[a]), np.nan)
    lon = np.where(both, flon[a] + f * (flon[b] - flon[a]), np.nan)
    near_a = ~both & has_a & (t - ft[a] <= near)
    near_b = ~both & ~near_a & has_b & (ft[b] - t <= near)
    for close, k in [(near_a, a), (near_b, b)]:
        lat[close], lon[close] = flat[k][close], flon[k][close]
    return lat, lon


def display_steps(t: np.ndarray, squeeze: bool) -> np.ndarray:
    """Display ms from each record to the next: a gap is drawn as 0.5 s."""
    steps = np.diff(t)
    return np.minimum(steps, GAP_MS) if squeeze else steps


class Dataset:
    def __init__(self, folder: Path):
        self.folder = Path(folder)
        meta_file = self.folder / "dataset.json"
        if not meta_file.exists():
            raise FileNotFoundError(
                f"{self.folder} is not a dataset folder (no dataset.json):"
                " import a CSV first"
            )
        self.meta = json.loads(meta_file.read_text())
        if self.meta.get("format", 1) < FORMAT:
            raise ValueError(
                f"{self.folder} was made by an older version of the app: import the"
                " CSV again, with --force (label files are kept)"
            )
        self.classes = CLASS_SETS[self.meta["classes"]]
        self.con = duckdb.connect()
        # Large queries (export) may spill to disk instead of using all memory
        self.con.execute(f"SET temp_directory = {sql_str(self.folder / '.tmp')}")
        self.con.execute(f"SET memory_limit = {sql_str(MEMORY_LIMIT)}")
        for name in DATA_FILES:
            path = sql_str(self.folder / f"{name}.parquet")
            self.con.execute(f"CREATE VIEW {name} AS SELECT * FROM {path}")
        # First record and end of the last record of each bird, in ms
        self.ranges = {
            d: (a, b)
            for d, a, b in self._query(
                "SELECT device, epoch_ms(min(t_start)), epoch_ms(max(t_end))"
                " FROM bursts GROUP BY device"
            ).fetchall()
        }

    def _query(self, sql: str, params=None, ann=None):
        # A cursor per query: the server asks from several threads
        cursor = self.con.cursor()
        if ann is not None:
            cursor.register("ann_ms", ann)
        return cursor.execute(sql, params or [])

    @staticmethod
    def _sets(ann) -> dict:
        """The label sets to show, and where each comes from."""
        sets = {name: name for name in LABEL_SETS}
        if ann is not None:
            sets["ann"] = ANN
        return sets

    def count_records(self, device: int, start: int, end: int) -> int:
        (n,) = self._query(
            "SELECT count(*) FROM records"
            " WHERE device = ? AND t >= epoch_ms(?) AND t < epoch_ms(?)",
            [device, math.floor(start), math.ceil(end)],
        ).fetchone()
        return n

    def record_runs(self, device: int, start: int, end: int) -> list[tuple]:
        """The records of one bird from start to end, cut where a fix starts or
        at a gap over 0.5 s: (first record, last record + 50 ms, records)."""
        rows = self._query(
            f"""
            SELECT min(t), max(t) + 50, count(*) FROM (
                SELECT t, sum(new) OVER (ORDER BY t ROWS UNBOUNDED PRECEDING) AS run
                FROM (
                    SELECT epoch_ms(t) AS t, CASE
                        WHEN epoch_ms(t) - lag(epoch_ms(t)) OVER w <= {GAP_MS}
                            AND fix_t = lag(fix_t) OVER w THEN 0
                        ELSE 1 END AS new
                    FROM records
                    WHERE device = ? AND t >= epoch_ms(?) AND t < epoch_ms(?)
                    WINDOW w AS (ORDER BY t)))
            GROUP BY run ORDER BY 1""",
            [device, math.floor(start), math.ceil(end)],
        ).fetchall()
        return [tuple(int(v) for v in r) for r in rows]

    def _rows(self, sql: str, params=None) -> list[dict]:
        cursor = self._query(sql, params)
        names = [d[0] for d in cursor.description]
        return [dict(zip(names, row)) for row in cursor.fetchall()]

    def birds(self) -> list[dict]:
        """One row per bird: time range and counts of records and fixes."""
        return self._rows(f"""
            SELECT device, first, last, records, fixes, with_position,
                coalesce(g.n, 0) AS gt_records, coalesce(p.n, 0) AS pred_records
            FROM (SELECT device, min(t_start) AS first,
                    max(t_end) - INTERVAL 50 MILLISECOND AS last,
                    sum(n_records)::BIGINT AS records
                  FROM bursts GROUP BY device)
            JOIN (SELECT device, count(*) AS fixes,
                    count(*) FILTER (WHERE {VALID_POSITION}) AS with_position
                  FROM fixes GROUP BY device) USING (device)
            LEFT JOIN (SELECT device, sum(n_records)::BIGINT AS n
                       FROM gt GROUP BY device) g USING (device)
            LEFT JOIN (SELECT device, sum(n_records)::BIGINT AS n
                       FROM pred GROUP BY device) p USING (device)
            ORDER BY device""")

    def label_counts(self) -> list[dict]:
        """Records per class code, GT and pred."""
        return self._rows("""
            SELECT label, sum(gt)::BIGINT AS gt_records,
                sum(pred)::BIGINT AS pred_records
            FROM (SELECT label, n_records AS gt, 0 AS pred FROM gt
                  UNION ALL
                  SELECT label, 0 AS gt, n_records AS pred FROM pred)
            GROUP BY label ORDER BY label""")

    def info(self) -> dict:
        """What the browser needs first: classes and birds."""
        c = self.classes
        birds = self.birds()
        for b in birds:
            b["first"], b["last"] = to_ms(b["first"]), to_ms(b["last"])
        return {
            "name": self.folder.name,
            "source": self.meta["source"]["path"],
            "sample_rate": self.meta["sample_rate"],
            "y_range": self.meta["y_range"],
            "altitude": self.meta["source"]["columns"] == 13,
            "positions": any(b["with_position"] for b in birds),
            "classes": {
                "name": c.name,
                "names": list(c.names),
                "colors": list(c.colors),
                "keys": [c.key(i) for i in range(len(c.names))],
            },
            "birds": birds,
        }

    def records(self, device: int, start_ms: int, end_ms: int) -> dict:
        """The records of one bird from start to end (end not included).

        Returns numpy arrays t (ms), f (its fix, ms), x, y, z, in time order.
        """
        return self._query(
            """
            SELECT epoch_ms(t) AS t, epoch_ms(fix_t) AS f, x, y, z FROM records
            WHERE device = ? AND t >= epoch_ms(?) AND t < epoch_ms(?)""",
            [device, math.floor(start_ms), math.ceil(end_ms)],
        ).fetchnumpy()

    def window(
        self, device: int, start_ms: int, seconds: float, squeeze: bool = True
    ) -> dict:
        """The IMU window: `seconds` of data from the first record at or after
        start. With squeeze, gaps count as 0.5 s; else clock time."""
        length = seconds * 1000
        first, end = self.ranges.get(device, (0, 0))
        start = max(int(start_ms), first)
        span = max(4 * length, FIRST_SPAN_MS)
        while True:
            r = self.records(device, start, start + span)
            if len(r["t"]):
                steps = display_steps(r["t"], squeeze)
                x = np.concatenate([[0], np.cumsum(steps)])
                if x[-1] >= length:
                    break
            if start + span >= end:
                break
            span *= 8
        if not len(r["t"]):
            return {"device": device, "t": [], "x": [], "f": [], "gt": [], "pred": []}
        keep = x < length
        r = {k: v[keep] for k, v in r.items()}
        x = x[keep]
        t0, t1 = int(r["t"][0]), int(r["t"][-1]) + 50
        downsampled = len(x) > MAX_POINTS
        if downsampled:
            r, x = _min_max(r, x, length)
        fixes = self._rows(
            """
            SELECT epoch_ms(t) AS t, speed, alt, lat, lon FROM fixes
            WHERE device = ? AND t >= epoch_ms(?) AND t <= epoch_ms(?)""",
            [device, int(r["f"].min()), int(r["f"].max())],
        )
        lat, lon = self.positions(device, r["t"])
        return {
            "device": device,
            "start": t0,
            "end": t1,
            "seconds": seconds,
            "squeeze": squeeze,
            "downsampled": downsampled,
            "t": _list(r["t"]),
            "x": _list(x / 1000),
            "f": _list(r["f"]),
            "ax": _list(r["x"]),
            "ay": _list(r["y"]),
            "az": _list(r["z"]),
            "lat": _list(np.round(lat, 7)),
            "lon": _list(np.round(lon, 7)),
            "fixes": fixes,
            "gt": self._intervals("gt", device, t0, t1),
            "pred": self._intervals("pred", device, t0, t1),
        }

    def positions(self, device: int, t: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Where the bird was at each time (ms): linear in time between the fix
        before and the fix after, if at most 30 min apart; else at a fix at most
        60 s away; else NaN. Fixes without a position are left out."""
        t = np.asarray(t, dtype=np.int64)
        if not len(t):
            return np.full(0, np.nan), np.full(0, np.nan)
        fx = self._query(
            f"""
            SELECT epoch_ms(t) AS t, lat, lon FROM fixes
            WHERE device = ? AND t >= epoch_ms(?) AND t <= epoch_ms(?)
                AND {VALID_POSITION}
            ORDER BY t""",
            [device, int(t.min()) - INTERP_MS, int(t.max()) + INTERP_MS],
        ).fetchnumpy()
        return interpolate(fx["t"], fx["lat"], fx["lon"], t, NEAR_MS)

    def fix_labels(self, start: int, end: int, device=None, ann=None) -> dict:
        """The fixes with a position from start to end, of one bird or of all,
        each with the most common GT and pred label of its burst, and whether
        it has more labels. With ann (the annotation, as Labels.frame()), its
        label too. Numpy arrays, in bird and time order."""
        one = "device = ? AND " if device is not None else ""
        dp = [device] if device is not None else []
        params = dp + [start, end]
        joins, cols = "", ""
        for name, source in self._sets(ann).items():
            runs = f"""(SELECT * FROM {source} WHERE {one}t_start >= epoch_ms(?)
                    AND t_start < epoch_ms(?) + INTERVAL 1 HOUR) r"""
            if name in LABEL_SETS:  # GT and pred runs know their fix
                runs = f"(SELECT r.device, r.fix_t, r.label, r.n_records FROM {runs})"
                params += dp + [start, end]
            else:  # the annotation: the burst it starts in
                bursts = f"(SELECT * FROM bursts {'WHERE device = ?' if dp else ''})"
                runs = f"""(SELECT r.device, b.fix_t, r.label, r.n_records FROM {runs}
                    ASOF JOIN {bursts} b
                        ON r.device = b.device AND r.t_start >= b.t_start)"""
                params += dp + [start, end] + dp
            joins += f"""
            LEFT JOIN (
                SELECT device, fix_t, arg_max(label, n) AS label,
                    count(*) > 1 AS mixed
                FROM (SELECT device, fix_t, label, sum(n_records) AS n FROM {runs}
                      GROUP BY device, fix_t, label)
                GROUP BY device, fix_t) {name}
                ON {name}.device = f.device AND {name}.fix_t = f.t"""
            cols += f", {name}.label AS {name}, {name}.mixed AS {name}_mixed"
        return self._query(
            f"""
            SELECT f.device, epoch_ms(f.t) AS t, f.lat, f.lon{cols}
            FROM (SELECT * FROM fixes WHERE {one}t >= epoch_ms(?)
                  AND t < epoch_ms(?) AND {VALID_POSITION}) f
            {joins}
            ORDER BY f.device, f.t""",
            params,
            ann,
        ).fetchnumpy()

    def track(self, device: int, start: int, end: int, ann=None) -> dict:
        """One bird's fixes from start to end, with their labels (fix_labels)."""
        data = self.fix_labels(start, end, device, ann)
        return {k: _list(v) for k, v in data.items() if k != "device"}

    def population(self, t: int, start: int, ann=None) -> dict:
        """All birds at time t (start: where the trail begins), each with its
        fixes with labels from start (and 30 min before t) to t:

        - a bird with a fix within 30 min of t: where it was at t (as
          positions, but up to 30 min from a fix); seen None
        - else a bird with a fix from start to t: at its last fix, last seen
          then (seen, ms)
        - else the bird is left out."""
        lo = min(start, t - INTERP_MS)
        data = self.fix_labels(lo, t + INTERP_MS + 1, None, ann)
        birds = []
        for device in np.unique(data["device"]):
            mine = data["device"] == device
            ft = data["t"][mine]
            lat, lon = interpolate(ft, data["lat"][mine], data["lon"][mine], [t])
            past = mine & (data["t"] <= t)
            fixes = {k: _list(v[past]) for k, v in data.items() if k != "device"}
            bird = {"device": int(device), "lat": lat[0], "lon": lon[0], "seen": None}
            if np.isnan(lat[0]):
                if not fixes["t"] or fixes["t"][-1] < start:
                    continue
                bird.update(lat=fixes["lat"][-1], lon=fixes["lon"][-1])
                bird["seen"] = fixes["t"][-1]
            birds.append({**bird, "fixes": fixes})
        return {"t": t, "start": start, "birds": birds}

    def burst_labels(self, device: int, fix_ms: int) -> dict | None:
        """The burst of one fix: its GT and pred runs, in time order."""
        rows = self._rows(
            """
            SELECT epoch_ms(b.t_start) AS t_start, epoch_ms(b.t_end) AS t_end,
                b.n_records, f.speed, f.alt, f.lat, f.lon
            FROM bursts b JOIN fixes f ON f.device = b.device AND f.t = b.fix_t
            WHERE b.device = ? AND b.fix_t = epoch_ms(?)""",
            [device, fix_ms],
        )
        if not rows:
            return None
        burst = rows[0]
        for name in LABEL_SETS:
            extra = ", confidence" if name == "pred" else ""
            burst[name] = self._rows(
                f"""
                SELECT label, n_records{extra} FROM {name}
                WHERE device = ? AND fix_t = epoch_ms(?)
                ORDER BY t_start""",
                [device, fix_ms],
            )
        return burst

    def _intervals(self, name: str, device: int, start: int, end: int) -> list:
        extra = ", confidence" if name == "pred" else ""
        return self._rows(
            f"""
            SELECT epoch_ms(t_start) AS t_start, epoch_ms(t_end) AS t_end,
                label{extra}
            FROM {name}
            WHERE device = ? AND t_end > epoch_ms(?) AND t_start < epoch_ms(?)
            ORDER BY t_start""",
            [device, start, end],
        )

    def seek_back(
        self, device: int, t_ms: int, seconds: float, squeeze: bool = True
    ) -> int:
        """The record from which `seconds` of data reach to t (t not included)."""
        length = seconds * 1000
        first, _ = self.ranges.get(device, (0, 0))
        if not squeeze:
            return max(first, int(t_ms - length))
        span = max(4 * length, FIRST_SPAN_MS)
        while True:
            ts = self.records(device, t_ms - span, t_ms)["t"]
            if len(ts):
                steps = display_steps(np.append(ts, t_ms), True)
                dist = np.cumsum(steps[::-1])[::-1]  # from each record to t
                within = dist <= length
                if not within.all() or t_ms - span <= first:
                    return int(ts[np.argmax(within)]) if within.any() else t_ms
            elif t_ms - span <= first:
                return t_ms
            span *= 8

    def next_burst(self, device: int, t_ms: int, forward: bool) -> int | None:
        """Start of the next burst after t, or of the last one before t."""
        if forward:
            sql = "t_start > epoch_ms(?) ORDER BY t_start"
        else:
            sql = "t_start < epoch_ms(?) ORDER BY t_start DESC"
        row = self._query(
            f"SELECT epoch_ms(t_start) FROM bursts WHERE device = ? AND {sql} LIMIT 1",
            [device, t_ms],
        ).fetchone()
        return row[0] if row else None

    def overview(self, device: int, start: int, end: int, points: int = 2000) -> dict:
        """Speed and altitude per fix, and activity per second, from start to
        end. Above `points`, the mean (speed, altitude) or the largest
        (activity) per bucket of time instead."""
        width = max(1, -(-(end - start) // points))  # ms per bucket
        out = {}
        for name, columns in [
            ("fixes", {"speed": "avg", "alt": "avg"}),
            ("seconds", {"activity": "max"}),
        ]:
            where = "device = ? AND t >= epoch_ms(?) AND t < epoch_ms(?)"
            params = [device, start, end]
            (n,) = self._query(
                f"SELECT count(*) FROM {name} WHERE {where}", params
            ).fetchone()
            if n <= points:
                cols = ", ".join(columns)
                sql = f"SELECT epoch_ms(t) AS t, {cols} FROM {name} WHERE {where}"
            else:
                cols = ", ".join(f"{f}({c}) AS {c}" for c, f in columns.items())
                bucket = f"(epoch_ms(t) - {start}) // {width}"
                sql = (
                    f"SELECT {start} + {bucket} * {width} + {width // 2} AS t, {cols}"
                    f" FROM {name} WHERE {where} GROUP BY {bucket} ORDER BY t"
                )
            data = self._query(sql, params).fetchnumpy()
            out[name] = {k: _list(v) for k, v in data.items()}
        out["bucket_ms"] = width
        return out

    def navigator(self, device: int, buckets: int = 1000, ann=None) -> dict:
        """The whole recording of a bird in buckets of time: records per
        bucket, and its most common GT and pred label (and annotation label,
        with ann)."""
        first, end = self.ranges.get(device, (0, 1))
        buckets = max(1, min(int(buckets), 5000))
        width = max(1, -(-(end - first) // buckets))
        n = np.zeros(buckets, dtype=np.int64)
        sets = self._sets(ann)
        labels = {name: [None] * buckets for name in sets}
        bucket = f"least((epoch_ms(t) - {first}) // {width}, {buckets - 1})"
        rows = self._query(
            f"SELECT {bucket} AS b, sum(n_records) FROM seconds"
            f" WHERE device = ? GROUP BY b",
            [device],
        ).fetchall()
        for b, count in rows:
            n[b] = count
        for name, source in sets.items():
            b_start = bucket.replace("epoch_ms(t)", "epoch_ms(t_start)")
            rows = self._query(
                f"""
                SELECT b, arg_max(label, n) FROM (
                    SELECT {b_start} AS b, label, sum(n_records) AS n
                    FROM {source} WHERE device = ? GROUP BY b, label)
                GROUP BY b""",
                [device],
                ann,
            ).fetchall()
            for b, label in rows:
                labels[name][b] = label
        return {
            "start": first,
            "end": end,
            "bucket_ms": width,
            "n": n.tolist(),
            **labels,
        }


def _min_max(r: dict, x: np.ndarray, length: float) -> tuple[dict, np.ndarray]:
    """Two points per bucket of display time: the smallest x, y, z, then the
    largest. Drawn as lines they look like the full data."""
    b = np.minimum((x * BUCKETS // length).astype(np.int64), BUCKETS - 1)
    idx = np.flatnonzero(np.diff(b, prepend=-1))
    half = length / BUCKETS / 2
    out = {
        "t": np.repeat(r["t"][idx], 2),
        "f": np.repeat(r["f"][idx], 2),
    }
    for k in ["x", "y", "z"]:
        lo = np.fmin.reduceat(r[k], idx)
        hi = np.fmax.reduceat(r[k], idx)
        out[k] = np.column_stack([lo, hi]).ravel()
    xs = np.column_stack([x[idx], x[idx] + half]).ravel()
    return out, xs
