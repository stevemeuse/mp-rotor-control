"""View ▸ Appearance: System, Dark or Light, for everything Qt draws outside the maps --
menus, Setup, dialogs -- plus the title bars (x11.py) and the menu bar (app.py).

Qt before 6.5 can't follow the desktop's dark mode by itself, so this works it out
(system_prefers_dark) and, in dark mode, gives the application a dark palette. The Fusion
style draws every widget from the palette, so menus and dialogs follow."""

from __future__ import annotations

import shutil
import subprocess

from PyQt6.QtGui import QColor, QPalette

try:
    from PyQt6.QtDBus import QDBusConnection, QDBusInterface
except ImportError:                     # QtDBus not packaged: theme-name check only
    QDBusConnection = QDBusInterface = None

MODES = ("system", "dark", "light")


def portal_color_scheme() -> int | None:
    """The desktop's colour-scheme preference from the XDG portal: 1 dark, 2 light, 0 none;
    None when there's no portal (or no answer)."""
    if QDBusConnection is None:
        return None
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        return None
    iface = QDBusInterface("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
                           "org.freedesktop.portal.Settings", bus)
    if not iface.isValid():
        return None
    iface.setTimeout(500)
    reply = iface.call("ReadOne", "org.freedesktop.appearance", "color-scheme")
    args = reply.arguments()
    if not args:
        return None
    v = args[0]
    v = getattr(v, "variant", lambda: v)()          # unwrap a QDBusVariant
    v = getattr(v, "value", lambda: v)() if not isinstance(v, int) else v
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def gtk_theme_name() -> str:
    """The desktop's GTK theme (Cinnamon's, else GNOME's), "" if it can't be read."""
    if not shutil.which("gsettings"):
        return ""
    for schema in ("org.cinnamon.desktop.interface", "org.gnome.desktop.interface"):
        try:
            out = subprocess.run(["gsettings", "get", schema, "gtk-theme"], capture_output=True,
                                 text=True, timeout=2)
        except (OSError, subprocess.SubprocessError):
            continue
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip().strip("'\"")
    return ""


def prefers_dark(scheme: int | None, theme: str) -> bool:
    """The decision, from the portal's colour scheme and the theme name: an explicit
    preference wins; otherwise a theme called "...Dark..." means dark."""
    if scheme == 1:
        return True
    if scheme == 2:
        return False
    return "dark" in theme.lower()


def system_prefers_dark() -> bool:
    return prefers_dark(portal_color_scheme(), gtk_theme_name())


def effective(mode: str, system_dark: bool) -> str:
    """"dark" or "light": what the app should look like for a View ▸ Appearance choice."""
    if mode == "dark" or (mode == "system" and system_dark):
        return "dark"
    return "light"


def dark_palette() -> QPalette:
    """A dark palette in the maps' colours, for the Fusion style."""
    p = QPalette()
    window, base, alt = QColor("#1b2128"), QColor("#10161c"), QColor("#1f262e")
    text, dim, mid = QColor("#e8eef2"), QColor("#6b7680"), QColor("#8a96a3")
    button = QColor("#252d36")
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        p.setColor(group, QPalette.ColorRole.Window, window)
        p.setColor(group, QPalette.ColorRole.WindowText, text)
        p.setColor(group, QPalette.ColorRole.Base, base)
        p.setColor(group, QPalette.ColorRole.AlternateBase, alt)
        p.setColor(group, QPalette.ColorRole.Text, text)
        p.setColor(group, QPalette.ColorRole.Button, button)
        p.setColor(group, QPalette.ColorRole.ButtonText, text)
        p.setColor(group, QPalette.ColorRole.BrightText, QColor("#ff5d5d"))
        p.setColor(group, QPalette.ColorRole.ToolTipBase, alt)
        p.setColor(group, QPalette.ColorRole.ToolTipText, text)
        p.setColor(group, QPalette.ColorRole.PlaceholderText, dim)
        p.setColor(group, QPalette.ColorRole.Highlight, QColor("#2f6d8a"))
        p.setColor(group, QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
        p.setColor(group, QPalette.ColorRole.Link, QColor("#3ad6ff"))
        p.setColor(group, QPalette.ColorRole.LinkVisited, QColor("#9aa8ff"))
        p.setColor(group, QPalette.ColorRole.Light, QColor("#3a444f"))
        p.setColor(group, QPalette.ColorRole.Midlight, QColor("#2e3740"))
        p.setColor(group, QPalette.ColorRole.Mid, mid)                # grey hint text in Setup
        p.setColor(group, QPalette.ColorRole.Dark, QColor("#0b0f13"))
        p.setColor(group, QPalette.ColorRole.Shadow, QColor("#000000"))
    d = QPalette.ColorGroup.Disabled
    for role, color in ((QPalette.ColorRole.Window, window), (QPalette.ColorRole.Base, alt),
                        (QPalette.ColorRole.Button, button), (QPalette.ColorRole.Mid, dim),
                        (QPalette.ColorRole.WindowText, dim), (QPalette.ColorRole.Text, dim),
                        (QPalette.ColorRole.ButtonText, dim), (QPalette.ColorRole.Highlight, QColor("#2a333c")),
                        (QPalette.ColorRole.HighlightedText, dim), (QPalette.ColorRole.Light, QColor("#3a444f")),
                        (QPalette.ColorRole.Dark, QColor("#0b0f13")), (QPalette.ColorRole.Shadow, QColor("#000000"))):
        p.setColor(d, role, color)
    return p
