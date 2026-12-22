"""Videos: videos.csv, the length of an MP4, the offset, and the server."""

import json
import struct
import urllib.error
import urllib.request

import pandas as pd
import pytest
from conftest import GULL_EXAMPLE, running_app

from bird_behavior_annotator.importer import import_csv
from bird_behavior_annotator.videos import (
    mp4_duration,
    parse_start,
    read_videos,
    save_offset,
)


def box(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", 8 + len(body)) + kind + body


def tiny_mp4(seconds: float, scale: int = 1000) -> bytes:
    """An MP4 header only: ftyp, then moov with mvhd (version 0), then mdat."""
    mvhd = bytes(4) + bytes(8) + struct.pack(">II", scale, int(seconds * scale))
    mvhd += bytes(80)
    return (
        box(b"ftyp", b"isom" + bytes(4))
        + box(b"moov", box(b"mvhd", mvhd))
        + box(b"mdat", bytes(1000))
    )


def test_parse_start():
    t = pd.Timestamp("2013-08-17 16:53:59.72").value // 10**6
    assert parse_start("2013-08-17 16:53:59.72") == t
    assert parse_start("2013-08-17T16:53:59.72Z") == t
    assert parse_start("2013-08-17 16:53:59") == t - 720
    with pytest.raises(ValueError, match="YYYY"):
        parse_start("17-08-2013")


def test_read_videos_and_offset(tmp_path):
    (tmp_path / "a.mp4").write_bytes(tiny_mp4(433.24))
    (tmp_path / "videos.csv").write_text(
        "bird,file,start,offset\n"
        "763,a.mp4,2013-08-17 16:53:59.00,0\n"
        "763,/no/such/b.mp4,2013-08-17 17:13:40.72,1.5\n"
    )
    a, b = read_videos(tmp_path)
    assert (a["id"], a["device"], a["exists"], a["offset"]) == (0, 763, True, 0.0)
    assert a["duration"] == pytest.approx(433.24)
    assert a["path"] == str(tmp_path / "a.mp4")
    assert (b["exists"], b["duration"], b["offset"]) == (False, None, 1.5)
    save_offset(tmp_path, 0, -0.3)
    assert [v["offset"] for v in read_videos(tmp_path)] == [-0.3, 1.5]
    assert "a.mp4" in (tmp_path / "videos.csv").read_text()
    with pytest.raises(ValueError, match="no video 5"):
        save_offset(tmp_path, 5, 1)
    assert read_videos(tmp_path / "none") == []
    assert mp4_duration(tmp_path / "videos.csv") is None


def request(url, body=None, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers=headers or {})
    if body is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def test_server_videos(tmp_path):
    folder = tmp_path / "ds"
    import_csv(GULL_EXAMPLE, folder, log=lambda s: None)
    video = tiny_mp4(10)
    (folder / "v.mp4").write_bytes(video)
    (folder / "videos.csv").write_text(
        "bird,file,start,offset\n6004,v.mp4,2013-05-28 10:02:50,0\n"
    )
    with running_app(folder) as url:
        code, _, body = request(url + "/api/videos")
        (v,) = json.loads(body)
        assert code == 200 and v["exists"] and v["duration"] == 10 and "path" not in v
        # The browser asks for parts of a video, to jump in it
        code, head, body = request(url + "/video/0", headers={"Range": "bytes=0-99"})
        assert code == 206 and body == video[:100]
        assert head["content-range"] == f"bytes 0-99/{len(video)}"
        assert head["content-type"] == "video/mp4"
        assert request(url + "/video/7")[0] == 404
        code, _, body = request(url + "/api/videos/offset", {"id": 0, "offset": 0.25})
        assert code == 200 and json.loads(body)["offset"] == 0.25
        assert read_videos(folder)[0]["offset"] == 0.25
        assert request(url + "/api/videos/offset", {"id": 3, "offset": 1})[0] == 400
