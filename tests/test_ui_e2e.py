"""M10: end-to-end UI run in the PC's Chrome (both layouts, all colours, light and dark, downloads).

Opt-in because it opens headless Chrome and takes ~1 minute: set MZV_E2E=1.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.skipif(os.environ.get("MZV_E2E") != "1", reason="set MZV_E2E=1 to run the browser test")
def test_ui_smoke_in_chrome():
    proc = subprocess.run([sys.executable, str(ROOT / "scripts" / "ui_smoke.py")], capture_output=True, text=True,
                          timeout=600, cwd=str(ROOT))
    print(proc.stdout[-3000:])
    assert proc.returncode == 0, proc.stdout[-3000:] + proc.stderr[-3000:]
    assert "unexpected errors: 0" in proc.stdout


@pytest.mark.skipif(os.environ.get("MZV_E2E") != "1", reason="set MZV_E2E=1 to run the browser test")
def test_server_log_in_and_download_in_chrome():
    """PLAN §18: the server profile in Chrome: log-in, member and admin Settings, files, blocked banner, people."""
    proc = subprocess.run([sys.executable, str(ROOT / "scripts" / "ui_server_smoke.py")], capture_output=True, text=True,
                          timeout=600, cwd=str(ROOT))
    print(proc.stdout[-3000:])
    assert proc.returncode == 0, proc.stdout[-3000:] + proc.stderr[-3000:]
    assert "unexpected errors: 0" in proc.stdout and proc.stdout.count("ok:") == 10
