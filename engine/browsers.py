"""Browsers installed on this PC, and opening the app's address in the one chosen in Settings.

Settings.browser: "" = automatic (Chrome if installed, else the Windows default browser),
"default" = the Windows default browser, anything else = the path to a browser's .exe.
"""
from __future__ import annotations

import os
import subprocess
import webbrowser
from pathlib import Path

AUTO, DEFAULT = "", "default"
_SKIP = {"iexplore.exe"}  # Internet Explorer can't run the app


def find_chrome() -> str | None:
    candidates: list[Path] = []
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base:
            candidates.append(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe")
    if os.name == "nt":
        import winreg

        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, r"Software\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe") as key:
                    candidates.insert(0, Path(winreg.QueryValue(key, None)))
            except OSError:
                pass
    for c in candidates:
        if c.is_file():
            return str(c)
    return None


def _exe_from_command(command: str) -> str:
    command = command.strip()
    if command.startswith('"'):
        return command[1:].split('"', 1)[0]
    return command.split(" -", 1)[0].strip()


def installed() -> list[dict]:
    """Browsers registered with Windows (the same list as Settings > Default apps), sorted by name."""
    if os.name != "nt":
        return []
    import winreg

    found: dict[str, dict] = {}
    roots = [(winreg.HKEY_CURRENT_USER, r"Software\Clients\StartMenuInternet"),
             (winreg.HKEY_LOCAL_MACHINE, r"Software\Clients\StartMenuInternet"),
             (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Clients\StartMenuInternet")]
    for hive, root in roots:
        try:
            parent = winreg.OpenKey(hive, root)
        except OSError:
            continue
        with parent:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(parent, i)
                except OSError:
                    break
                i += 1
                try:
                    with winreg.OpenKey(parent, sub) as key:
                        name = (winreg.QueryValue(key, None) or sub).strip()
                    with winreg.OpenKey(parent, sub + r"\shell\open\command") as key:
                        exe = _exe_from_command(winreg.QueryValue(key, None) or "")
                except OSError:
                    continue
                if not exe or not os.path.isfile(exe) or os.path.basename(exe).lower() in _SKIP:
                    continue
                found.setdefault(os.path.normcase(os.path.normpath(exe)), {"name": name, "path": os.path.normpath(exe)})
    return sorted(found.values(), key=lambda b: b["name"].lower())


def open_url(url: str, choice: str | None) -> str:
    """Open url in the chosen browser. Returns what was used: a browser path or "default"."""
    choice = choice or AUTO
    if choice not in (AUTO, DEFAULT) and os.path.isfile(choice):
        subprocess.Popen([choice, url], close_fds=True)
        return choice
    chrome = find_chrome() if choice != DEFAULT else None
    if chrome:
        subprocess.Popen([chrome, url], close_fds=True)
        return chrome
    if os.name == "nt":
        os.startfile(url)  # Windows default browser
    else:
        webbrowser.open(url)
    return DEFAULT
