"""Export the annotation to the CSV formats bird-behavior trains on.

One row per record, without header, the label in the label column:

    starts  8 columns, as starts.csv: device, date_time, index, label, x, y, z,
            speed
    app     12 or 13 columns, as birdapp's CSV: the 8 (the label in the GT
            column), then pred label, confidence, latitude, longitude
            [, altitude, if the imported CSV had it]

- label: the annotation; with fill_gt, the annotation, else the GT label;
  -1 where there is none. With only_labeled, rows without a label are left
  out.
- date_time is the fix time and index the record's index, as in the imported
  CSV, so the rows are those of that CSV, in bird and time order. Numbers have
  6 decimals; speed is in m/s.
"""

from pathlib import Path

from bird_behavior_annotator.dataset import ANN
from bird_behavior_annotator.importer import sql_str

FORMATS = ["starts", "app"]


def f6(column: str) -> str:
    return f"printf('%.6f', {column})"


def export_csv(
    ds,
    out: Path,
    labels=None,
    fill_gt: bool = False,
    fmt: str = "starts",
    only_labeled: bool = False,
) -> dict:
    """Write the CSV; returns the counts of rows. labels: a labels.Labels, or
    None for no annotation (then fill_gt gives the GT labels back)."""
    if fmt not in FORMATS:
        raise ValueError(f"format {fmt}: one of {FORMATS}")
    ann = labels.frame() if labels is not None else None
    if ann is None or ann.empty:
        ann_source = "(SELECT NULL::BIGINT AS device, NULL::TIMESTAMP AS t_start,"
        ann_source += " NULL::TIMESTAMP AS t_end, NULL::BIGINT AS label WHERE false)"
        ann = None
    else:
        ann_source = ANN
    # Each record takes the run that starts last at or before it (ASOF), if
    # the record is inside it: so one row per record, also where runs overlap
    a_label = "CASE WHEN r.t < a.t_end THEN a.label END"
    g_label = "CASE WHEN r.t < g.t_end THEN g.label END"
    label = (
        f"coalesce({a_label}, {g_label}, -1)" if fill_gt else f"coalesce({a_label}, -1)"
    )
    columns = [
        "r.device",
        "strftime(r.fix_t, '%Y-%m-%d %H:%M:%S')",
        "r.idx",
        label,
        f6("r.x"),
        f6("r.y"),
        f6("r.z"),
        f6("r.speed"),
    ]
    joins = ""
    if fmt == "app":
        inside = "r.t < p.t_end"
        columns += [
            f"CASE WHEN {inside} THEN p.label ELSE -1 END",
            f"CASE WHEN {inside} THEN {f6('p.confidence')} ELSE '-1' END",
            f6("f.lat"),
            f6("f.lon"),
        ]
        if ds.meta["source"]["columns"] == 13:
            columns.append(f6("f.alt"))
        joins = """
            ASOF LEFT JOIN pred p
                ON p.device = r.device AND p.fix_t = r.fix_t AND r.t >= p.t_start
            JOIN fixes f ON f.device = r.device AND f.t = r.fix_t"""
    where = f"WHERE {label} >= 0" if only_labeled else ""
    records = sql_str(ds.folder / "records.parquet")
    rows = f"""
        FROM read_parquet({records}, file_row_number = true) r
        ASOF LEFT JOIN {ann_source} a ON a.device = r.device AND r.t >= a.t_start
        ASOF LEFT JOIN gt g
            ON g.device = r.device AND g.fix_t = r.fix_t AND r.t >= g.t_start
        {joins}
        {where}"""
    cursor = ds.con.cursor()
    if ann is not None:
        cursor.register("ann_ms", ann)
    n_rows, n_ann, n_labeled = cursor.execute(
        f"SELECT count(*), count({a_label}), count(*) FILTER (WHERE {label} >= 0)"
        f" {rows}"
    ).fetchone()
    out = Path(out)
    select = ", ".join(columns)
    cursor.execute(
        f"COPY (SELECT {select} {rows} ORDER BY r.file_row_number)"
        f" TO {sql_str(out)} (FORMAT csv, HEADER false)"
    )
    cursor.close()
    return {
        "path": str(out),
        "format": fmt,
        "columns": len(columns),
        "rows": n_rows,
        "annotation_rows": n_ann,
        "gt_rows": n_labeled - n_ann if fill_gt else 0,
        "unlabeled_rows": n_rows - n_labeled,
    }
