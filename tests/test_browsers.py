"""Settings > "Open the app in": which browser the desktop shortcut opens."""
from __future__ import annotations

import runpy
import sys

import pytest
from fastapi.testclient import TestClient

from engine import browsers
from engine.config import COOKIE_NAME, ROOT
from engine.server import create_app
from engine.settings import Settings


def make_client() -> TestClient:
    c = TestClient(create_app("b" * 43, 47815, demo=True), base_url="http://127.0.0.1:47815")
    c.cookies.set(COOKIE_NAME, "b" * 43)
    return c


def test_setting_defaults_to_chrome_and_validates():
    assert Settings().browser == ""  # "" = Chrome if installed, else Windows default
    with make_client() as c:
        before = c.get("/api/settings").json()["browser"]
        assert c.put("/api/settings", json={"browser": "default"}).json()["browser"] == "default"
        assert c.put("/api/settings", json={"browser": r"C:\Apps\Brave\brave.exe"}).status_code == 200
        assert c.put("/api/settings", json={"browser": "notepad"}).status_code == 400
        c.put("/api/settings", json={"browser": before})


@pytest.mark.skipif(sys.platform != "win32", reason="reads the Windows registry")
def test_installed_browsers_listed():
    with make_client() as c:
        d = c.get("/api/browsers").json()
    assert isinstance(d["browsers"], list)
    for b in d["browsers"]:
        assert b["name"] and b["path"].lower().endswith(".exe")
        assert not b["path"].lower().endswith("iexplore.exe")


def test_exe_from_command():
    assert browsers._exe_from_command('"C:\\Program Files\\Mozilla Firefox\\firefox.exe" -osint -url "%1"') == \
        "C:\\Program Files\\Mozilla Firefox\\firefox.exe"
    assert browsers._exe_from_command("C:\\x\\b.exe") == "C:\\x\\b.exe"


@pytest.fixture
def opened(monkeypatch):
    calls = []
    monkeypatch.setattr(browsers.subprocess, "Popen", lambda args, **k: calls.append(("exe", args[0])))
    monkeypatch.setattr(browsers.os, "startfile", lambda url: calls.append(("default", url)), raising=False)
    monkeypatch.setattr(browsers.webbrowser, "open", lambda url: calls.append(("default", url)))
    monkeypatch.setattr(browsers, "find_chrome", lambda: r"C:\Chrome\chrome.exe")
    return calls


def test_open_url_follows_the_choice(opened, tmp_path):
    exe = tmp_path / "firefox.exe"
    exe.write_bytes(b"")
    browsers.open_url("http://x/", "")
    browsers.open_url("http://x/", "default")
    browsers.open_url("http://x/", str(exe))
    browsers.open_url("http://x/", str(tmp_path / "uninstalled.exe"))  # gone: back to automatic
    assert opened == [("exe", r"C:\Chrome\chrome.exe"), ("default", "http://x/"),
                      ("exe", str(exe)), ("exe", r"C:\Chrome\chrome.exe")]


def test_open_url_without_chrome_uses_windows_default(opened, monkeypatch):
    monkeypatch.setattr(browsers, "find_chrome", lambda: None)
    browsers.open_url("http://x/", "")
    assert opened == [("default", "http://x/")]


def test_launcher_reads_the_setting(tmp_path, monkeypatch):
    launcher = runpy.run_path(str(ROOT / "launcher.pyw"), run_name="launcher_test")
    f = tmp_path / "settings.json"
    monkeypatch.setitem(launcher["chosen_browser"].__globals__, "SETTINGS_FILE", f)
    assert launcher["chosen_browser"]() == ""
    f.write_text('{"browser": "default"}', encoding="utf-8")
    assert launcher["chosen_browser"]() == "default"
