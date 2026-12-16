"""Ask the window manager for a dark or light title bar.

On X11 the title bar belongs to the window manager, drawn from the desktop theme; an app
can't colour it. What it can do is set _GTK_THEME_VARIANT ("dark" or "light") on its
window, which Mutter-based window managers (GNOME, Cinnamon's Muffin) and some others honour
by drawing that window's frame with that variant of the current theme; removing it gives
the theme's normal frame back. Other windows are untouched. Window managers that don't know
the hint ignore it; on Wayland, or if libX11 can't be loaded, this does nothing."""

from __future__ import annotations

import ctypes
import ctypes.util

from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QWidget

_PROP_MODE_REPLACE = 0
_x11 = None


def _lib():
    global _x11
    if _x11 is None:
        try:
            lib = ctypes.cdll.LoadLibrary(ctypes.util.find_library("X11") or "libX11.so.6")
        except OSError:
            _x11 = False
            return None
        lib.XOpenDisplay.restype = ctypes.c_void_p
        lib.XOpenDisplay.argtypes = [ctypes.c_char_p]
        lib.XInternAtom.restype = ctypes.c_ulong
        lib.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        lib.XChangeProperty.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong,
                                        ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
        lib.XDeleteProperty.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong]
        lib.XFlush.argtypes = [ctypes.c_void_p]
        lib.XCloseDisplay.argtypes = [ctypes.c_void_p]
        _x11 = lib
    return _x11 or None


def set_title_bar_variant(window: QWidget, variant: str | None) -> bool:
    """Ask for the "dark" or "light" title bar on a top-level window, or None for the theme's
    own. Returns whether the request was made (X11 only)."""
    if QGuiApplication.platformName() != "xcb":
        return False
    lib = _lib()
    if lib is None:
        return False
    wid = int(window.winId())                   # creates the native window if need be
    dpy = lib.XOpenDisplay(None)
    if not dpy:
        return False
    try:
        prop = lib.XInternAtom(dpy, b"_GTK_THEME_VARIANT", 0)
        if variant:
            utf8 = lib.XInternAtom(dpy, b"UTF8_STRING", 0)
            value = variant.encode("ascii")
            lib.XChangeProperty(dpy, wid, prop, utf8, 8, _PROP_MODE_REPLACE, value, len(value))
        else:
            lib.XDeleteProperty(dpy, wid, prop)
        lib.XFlush(dpy)
    finally:
        lib.XCloseDisplay(dpy)
    return True
