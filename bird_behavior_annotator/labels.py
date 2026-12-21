"""The annotation: labels made in the app, one SQLite file per annotator.

labels_<name>.sqlite in the dataset folder, two tables:

    labels  one row per stretch of records with one label: device, t_start,
            t_end (ms since 1970 UTC; t_end = last record + 50 ms), label,
            n_records, time (when it was set, UTC)
    edits   the history, one row per change: id, time, annotator, action (set,
            erase, copy_gt, copy_pred, undo), device, t_start, t_end, label,
            before (the labels the change replaced, as JSON, for undo), undone

- A stretch never spans a gap over 0.5 s or two fixes, as the GT bouts.
  Touching stretches with the same label, in one run of records, are joined.
- Each change is written to disk at once (an SQLite commit), so nothing is lost
  if the laptop shuts down.
- Undo takes back the last change not undone yet, again and again.
"""

import json
import re
import sqlite3
import threading
from datetime import datetime, timezone

import pandas as pd

NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
ACTIONS = ["set", "erase", "copy_gt", "copy_pred"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS labels (
    device INTEGER NOT NULL,
    t_start INTEGER NOT NULL,
    t_end INTEGER NOT NULL,
    label INTEGER NOT NULL,
    n_records INTEGER NOT NULL,
    time TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS labels_device_start ON labels (device, t_start);
CREATE TABLE IF NOT EXISTS edits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    time TEXT NOT NULL,
    annotator TEXT NOT NULL,
    action TEXT NOT NULL,
    device INTEGER NOT NULL,
    t_start INTEGER NOT NULL,
    t_end INTEGER NOT NULL,
    label INTEGER,
    before TEXT NOT NULL,
    undone INTEGER NOT NULL DEFAULT 0
);
"""


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class Labels:
    def __init__(self, ds, name: str):
        """The labels of annotator `name` in dataset `ds`; the file is made if
        it is not there."""
        if not NAME_RE.match(name):
            raise ValueError(
                f"name {name!r}: use letters, digits, - and _ only (at most 40)"
            )
        self.ds = ds
        self.name = name
        self.path = ds.folder / f"labels_{name}.sqlite"
        self.con = sqlite3.connect(
            self.path, check_same_thread=False, isolation_level=None
        )
        self.con.executescript(SCHEMA)
        self.lock = threading.Lock()  # the server asks from several threads

    def close(self):
        self.con.close()

    def intervals(self, device: int, start: int, end: int) -> list[dict]:
        """The labels of one bird that overlap start..end, in time order."""
        with self.lock:
            rows = self.con.execute(
                "SELECT t_start, t_end, label, n_records FROM labels"
                " WHERE device = ? AND t_end > ? AND t_start < ? ORDER BY t_start",
                (device, start, end),
            ).fetchall()
        return [dict(zip(["t_start", "t_end", "label", "n_records"], r)) for r in rows]

    def frame(self) -> pd.DataFrame:
        """All labels, for queries over many fixes (map, navigator, export)."""
        with self.lock:
            return pd.read_sql_query(
                "SELECT device, t_start, t_end, label, n_records FROM labels",
                self.con,
            )

    def history(self, limit: int = 100) -> list[dict]:
        with self.lock:
            cur = self.con.execute(
                "SELECT id, time, annotator, action, device, t_start, t_end, label,"
                " undone FROM edits ORDER BY id DESC LIMIT ?",
                (limit,),
            )
            names = [d[0] for d in cur.description]
            return [dict(zip(names, r)) for r in cur.fetchall()]

    # ---- Changes

    def edit(
        self, action: str, device: int, start: int, end: int, label: int = None
    ) -> dict:
        """Label (set), erase, or copy the GT or pred labels (copy_gt,
        copy_pred) for the records of one bird from start to end."""
        if action not in ACTIONS:
            raise ValueError(f"unknown action {action}")
        if end <= start:
            raise ValueError("the selection is empty")
        if action == "set":
            if label is None or not 0 <= label < len(self.ds.classes.names):
                raise ValueError(f"label {label} is not a class")
            new = [r + (label,) for r in self.ds.record_runs(device, start, end)]
        elif action == "erase":
            new = []
        else:  # copy the GT or pred labels inside start..end
            new = []
            for iv in self.ds._intervals(action[5:], device, start, end):
                a, b = max(iv["t_start"], start), min(iv["t_end"], end)
                new += [r + (iv["label"],) for r in self.ds.record_runs(device, a, b)]
        with self.lock:
            self.con.execute("BEGIN IMMEDIATE")
            try:
                before = self._replace(device, start, end, new)
                self.con.execute(
                    "INSERT INTO edits (time, annotator, action, device, t_start,"
                    " t_end, label, before) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        now(),
                        self.name,
                        action,
                        device,
                        start,
                        end,
                        label,
                        json.dumps(before),
                    ),
                )
                self.con.execute("COMMIT")
            except Exception:
                self.con.execute("ROLLBACK")
                raise
        return {
            "action": action,
            "device": device,
            "t_start": start,
            "t_end": end,
            "label": label,
            "n_records": sum(r[2] for r in new),
            "n_before": sum(r[2] for r in before),
        }

    def undo(self) -> dict | None:
        """Take back the last change not undone yet. None if there is none."""
        with self.lock:
            row = self.con.execute(
                "SELECT id, action, device, t_start, t_end, label, before FROM edits"
                " WHERE undone = 0 AND action != 'undo' ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if row is None:
                return None
            id_, action, device, start, end, label, before = row
            self.con.execute("BEGIN IMMEDIATE")
            try:
                now_there = self._replace(
                    device, start, end, [tuple(b) for b in json.loads(before)]
                )
                self.con.execute("UPDATE edits SET undone = 1 WHERE id = ?", (id_,))
                self.con.execute(
                    "INSERT INTO edits (time, annotator, action, device, t_start,"
                    " t_end, label, before) VALUES (?, ?, 'undo', ?, ?, ?, ?, ?)",
                    (
                        now(),
                        self.name,
                        device,
                        start,
                        end,
                        label,
                        json.dumps(now_there),
                    ),
                )
                self.con.execute("COMMIT")
            except Exception:
                self.con.execute("ROLLBACK")
                raise
        return {
            "action": action,
            "device": device,
            "t_start": start,
            "t_end": end,
            "label": label,
        }

    def _replace(self, device: int, start: int, end: int, new: list) -> list:
        """Put `new` labels (t_start, t_end, n_records, label) in place of those
        inside start..end; labels reaching outside are cut at start and end.
        Returns what was inside before, in the same form."""
        rows = self.con.execute(
            "SELECT rowid, t_start, t_end, label, n_records, time FROM labels"
            " WHERE device = ? AND t_end > ? AND t_start < ?",
            (device, start, end),
        ).fetchall()
        before = []
        for rowid, s, e, label, n, time in rows:
            a, b = max(s, start), min(e, end)
            inside = n if (a, b) == (s, e) else self.ds.count_records(device, a, b)
            if inside:
                before.append((a, b, inside, label))
            self.con.execute("DELETE FROM labels WHERE rowid = ?", (rowid,))
            for a, b in [(s, start), (end, e)]:  # the parts outside stay
                if a < b and (k := self.ds.count_records(device, a, b)):
                    self._insert(device, a, b, label, k, time)
        t = now()
        for a, b, k, label in new:
            self._insert(device, a, b, label, k, t)
        for at in (start, end):
            self._join_at(device, at)
        return before

    def _join_at(self, device: int, at: int):
        """Join the stretch ending at `at` and the one starting there, if they
        have the same label and their records are one run."""
        left = self.con.execute(
            "SELECT rowid, t_start, label, n_records, time FROM labels"
            " WHERE device = ? AND t_end = ?",
            (device, at),
        ).fetchone()
        right = self.con.execute(
            "SELECT rowid, t_end, label, n_records, time FROM labels"
            " WHERE device = ? AND t_start = ?",
            (device, at),
        ).fetchone()
        if not left or not right or left[2] != right[2]:
            return
        if len(self.ds.record_runs(device, left[1], right[1])) != 1:
            return
        self.con.execute(
            "DELETE FROM labels WHERE rowid IN (?, ?)", (left[0], right[0])
        )
        self._insert(
            device,
            left[1],
            right[1],
            left[2],
            left[3] + right[3],
            max(left[4], right[4]),
        )

    def _insert(self, device, a, b, label, n, time):
        self.con.execute(
            "INSERT INTO labels (device, t_start, t_end, label, n_records, time)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (device, int(a), int(b), int(label), int(n), time),
        )
