"""Videos of the birds: videos.csv in the dataset folder, one row per video.

    bird,file,start,offset
    763,/path/to/movie763_20130817_16535900.mp4,2013-08-17 16:53:59.00,0

- bird: the device.
- file: the video file; a path relative to the dataset folder, or a full one.
- start: when the video starts, in the clock of the data (UTC), as
  YYYY-MM-DD HH:MM:SS[.ff].
- offset: seconds added to line the video up with the data; the app's
  buttons change it and save it here.

A video at second s shows the data at start + offset + s. Browsers play MP4
(H.264) and WebM; other files: convert them once, as the README says.
"""

import csv
import os
import struct
from datetime import datetime, timezone
from pathlib import Path

FILE = "videos.csv"
COLUMNS = ["bird", "file", "start", "offset"]


def parse_start(text: str) -> int:
    """A start time as ms since 1970 UTC."""
    text = text.strip().replace("T", " ").rstrip("Z")
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
        try:
            dt = datetime.strptime(text, fmt)
            return round(dt.replace(tzinfo=timezone.utc).timestamp() * 1000)
        except ValueError:
            pass
    raise ValueError(f"start {text!r}: use YYYY-MM-DD HH:MM:SS[.ff]")


def mp4_duration(path: Path) -> float | None:
    """The length of an MP4 in s, from its header (mvhd); None if not found."""
    try:
        with open(path, "rb") as f:
            end = os.fstat(f.fileno()).st_size
            return _find_mvhd(f, 0, end)
    except OSError:
        return None


def _find_mvhd(f, start: int, end: int) -> float | None:
    pos = start
    while pos + 8 <= end:
        f.seek(pos)
        size, kind = struct.unpack(">I4s", f.read(8))
        head = 8
        if size == 1:
            size, head = struct.unpack(">Q", f.read(8))[0], 16
        elif size == 0:
            size = end - pos
        if size < head:
            return None
        if kind == b"moov":
            return _find_mvhd(f, pos + head, pos + size)
        if kind == b"mvhd":
            version = f.read(1)[0]
            f.seek(pos + head + (20 if version == 1 else 12))
            scale = struct.unpack(">I", f.read(4))[0]
            fmt = ">Q" if version == 1 else ">I"
            duration = struct.unpack(fmt, f.read(8 if version == 1 else 4))[0]
            return duration / scale if scale else None
        pos += size
    return None


def read_videos(folder: Path) -> list[dict]:
    """The videos of videos.csv, with id (their row), times in ms, duration
    and whether the file is there. No file: none."""
    path = Path(folder) / FILE
    if not path.exists():
        return []
    videos = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for i, row in enumerate(csv.DictReader(f)):
            file = Path(row["file"].strip()).expanduser()
            if not file.is_absolute():
                file = Path(folder) / file
            exists = file.is_file()
            start = parse_start(row["start"])
            offset = float(row.get("offset") or 0)
            duration = mp4_duration(file) if exists else None
            videos.append(
                {
                    "id": i,
                    "device": int(row["bird"]),
                    "file": row["file"].strip(),
                    "name": file.name,
                    "path": str(file),
                    "exists": exists,
                    "start": start,
                    "offset": offset,
                    "duration": duration,
                }
            )
    return videos


def save_offset(folder: Path, video_id: int, offset: float) -> None:
    """Write a new offset for one video into videos.csv, the rest unchanged."""
    path = Path(folder) / FILE
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fields = list(reader.fieldnames)
        rows = list(reader)
    if not 0 <= video_id < len(rows):
        raise ValueError(f"no video {video_id} in {FILE}")
    if "offset" not in fields:
        fields.append("offset")
    rows[video_id]["offset"] = f"{offset:.2f}"
    tmp = path.with_suffix(".csv.tmp")
    with open(tmp, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    os.replace(tmp, path)
