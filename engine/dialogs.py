"""Windows dialogs (folder / file pickers) and the list of installed fonts.

Pickers run in a short-lived child process using Tk's native Windows dialogs, so a dialog can
never block or crash the engine. The dialog is kept on top so it doesn't hide behind Chrome.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

_PICKER = r"""
import json, sys, tkinter as tk
from tkinter import filedialog
a = json.loads(sys.argv[1])
root = tk.Tk(); root.withdraw(); root.attributes('-topmost', True); root.update()
init = a.get('initial') or None
if a['kind'] == 'folder':
    r = filedialog.askdirectory(parent=root, title=a['title'], initialdir=init, mustexist=False)
else:
    r = filedialog.askopenfilename(parent=root, title=a['title'], initialdir=init,
                                   filetypes=[tuple(t) for t in a['types']] + [('All files', '*.*')])
root.destroy()
sys.stdout.write(json.dumps(r or ''))
"""


def ask_path(kind: str, title: str, initial: str | None = None, timeout: float = 900,
             types: list[tuple[str, str]] | None = None) -> str | None:
    """Show a Windows folder/file picker. Returns the chosen path, or None if cancelled."""
    if initial:
        initial = initial if os.path.isdir(initial) else os.path.dirname(initial)
        if not os.path.isdir(initial or ""):
            initial = None
    args = json.dumps({"kind": kind, "title": title, "initial": initial,
                       "types": types or [("Cookies file", "*.txt")]})
    proc = subprocess.run([sys.executable, "-c", _PICKER, args], capture_output=True, text=True, timeout=timeout,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        path = json.loads(proc.stdout.strip() or '""')
    except ValueError:
        path = ""
    return os.path.normpath(path) if path else None


def show_in_folder(path) -> None:
    """Open Explorer with the file selected (or the folder itself)."""
    path = os.path.normpath(str(path))
    if os.name != "nt":
        return
    if os.path.isdir(path):
        subprocess.Popen(["explorer", path])
    else:
        subprocess.Popen(f'explorer /select,"{path}"')


_STYLE_WORDS = {"bold", "italic", "oblique", "light", "semilight", "semibold", "demibold", "black", "heavy", "medium",
                "thin", "extralight", "ultralight", "extrabold", "ultrabold", "regular", "condensed", "semicondensed",
                "narrow", "book", "roman", "normal", "display", "variable", "extra", "ultra", "semi", "demi"}


def _family(name: str) -> str:
    name = re.sub(r"\s*\((TrueType|OpenType|All res|VGA res|[^)]*res)\)\s*$", "", name, flags=re.I).strip()
    words = name.split()
    while len(words) > 1 and words[-1].lower().replace("-", "") in _STYLE_WORDS:
        words.pop()
    return " ".join(words)


def list_windows_fonts() -> list[str]:
    """Font family names installed on Windows (machine and per-user), sorted."""
    if os.name != "nt":
        return []
    import winreg

    families: set[str] = set()
    key_path = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, key_path) as key:
                i = 0
                while True:
                    try:
                        value_name, _data, _type = winreg.EnumValue(key, i)
                    except OSError:
                        break
                    i += 1
                    for part in value_name.split(" & "):
                        fam = _family(part)
                        if fam and not fam.startswith("@") and len(fam) < 60:
                            families.add(fam)
        except OSError:
            continue
    return sorted(families, key=str.lower)
