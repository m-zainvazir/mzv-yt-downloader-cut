"""M9: updates, notifications, cookies copy."""
from __future__ import annotations

from fastapi.testclient import TestClient

from engine import notify, updater
from engine.config import COOKIE_NAME, DATA_DIR
from engine.server import create_app


def test_version_compare():
    assert updater.is_newer("2026.11.02", "2026.10.26")
    assert updater.is_newer("2026.10.27.123456.dev0", "2026.10.26")
    assert not updater.is_newer("2026.10.26", "2026.10.26")
    assert not updater.is_newer(None, "2026.10.26")


def test_update_skips_when_checked_recently(monkeypatch):
    monkeypatch.setattr(updater, "latest_version", lambda pre=False: (_ for _ in ()).throw(AssertionError("no network call")))
    updater._save_state({"checked": __import__("time").time(), "latest": "2026.10.26"})
    assert updater.check_and_update()["message"] == "Checked recently."


def test_update_upgrades_when_newer(monkeypatch):
    calls = []
    monkeypatch.setattr(updater, "latest_version", lambda pre=False: "2099.1.1")
    monkeypatch.setattr(updater, "upgrade", lambda pre=False, target=None: (calls.append(pre) or (True, "")))
    r = updater.check_and_update(force=True)
    assert r["updated"] and r["latest"] == "2099.1.1" and calls == [False]


def test_toast_text_and_escaping():
    script = notify.toast_script("MZV <YT>", "Tom's 2 downloads & more")
    assert "MZV &lt;YT&gt;" in script and "Tom''s 2 downloads &amp; more" in script
    assert notify.batch_text(1, 0) == "Your download finished."
    assert notify.batch_text(5, 0) == "5 downloads finished."
    assert notify.batch_text(5, 2) == "3 downloads finished, 2 failed."
    assert notify.batch_text(2, 2) == "2 downloads failed. Open the app to see why."


def test_cookies_are_copied_into_data(tmp_path):
    src = tmp_path / "my-cookies.txt"
    src.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    c = TestClient(create_app("c" * 43, 47815, demo=True), base_url="http://127.0.0.1:47815")
    c.cookies.set(COOKIE_NAME, "c" * 43)
    r = c.put("/api/settings", json={"cookies_file": str(src)})
    assert r.status_code == 200
    assert r.json()["cookies_file"] == str(DATA_DIR / "cookies.txt")
    assert (DATA_DIR / "cookies.txt").read_text(encoding="utf-8").startswith("# Netscape")
    assert c.put("/api/settings", json={"cookies_file": str(tmp_path / "missing.txt")}).status_code == 400
    c.put("/api/settings", json={"cookies_file": None})


def test_tests_never_pop_real_notifications(monkeypatch):
    """Test downloads used to show real "Your download finished" toasts on the desktop."""
    popped = []
    monkeypatch.setattr(notify.subprocess, "Popen", lambda *a, **k: popped.append(a))
    assert notify.show("Your download finished.") is False
    assert popped == []
