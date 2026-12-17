"""Command line of bird-behavior-annotator.

python -m bird_behavior_annotator import data.csv [--out FOLDER] [--classes goose]
python -m bird_behavior_annotator info FOLDER   (or the CSV it was made from)
"""

import argparse
from pathlib import Path

import duckdb

from bird_behavior_annotator.classes import CLASS_SETS
from bird_behavior_annotator.dataset import Dataset
from bird_behavior_annotator.importer import default_folder, import_csv


def table(header: list[str], rows: list[list]) -> str:
    """Text table: numbers right-aligned with thousands separators."""
    cells = [header] + [
        [f"{v:,}" if isinstance(v, int) else str(v) for v in row] for row in rows
    ]
    numeric = [
        bool(rows) and all(isinstance(row[i], int) for row in rows)
        for i in range(len(header))
    ]
    widths = [max(len(r[i]) for r in cells) for i in range(len(header))]
    lines = []
    for r in cells:
        parts = [
            c.rjust(w) if num else c.ljust(w) for c, w, num in zip(r, widths, numeric)
        ]
        lines.append("  ".join(parts).rstrip())
    return "\n".join(lines)


def show_info(path: Path) -> None:
    folder = default_folder(path) if path.suffix.lower() == ".csv" else path
    ds = Dataset(folder)
    m = ds.meta
    src = m["source"]
    speed = ", speed km/h, divided by 3.6" if src["speed_unit"] == "km/h" else ""
    header = ", header" if src["header"] else ""
    print(f"Dataset folder  {ds.folder}")
    print(f"Source          {src['path']} ({src['columns']} columns{header}{speed})")
    print(f"Imported        {m['imported']}, in {m['import_seconds']:g} s")
    print(
        f"Classes         {m['classes']}; {m['sample_rate']} records per second;"
        f" IMU y axis {m['y_range'][0]:g} to {m['y_range'][1]:g} g"
    )
    c = m["counts"]
    print(f"CSV rows        {c['rows']:,}")
    if c["rows_skipped"]:
        print(f"Skipped         {c['rows_skipped']:,} rows: no device or time")
    if c["rows_repeated"]:
        print(f"Repeated        {c['rows_repeated']:,} rows exactly: each kept once")
    print()

    birds = ds.birds()
    rows = [
        [
            str(b["device"]),
            f"{b['first']:%Y-%m-%d %H:%M:%S}",
            f"{b['last']:%Y-%m-%d %H:%M:%S}",
            b["records"],
            b["fixes"],
            b["with_position"],
            b["gt_records"],
            b["pred_records"],
        ]
        for b in birds
    ]
    total = [f"all {len(birds)}", "", ""] + [
        sum(r[i] for r in rows) for i in range(3, 8)
    ]
    header = [
        "bird",
        "first record UTC",
        "last record UTC",
        "records",
        "fixes",
        "with position",
        "GT records",
        "pred records",
    ]
    print(table(header, rows + [total]))
    print("One burst per fix: all records of the fix.")

    counts = ds.label_counts()
    if counts:
        print()
        rows = [
            [f"{c['label']} {ds.classes.label_name(c['label'])}"]
            + [c["gt_records"], c["pred_records"]]
            for c in counts
        ]
        print(table(["class", "GT records", "pred records"], rows))


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m bird_behavior_annotator",
        description="Annotate bird accelerometer data record by record.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("import", help="convert a CSV into a dataset folder")
    p.add_argument(
        "csv", type=Path, help="CSV, 8 columns (starts.csv) or 12-13 (birdapp)"
    )
    p.add_argument(
        "--out",
        type=Path,
        help="dataset folder; default: next to the CSV, named <CSV name>_dataset",
    )
    p.add_argument(
        "--classes",
        choices=sorted(CLASS_SETS),
        default="gull",
        help="class set of the labels (default: gull)",
    )
    p.add_argument(
        "--force",
        action="store_true",
        help="import again into a dataset folder; its label files are kept",
    )
    p = sub.add_parser("info", help="show what a dataset folder holds")
    p.add_argument("path", type=Path, help="dataset folder, or the CSV it came from")
    args = parser.parse_args(argv)

    try:
        if args.command == "import":
            import_csv(args.csv, args.out, args.classes, args.force)
        elif args.command == "info":
            show_info(args.path)
    except (OSError, ValueError, duckdb.Error) as e:
        parser.exit(1, f"error: {e}\n")


if __name__ == "__main__":
    main()
