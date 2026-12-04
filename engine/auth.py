"""Log-in helpers for the server (PLAN §18, C3): the visitor's real address and the log-in pages.

The log-in page follows the C4 mockup (option A): a small card with the app's own look.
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


# The pages share the app's own stylesheet; the look (light/dark, colour) is the one this browser used last.
_HEAD = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{title}</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><link rel="icon" href="/static/favicon.png">
<link rel="stylesheet" href="/static/styles/app.css"></head><body style="margin:0">
<div class="app" id="root" data-palette="violet">
<script>
(() => {{
  const r = document.getElementById('root');
  let look = {{}};
  try {{ look = JSON.parse(localStorage.getItem('mzv.look') || '{{}}') || {{}}; }} catch {{ /* private window */ }}
  r.dataset.palette = look.palette || 'violet';
  r.dataset.theme = look.theme || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
  document.documentElement.style.colorScheme = r.dataset.theme;
}})();
</script>
<main style="min-height:100vh;display:flex;align-items:center;justify-content:center;padding:40px 16px">
<div class="card" style="width:100%;max-width:380px;padding:28px;display:flex;flex-direction:column;gap:14px;box-shadow:var(--shadow-lg)">
<div style="display:flex;align-items:center;gap:10px"><span class="monogram" aria-hidden="true">MZV</span>
<span style="font-weight:700;font-size:1.143rem">{name}</span></div>"""

LOGIN_PAGE = _HEAD + """
<form id="f" style="display:flex;flex-direction:column;gap:14px" novalidate>
  <div style="display:flex;flex-direction:column;gap:2px"><h1 style="margin:0;font-size:1.43rem;font-weight:700">Log in</h1>
    <span class="note">Use the name and password you were given.</span></div>
  <div style="display:flex;flex-direction:column;gap:6px"><label class="lbl" for="n">Username</label>
    <input id="n" name="name" class="field" autocomplete="username" autocapitalize="none" spellcheck="false" autofocus required
      style="height:44px;font-size:16px"></div>
  <div style="display:flex;flex-direction:column;gap:6px"><label class="lbl" for="p">Password</label>
    <div style="position:relative"><input id="p" name="password" type="password" class="field" autocomplete="current-password" required
      style="height:44px;width:100%;font-size:16px;padding-right:64px">
    <button type="button" id="show" class="link" style="position:absolute;right:12px;top:12px;text-decoration:none"
      aria-controls="p" aria-pressed="false">Show</button></div></div>
  <div id="msg" class="err" role="alert" hidden><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 8v5M12 16h.01"/></svg>
    <span id="msgtext"></span></div>
  <button id="b" class="btn btn-primary lg" style="width:100%">Log in</button>
  <span class="note">No account? Ask the person who runs this server to add you.</span>
</form>
</div></main></div>
<script>
const f = document.getElementById('f'), b = document.getElementById('b'), msg = document.getElementById('msg');
const n = document.getElementById('n'), p = document.getElementById('p'), show = document.getElementById('show');
function say(text) {{ document.getElementById('msgtext').textContent = text; msg.hidden = !text; }}
show.addEventListener('click', () => {{
  const on = p.type === 'password';
  p.type = on ? 'text' : 'password';
  show.textContent = on ? 'Hide' : 'Show';
  show.setAttribute('aria-pressed', String(on));
}});
f.addEventListener('submit', async (e) => {{
  e.preventDefault();
  if (!n.value.trim() || !p.value) {{ say('Type your username and password.'); return; }}
  b.disabled = true; say('');
  try {{
    const r = await fetch('/api/login', {{method: 'POST', headers: {{'Content-Type': 'application/json'}},
      body: JSON.stringify({{name: n.value, password: p.value}})}});
    if (r.ok) {{ location.replace('/'); return; }}
    say(((await r.json().catch(() => null)) || {{}}).error || 'Something went wrong. Try again.');
    if (r.status === 401) {{ p.value = ''; p.focus(); }}
  }} catch {{ say('The server isn’t answering. Try again in a moment.'); }}
  b.disabled = false;
}});
</script></body></html>"""

NOT_ON_LIST_PAGE = _HEAD + """
<p style="margin:0;font-size:1rem;line-height:1.5">{text}</p>
</div></main></div></body></html>"""


def login_page() -> str:
    return LOGIN_PAGE.format(name=escape(APP_NAME), title=f"Log in · {escape(APP_NAME)}")


def not_on_list_page(login: str | None) -> str:
    if login:
        text = f"You're signed in as <b>{escape(login)}</b>, but that account isn't on this app's list. Ask the admin to add it."
    else:
        text = "This app is only reachable through its secure link (Tailscale or Cloudflare). Open it from there."
    return NOT_ON_LIST_PAGE.format(name=escape(APP_NAME), title=escape(APP_NAME), text=text)
