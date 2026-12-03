"""Log-in helpers for the server (PLAN §18, C3): the visitor's real address and the log-in pages.

The log-in page here is deliberately plain and temporary; the designed one comes with the C4 mockups.
"""
from __future__ import annotations

from html import escape

from fastapi import Request

from .config import APP_NAME
from .deploy import Deploy

SESSION_COOKIE = "mzv_session"
SESSION_MAX_AGE = 30 * 86400


def client_ip(request: Request, deploy: Deploy) -> str:
    """The visitor's address. Behind a trusted proxy (Caddy…), the right-most untrusted X-Forwarded-For entry."""
    peer = request.client.host if request.client else ""
    if not deploy.is_trusted_proxy(peer):
        return peer
    hops = [h.strip() for h in request.headers.get("x-forwarded-for", "").split(",") if h.strip()]
    for hop in reversed(hops):
        if not deploy.is_trusted_proxy(hop):
            return hop
    return hops[0] if hops else peer


def header_login(request: Request, deploy: Deploy) -> str | None:
    """MZV_AUTH=header: the login the proxy vouches for, but only if the request really came from that proxy."""
    peer = request.client.host if request.client else ""
    if not deploy.auth_header or not deploy.is_trusted_proxy(peer):
        return None
    value = request.headers.get(deploy.auth_header, "").strip()
    return value or None


_STYLE = """body{font-family:Inter,system-ui,'Segoe UI',sans-serif;background:#f4f5f7;color:#15171c;display:grid;
place-items:center;min-height:100vh;margin:0}main{width:min(340px,90vw);padding:28px;background:#fff;border-radius:14px;
box-shadow:0 8px 30px rgba(20,20,40,.08)}h1{font-size:19px;margin:0 0 18px}label{display:block;font-size:13px;margin:12px 0 4px}
input{width:100%;box-sizing:border-box;padding:9px 11px;border:1px solid #cfd2da;border-radius:8px;font:inherit}
button{margin-top:18px;width:100%;padding:10px;border:0;border-radius:8px;background:#6d4fe0;color:#fff;font:inherit;
font-weight:600;cursor:pointer}button:disabled{opacity:.6}#msg{color:#c62828;font-size:13px;min-height:18px;margin-top:12px}
p{font-size:14px;line-height:1.5}@media (prefers-color-scheme:dark){body{background:#0b0c10;color:#ecedf1}
main{background:#16181f}input{background:#0f1116;color:#ecedf1;border-color:#2c2f3a}}"""

LOGIN_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Log in · {name}</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><link rel="icon" href="/static/favicon.png">
<style>{style}</style></head><body><main><h1>{name}</h1>
<form id="f"><label for="n">Username</label><input id="n" name="name" autocomplete="username" autofocus required>
<label for="p">Password</label><input id="p" name="password" type="password" autocomplete="current-password" required>
<button id="b">Log in</button><div id="msg" role="alert"></div></form></main>
<script>
document.getElementById('f').addEventListener('submit', async (e) => {{
  e.preventDefault();
  const b = document.getElementById('b'), msg = document.getElementById('msg');
  b.disabled = true; msg.textContent = '';
  try {{
    const r = await fetch('/api/login', {{method: 'POST', headers: {{'Content-Type': 'application/json'}},
      body: JSON.stringify({{name: document.getElementById('n').value, password: document.getElementById('p').value}})}});
    if (r.ok) {{ location.replace('/'); return; }}
    msg.textContent = ((await r.json().catch(() => null)) || {{}}).error || 'Something went wrong. Try again.';
  }} catch {{ msg.textContent = 'The server isn\\u2019t answering. Try again in a moment.'; }}
  b.disabled = false;
}});
</script></body></html>"""

NOT_ON_LIST_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{name}</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><style>{style}</style></head>
<body><main><h1>{name}</h1><p>{text}</p></main></body></html>"""


def login_page() -> str:
    return LOGIN_PAGE.format(name=escape(APP_NAME), style=_STYLE)


def not_on_list_page(login: str | None) -> str:
    if login:
        text = f"You're signed in as <b>{escape(login)}</b>, but that account isn't on this app's list. Ask the admin to add it."
    else:
        text = "This app is only reachable through its secure link (Tailscale or Cloudflare). Open it from there."
    return NOT_ON_LIST_PAGE.format(name=escape(APP_NAME), style=_STYLE, text=text)
