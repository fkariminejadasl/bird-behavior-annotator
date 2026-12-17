"""Reading a dataset folder, and the command line."""

import numpy as np
import pandas as pd
import pytest
from conftest import GULL_EXAMPLE, read_csv

from bird_behavior_annotator.__main__ import main
from bird_behavior_annotator.dataset import Dataset
from bird_behavior_annotator.importer import import_csv


@pytest.fixture(scope="module")
def gull(tmp_path_factory):
    folder = tmp_path_factory.mktemp("gull") / "ds"
    import_csv(GULL_EXAMPLE, folder, log=lambda s: None)
    return Dataset(folder)


def test_birds(gull):
    (bird,) = gull.birds()
    assert bird["device"] == 6004
    assert (bird["records"], bird["fixes"], bird["with_position"]) == (4300, 93, 93)
    assert (bird["gt_records"], bird["pred_records"]) == (0, 4300)
    df = read_csv(GULL_EXAMPLE)
    assert bird["first"] == pd.Timestamp(df.date_time.min())
    last = df[df.date_time == df.date_time.max()].idx.max()
    assert bird["last"] == pd.Timestamp(df.date_time.max()) + pd.Timedelta(
        milliseconds=50 * last
    )


def test_label_counts(gull):
    df = read_csv(GULL_EXAMPLE)
    expected = df.pred.value_counts().sort_index()
    counts = gull.label_counts()
    assert {c["label"]: c["pred_records"] for c in counts} == expected.to_dict()
    assert all(c["gt_records"] == 0 for c in counts)


def test_records_window(gull):
    """A 10 s window from the first fix: its records, in time order."""
    df = read_csv(GULL_EXAMPLE)
    fix = df.date_time.iloc[0]
    start = int(pd.Timestamp(fix).value // 10**6)
    r = gull.records(6004, start, start + 10_000)
    burst = df[df.date_time == fix]
    expected = start + 50 * burst.idx.to_numpy()
    expected = expected[expected < start + 10_000]
    np.testing.assert_array_equal(r["t"], expected)
    np.testing.assert_allclose(r["x"], burst.x.to_numpy()[: len(expected)])
    assert len(gull.records(6004, start - 10_000, start)["t"]) == 0
    assert len(gull.records(1, start, start + 10_000)["t"]) == 0


def test_not_a_dataset(tmp_path):
    with pytest.raises(FileNotFoundError, match="dataset.json"):
        Dataset(tmp_path)


def test_command_line(tmp_path, capsys):
    folder = tmp_path / "ds"
    main(["import", str(GULL_EXAMPLE), "--out", str(folder)])
    assert "4,300 records, 93 fixes" in capsys.readouterr().out
    main(["info", str(folder)])
    out = capsys.readouterr().out
    assert "6004" in out and "4,300" in out and "5 SitStand" in out
    with pytest.raises(SystemExit) as e:
        main(["import", str(GULL_EXAMPLE), "--out", str(folder)])
    assert e.value.code == 1
    assert "--force" in capsys.readouterr().err
