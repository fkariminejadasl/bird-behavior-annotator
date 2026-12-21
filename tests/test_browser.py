"""The page in a real browser: headless Chrome runs the app's self-test
(static/js/selftest.js), which presses keys and buttons and checks the result.
Skipped where Chrome is not installed."""

import shutil
import subprocess

import pytest
from conftest import GULL_EXAMPLE, running_app

from bird_behavior_annotator.importer import import_csv

CHROME = shutil.which("google-chrome") or shutil.which("chromium")


@pytest.mark.skipif(CHROME is None, reason="no Chrome")
def test_selftest_in_chrome(tmp_path):
    folder = tmp_path / "ds"
    import_csv(GULL_EXAMPLE, folder, log=lambda s: None)
    with running_app(folder) as url:
        out = subprocess.run(
            [
                CHROME,
                "--headless=new",
                "--use-angle=swiftshader",  # WebGL without a graphics card, for the map
                "--enable-unsafe-swiftshader",
                "--no-first-run",
                f"--user-data-dir={tmp_path / 'profile'}",
                "--window-size=1500,950",
                "--virtual-time-budget=30000",
                "--enable-logging=stderr",
                "--v=0",
                "--dump-dom",
                url + "/?selftest",
            ],
            capture_output=True,
            text=True,
            timeout=120,
        )
    lines = [line for line in out.stderr.splitlines() if "SELFTEST" in line]
    assert any("SELFTEST DONE 0 failed" in line for line in lines), "\n".join(lines)
    # The example has positions, so the map ran its checks too
    report = "\n".join(lines)
    assert any("SELFTEST ok map: click a fix" in line for line in lines), report
    # and the labeling checks
    assert any("SELFTEST ok key 0 labels" in line for line in lines), report
    # and the many-birds checks
    assert any("SELFTEST ok play x3600" in line for line in lines), report
    assert not [line for line in out.stderr.splitlines() if "Uncaught" in line]
