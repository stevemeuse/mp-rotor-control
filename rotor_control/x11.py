"""Ask the window manager for a dark title bar.

On X11 the title bar belongs to the window manager, drawn from the desktop theme; an app
can't colour it. What it can do is set _GTK_THEME_VARIANT=dark on its window, which
Mutter-based window managers (GNOME, Cinnamon's Muffin) and some others honour by drawing
that window's frame with the dark variant of the current theme. Other windows keep the
normal look. Window managers that don't know the hint ignore it; on Wayland, or if libX11
can't be loaded, this does nothing."""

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
        lib.XFlush.argtypes = [ctypes.c_void_p]
        lib.XCloseDisplay.argtypes = [ctypes.c_void_p]
        _x11 = lib
    return _x11 or None


def request_dark_title_bar(window: QWidget) -> bool:
    """Set _GTK_THEME_VARIANT=dark on a top-level window. Returns whether it was set."""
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
        utf8 = lib.XInternAtom(dpy, b"UTF8_STRING", 0)
        value = b"dark"
        lib.XChangeProperty(dpy, wid, prop, utf8, 8, _PROP_MODE_REPLACE, value, len(value))
        lib.XFlush(dpy)
    finally:
        lib.XCloseDisplay(dpy)
    return True
