"""C7 (PLAN §18): the server package in deploy/ stays in step with the app."""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEPLOY = ROOT / "deploy"


def pins(path: Path) -> dict[str, str]:
    out = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        m = re.match(r"^([A-Za-z0-9_.-]+)(?:\[[^\]]*\])?==([^\s#]+)", line.strip())
        if m:
            out[m.group(1).lower().replace("_", "-")] = m.group(2)
    return out


def test_the_server_runs_the_same_web_stack_as_the_desktop():
    server, desktop = pins(DEPLOY / "requirements.txt"), pins(ROOT / "requirements.lock.txt")
    shared = set(server) & set(desktop)
    assert {"fastapi", "starlette", "opentelemetry-api", "pydantic", "uvicorn"} <= shared
    assert {name: server[name] for name in shared} == {name: desktop[name] for name in shared}


def test_the_po_token_plugin_matches_its_helper():
    plugin = pins(DEPLOY / "requirements.txt")["bgutil-ytdlp-pot-provider"]
    compose = (DEPLOY / "compose.yaml").read_text(encoding="utf-8")
    assert f"brainicism/bgutil-ytdlp-pot-provider:{plugin}\n" in compose


def test_secrets_and_data_stay_out():
    assert "deploy/.env" in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    ignore = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert ignore[[i for i, l in enumerate(ignore) if not l.startswith("#")][0]] == "*"  # everything out first…
    assert not any(l.startswith("!") and ("data" in l or ".env" in l) for l in ignore)  # …and never let back in
    example = (DEPLOY / ".env.example").read_text(encoding="utf-8")
    assert re.search(r"^DUCKDNS_TOKEN=$", example, re.M) and re.search(r"^MZV_DOMAIN=$", example, re.M)
