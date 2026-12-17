"""Shared test data and helpers."""

import socket
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from bird_behavior_annotator.importer import sql_str

ROOT = Path(__file__).resolve().parents[1]
GULL_EXAMPLE = ROOT / "examples" / "6004_gull.csv"
# The larger test files of docs/design.md; their tests are skipped without them
DATA = Path.home() / "Downloads" / "bird" / "data"
STARTS_GIMU = DATA / "final" / "starts_gimu_behavior.csv"
GOOSE = DATA / "brent_goose_final" / "brent_goose_starts.csv"

NAMES = [
    "device",
    "date_time",
    "idx",
    "gt",
    "x",
    "y",
    "z",
    "speed",
    "pred",
    "conf",
    "lat",
    "lon",
    "alt",
]


def needs(path: Path):
    return pytest.mark.skipif(not path.exists(), reason=f"{path} not here")


def read_csv(path: Path) -> pd.DataFrame:
    """A headerless CSV of the 8, 12 or 13 columns, named as in NAMES."""
    df = pd.read_csv(path, header=None)
    df.columns = NAMES[: df.shape[1]]
    return df


def write_csv(path: Path, rows: list[list], header: list[str] | None = None) -> Path:
    lines = [",".join(header)] if header else []
    lines += [",".join("" if v is None else str(v) for v in row) for row in rows]
    path.write_text("\n".join(lines) + "\n")
    return path


def table(folder: Path, name: str) -> pd.DataFrame:
    return pd.read_parquet(folder / f"{name}.parquet")


def rebuild(folder: Path, n_columns: int) -> pd.DataFrame:
    """The CSV rows, made again from a dataset folder, one per record."""
    f = {
        n: sql_str(folder / f"{n}.parquet") for n in ["records", "fixes", "gt", "pred"]
    }
    con = duckdb.connect()
    df = con.execute(f"""
        SELECT r.device, strftime(r.fix_t, '%Y-%m-%d %H:%M:%S') AS date_time,
            r.idx, coalesce(g.label, -1) AS gt, r.x, r.y, r.z, r.speed,
            coalesce(p.label, -1) AS pred, coalesce(p.confidence, -1) AS conf,
            f.lat, f.lon, f.alt
        FROM {f['records']} r
        JOIN {f['fixes']} f ON f.device = r.device AND f.t = r.fix_t
        LEFT JOIN {f['gt']} g
            ON g.device = r.device AND r.t >= g.t_start AND r.t < g.t_end
        LEFT JOIN {f['pred']} p
            ON p.device = r.device AND r.t >= p.t_start AND r.t < p.t_end""").df()
    return df[NAMES[:n_columns]]


def same_rows(a: pd.DataFrame, b: pd.DataFrame) -> None:
    """The same rows in any order; numbers equal to 1e-9."""
    assert len(a) == len(b)
    a = a.sort_values(list(a.columns)).reset_index(drop=True)
    b = b.sort_values(list(b.columns)).reset_index(drop=True)
    pd.testing.assert_frame_equal(a, b, check_dtype=False, rtol=0, atol=1e-9)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextmanager
def running_app(folder: Path):
    """The app's server in a thread; yields its address."""
    import uvicorn

    from bird_behavior_annotator.server import create_app

    port = free_port()
    config = uvicorn.Config(
        create_app(folder), host="127.0.0.1", port=port, log_level="warning"
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(10)
