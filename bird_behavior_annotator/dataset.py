"""Read a dataset folder, the files of importer.py, with DuckDB.

Only the part asked for is read from the Parquet files, so a large dataset
opens at once. Times go in and out as milliseconds since 1970-01-01 UTC, as
the browser counts them.
"""

import json
from pathlib import Path

import duckdb

from bird_behavior_annotator.classes import CLASS_SETS
from bird_behavior_annotator.importer import DATA_FILES, sql_str

VALID_POSITION = "lat IS NOT NULL AND lon IS NOT NULL AND NOT (lat = 0 AND lon = 0)"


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
        self.classes = CLASS_SETS[self.meta["classes"]]
        self.con = duckdb.connect()
        for name in DATA_FILES:
            path = sql_str(self.folder / f"{name}.parquet")
            self.con.execute(f"CREATE VIEW {name} AS SELECT * FROM {path}")

    def _rows(self, sql: str, params=None) -> list[dict]:
        cursor = self.con.execute(sql, params or [])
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

    def records(self, device: int, start_ms: int, end_ms: int) -> dict:
        """The records of one bird from start to end (end not included).

        Returns numpy arrays t (ms), x, y, z, in time order.
        """
        return self.con.execute(
            """
            SELECT epoch_ms(t) AS t, x, y, z FROM records
            WHERE device = ? AND t >= epoch_ms(?) AND t < epoch_ms(?)""",
            [device, start_ms, end_ms],
        ).fetchnumpy()
