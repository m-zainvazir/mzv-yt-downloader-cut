"""Windows notification when a batch of downloads finishes (PLAN §11).

Uses Windows' built-in toast notifications through PowerShell (no extra software, no system changes).
Windows shows these under "Windows PowerShell"; showing the app's own name needs a one-time
registration of the app's notification ID (asked about in PLAN §17).
"""
from __future__ import annotations

import logging
import os
import subprocess
from xml.sax.saxutils import escape

from .config import APP_NAME

log = logging.getLogger("notify")
POWERSHELL_AUMID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def toast_script(title: str, body: str, app_id: str = POWERSHELL_AUMID) -> str:
    xml = (f"<toast><visual><binding template='ToastGeneric'><text>{escape(title)}</text>"
           f"<text>{escape(body)}</text></binding></visual></toast>")
    xml_ps = xml.replace("'", "''")
    app_ps = app_id.replace("'", "''")
    return (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
        "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null;"
        "$x = New-Object Windows.Data.Xml.Dom.XmlDocument;"
        f"$x.LoadXml('{xml_ps}');"
        "$t = [Windows.UI.Notifications.ToastNotification]::new($x);"
        f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{app_ps}').Show($t)"
    )


def show(body: str, title: str = APP_NAME) -> bool:
    if os.environ.get("MZV_NO_NOTIFY") == "1":  # tests: never pop real Windows notifications
        log.info("Notification (silenced): %s", body)
        return False
    try:
        subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command",
                          toast_script(title, body)], creationflags=NO_WINDOW,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError as exc:
        log.warning("Notification failed: %s", exc)
        return False


def batch_text(count: int, failed: int) -> str:
    ok = count - failed
    if failed and ok:
        return f"{ok} download{'s' if ok != 1 else ''} finished, {failed} failed."
    if failed:
        return f"{failed} download{'s' if failed != 1 else ''} failed. Open the app to see why."
    return f"{count} download{'s' if count != 1 else ''} finished." if count != 1 else "Your download finished."
