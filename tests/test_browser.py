"""The page in a real browser: headless Chrome runs the app's self-test
(static/js/selftest.js), which presses keys and buttons and checks the result.
Skipped where Chrome is not installed."""

import shutil
import subprocess
from pathlib import Path

import pandas as pd
import pytest
from conftest import DATA, GULL_EXAMPLE, running_app

from bird_behavior_annotator.importer import import_csv

CHROME = shutil.which("google-chrome") or shutil.which("chromium")
SPOONBILL = DATA / "spoonbill" / "video_annotated_data.csv"
VIDEO = (
    DATA / "spoonbill" / "videos" / "movie763_20130817_16535900-20130817_17011200.mp4"
)


def selftest(folder: Path, profile: Path, budget: int) -> list[str]:
    """Run the page's self-test in headless Chrome; its SELFTEST lines."""
    with running_app(folder) as url:
        out = subprocess.run(
            [
                CHROME,
                "--headless=new",
                "--use-angle=swiftshader",  # WebGL without a graphics card, for the map
                "--enable-unsafe-swiftshader",
                "--autoplay-policy=no-user-gesture-required",  # the video may play
                "--no-first-run",
                f"--user-data-dir={profile}",
                "--window-size=1500,950",
                f"--virtual-time-budget={budget}",
                "--enable-logging=stderr",
                "--v=0",
                "--dump-dom",
                url + "/?selftest",
            ],
            capture_output=True,
            text=True,
            timeout=180,
        )
    errors = [line for line in out.stderr.splitlines() if "Uncaught" in line]
    assert not errors, "\n".join(errors)
    return [line for line in out.stderr.splitlines() if "SELFTEST" in line]


@pytest.mark.skipif(CHROME is None, reason="no Chrome")
def test_selftest_in_chrome(tmp_path):
    folder = tmp_path / "ds"
    import_csv(GULL_EXAMPLE, folder, log=lambda s: None)
    lines = selftest(folder, tmp_path / "profile", 30000)
    report = "\n".join(lines)
    assert any("SELFTEST DONE 0 failed" in line for line in lines), report
    # The example has positions, so the map ran its checks too
    assert any("SELFTEST ok map: click a fix" in line for line in lines), report
    # and the labeling checks
    assert any("SELFTEST ok key 0 labels" in line for line in lines), report  # gulls: 0
    # and the many-birds checks
    assert any("SELFTEST ok play x3600" in line for line in lines), report


@pytest.mark.skipif(
    CHROME is None or not SPOONBILL.exists() or not VIDEO.exists(),
    reason="no Chrome, or no spoonbill data and video",
)
def test_video_in_chrome(tmp_path):
    """Spoonbill 763 with its first video of 2013-08-17: the video checks."""
    v = pd.read_csv(SPOONBILL)
    v = v[v.BirdID == 763]
    rows = pd.DataFrame(
        {
            "device": v["BirdID"],
            "date_time": v["date.time"],
            "index": v["Index"],
            "label": v["behaviour.index"],
            "x": v["x"],
            "y": v["y"],
            "z": v["z"],
            "speed": v["speed_2d"],
        }
    )
    csv = tmp_path / "spoonbill.csv"
    rows.to_csv(csv, header=False, index=False, float_format="%.6f")
    folder = tmp_path / "ds"
    import_csv(csv, folder, classes="spoonbill", log=lambda s: None)
    (folder / "videos.csv").write_text(
        f"bird,file,start,offset\n763,{VIDEO},2013-08-17 16:53:59.00,0\n"
    )
    lines = selftest(folder, tmp_path / "profile", 150000)
    report = "\n".join(lines)
    assert any("SELFTEST DONE 0 failed" in line for line in lines), report
    for check in ["the frame of the cursor time", "+0.1 s moves", "moving it moves"]:
        assert any(f"SELFTEST ok video: {check}" in line for line in lines), report
