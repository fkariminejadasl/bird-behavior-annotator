"""Command line of bird-behavior-annotator.

python -m bird_behavior_annotator data.csv     (or a dataset folder) runs the app

python -m bird_behavior_annotator import data.csv [--out FOLDER] [--classes goose]
python -m bird_behavior_annotator import tag1.csv tag2.csv --out FOLDER [--gt labels.csv]
python -m bird_behavior_annotator info FOLDER   (or the CSV it was made from)
python -m bird_behavior_annotator export FOLDER --annotator NAME [--fill-gt]
    [--format starts|app] [--only-labeled] [--out FILE]
"""

import argparse
import sys
from pathlib import Path

import duckdb

from bird_behavior_annotator.classes import CLASS_SETS
from bird_behavior_annotator.dataset import Dataset
from bird_behavior_annotator.export import FORMATS, export_csv
from bird_behavior_annotator.importer import default_folder, import_csv
from bird_behavior_annotator.labels import Labels
from bird_behavior_annotator.server import serve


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
    if src.get("kind", "").startswith("ornitela"):
        files = src["files"]
        print(f"Source          {src['kind']}, {len(files)} file(s): {files[0]}")
        for f in files[1:]:
            print(f"                {f}")
        scales = ", ".join(f"{d}: {v:g}" for d, v in src["scales"].items())
        print(f"Counts per g    {scales}")
        if "gt" in src:
            g = src["gt"]
            where = f" ({g['filter']})" if g.get("filter") else ""
            print(f"GT labels       {g['file']}{where}")
    else:
        print(
            f"Source          {src['path']} ({src['columns']} columns{header}{speed})"
        )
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


def run_app(path: Path, out: Path | None, classes: str, port: int, browser: bool):
    """Import the CSV if not done yet, then run the app."""
    if path.suffix.lower() == ".csv":
        folder = out or default_folder(path)
        if not (folder / "dataset.json").exists():
            print(f"First time: importing {path} into {folder}")
            import_csv(path, folder, classes)
    else:
        folder = path
    serve(folder, port, browser)


def run_export(args) -> None:
    folder = (
        default_folder(args.path) if args.path.suffix.lower() == ".csv" else args.path
    )
    ds = Dataset(folder)
    names = sorted(p.stem[len("labels_") :] for p in folder.glob("labels_*.sqlite"))
    name = args.annotator
    if name is None and len(names) == 1:
        name = names[0]
    if name is None:
        found = ", ".join(names) if names else "none"
        raise ValueError(f"give --annotator; label files here: {found}")
    if name not in names:
        raise ValueError(f"no labels_{name}.sqlite in {folder}")
    out = args.out or folder / f"export_{name}_{args.format}.csv"
    r = export_csv(
        ds, out, Labels(ds, name), args.fill_gt, args.format, args.only_labeled
    )
    gt = f", {r['gt_rows']:,} from GT" if args.fill_gt else ""
    print(
        f"{r['rows']:,} rows ({r['columns']} columns) in {r['path']}:"
        f" {r['annotation_rows']:,} labeled by {name}{gt},"
        f" {r['unlabeled_rows']:,} without a label (-1)"
    )


COMMANDS = ["import", "info", "serve", "export"]


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    # The app is the default: python -m bird_behavior_annotator data.csv
    if argv and argv[0] not in COMMANDS + ["-h", "--help"]:
        argv.insert(0, "serve")
    parser = argparse.ArgumentParser(
        prog="python -m bird_behavior_annotator",
        description="Annotate bird accelerometer data record by record."
        " Run the app with: python -m bird_behavior_annotator data.csv",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def out_and_classes(p):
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

    p = sub.add_parser("serve", help="run the app (the default command)")
    p.add_argument("path", type=Path, help="CSV, or a dataset folder")
    out_and_classes(p)
    p.add_argument("--port", type=int, default=8050, help="default: 8050")
    p.add_argument("--no-browser", action="store_true", help="do not open the browser")
    p = sub.add_parser("import", help="convert a CSV into a dataset folder")
    p.add_argument(
        "csv",
        type=Path,
        nargs="+",
        help="CSV, 8 columns (starts.csv) or 12-13 (birdapp); or Ornitela tag"
        " files, one or more",
    )
    out_and_classes(p)
    p.add_argument(
        "--force",
        action="store_true",
        help="import again into a dataset folder; its label files are kept",
    )
    p.add_argument(
        "--scale",
        action="append",
        metavar="DEVICE=COUNTS",
        help="Ornitela raw counts: the counts per g of a tag (default: measured"
        " from its still moments); once per tag",
    )
    p.add_argument(
        "--gt",
        type=Path,
        help="Ornitela: GT labels, a CSV with device_id, time_utc and label",
    )
    p.add_argument(
        "--gt-filter",
        metavar="COLUMN=VALUE",
        help="only the GT rows with this value, as set=clean",
    )
    p = sub.add_parser("info", help="show what a dataset folder holds")
    p.add_argument("path", type=Path, help="dataset folder, or the CSV it came from")
    p = sub.add_parser(
        "export", help="write an annotation as a CSV, for training (one row per record)"
    )
    p.add_argument("path", type=Path, help="dataset folder, or the CSV it came from")
    p.add_argument(
        "--annotator", help="whose labels (labels_NAME.sqlite); not needed if one"
    )
    p.add_argument(
        "--fill-gt", action="store_true", help="where not annotated, the GT label"
    )
    p.add_argument(
        "--format",
        choices=FORMATS,
        default="starts",
        help="starts: 8 columns as starts.csv (default); app: 12-13 as birdapp",
    )
    p.add_argument(
        "--only-labeled", action="store_true", help="leave out rows without a label"
    )
    p.add_argument(
        "--out",
        type=Path,
        help="CSV to write; default: export_NAME_FORMAT.csv in the dataset folder",
    )
    args = parser.parse_args(argv)

    try:
        if args.command == "serve":
            run_app(args.path, args.out, args.classes, args.port, not args.no_browser)
        elif args.command == "import":
            scales = {}
            for item in args.scale or []:
                device, _, counts = item.partition("=")
                scales[int(device)] = float(counts)
            files = args.csv if len(args.csv) > 1 else args.csv[0]
            import_csv(
                files,
                args.out,
                args.classes,
                args.force,
                scales=scales or None,
                gt=args.gt,
                gt_filter=args.gt_filter,
            )
        elif args.command == "info":
            show_info(args.path)
        elif args.command == "export":
            run_export(args)
    except (OSError, ValueError, duckdb.Error) as e:
        parser.exit(1, f"error: {e}\n")
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
