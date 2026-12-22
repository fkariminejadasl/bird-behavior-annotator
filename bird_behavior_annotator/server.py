"""The web server: the page, its JavaScript, and the data as JSON.

It runs on this computer only (127.0.0.1); the browser asks it for the part of
the data on screen.
"""

import logging
import mimetypes
import os
import socket
import threading
import webbrowser
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from bird_behavior_annotator.dataset import Dataset
from bird_behavior_annotator.export import FORMATS, export_csv
from bird_behavior_annotator.labels import Labels
from bird_behavior_annotator.videos import read_videos, save_offset

STATIC = Path(__file__).parent / "static"

# Windows can map .js to text/plain, and browsers then refuse the scripts
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/javascript", ".mjs")
mimetypes.add_type("text/css", ".css")


class Edit(BaseModel):
    annotator: str
    action: str  # set, erase, copy_gt, copy_pred
    device: int
    start: int  # ms
    end: int
    label: int | None = None


class Annotator(BaseModel):
    annotator: str


class Offset(BaseModel):
    id: int
    offset: float  # s


class Export(BaseModel):
    annotator: str
    format: str = "starts"
    fill_gt: bool = False
    only_labeled: bool = False


def create_app(folder: Path) -> FastAPI:
    ds = Dataset(folder)
    app = FastAPI(title="bird-behavior-annotator")
    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    files = {}  # annotator name: their Labels
    lock = threading.Lock()

    def labels(name: str | None) -> Labels | None:
        """The labels file of an annotator, opened once; None for no name."""
        if not name:
            return None
        with lock:
            if name not in files:
                try:
                    files[name] = Labels(ds, name)
                except ValueError as e:
                    raise HTTPException(400, str(e))
            return files[name]

    def frame(name: str | None):
        lab = labels(name)
        return lab.frame() if lab else None

    @app.get("/")
    def page():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/info")
    def info():
        return ds.info()

    @app.get("/api/window")
    def window(
        device: int,
        start: int,
        seconds: float = Query(10, gt=0, le=3600),
        squeeze: bool = True,
        annotator: str | None = None,
        center: bool = False,
    ):
        # center: start is the moment to put in the middle of the window
        if center:
            start = ds.seek_back(device, start, seconds / 2, squeeze)
        w = ds.window(device, start, seconds, squeeze)
        lab = labels(annotator)
        w["ann"] = lab.intervals(device, w["start"], w["end"]) if lab and w["t"] else []
        return w

    @app.get("/api/seek_back")
    def seek_back(
        device: int, t: int, seconds: float = Query(gt=0), squeeze: bool = True
    ):
        return {"t": ds.seek_back(device, t, seconds, squeeze)}

    @app.get("/api/burst")
    def burst(device: int, t: int, forward: bool = True):
        return {"t": ds.next_burst(device, t, forward)}

    @app.get("/api/overview")
    def overview(
        device: int, start: int, end: int, points: int = Query(2000, gt=0, le=20000)
    ):
        return ds.overview(device, start, end, points)

    @app.get("/api/track")
    def track(device: int, start: int, end: int, annotator: str | None = None):
        return ds.track(device, start, end, frame(annotator))

    @app.get("/api/population")
    def population(t: int, start: int, annotator: str | None = None):
        return ds.population(t, start, frame(annotator))

    @app.get("/api/burst_labels")
    def burst_labels(device: int, t: int, annotator: str | None = None):
        burst = ds.burst_labels(device, t)
        lab = labels(annotator)
        if burst and lab:
            burst["ann"] = [
                iv
                for iv in lab.intervals(device, burst["t_start"], burst["t_end"])
                if iv["t_start"] >= burst["t_start"]
            ]
        return burst

    @app.get("/api/navigator")
    def navigator(
        device: int,
        buckets: int = Query(1000, gt=0, le=5000),
        annotator: str | None = None,
    ):
        return ds.navigator(device, buckets, frame(annotator))

    @app.get("/api/videos")
    def videos():
        """The videos of videos.csv; a file is fetched as /video/<id>."""
        out = []
        for v in read_videos(ds.folder):
            v = {k: x for k, x in v.items() if k != "path"}
            out.append(v)
        return out

    @app.get("/video/{video_id}")
    def video(video_id: int):
        # FileResponse answers Range requests, so the browser can seek
        for v in read_videos(ds.folder):
            if v["id"] == video_id and v["exists"]:
                return FileResponse(v["path"])
        raise HTTPException(404, f"no video {video_id}")

    @app.post("/api/videos/offset")
    def video_offset(o: Offset):
        try:
            save_offset(ds.folder, o.id, o.offset)
        except (ValueError, OSError) as e:
            raise HTTPException(400, str(e))
        return {"id": o.id, "offset": round(o.offset, 2)}

    @app.post("/api/edit")
    def edit(e: Edit):
        try:
            return labels(e.annotator).edit(e.action, e.device, e.start, e.end, e.label)
        except ValueError as err:
            raise HTTPException(400, str(err))

    @app.post("/api/undo")
    def undo(a: Annotator):
        return labels(a.annotator).undo()

    @app.get("/api/history")
    def history(annotator: str, limit: int = Query(100, gt=0, le=10000)):
        return labels(annotator).history(limit)

    @app.post("/api/export")
    def export(x: Export):
        if x.format not in FORMATS:
            raise HTTPException(400, f"format: one of {FORMATS}")
        name = f"export_{x.annotator}_{x.format}.csv"
        return export_csv(
            ds,
            ds.folder / name,
            labels(x.annotator),
            x.fill_gt,
            x.format,
            x.only_labeled,
        )

    return app


# At Ctrl+C, the seconds a video still being sent to the browser may take
STOP_WAIT_S = 1


def port_free(port: int) -> bool:
    """True if the app can listen on the port. Closed connections of an app
    stopped just before (TIME_WAIT, up to a minute) do not count: the server
    reuses the port as the operating system allows (SO_REUSEADDR, as uvicorn;
    on Windows that option means something else and is left out)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if os.name != "nt":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def serve(folder: Path, port: int = 8050, open_browser: bool = True) -> None:
    """Run the app until Ctrl+C."""
    if not port_free(port):
        raise OSError(
            f"port {port} is in use, maybe by another copy of the app:"
            f" stop it, or give another port, as --port {port + 10}"
        )
    app = create_app(folder)
    url = f"http://127.0.0.1:{port}"
    print(
        f"The app runs at {url} ; open it in the browser. Ctrl+C stops it.", flush=True
    )
    if open_browser:
        threading.Timer(1.0, webbrowser.open, [url]).start()
    # A browser showing a video keeps its download open: without a time limit
    # Ctrl+C would wait for it, and a second Ctrl+C hang
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        timeout_graceful_shutdown=STOP_WAIT_S,
    )
    server = uvicorn.Server(config)
    # Stopping cuts that download; uvicorn logs it as an error: not shown
    logging.getLogger("uvicorn.error").addFilter(lambda record: not server.should_exit)
    try:
        server.run()
    except KeyboardInterrupt:  # uvicorn passes the Ctrl+C on once stopped
        pass
    print("The app stopped.", flush=True)
