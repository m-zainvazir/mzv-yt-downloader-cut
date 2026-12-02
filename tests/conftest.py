"""Test setup: all test data stays inside the project (data/test-data), demo backend runs instantly."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEST_DATA = ROOT / "data" / "test-data"
os.environ["MZV_DATA_DIR"] = str(TEST_DATA)
os.environ["MZV_DEMO_DELAY"] = "0"
os.environ["MZV_NO_NOTIFY"] = "1"  # test downloads must not pop real Windows notifications
shutil.rmtree(TEST_DATA, ignore_errors=True)
TEST_DATA.mkdir(parents=True, exist_ok=True)
