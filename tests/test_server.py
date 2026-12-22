"""The viewer's data: IMU window, seek, bursts, overview, navigator; the
server; and the command that runs the app."""

import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

import numpy as np
import pandas as pd
import pytest
from conftest import GULL_EXAMPLE, free_port, running_app, write_csv

from bird_behavior_annotator import __main__ as cli
from bird_behavior_annotator.dataset import MAX_POINTS, Dataset
from bird_behavior_annotator.importer import import_csv
from bird_behavior_annotator.server import port_free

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
        for path in ["/static/js/app.js", "/static/vendor/maplibre/maplibre-gl.mjs"]:
            kind, _ = get(url + path)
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
            f"/api/track?device=6004&start={start}&end={start + 86400000}",
            f"/api/burst_labels?device=6004&t={start}",
            f"/api/population?t={start}&start={start - 3600000}",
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


POSIX = pytest.mark.skipif(os.name == "nt", reason="Linux and macOS behaviour")


@POSIX
def test_port_free_after_a_stop():
    port = free_port()
    with socket.socket() as server:
        # as the app's server (asyncio) does
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", port))
        server.listen()
        assert not port_free(port)  # another app listens
        client = socket.create_connection(("127.0.0.1", port))
        conn, _ = server.accept()
        conn.close()  # the app closes first, as at Ctrl+C
        client.close()
    time.sleep(0.2)
    # Its closed connection waits up to a minute (TIME_WAIT): the port is free
    assert port_free(port)


def start_app(folder, port):
    """The app as a person starts it, in a process of its own."""
    cmd = [sys.executable, "-m", "bird_behavior_annotator", str(folder)]
    app = subprocess.Popen(
        cmd + ["--no-browser", "--port", str(port)],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
    )
    for _ in range(100):
        try:
            get(f"http://127.0.0.1:{port}/api/info")
            return app
        except OSError:
            time.sleep(0.2)
    app.kill()
    raise AssertionError(app.communicate()[0])


@POSIX
def test_ctrl_c_stops_with_a_video_open(tmp_path):
    """A browser showing a video keeps its download open. Ctrl+C still stops
    the app within seconds, without an error, and the port can be used again
    at once."""
    folder = tmp_path / "ds"
    import_csv(GULL_EXAMPLE, folder, log=quiet)
    (folder / "v.mp4").write_bytes(bytes(50_000_000))
    (folder / "videos.csv").write_text(
        "bird,file,start,offset\n6004,v.mp4,2013-05-28 10:02:50,0\n"
    )
    port = free_port()
    app = start_app(folder, port)
    # The download starts, then the reader stops reading, as a browser does
    video = socket.create_connection(("127.0.0.1", port))
    video.sendall(b"GET /video/0 HTTP/1.1\r\nHost: app\r\n\r\n")
    assert b"200 OK" in video.recv(1000)
    time.sleep(0.5)
    start = time.monotonic()
    app.send_signal(signal.SIGINT)
    out = app.communicate(timeout=15)[0]
    assert time.monotonic() - start < 5, out
    assert "The app stopped." in out and "Traceback" not in out and "ERROR" not in out
    video.close()
    app = start_app(folder, port)  # the same port, at once
    app.send_signal(signal.SIGINT)
    assert "The app stopped." in app.communicate(timeout=15)[0]


@pytest.fixture(scope="module")
def with_positions(tmp_path_factory):
    """Bird 1, four fixes of 20 records. A 00:00 at (52.0, 4.0): pred 5 on 12
    records, then 6; B 00:05 at (52.1, 4.1): pred 2; C 01:00 at (0, 0), not a
    position; D 02:00 at (52.2, 4.2): no pred."""
    rows = []
    fixes = [
        ("2020-01-01 00:00:00", 52.0, 4.0, lambda i: 5 if i < 12 else 6),
        ("2020-01-01 00:05:00", 52.1, 4.1, lambda i: 2),
        ("2020-01-01 01:00:00", 0, 0, lambda i: 2),
        ("2020-01-01 02:00:00", 52.2, 4.2, lambda i: -1),
    ]
    for fix, lat, lon, pred in fixes:
        rows += [
            [1, fix, i, -1, 0, 0, 1, 3.0, pred(i), 0.9, lat, lon] for i in range(20)
        ]
    tmp = tmp_path_factory.mktemp("pos")
    import_csv(write_csv(tmp / "s.csv", rows), tmp / "ds", log=quiet)
    return Dataset(tmp / "ds")


def test_positions(with_positions):
    ds = with_positions
    t = np.array([T0, T0 + 950, T0 + 300_000, T0 + 3600_000, T0 + 7200_000 + 500])
    lat, lon = ds.positions(1, t)
    assert lat[0] == 52.0 and lon[0] == 4.0
    # Between A and B, 5 min apart: on the straight line
    assert lat[1] == pytest.approx(52.0 + 0.1 * 950 / 300_000)
    assert lon[1] == pytest.approx(4.0 + 0.1 * 950 / 300_000)
    assert lat[2] == pytest.approx(52.1)
    # C has no position, and B and D are 115 min apart: none
    assert np.isnan(lat[3])
    # After D, the last fix: D's position, as it is 0.5 s away
    assert (lat[4], lon[4]) == (52.2, 4.2)
    w = ds.window(1, T0, 3)
    assert len(w["lat"]) == len(w["t"]) and w["lat"][0] == 52.0


def test_track_and_burst_labels(with_positions):
    ds = with_positions
    tr = ds.track(1, T0, T0 + 3 * 3600_000)
    assert tr["t"] == [T0, T0 + 300_000, T0 + 7200_000]  # C left out
    assert tr["pred"] == [5, 2, None]
    assert tr["pred_mixed"] == [True, False, None]
    assert tr["gt"] == [None, None, None]
    assert ds.track(1, T0 + 60_000, T0 + 600_000)["t"] == [T0 + 300_000]
    b = ds.burst_labels(1, T0)
    assert (b["n_records"], b["lat"], b["speed"]) == (20, 52.0, 3.0)
    assert [(r["label"], r["n_records"]) for r in b["pred"]] == [(5, 12), (6, 8)]
    assert b["gt"] == []
    assert ds.burst_labels(1, T0 + 1) is None
    assert ds.info()["positions"]


def post(url, body):
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_labeling_through_the_server(tmp_path):
    folder = tmp_path / "ds"
    import_csv(GULL_EXAMPLE, folder, log=quiet)
    with running_app(folder) as url:
        info = json.loads(get(url + "/api/info")[1])
        start = info["birds"][0]["first"]
        edit = {"annotator": "me", "device": 6004, "start": start, "end": start + 500}
        code, r = post(url + "/api/edit", {**edit, "action": "set", "label": 2})
        assert code == 200 and r["n_records"] == 10
        w = json.loads(
            get(f"{url}/api/window?device=6004&start={start}&annotator=me")[1]
        )
        assert w["ann"] == [
            {"t_start": start, "t_end": start + 500, "label": 2, "n_records": 10}
        ]
        assert (
            json.loads(get(f"{url}/api/window?device=6004&start={start}")[1])["ann"]
            == []
        )
        tr = json.loads(
            get(
                f"{url}/api/track?device=6004&start={start}&end={start + 600000}"
                "&annotator=me"
            )[1]
        )
        assert tr["ann"][0] == 2
        b = json.loads(
            get(f"{url}/api/burst_labels?device=6004&t={start}&annotator=me")[1]
        )
        assert b["ann"][0]["label"] == 2
        code, r = post(url + "/api/export", {"annotator": "me", "only_labeled": True})
        assert code == 200 and r["rows"] == 10
        assert (folder / "export_me_starts.csv").exists()
        code, r = post(url + "/api/undo", {"annotator": "me"})
        assert code == 200 and r["action"] == "set"
        code, r = post(url + "/api/undo", {"annotator": "me"})
        assert code == 200 and r is None
        h = json.loads(get(url + "/api/history?annotator=me")[1])
        assert [x["action"] for x in h] == ["undo", "set"]
        # Wrong input: an answer saying why, nothing saved
        code, r = post(url + "/api/edit", {**edit, "action": "set", "label": 99})
        assert code == 400 and "class" in r["detail"]
        code, r = post(
            url + "/api/edit", {**edit, "annotator": "a b", "action": "erase"}
        )
        assert code == 400 and "letters" in r["detail"]
    assert (folder / "labels_me.sqlite").exists()


def test_population(tmp_path):
    """Bird 1: fixes at 00:00 (52.0, 4.0) and 00:05 (52.1, 4.1), pred 5; bird
    2: fixes at 00:00 (53.0, 5.0) and 02:00 (53.2, 5.2), pred 3."""
    rows = []
    for device, fix, lat, lon, pred in [
        (1, "2020-01-01 00:00:00", 52.0, 4.0, 5),
        (1, "2020-01-01 00:05:00", 52.1, 4.1, 5),
        (2, "2020-01-01 00:00:00", 53.0, 5.0, 3),
        (2, "2020-01-01 02:00:00", 53.2, 5.2, 3),
    ]:
        rows += [
            [device, fix, i, -1, 0, 0, 1, 1.0, pred, 0.9, lat, lon] for i in range(20)
        ]
    import_csv(write_csv(tmp_path / "s.csv", rows), tmp_path / "ds", log=quiet)
    ds = Dataset(tmp_path / "ds")
    t = T0 + 150_000  # 00:02:30
    pop = ds.population(t, t - 3600_000)
    assert (pop["t"], pop["start"]) == (t, t - 3600_000)
    one, two = pop["birds"]
    # Bird 1: halfway between its fixes; bird 2: its fixes are 2 h apart, so
    # at its fix of 2.5 min before
    assert (one["device"], one["lat"], one["lon"]) == (1, pytest.approx(52.05), 4.05)
    assert (two["device"], two["lat"], two["lon"]) == (2, 53.0, 5.0)
    # Their fixes up to t, with labels
    assert one["fixes"]["t"] == [T0] and one["fixes"]["pred"] == [5]
    assert two["fixes"]["pred"] == [3]
    assert one["seen"] is None and two["seen"] is None
    # At 01:00 neither bird has a fix within 30 min. With a trail from 00:00
    # each is at its last fix, last seen then; with no trail, neither shows
    t = T0 + 3600_000
    one, two = ds.population(t, T0)["birds"]
    assert (one["lat"], one["lon"], one["seen"]) == (52.1, 4.1, T0 + 300_000)
    assert (two["lat"], two["lon"], two["seen"]) == (53.0, 5.0, T0)
    # A trail from 00:10, after their last fixes, or no trail: neither shows
    assert ds.population(t, T0 + 600_000)["birds"] == []
    assert ds.population(t, t)["birds"] == []


def test_window_centred_on_a_moment(two_bursts):
    """center: the moment asked is in the middle of the window, gaps squeezed:
    here the first record of burst 2, after 0.5 s of burst 1 and the gap."""
    with running_app(two_bursts.folder) as url:
        _, body = get(
            f"{url}/api/window?device=1&start={T0 + 300_000}&seconds=2&center=true"
        )
    w = json.loads(body)
    k = w["t"].index(T0 + 300_000)
    assert w["x"][k] == pytest.approx(1.0)
    assert w["start"] == T0 + 450
