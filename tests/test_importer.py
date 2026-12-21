"""CSV to dataset folder: counts, record times, bouts, and nothing lost."""

import json

import pandas as pd
import pytest
from conftest import (
    GOOSE,
    GULL_EXAMPLE,
    STARTS_GIMU,
    needs,
    read_csv,
    rebuild,
    same_rows,
    table,
    write_csv,
)

from bird_behavior_annotator.importer import default_folder, import_csv, sniff

T0 = pd.Timestamp("2020-01-01 00:00:00")


def ms(n: float) -> pd.Timedelta:
    return pd.Timedelta(milliseconds=n)


def quiet(text):
    pass


def check_against_csv(csv, folder) -> None:
    """Counts per bird and per fix, as pandas finds them in the CSV."""
    df = read_csv(csv)
    n_columns = df.shape[1]
    df["fix_t"] = pd.to_datetime(df.date_time)
    records = table(folder, "records")
    fixes = table(folder, "fixes")
    bursts = table(folder, "bursts")

    expected = df.groupby("device").size()
    assert records.groupby("device").size().to_dict() == expected.to_dict()
    expected = df.groupby("device").fix_t.nunique()
    assert fixes.groupby("device").size().to_dict() == expected.to_dict()
    assert bursts.groupby("device").size().to_dict() == expected.to_dict()

    # One burst per fix: its records, first and last record time
    g = df.groupby(["device", "fix_t"]).idx.agg(["size", "min", "max"]).reset_index()
    expected = pd.DataFrame(
        {
            "device": g.device,
            "fix_t": g.fix_t,
            "n_records": g["size"],
            "t_start": g.fix_t + pd.to_timedelta(g["min"] * 50, unit="ms"),
            "t_end": g.fix_t + pd.to_timedelta((g["max"] + 1) * 50, unit="ms"),
        }
    )
    got = bursts.sort_values(["device", "fix_t"]).reset_index(drop=True)
    pd.testing.assert_frame_equal(got[expected.columns], expected, check_dtype=False)

    # Sorted by bird and time
    assert records.equals(
        records.sort_values(["device", "t"], kind="stable").reset_index(drop=True)
    )
    # Nothing lost: the rows come back
    same_rows(rebuild(folder, n_columns), read_csv(csv))


def test_gull_example(tmp_path):
    meta = import_csv(GULL_EXAMPLE, tmp_path / "ds", log=quiet)
    c = meta["counts"]
    assert (c["birds"], c["records"], c["fixes"], c["bursts"]) == (1, 4300, 93, 93)
    assert (c["gt_bouts"], c["pred_records"], c["fixes_with_position"]) == (
        0,
        4300,
        93,
    )
    assert json.loads((tmp_path / "ds" / "dataset.json").read_text()) == meta
    check_against_csv(GULL_EXAMPLE, tmp_path / "ds")


@needs(STARTS_GIMU)
def test_starts_gimu(tmp_path):
    meta = import_csv(STARTS_GIMU, tmp_path / "ds", log=quiet)
    c = meta["counts"]
    assert (c["birds"], c["records"], c["fixes"]) == (19, 86760, 1822)
    assert c["gt_records"] == 86760
    check_against_csv(STARTS_GIMU, tmp_path / "ds")


@needs(GOOSE)
def test_goose(tmp_path):
    meta = import_csv(GOOSE, tmp_path / "ds", classes="goose", log=quiet)
    c = meta["counts"]
    assert (c["birds"], c["records"], c["fixes"]) == (3, 334840, 31)
    assert (c["gt_records"], c["pred_records"], c["fixes_with_position"]) == (
        334840,
        0,
        0,
    )
    check_against_csv(GOOSE, tmp_path / "ds")


def test_bouts_gaps_and_order(tmp_path):
    """8 columns, two birds, out of order in the file; records missing."""
    rows = []
    # bird 2: two fixes 1 s apart, one label: two bouts, one per fix
    for fix in ["2020-01-01 00:00:10", "2020-01-01 00:00:11"]:
        rows += [[2, fix, i, 0, 0.1, 0.2, 1.0, 3.0] for i in range(20)]
    # bird 1, later fix: no label
    rows += [[1, "2020-01-01 00:05:00", i, -1, 0, 0, 1, 2.0] for i in range(20)]
    # bird 1: label 5 on 0-59, 60-70 missing, label 6 on 71-90;
    # records 30-33 missing too, a hole shorter than 0.5 s
    rows += [
        [1, "2020-01-01 00:00:00", i, 5 if i < 60 else 6, i / 100, 0, 1, 1.5]
        for i in list(range(30)) + list(range(34, 60)) + list(range(71, 91))
    ]
    csv = write_csv(tmp_path / "starts.csv", rows)
    folder = tmp_path / "ds"
    import_csv(csv, folder, log=quiet)

    gt = table(folder, "gt")
    expected = pd.DataFrame(
        [
            [1, T0, T0 + ms(3000), 5, 56, T0],
            [1, T0 + ms(3550), T0 + ms(4550), 6, 20, T0],
            [2, T0 + ms(10000), T0 + ms(11000), 0, 20, T0 + ms(10000)],
            [2, T0 + ms(11000), T0 + ms(12000), 0, 20, T0 + ms(11000)],
        ],
        columns=["device", "t_start", "t_end", "label", "n_records", "fix_t"],
    )
    pd.testing.assert_frame_equal(gt, expected, check_dtype=False)

    bursts = table(folder, "bursts")
    assert bursts.device.tolist() == [1, 1, 2, 2]
    assert bursts.n_records.tolist() == [76, 20, 20, 20]
    assert bursts.t_end[0] == T0 + ms(4550)

    fixes = table(folder, "fixes")
    assert fixes.lat.isna().all() and fixes.alt.isna().all()
    assert fixes.speed.tolist() == [1.5, 2.0, 3.0, 3.0]
    assert len(table(folder, "pred")) == 0

    # Seconds of bird 1, first fix: 20, 10 + 6, 20, 9 (71-79), 11 (80-90)
    s = table(folder, "seconds")
    s = s[(s.device == 1) & (s.t < T0 + ms(10000))]
    assert s.n_records.tolist() == [20, 16, 20, 9, 11]
    assert s.activity.iloc[0] == pytest.approx(pd.Series(range(20)).std(ddof=0) / 100)

    records = table(folder, "records")
    assert records.device.is_monotonic_increasing
    same_rows(rebuild(folder, 8), read_csv(csv))


def test_header_iso_km_h_and_no_index(tmp_path):
    """As Simon's file: header, ISO time, km/h, rows without an index, and an
    index that starts again at 0 for each 20 records."""
    header = (
        "device_id,date_time,index,ground_truth_label,imu_x,imu_y,imu_z,"
        "gps_km_h,label,confidence,latitude,longitude"
    ).split(",")
    rows = [[7, "2025-05-01T00:02:30Z", None, -1, 100, 0, 1, 36, 4, 0.9, 52, 4]]
    rows += [
        [7, "2025-05-01T00:02:31Z", n % 20, -1, n, 0, 1, 36]
        + ([4, 0.9] if n < 20 else [5, 0.8])
        + [52.1, 4.1]
        for n in range(40)
    ]
    csv = write_csv(tmp_path / "app.csv", rows, header)
    assert sniff(csv) == {"columns": 12, "header": True, "speed_unit": "km/h"}
    folder = tmp_path / "ds"
    meta = import_csv(csv, folder, log=quiet)
    assert meta["source"]["speed_unit"] == "km/h"

    t1 = pd.Timestamp("2025-05-01 00:02:30")
    t2 = pd.Timestamp("2025-05-01 00:02:31")
    records = table(folder, "records")
    assert records.speed.tolist() == pytest.approx([10.0] * 41)
    # The 40 records of :31 in file order (x is the place in the file)
    assert records.x.tolist() == [100] + list(range(40))
    assert records.t.tolist() == [t1] + [t2 + ms(50 * n) for n in range(40)]
    assert records.idx.isna().tolist() == [True] + [False] * 40

    pred = table(folder, "pred")
    assert pred.label.tolist() == [4, 4, 5]
    assert pred.n_records.tolist() == [1, 20, 20]
    assert pred.t_start.tolist() == [t1, t2, t2 + ms(1000)]
    assert pred.model.tolist() == ["csv"] * 3
    assert table(folder, "fixes").lat.tolist() == [52, 52.1]


def test_same_index_twice_is_kept(tmp_path):
    """As in the goose file: two segments overlap by two indices."""
    rows = [[1, "2020-01-01 00:00:00", i, 3, i, 0, 1, 0] for i in range(20)]
    rows += [[1, "2020-01-01 00:00:00", 18 + i, 3, 100 + i, 0, 1, 0] for i in range(20)]
    csv = write_csv(tmp_path / "s.csv", rows)
    import_csv(csv, tmp_path / "ds", log=quiet)
    records = table(tmp_path / "ds", "records")
    assert len(records) == 40
    # Same time: file order
    assert records.x.tolist() == list(range(19)) + [100, 19] + list(range(101, 120))
    assert records.t.iloc[-1] == T0 + ms(50 * 37)
    gt = table(tmp_path / "ds", "gt")
    assert gt.n_records.tolist() == [40]


def test_index_minus_one_means_none(tmp_path):
    rows = [[1, "2020-01-01 00:00:00", -1, 2, i, 0, 1, 0] for i in range(25)]
    csv = write_csv(tmp_path / "s.csv", rows)
    import_csv(csv, tmp_path / "ds", log=quiet)
    records = table(tmp_path / "ds", "records")
    assert records.t.tolist() == [T0 + ms(50 * i) for i in range(25)]
    assert (records.idx == -1).all()


def test_existing_dataset_and_force(tmp_path):
    folder = tmp_path / "ds"
    import_csv(GULL_EXAMPLE, folder, log=quiet)
    with pytest.raises(FileExistsError):
        import_csv(GULL_EXAMPLE, folder, log=quiet)
    (folder / "labels_ann.sqlite").write_text("keep me")
    import_csv(GULL_EXAMPLE, folder, force=True, log=quiet)
    assert (folder / "labels_ann.sqlite").read_text() == "keep me"
    assert not (folder / ".import").exists()


def test_default_folder_and_bad_files(tmp_path):
    assert default_folder(tmp_path / "a.csv") == tmp_path / "a_dataset"
    csv = write_csv(tmp_path / "five.csv", [[1, 2, 3, 4, 5]])
    with pytest.raises(ValueError, match="8, 12 or 13 columns"):
        import_csv(csv, tmp_path / "ds", log=quiet)
    csv = write_csv(tmp_path / "time.csv", [[1, "yesterday", 0, -1, 0, 0, 1, 0]])
    with pytest.raises(Exception, match="yesterday"):
        import_csv(csv, tmp_path / "ds2", log=quiet)
    assert not (tmp_path / "ds2" / "dataset.json").exists()
    assert not (tmp_path / "ds2" / ".import").exists()


def test_rows_without_device_or_time_are_skipped(tmp_path):
    rows = [[1, "2020-01-01 00:00:00", i, -1, 0, 0, 1, 0] for i in range(3)]
    rows += [[None, "2020-01-01 00:00:00", 3, -1, 0, 0, 1, 0]]
    rows += [[1, None, 4, -1, 0, 0, 1, 0]]
    csv = write_csv(tmp_path / "s.csv", rows)
    meta = import_csv(csv, tmp_path / "ds", log=quiet)
    c = meta["counts"]
    assert (c["rows"], c["rows_skipped"], c["rows_repeated"]) == (5, 2, 0)
    assert c["records"] == 3


def test_repeated_rows_kept_once(tmp_path):
    """As in Simon's file: every row of a burst twice, one after the other."""
    rows = []
    for i in range(20):
        rows += [[1, "2020-01-01 00:00:00", i, -1, i, 0, 1, 0, 5, 0.9, 52, 4]] * 2
    csv = write_csv(tmp_path / "s.csv", rows)
    meta = import_csv(csv, tmp_path / "ds", log=quiet)
    c = meta["counts"]
    assert (c["rows"], c["rows_repeated"], c["records"]) == (40, 20, 20)
    records = table(tmp_path / "ds", "records")
    assert records.x.tolist() == list(range(20))
    assert records.t.tolist() == [T0 + ms(50 * i) for i in range(20)]
