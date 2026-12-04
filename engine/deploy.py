"""How this copy of the engine is deployed (PLAN §18): one codebase, three switches.

Everything that differs between the hosting options (desktop shortcut, Tailscale, Cloudflare, a cloud
server…) is read here from MZV_* environment variables, so switching options is a settings change.

    MZV_PROFILE      desktop (default) | server
    MZV_AUTH         local | accounts | header       who can use it
    MZV_DELIVERY     folder | browser                 where finished files go
    MZV_HOST         address to listen on             desktop 127.0.0.1, server 0.0.0.0
    MZV_PORT         port                             desktop 47815, server 8080
    MZV_PUBLIC_URL   e.g. https://mzv-yt.duckdns.org  server: required (Host/Origin checks)
    MZV_ALLOWED_HOSTS  extra Host values, comma-separated
    MZV_AUTH_HEADER  header=: the header holding the user's login, e.g. Tailscale-User-Login
                     or Cf-Access-Authenticated-User-Email
    MZV_TRUSTED_PROXIES  addresses (IPs or CIDR ranges, comma-separated) of the proxy in front
                     (Caddy, cloudflared, tailscale serve), whose X-Forwarded-For / identity header
                     is believed. Server default: loopback and private ranges, because in Docker only
                     the proxy can reach the app.
    MZV_YT_PROXY     proxy URL for YouTube traffic    empty = direct, e.g. socks5://warp:1080
    MZV_POT_URL      the PO-token helper (bgutil-ytdlp-pot-provider's HTTP server), e.g.
                     http://bgutil:4416. Empty = none. Needs the plugin installed (the server image has it).
    MZV_KEEP_HOURS   hours finished files stay on the server for the browser to fetch (24)
    MZV_DISK_LIMIT_GB  most space finished files may take on the server (20)

The profile sets the defaults: desktop = local + folder (today's app), server = accounts + browser.
The desktop profile is exactly the app as it was before (PLAN §1–§17).
"""
from __future__ import annotations

import ipaddress
import os
from dataclasses import dataclass, field
from typing import Literal, Mapping
from urllib.parse import urlparse

Profile = Literal["desktop", "server"]
Auth = Literal["local", "accounts", "header"]
Delivery = Literal["folder", "browser"]

PROFILES = ("desktop", "server")
AUTHS = ("local", "accounts", "header")
DELIVERIES = ("folder", "browser")

DESKTOP_PORT = 47815
SERVER_PORT = 8080
LOOPBACK = ("127.0.0.1/32", "::1/128")
PRIVATE = LOOPBACK + ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")


class DeployError(ValueError):
    """A deployment setting is missing or wrong. The message says which one and how to fix it."""


@dataclass(frozen=True)
class Deploy:
    profile: Profile = "desktop"
    auth: Auth = "local"
    delivery: Delivery = "folder"
    host: str = "127.0.0.1"
    port: int = DESKTOP_PORT
    public_url: str | None = None
    extra_hosts: tuple[str, ...] = field(default_factory=tuple)
    yt_proxy: str | None = None
    pot_url: str | None = None
    keep_hours: float = 24.0
    disk_limit_gb: float = 20.0
    auth_header: str | None = None
    trusted_proxies: tuple[str, ...] = LOOPBACK

    @property
    def secure_cookies(self) -> bool:
        """Cookies only travel over HTTPS when the public address is HTTPS."""
        return bool(self.public_url and self.public_url.lower().startswith("https://"))

    def is_trusted_proxy(self, address: str | None) -> bool:
        try:
            ip = ipaddress.ip_address((address or "").split("%")[0])
        except ValueError:
            return False
        return any(ip in ipaddress.ip_network(net, strict=False) for net in self.trusted_proxies)

    @property
    def desktop(self) -> bool:
        """True when the engine runs on the user's own Windows PC behind the desktop shortcut.

        Only then are the Windows-only parts used: folder/file pickers, Explorer, installed fonts and
        browsers, Windows notifications, opening a browser, and exiting when no tab is open.
        """
        return self.profile == "desktop"

    @property
    def public_host(self) -> str | None:
        """host[:port] of the public address, as browsers send it in the Host header."""
        return urlparse(self.public_url).netloc.lower() if self.public_url else None

    def allowed_hosts(self, port: int | None = None) -> set[str]:
        """Host header values that may reach the engine (blocks DNS-rebinding pages)."""
        p = port or self.port
        hosts = {f"127.0.0.1:{p}", f"localhost:{p}"}  # this machine (and Docker's health check)
        if self.public_host:
            hosts.add(self.public_host)
        hosts.update(h.lower() for h in self.extra_hosts)
        return hosts

    def allowed_origins(self, port: int | None = None) -> set[str]:
        """Origin header values our own page sends."""
        p = port or self.port
        origins = {f"http://127.0.0.1:{p}", f"http://localhost:{p}"}
        if self.public_url:
            u = urlparse(self.public_url)
            origins.add(f"{u.scheme}://{u.netloc}".lower())
        origins.update(f"{s}://{h.lower()}" for h in self.extra_hosts for s in ("http", "https"))
        return origins

    def public(self) -> dict:
        """What the front end may know, so it can show the right controls."""
        return {"profile": self.profile, "auth": self.auth, "delivery": self.delivery, "keep_hours": self.keep_hours,
                "features": {"pickers": self.desktop, "open_folder": self.desktop and self.delivery == "folder",
                             "fonts": self.desktop, "browsers": self.desktop, "notify": self.desktop}}


def _choice(env: Mapping[str, str], name: str, allowed: tuple[str, ...], default: str) -> str:
    value = (env.get(name) or "").strip().lower() or default
    if value not in allowed:
        raise DeployError(f"{name}={value!r} isn't valid. Use one of: {', '.join(allowed)}.")
    return value


def _number(env: Mapping[str, str], name: str, default: float, kind=float, low: float = 0) -> float:
    raw = (env.get(name) or "").strip()
    if not raw:
        return default
    try:
        value = kind(raw)
    except ValueError:
        raise DeployError(f"{name}={raw!r} isn't a number.") from None
    if value <= low:
        raise DeployError(f"{name} must be more than {low:g}.")
    return value


def load(env: Mapping[str, str] | None = None) -> Deploy:
    """Read and check the MZV_* settings. Raises DeployError with a plain message when one is wrong."""
    env = os.environ if env is None else env
    profile = _choice(env, "MZV_PROFILE", PROFILES, "desktop")
    server = profile == "server"
    auth = _choice(env, "MZV_AUTH", AUTHS, "accounts" if server else "local")
    delivery = _choice(env, "MZV_DELIVERY", DELIVERIES, "browser" if server else "folder")
    host = (env.get("MZV_HOST") or "").strip() or ("0.0.0.0" if server else "127.0.0.1")
    port = int(_number(env, "MZV_PORT", SERVER_PORT if server else DESKTOP_PORT, int))
    if port > 65535:
        raise DeployError("MZV_PORT must be 65535 or less.")

    public_url = (env.get("MZV_PUBLIC_URL") or "").strip().rstrip("/") or None
    if public_url:
        u = urlparse(public_url)
        if u.scheme not in ("http", "https") or not u.netloc or u.path or u.query:
            raise DeployError(f"MZV_PUBLIC_URL={public_url!r} should look like https://mzv-yt.duckdns.org")
    extra = tuple(h.strip() for h in (env.get("MZV_ALLOWED_HOSTS") or "").split(",") if h.strip())
    proxy = (env.get("MZV_YT_PROXY") or "").strip() or None
    if proxy and "://" not in proxy:
        raise DeployError(f"MZV_YT_PROXY={proxy!r} should look like socks5://host:1080 or http://host:8080")

    pot_url = (env.get("MZV_POT_URL") or "").strip().rstrip("/") or None
    if pot_url:
        u = urlparse(pot_url)
        if u.scheme not in ("http", "https") or not u.netloc:
            raise DeployError(f"MZV_POT_URL={pot_url!r} should look like http://bgutil:4416")

    if server and auth == "local":
        raise DeployError("MZV_AUTH=local only works with the desktop shortcut. "
                          "On a server use MZV_AUTH=accounts (or header behind Tailscale / Cloudflare Access).")
    if server and delivery == "folder":
        raise DeployError("MZV_DELIVERY=folder would save files on the server's own disk. "
                          "On a server use MZV_DELIVERY=browser.")
    if server and not public_url:
        raise DeployError("Set MZV_PUBLIC_URL to the address people open, e.g. https://mzv-yt.duckdns.org")
    if not server and host not in ("127.0.0.1", "localhost"):
        raise DeployError("The desktop profile only listens on this PC (127.0.0.1). "
                          "To let other devices in, use MZV_PROFILE=server.")
    auth_header = (env.get("MZV_AUTH_HEADER") or "").strip() or None
    if auth == "header" and not auth_header:
        raise DeployError("MZV_AUTH=header needs MZV_AUTH_HEADER, e.g. Tailscale-User-Login "
                          "or Cf-Access-Authenticated-User-Email.")
    raw_proxies = (env.get("MZV_TRUSTED_PROXIES") or "").strip()
    proxies = tuple(x.strip() for x in raw_proxies.split(",") if x.strip()) or (PRIVATE if server else LOOPBACK)
    for net in proxies:
        try:
            ipaddress.ip_network(net, strict=False)
        except ValueError:
            raise DeployError(f"MZV_TRUSTED_PROXIES: {net!r} isn't an IP address or range.") from None

    return Deploy(profile=profile, auth=auth, delivery=delivery, host=host, port=port, public_url=public_url,
                  extra_hosts=extra, yt_proxy=proxy, pot_url=pot_url, auth_header=auth_header, trusted_proxies=proxies,
                  keep_hours=_number(env, "MZV_KEEP_HOURS", 24.0),
                  disk_limit_gb=_number(env, "MZV_DISK_LIMIT_GB", 20.0))


_current: Deploy | None = None


def get() -> Deploy:
    """The deployment this process runs as (read once)."""
    global _current
    if _current is None:
        _current = load()
    return _current
