"""yt-dlp updates on a server (PLAN §18, C6).

In Docker the image's own Python packages are thrown away whenever the container is recreated, and they
shouldn't be changed in place anyway. So on a server, "Update now" and the automatic update install yt-dlp
(and the PO-token plugin, if the image has it) into data/pylib, which lives on the data volume. At start-up,
before anything imports yt_dlp, `activate()` puts data/pylib first on sys.path, but only while its yt-dlp
is newer than the image's: after the image is rebuilt with a newer one, the old copy is removed.

The desktop app never uses this; it updates its own .venv as before (engine/updater.py).
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import sys
from importlib import invalidate_caches
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from .config import CACHE_DIR, DATA_DIR

log = logging.getLogger("updater")

PYLIB = DATA_DIR / "pylib"


def version_key(v: str | None) -> tuple[int, ...]:
    """yt-dlp versions are dates (2026.11.02, nightly 2026.11.02.123456.dev0): compare the numbers."""
    return tuple(int(x) for x in re.findall(r"\d+", v or ""))


def staged_version(root: Path = PYLIB) -> str | None:
    """The yt-dlp version saved in root, read from its pip metadata (without importing it)."""
    for info in sorted(root.glob("yt_dlp-*.dist-info")):
        try:
            for line in (info / "METADATA").read_text(encoding="utf-8").splitlines():
                if line.startswith("Version:"):
                    return line.split(":", 1)[1].strip()
        except OSError:
            continue
    return None


def image_version() -> str | None:
    try:
        return version("yt-dlp")
    except PackageNotFoundError:
        return None


def _leftovers(root: Path) -> tuple[Path, Path]:
    return root.with_name(root.name + ".new"), root.with_name(root.name + ".old")


def activate(root: Path = PYLIB) -> str | None:
    """Use the yt-dlp in root when it is newer than the image's. Returns its version, or None."""
    for left in _leftovers(root):
        shutil.rmtree(left, ignore_errors=True)
    staged = staged_version(root) if (root / "yt_dlp").is_dir() else None
    if not staged:
        return None
    if "yt_dlp" in sys.modules:
        log.warning("yt-dlp was imported before data/pylib could be used; the update applies after a restart")
        return None
    base = image_version()
    if base and version_key(staged) <= version_key(base):
        log.info("The image's yt-dlp %s is as new as the saved update %s; removing the saved copy", base, staged)
        shutil.rmtree(root, ignore_errors=True)
        return None
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
        invalidate_caches()
    log.info("Using yt-dlp %s from %s (the image has %s)", staged, root, base)
    return staged


def install(packages: list[str], pre: bool = False, timeout: float = 600, root: Path = PYLIB) -> tuple[bool, str]:
    """pip install the packages into root (via root.new, swapped in only when pip succeeds)."""
    new, old = _leftovers(root)
    shutil.rmtree(new, ignore_errors=True)
    env = dict(os.environ, PIP_CACHE_DIR=str(CACHE_DIR / "pip"), PIP_DISABLE_PIP_VERSION_CHECK="1")
    cmd = [sys.executable, "-m", "pip", "install", "--upgrade", "--quiet", "--no-warn-script-location",
           "--target", str(new)] + (["--pre"] if pre else []) + packages
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
    out = (proc.stdout + proc.stderr).strip()[-800:]
    if proc.returncode != 0 or not staged_version(new):
        shutil.rmtree(new, ignore_errors=True)
        return False, out or "pip didn't install yt-dlp"
    shutil.rmtree(old, ignore_errors=True)
    if root.exists():
        root.rename(old)  # the running engine may still read from it; it is removed at the next start
    new.rename(root)
    return True, out
