"""Ornitela tag files: raw counts and calibrated exports."""

import json

import numpy as np
import pandas as pd
import pytest
from conftest import DATA, needs, table, write_csv

from bird_behavior_annotator.importer import import_csv
from bird_behavior_annotator.ornitela import kind_of, still_scale

ACC_CORRECT = DATA / "brent_goose" / "ACC_correct"
SEGMENTS = DATA / "brent_goose_final" / "brent_goose_segments_v2.csv"

RAW = [
    "device_id",
    "UTC_datetime",
    "datatype",
    "Latitude",
    "Longitude",
    "MSL_altitude_m",
    "speed_km/h",
    "acc_x",
    "acc_y",
    "acc_z",
    "UTC_timestamp",
]
CALIBRATED = [
    "device_id",
    "UTC_datetime",
    "datatype",
    "Latitude",
    "Longitude",
    "Altitude_m",
    "speed_km_h",
    "acc_x",
    "acc_y",
    "acc_z",
    "x_g",
    "y_g",
    "z_g",
]


def raw_row(device, ms, datatype, acc=(600, 0, 800), gps=None):
    """A row of a raw export at ms after 2025-10-14 10:00:00."""
    t = pd.Timestamp("2025-10-14 10:00:00") + pd.Timedelta(milliseconds=ms)
    lat, lon, alt, kmh = gps or (None, None, None, None)
    stamp = t.strftime("%Y-%m-%d %H:%M:%S.") + f"{t.microsecond // 1000:03d}"
    row = [device, t.strftime("%Y-%m-%d %H:%M:%S"), datatype, lat, lon, alt, kmh]
    return row + list(acc) + [stamp]


def raw_rows():
    """Tag 1: a fix, then 2.05 s later a burst of 25 records whose second the
    tag writes late at records 19-21; a fix at 0, 0; a burst 10 min on, with no
    fix near. Tag 2: a fix and a burst."""
    rows = [raw_row(1, 0, "GPS", gps=(53.0, 5.0, 4, 36))]
    ms = [2050 + 50 * k for k in range(19)]  # 02.050 to 02.950
    ms += [2000, 2050, 2100]  # written 1 s late: 03.000, 03.050, 03.100
    ms += [3150, 3200, 3250]
    types = ["SEN_ACC_20Hz_START"] + ["SEN_ACC_20Hz"] * 23 + ["SEN_ACC_20Hz_END"]
    rows += [raw_row(1, m, k) for m, k in zip(ms, types)]
    rows.append(raw_row(1, 300_000, "GPS", gps=(0, 0, 0, 0)))
    rows += [raw_row(1, 600_000 + 50 * k, "SEN_ACC_20Hz") for k in range(5)]
    rows[-5][2] = "SEN_ACC_20Hz_START"
    rows.append(raw_row(2, 0, "GPS", gps=(52.0, 4.0, -3, 0)))
    rows += [
        raw_row(2, 2050 + 50 * k, "SEN_ACC_20Hz", acc=(0, 0, 900)) for k in range(4)
    ]
    rows[-4][2] = "SEN_ACC_20Hz_START"
    return rows


def test_kind(tmp_path):
    raw = write_csv(tmp_path / "raw.csv", raw_rows(), RAW)
    calibrated = write_csv(tmp_path / "cal.csv", [], CALIBRATED)
    other = write_csv(tmp_path / "other.csv", [[1, 2]], ["a", "b"])
    assert kind_of(raw) == "raw"
    assert kind_of(calibrated) == "calibrated"
    assert kind_of(other) is None


def test_still_scale():
    # Still at 1000 counts, then moving: the scale is the still length
    rng = np.random.default_rng(0)
    x = np.r_[np.full(400, 600.0), rng.normal(0, 800, 400)]
    y = np.r_[np.zeros(400), rng.normal(0, 800, 400)]
    z = np.r_[np.full(400, 800.0), rng.normal(0, 800, 400)]
    assert still_scale(x, y, z) == pytest.approx(1000)


def test_raw(tmp_path):
    raw = write_csv(tmp_path / "raw.csv", raw_rows(), RAW)
    folder = tmp_path / "ds"
    meta = import_csv(raw, folder, classes="goose", log=lambda *_: None)
    assert meta["source"]["kind"] == "ornitela raw"
    assert meta["source"]["scales"] == {"1": 1000.0, "2": 900.0}
    assert meta["source"]["columns"] == 13
    c = meta["counts"]
    assert (c["birds"], c["records"], c["bursts"]) == (2, 34, 3)
    # Fixes: the 2 with a position, and the burst with no fix near; not 0, 0
    assert (c["fixes"], c["fixes_with_position"]) == (3, 2)

    r = table(folder, "records")
    one = r[r.device == 1]
    # Counts to g: x is acc_y, y is acc_x
    assert np.allclose(one[["x", "y", "z"]].to_numpy(), [0.0, 0.6, 0.8])
    t0 = pd.Timestamp("2025-10-14 10:00:00")
    ms = ((one.t - t0).dt.total_seconds() * 1000).round().astype(int).tolist()
    # The late second corrected: time goes on, no record shares its time
    assert ms[:25] == [2050 + 50 * k for k in range(19)] + [3000, 3050, 3100] + [
        3150,
        3200,
        3250,
    ]
    assert ms[25:] == [600_000 + 50 * k for k in range(5)]
    assert one.idx.tolist() == list(range(25)) + list(range(5))
    # The first burst belongs to the fix 2.05 s before; the last to its own start
    assert (one.fix_t.iloc[0] - t0).total_seconds() == 0
    assert (one.fix_t.iloc[-1] - t0).total_seconds() == 600

    f = table(folder, "fixes")
    first = f[(f.device == 1) & (f.t == t0)].iloc[0]
    assert (first.lat, first.lon, first.alt, first.speed) == (53.0, 5.0, 4, 10.0)
    assert f[(f.device == 1)].lat.isna().sum() == 1
    b = table(folder, "bursts")
    assert sorted(b.n_records) == [4, 5, 25]


def test_gt_labels(tmp_path):
    raw = write_csv(tmp_path / "raw.csv", raw_rows(), RAW)
    # Labels by tag and time; only the rows of the clean set
    gt = write_csv(
        tmp_path / "gt.csv",
        [
            ["clean", 1, "2025-10-14 10:00:02.150", "Walking", 0, 0.6, 0.8],
            ["clean", 1, "2025-10-14 10:00:02.200", "Walking", 0, 0.6, 0.8],
            ["transition", 1, "2025-10-14 10:00:02.250", "Walking", 0, 0.6, 0.8],
            ["clean", 2, "2025-10-14T10:00:02.050Z", "Sitting", 0, 0, 1],
            ["clean", 2, "2025-10-14 10:00:02.100", "Sitting", 0, 0, 1],
        ],
        ["set", "device_id", "time_utc", "label", "x", "y", "z"],
    )
    folder = tmp_path / "ds"
    meta = import_csv(
        raw, folder, "goose", gt=gt, gt_filter="set=clean", log=lambda *_: None
    )
    assert meta["source"]["gt"]["rows"] == 4
    assert meta["counts"]["gt_records"] == 4
    g = table(folder, "gt").sort_values(["device", "t_start"])
    assert g[["device", "label", "n_records"]].values.tolist() == [
        [1, 9, 2],
        [2, 10, 2],
    ]

    # Unknown label names stop the import
    bad = write_csv(
        tmp_path / "bad.csv",
        [[1, "2025-10-14 10:00:02.100", "Dancing"]],
        ["device_id", "time_utc", "label"],
    )
    with pytest.raises(ValueError, match="Dancing"):
        import_csv(raw, tmp_path / "ds2", "goose", gt=bad, log=lambda *_: None)


def test_two_labels_at_a_time_written_twice(tmp_path):
    raw = write_csv(tmp_path / "raw.csv", raw_rows(), RAW)
    # 02.050 is written twice: the record of 02.050 and the late one (03.050).
    # Without x, y, z both get the label; with them, only the one that fits.
    rows = [[1, "2025-10-14 10:00:02.050", "Grooming"]]
    plain = write_csv(tmp_path / "plain.csv", rows, ["device_id", "time_utc", "label"])
    import_csv(raw, tmp_path / "a", "goose", gt=plain, log=lambda *_: None)
    assert table(tmp_path / "a", "gt").n_records.sum() == 2

    raw2 = raw_rows()
    raw2[21][7:10] = [0, 600, 800]  # the late 02.050 record: other values
    raw2 = write_csv(tmp_path / "raw2.csv", raw2, RAW)
    rows = [rows[0] + [0.6, 0, 0.8]]  # x, y, z of the late record
    fit = write_csv(
        tmp_path / "fit.csv", rows, ["device_id", "time_utc", "label", "x", "y", "z"]
    )
    import_csv(raw2, tmp_path / "b", "goose", gt=fit, log=lambda *_: None)
    g = table(tmp_path / "b", "gt")
    assert g.n_records.tolist() == [1]
    assert g.t_start.iloc[0] == pd.Timestamp("2025-10-14 10:00:03.050")


def test_calibrated(tmp_path):
    rows = [[7, "2025-06-01 00:03:40", "GPS", 51.9, 4.1, 9, 18, 0, 0, 0, 0, 0, 0]]
    for k in range(20):
        rows.append(
            [7, "2025-06-01 00:03:41", "SENSORS", "", "", "", "", 1, 2, 3]
            + [0.1, 0.2, 0.9]
        )
    path = write_csv(tmp_path / "cal.csv", rows, CALIBRATED)
    folder = tmp_path / "ds"
    meta = import_csv(path, folder, log=lambda *_: None)
    assert meta["source"]["kind"] == "ornitela calibrated"
    assert meta["source"]["scales"] == {"7": 1.0}
    r = table(folder, "records")
    assert len(r) == 20
    assert np.allclose(r[["x", "y", "z"]].to_numpy(), [0.2, 0.1, 0.9])
    t0 = pd.Timestamp("2025-06-01 00:03:41")
    assert ((r.t - t0).dt.total_seconds() * 1000).round().tolist() == list(
        range(0, 1000, 50)
    )
    assert (r.fix_t == pd.Timestamp("2025-06-01 00:03:40")).all()
    f = table(folder, "fixes")
    assert f[["lat", "lon", "alt", "speed"]].values.tolist() == [[51.9, 4.1, 9, 5.0]]


def test_several_files_and_scale_option(tmp_path):
    rows = raw_rows()
    a = write_csv(tmp_path / "a.csv", [r for r in rows if r[0] == 1], RAW)
    b = write_csv(tmp_path / "b.csv", [r for r in rows if r[0] == 2], RAW)
    with pytest.raises(ValueError, match="--out"):
        import_csv([a, b], log=lambda *_: None)
    meta = import_csv([a, b], tmp_path / "ds", scales={2: 450}, log=lambda *_: None)
    assert meta["source"]["scales"] == {"1": 1000.0, "2": 450.0}
    r = table(tmp_path / "ds", "records")
    assert np.allclose(r[r.device == 2].z, 2.0)
    assert json.loads((tmp_path / "ds" / "dataset.json").read_text())["source"][
        "files"
    ] == [str(a.resolve()), str(b.resolve())]


@needs(ACC_CORRECT)
@needs(SEGMENTS)
def test_brent_goose_tags(tmp_path):
    files = sorted(ACC_CORRECT.glob("*.csv"))
    meta = import_csv(
        files,
        tmp_path / "ds",
        "goose",
        gt=SEGMENTS,
        gt_filter="set=clean",
        log=lambda *_: None,
    )
    c = meta["counts"]
    assert (c["birds"], c["records"], c["bursts"]) == (3, 1_333_052, 3_377)
    assert c["gt_records"] == 56_300
    # bird-behavior's calibration gives 1044.0, 962.7 and 961.4 counts per g
    scales = meta["source"]["scales"]
    assert scales["240932"] == pytest.approx(1044.0, abs=0.1)
    assert scales["370389"] == pytest.approx(962.7, abs=0.1)
    assert scales["370393"] == pytest.approx(961.4, abs=0.1)
    # GT records per label: as many as rows in the clean label set
    seg = pd.read_csv(SEGMENTS, usecols=["set", "label"])
    want = seg[seg.set == "clean"].label.value_counts()
    names = meta["classes"]
    from bird_behavior_annotator.classes import CLASS_SETS

    codes = {n: i for i, n in enumerate(CLASS_SETS[names].names)}
    got = table(tmp_path / "ds", "gt").groupby("label").n_records.sum()
    assert {n: got[codes[n]] for n in want.index} == want.to_dict()


def test_command_line(tmp_path, capsys):
    from bird_behavior_annotator.__main__ import main

    rows = raw_rows()
    a = write_csv(tmp_path / "a.csv", [r for r in rows if r[0] == 1], RAW)
    b = write_csv(tmp_path / "b.csv", [r for r in rows if r[0] == 2], RAW)
    gt = write_csv(
        tmp_path / "gt.csv",
        [["clean", 2, "2025-10-14 10:00:02.050", "Sitting"]],
        ["set", "device_id", "time_utc", "label"],
    )
    folder = tmp_path / "ds"
    args = ["import", str(a), str(b), "--out", str(folder), "--classes", "goose"]
    args += ["--scale", "2=450", "--gt", str(gt), "--gt-filter", "set=clean"]
    main(args)
    main(["info", str(folder)])
    out = capsys.readouterr().out
    assert "ornitela raw, 2 file(s)" in out
    assert "Counts per g    1: 1000, 2: 450" in out
    assert "(set=clean)" in out
    assert table(folder, "gt").n_records.tolist() == [1]
