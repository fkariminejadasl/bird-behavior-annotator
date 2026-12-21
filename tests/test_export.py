"""Export: the rows of the imported CSV, with the annotation as label."""

import pandas as pd
import pytest
from conftest import GOOSE, GULL_EXAMPLE, STARTS_GIMU, needs, read_csv, same_rows

from bird_behavior_annotator.__main__ import main
from bird_behavior_annotator.dataset import Dataset
from bird_behavior_annotator.export import export_csv
from bird_behavior_annotator.importer import import_csv
from bird_behavior_annotator.labels import Labels


def dataset(csv, folder, **kw):
    import_csv(csv, folder, log=lambda s: None, **kw)
    return Dataset(folder)


@pytest.mark.parametrize(
    "csv, fmt, classes",
    [
        (GULL_EXAMPLE, "app", "gull"),
        pytest.param(STARTS_GIMU, "app", "gull", marks=needs(STARTS_GIMU)),
        pytest.param(STARTS_GIMU, "starts", "gull", marks=needs(STARTS_GIMU)),
        pytest.param(GOOSE, "starts", "goose", marks=needs(GOOSE)),
    ],
)
def test_no_annotation_and_gt_gives_the_csv_back(tmp_path, csv, fmt, classes):
    ds = dataset(csv, tmp_path / "ds", classes=classes)
    out = tmp_path / "out.csv"
    r = export_csv(ds, out, None, fill_gt=True, fmt=fmt)
    original = read_csv(csv)
    if fmt == "starts":  # the first 8 columns, the pred label is not in them
        original = original.iloc[:, :8]
    assert r["rows"] == len(original) and r["annotation_rows"] == 0
    same_rows(read_csv(out), original)


def test_annotation_in_the_label_column(tmp_path):
    ds = dataset(GULL_EXAMPLE, tmp_path / "ds")
    lab = Labels(ds, "ann")
    df = read_csv(GULL_EXAMPLE)
    first = pd.Timestamp(df.date_time[0]).value // 10**6
    lab.edit("set", 6004, first, first + 500, 3)  # the first 10 records
    out = tmp_path / "out.csv"
    r = export_csv(ds, out, lab, fmt="starts")
    got = read_csv(out)
    assert (r["rows"], r["annotation_rows"], r["unlabeled_rows"]) == (4300, 10, 4290)
    assert got.shape == (4300, 8)
    assert (got["gt"][:10] == 3).all() and (got["gt"][10:] == -1).all()
    # Everything else as in the CSV
    same_rows(got.drop(columns="gt"), df.iloc[:, :8].drop(columns="gt"))

    r = export_csv(ds, out, lab, fmt="app", only_labeled=True)
    got = read_csv(out)
    assert r["rows"] == 10 and got.shape == (10, 13)
    assert (got.pred == df.pred[:10]).all() and (got.alt == df.alt[:10]).all()


def test_fill_with_gt(tmp_path):
    rows = [[1, "2020-01-01 00:00:00", i, 5, 0, 0, 1, 0] for i in range(20)]
    csv = tmp_path / "s.csv"
    csv.write_text("\n".join(",".join(map(str, r)) for r in rows) + "\n")
    ds = dataset(csv, tmp_path / "ds")
    lab = Labels(ds, "ann")
    t0 = pd.Timestamp("2020-01-01").value // 10**6
    lab.edit("set", 1, t0 + 500, t0 + 1000, 2)
    out = tmp_path / "out.csv"
    r = export_csv(ds, out, lab, fill_gt=True)
    assert (r["annotation_rows"], r["gt_rows"], r["unlabeled_rows"]) == (10, 10, 0)
    assert read_csv(out)["gt"].tolist() == [5] * 10 + [2] * 10


def test_export_command(tmp_path, capsys):
    folder = tmp_path / "ds"
    ds = dataset(GULL_EXAMPLE, folder)
    Labels(ds, "fatemeh").edit("set", 6004, 0, 2_000_000_000_000, 4)
    main(["export", str(folder)])  # one label file: no --annotator needed
    out = folder / "export_fatemeh_starts.csv"
    assert "4,300 rows (8 columns)" in capsys.readouterr().out
    assert (read_csv(out)["gt"] == 4).all()
    Labels(ds, "other")
    with pytest.raises(SystemExit):
        main(["export", str(folder)])  # two files: say whose
    assert "--annotator" in capsys.readouterr().err
    main(["export", str(folder), "--annotator", "other", "--format", "app"])
    assert (read_csv(folder / "export_other_app.csv")["gt"] == -1).all()
