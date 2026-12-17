"""The viewer's data: IMU window, seek, bursts, overview, navigator; the
server; and the command that runs the app."""

import json
import urllib.request

import numpy as np
import pandas as pd
import pytest
from conftest import GULL_EXAMPLE, running_app, write_csv

from bird_behavior_annotator import __main__ as cli
from bird_behavior_annotator.dataset import MAX_POINTS, Dataset
from bird_behavior_annotator.importer import import_csv

T0 = int(pd.Timestamp("2020-01-01").value // 10**6)  # ms


def quiet(text):
    pass


@pytest.fixture(scope="module")
def two_bursts(tmp_path_factory):
    """Bird 1: two bursts of 20 records, 5 min apart; GT 5, then 6."""
    rows = []
    for fix, label in [("2020-01-01 00:00:00", 5), ("2020-01-01 00:05:00", 6)]:
        rows += [[1, fix, i, label, i / 10, 0, 1, 2.0] for i in range(20)]
    tmp = tmp_path_factory.mktemp("two")
    folder = tmp / "ds"
    import_csv(write_csv(tmp / "s.csv", rows), folder, log=quiet)
    return Dataset(folder)


def test_window_squeezes_gaps(two_bursts):
    w = two_bursts.window(1, T0, 10)
    assert len(w["t"]) == 40
    # Burst 2 starts 0.5 s after the last record of burst 1
    assert w["x"][:20] == pytest.approx([i * 0.05 for i in range(20)])
    assert w["x"][20:] == pytest.approx([1.45 + i * 0.05 for i in range(20)])
    assert w["t"][20] == T0 + 300_000
    assert (w["start"], w["end"]) == (T0, T0 + 300_000 + 1000)
    assert [g["label"] for g in w["gt"]] == [5, 6]
    assert [f["speed"] for f in w["fixes"]] == [2.0, 2.0]
    assert not w["downsampled"]


def test_window_length_and_real_time(two_bursts):
    w = two_bursts.window(1, T0, 1)
    assert len(w["t"]) == 20  # 1 s of data
    w = two_bursts.window(1, T0 + 500, 1.0)
    assert w["x"][-1] < 1 and w["t"][0] == T0 + 500
    w = two_bursts.window(1, T0, 10, squeeze=False)
    assert len(w["t"]) == 20  # burst 2 is 5 min later in clock time
    # A start in a gap: the window begins at the next record
    assert two_bursts.window(1, T0 + 60_000, 10)["start"] == T0 + 300_000
    # After the last record, or another bird: no records
    assert two_bursts.window(1, T0 + 400_000, 10)["t"] == []
    assert two_bursts.window(2, T0, 10)["t"] == []


def test_seek_back_and_bursts(two_bursts):
    t2 = T0 + 300_000
    # 1 s of data before burst 2: the 0.5 s gap, then 10 records
    assert two_bursts.seek_back(1, t2, 1) == T0 + 450
    assert two_bursts.seek_back(1, t2, 100) == T0
    assert two_bursts.seek_back(1, T0, 5) == T0
    assert two_bursts.seek_back(1, t2, 1, squeeze=False) == t2 - 1000
    assert two_bursts.next_burst(1, T0, True) == t2
    assert two_bursts.next_burst(1, t2, False) == T0
    assert two_bursts.next_burst(1, t2, True) is None


def test_overview_and_navigator(two_bursts):
    ov = two_bursts.overview(1, T0, T0 + 3600_000)
    assert ov["fixes"]["t"] == [T0, T0 + 300_000]
    assert len(ov["seconds"]["t"]) == 2
    ov = two_bursts.overview(1, T0, T0 + 3600_000, points=1)
    assert len(ov["fixes"]["t"]) == 1 and ov["fixes"]["speed"] == [2.0]
    nav = two_bursts.navigator(1, 10)
    assert len(nav["n"]) == 10 and sum(nav["n"]) == 40
    assert nav["gt"][0] == 5 and nav["gt"][-1] == 6
    assert nav["pred"] == [None] * 10


def test_long_window_is_downsampled(tmp_path):
    n = MAX_POINTS + 5000
    rows = [[1, "2020-01-01 00:00:00", i, -1, np.sin(i / 7), 0, 1, 0] for i in range(n)]
    import_csv(write_csv(tmp_path / "s.csv", rows), tmp_path / "ds", log=quiet)
    w = Dataset(tmp_path / "ds").window(1, T0, n / 20)
    assert w["downsampled"] and len(w["t"]) <= 4000
    assert max(w["ax"]) == pytest.approx(max(np.sin(np.arange(n) / 7)))
    assert min(w["ax"]) == pytest.approx(min(np.sin(np.arange(n) / 7)))
    assert w["x"] == sorted(w["x"])


def get(url):
    with urllib.request.urlopen(url) as r:
        return r.headers.get("content-type"), r.read()


def test_server(tmp_path):
    folder = tmp_path / "ds"
    import_csv(GULL_EXAMPLE, folder, log=quiet)
    with running_app(folder) as url:
        kind, page = get(url + "/")
        assert "text/html" in kind and b"Bird behavior annotator" in page
        kind, _ = get(url + "/static/js/app.js")
        assert "javascript" in kind
        _, body = get(url + "/api/info")
        info = json.loads(body)
        assert info["birds"][0]["device"] == 6004 and info["altitude"]
        start = info["birds"][0]["first"]
        _, body = get(f"{url}/api/window?device=6004&start={start}&seconds=10")
        w = json.loads(body)
        assert w["start"] == start and 0 < len(w["t"]) <= 200
        for path in [
            f"/api/seek_back?device=6004&t={start}&seconds=5",
            f"/api/burst?device=6004&t={start}",
            f"/api/overview?device=6004&start={start}&end={start + 86400000}",
            "/api/navigator?device=6004&buckets=100",
        ]:
            kind, _ = get(url + path)
            assert "json" in kind


def test_run_app_imports_once(tmp_path, monkeypatch):
    served = []
    monkeypatch.setattr(cli, "serve", lambda *a: served.append(a))
    csv = tmp_path / "gull.csv"
    csv.write_bytes(GULL_EXAMPLE.read_bytes())
    cli.main([str(csv), "--no-browser", "--port", "8123"])
    folder = tmp_path / "gull_dataset"
    assert served == [(folder, 8123, False)]
    assert (folder / "dataset.json").exists()
    stamp = (folder / "dataset.json").stat().st_mtime
    cli.main(["serve", str(folder)])  # a dataset folder: no import
    assert served[-1] == (folder, 8050, True)
    cli.main([str(csv)])  # imported already: not again
    assert (folder / "dataset.json").stat().st_mtime == stamp
