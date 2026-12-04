"""M0: tool discovery and the engine's security guard."""
from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from engine import tools
from engine.config import COOKIE_NAME
from engine.server import create_app

PORT = 47815
SECRET = "s" * 43
BASE = f"http://127.0.0.1:{PORT}"


@pytest.fixture()
def client() -> TestClient:
    return TestClient(create_app(SECRET, PORT), base_url=BASE, follow_redirects=False)


def test_ffmpeg_found_with_ffprobe():
    folder = tools.find_ffmpeg_dir()
    assert folder is not None, "FFmpeg not found on PATH or in winget's folder"
    assert tools.ffmpeg_version(folder)


def test_js_runtime_found():
    assert tools.js_runtime_label()  # Node on the desktop PC, Deno in the server image
    if os.name == "nt":
        assert tools.node_version(tools.find_node()) and tools.js_runtime_label().startswith("Node ")


def test_api_locked_without_key(client):
    assert client.get("/api/ping").status_code == 401


def test_wrong_host_rejected(client):
    r = client.get("/api/ping", headers={"host": "evil.example:47815"}, cookies={COOKIE_NAME: SECRET})
    assert r.status_code == 403


def test_foreign_origin_rejected(client):
    r = client.post("/api/launch-code", headers={"origin": "https://evil.example"}, cookies={COOKIE_NAME: SECRET})
    assert r.status_code == 403


def test_launch_code_unlocks_once(client):
    code = client.post("/api/launch-code", cookies={COOKIE_NAME: SECRET}).json()["code"]
    first = client.get(f"/?code={code}")
    assert first.status_code == 303
    assert first.cookies.get(COOKIE_NAME) == SECRET
    fresh = TestClient(create_app(SECRET, PORT), base_url=BASE, follow_redirects=False)
    assert fresh.get(f"/?code={code}").cookies.get(COOKIE_NAME) is None  # different app instance: code unknown
    again = client.get(f"/?code={code}")
    assert again.cookies.get(COOKIE_NAME) is None  # already used


def test_locked_page_without_cookie(client):
    r = client.get("/")
    assert r.status_code == 401
    assert "desktop shortcut" in r.text


def test_engine_info(client):
    d = client.get("/api/engine", cookies={COOKIE_NAME: SECRET}).json()
    assert d["yt_dlp"] and d["ffmpeg"] and d["js"]  # Node on the desktop, Deno in the server image
