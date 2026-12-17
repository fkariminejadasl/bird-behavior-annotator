"""The web server: the page, its JavaScript, and the data as JSON.

It runs on this computer only (127.0.0.1); the browser asks it for the part of
the data on screen.
"""

import mimetypes
import socket
import threading
import webbrowser
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from bird_behavior_annotator.dataset import Dataset

STATIC = Path(__file__).parent / "static"

# Windows can map .js to text/plain, and browsers then refuse the scripts
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/javascript", ".mjs")
mimetypes.add_type("text/css", ".css")


def create_app(folder: Path) -> FastAPI:
    ds = Dataset(folder)
    app = FastAPI(title="bird-behavior-annotator")
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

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
    ):
        return ds.window(device, start, seconds, squeeze)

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
    def track(device: int, start: int, end: int):
        return ds.track(device, start, end)

    @app.get("/api/burst_labels")
    def burst_labels(device: int, t: int):
        return ds.burst_labels(device, t)

    @app.get("/api/navigator")
    def navigator(device: int, buckets: int = Query(1000, gt=0, le=5000)):
        return ds.navigator(device, buckets)

    return app


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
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
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
