"""The annotation file: label, erase, copy, undo, history, saved on disk."""

import pandas as pd
import pytest
from conftest import write_csv

from bird_behavior_annotator.dataset import Dataset
from bird_behavior_annotator.importer import import_csv
from bird_behavior_annotator.labels import Labels

T0 = int(pd.Timestamp("2020-01-01").value // 10**6)  # ms
B = T0 + 300_000  # the second burst
ALL = (T0, T0 + 3600_000)


@pytest.fixture
def ds(tmp_path):
    """Bird 1: burst A at 00:00, 20 records, GT 5 then 6 (10 records each),
    pred 2; burst B at 00:05, 20 records, no GT, pred 3."""
    rows = []
    for i in range(20):
        rows.append(["2020-01-01 00:00:00", i, 5 if i < 10 else 6, 2])
    for i in range(20):
        rows.append(["2020-01-01 00:05:00", i, -1, 3])
    rows = [[1, t, i, gt, 0, 0, 1, 2.0, p, 0.9, 52, 4] for t, i, gt, p in rows]
    csv = write_csv(tmp_path / "s.csv", rows)
    import_csv(csv, tmp_path / "ds", log=lambda s: None)
    return Dataset(tmp_path / "ds")


def stretches(lab):
    return [
        (iv["t_start"] - T0, iv["t_end"] - T0, iv["label"], iv["n_records"])
        for iv in lab.intervals(1, *ALL)
    ]


def test_label_is_cut_at_gaps(ds):
    lab = Labels(ds, "ann")
    r = lab.edit("set", 1, T0, T0 + 400_000, 1)
    assert r["n_records"] == 40 and r["n_before"] == 0
    # One stretch per burst, from the first record to the last + 50 ms
    assert stretches(lab) == [(0, 1000, 1, 20), (300_000, 301_000, 1, 20)]
    assert lab.path.name == "labels_ann.sqlite" and lab.path.exists()


def test_label_over_labels_and_erase(ds):
    lab = Labels(ds, "ann")
    lab.edit("set", 1, *ALL, 1)
    lab.edit("set", 1, T0 + 250, T0 + 500, 4)
    assert stretches(lab) == [
        (0, 250, 1, 5),
        (250, 500, 4, 5),
        (500, 1000, 1, 10),
        (300_000, 301_000, 1, 20),
    ]
    r = lab.edit("erase", 1, T0 + 100, T0 + 300_500)
    assert r["n_before"] == 18 + 10
    assert stretches(lab) == [(0, 100, 1, 2), (300_500, 301_000, 1, 10)]


def test_copy_gt_and_pred(ds):
    lab = Labels(ds, "ann")
    lab.edit("set", 1, *ALL, 7)
    lab.edit("copy_gt", 1, *ALL)
    # Burst B has no GT, so no label there now
    assert stretches(lab) == [(0, 500, 5, 10), (500, 1000, 6, 10)]
    lab.edit("copy_pred", 1, T0 + 500, B + 500)
    assert stretches(lab) == [
        (0, 500, 5, 10),
        (500, 1000, 2, 10),
        (300_000, 300_500, 3, 10),
    ]


def test_undo_goes_back_step_by_step(ds):
    lab = Labels(ds, "ann")
    states = [stretches(lab)]
    for action, start, end, label in [
        ("set", T0, B + 1000, 1),
        ("set", T0 + 250, T0 + 750, 4),
        ("erase", T0 + 600, B + 200, None),
        ("copy_pred", T0, T0 + 300, None),
    ]:
        lab.edit(action, 1, start, end, label)
        states.append(stretches(lab))
    for state in reversed(states[:-1]):
        assert lab.undo() is not None
        assert stretches(lab) == state
    assert lab.undo() is None
    history = lab.history()
    assert [h["action"] for h in history] == ["undo"] * 4 + [
        "copy_pred",
        "erase",
        "set",
        "set",
    ]
    assert all(h["undone"] for h in history[4:]) and history[0]["annotator"] == "ann"


def test_saved_on_disk(ds):
    lab = Labels(ds, "ann")
    lab.edit("set", 1, *ALL, 3)
    lab.close()
    again = Labels(ds, "ann")
    assert stretches(again) == [(0, 1000, 3, 20), (300_000, 301_000, 3, 20)]
    assert len(again.history()) == 1


def test_wrong_input(ds):
    with pytest.raises(ValueError, match="letters"):
        Labels(ds, "a b")
    lab = Labels(ds, "ann")
    with pytest.raises(ValueError, match="class"):
        lab.edit("set", 1, *ALL, 10)
    with pytest.raises(ValueError, match="empty"):
        lab.edit("set", 1, T0 + 5, T0 + 5, 1)
    with pytest.raises(ValueError, match="action"):
        lab.edit("paint", 1, *ALL, 1)
    assert stretches(lab) == [] and lab.history() == []


def test_map_and_navigator_show_the_annotation(ds):
    lab = Labels(ds, "ann")
    lab.edit("set", 1, T0, T0 + 250, 4)
    lab.edit("set", 1, T0 + 250, T0 + 1000, 8)
    lab.edit("set", 1, B, B + 1000, 9)
    tr = ds.track(1, *ALL, lab.frame())
    assert tr["ann"] == [8, 9] and tr["ann_mixed"] == [True, False]
    assert tr["gt"][0] in (5, 6) and tr["gt"][1] is None  # 5, 6: 10 records each
    nav = ds.navigator(1, 2, lab.frame())
    assert nav["ann"] == [8, 9]
    assert "ann" not in ds.navigator(1, 2)
