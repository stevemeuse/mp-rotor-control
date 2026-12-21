"""Behaviour shared by every map view: station/rotor/target state, the heading
read-out, and mouse handling (click = turn, drag = pan, wheel = zoom,
right-click = short/long path)."""

from __future__ import annotations

import html
import math
import time

import numpy as np

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import (QColor, QFont, QFontMetrics, QIcon, QImage, QPainter, QPainterPath,
                         QPen, QPixmap, QPolygonF)
from PyQt6.QtWidgets import QAbstractButton, QMenu, QToolButton, QToolTip, QVBoxLayout, QWidget

from . import aurora, geo, tropo
from .style import (BAD_COLOR, DIM_TEXT, FORWARD_COLOR, OFFLINE, REC_COLOR, REFLECTED_COLOR,
                    TEXT_COLOR, WARN_COLOR)

# The map's names for the shared MP palette (style.py)
ROTOR_COLOR = FORWARD_COLOR              # the main reading: where the antenna points
TARGET_COLOR = REFLECTED_COLOR            # the second reading: where it's going
LONG_PATH_COLOR = WARN_COLOR
#: the original short path, drawn faintly while the antenna is on the long path
SHORT_PATH_COLOR = QColor(255, 214, 10, 110)
STATION_COLOR = REC_COLOR                 # own station
#: grey line: night is shaded in this colour, up to NIGHT_ALPHA opacity
NIGHT_RGB = (0, 6, 24)
NIGHT_ALPHA = 205
SUN_COLOR = QColor("#ffd23f")
#: the moon: its marker, the line along its azimuth and the Track Moon button
MOON_COLOR = QColor("#c8d3e6")
MOON_DARK = QColor(70, 78, 92)             # the unlit part of the moon marker
#: the terminator (sunrise/sunset line) at the day-side edge of the grey line
TERMINATOR_COLOR = QColor(226, 232, 240, 150)
GREYLINE_STEP = 4                         # shade computed every this many pixels, then smoothed
HEARD_COLOR = QColor(255, 221, 0)          # grid squares heard via WSJT-X
TX_COLOR = BAD_COLOR                       # the square WSJT-X is transmitting to
TOOLTIP_MAX_CALLS = 12

DRAG_THRESHOLD = 6


def _icon(kind: str, size: int = 18) -> QIcon:
    """Draw the zoom-control glyphs ourselves so they look the same on every desktop/font."""
    icon = QIcon()
    for mode, color in ((QIcon.Mode.Normal, TEXT_COLOR), (QIcon.Mode.Disabled, QColor(255, 255, 255, 70))):
        pm = QPixmap(size * 2, size * 2)          # 2x for HiDPI screens
        pm.setDevicePixelRatio(2.0)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(color, 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        c, r = size / 2.0, size * 0.32
        if kind in ("in", "out"):
            p.drawLine(QPointF(c - r, c), QPointF(c + r, c))
            if kind == "in":
                p.drawLine(QPointF(c, c - r), QPointF(c, c + r))
        else:  # "fit": four corner brackets
            a, b, k = c - r, c + r, r * 0.6
            for x, y, dx, dy in ((a, a, 1, 1), (b, a, -1, 1), (a, b, 1, -1), (b, b, -1, -1)):
                p.drawLine(QPointF(x, y), QPointF(x + dx * k, y))
                p.drawLine(QPointF(x, y), QPointF(x, y + dy * k))
        p.end()
        icon.addPixmap(pm, mode)
    return icon


class ZoomControl(QWidget):
    """Small +/-/reset button stack overlaid on the top-right corner of a map."""

    STYLE = """
        QToolButton {
            background: rgba(16, 22, 28, 200);
            border: 1px solid rgba(255, 255, 255, 60);
            border-radius: 5px;
        }
        QToolButton:hover   { background: rgba(48, 62, 76, 230); border-color: rgba(255, 255, 255, 120); }
        QToolButton:pressed { background: rgba(255, 159, 28, 160); }
        QToolButton:disabled { background: rgba(16, 22, 28, 140); border-color: rgba(255, 255, 255, 30); }
    """

    def __init__(self, view: "BaseMapView"):
        super().__init__(view)
        self.setStyleSheet(self.STYLE)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)
        self.btn_in = self._button("in", "Zoom in  (+, Ctrl++ or mouse wheel)", lambda: view.zoom(0.8))
        self.btn_out = self._button("out", "Zoom out  (−, Ctrl+− or mouse wheel)", lambda: view.zoom(1.25))
        self.btn_fit = self._button("fit", "Reset view  (Home or Ctrl+0)", view.reset_zoom)
        for b in (self.btn_in, self.btn_out):
            lay.addWidget(b)
        lay.addSpacing(5)
        lay.addWidget(self.btn_fit)
        self.adjustSize()

    def _button(self, kind, tip, slot):
        b = QToolButton(self)
        b.setIcon(_icon(kind))
        b.setIconSize(QSize(18, 18))
        b.setFixedSize(30, 30)
        b.setToolTip(tip)
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)   # keep keyboard focus on the map
        b.setAutoRepeat(kind != "fit")             # hold to keep zooming
        b.setAutoRepeatDelay(400)
        b.setAutoRepeatInterval(120)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(slot)
        return b

    def refresh(self, can_in: bool, can_out: bool, zoomed: bool):
        for b, on in ((self.btn_in, can_in), (self.btn_out, can_out), (self.btn_fit, zoomed)):
            if b.isEnabled() != on:
                b.setEnabled(on)


class PresetButton(QAbstractButton):
    """One preset heading, painted in the same style as the ROTOR/TARGET read-out:
    a dark translucent rounded panel, small grey label, big bold heading."""

    def __init__(self, label: str, heading: float, shortcut: str, parent=None):
        super().__init__(parent)
        self.label, self.heading = label, heading
        self.active = False
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(f"Turn to {label} — {heading:.0f}°" + (f"  ({shortcut})" if shortcut else ""))
        self.setMouseTracking(True)

    def _fonts(self):
        small = QFont(self.font())
        big = QFont(self.font())
        big.setPointSizeF(big.pointSizeF() * 1.45)
        big.setBold(True)
        return small, big

    def content_width(self) -> int:
        small, big = self._fonts()
        return QFontMetrics(small).horizontalAdvance(self.label.upper()) + 14 + \
            QFontMetrics(big).horizontalAdvance("359°") + 24

    def sizeHint(self):
        small, big = self._fonts()
        return QSize(self.content_width(), QFontMetrics(big).height() + 10)

    def set_active(self, on: bool):
        if on != self.active:
            self.active = on
            self.update()

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)

    def value_text(self) -> str:
        return f"{self.heading:.0f}°"

    def colors(self) -> tuple[QColor, QPen, QColor, QColor]:
        """Background, border, label colour and value colour for the current state."""
        if self.isDown():
            bg = QColor(255, 159, 28, 150)
        elif self.underMouse():
            bg = QColor(48, 62, 76, 230)
        else:
            bg = QColor(16, 22, 28, 200)
        border = QPen(TARGET_COLOR, 2) if self.active else QPen(QColor(255, 255, 255, 60), 1)
        return bg, border, DIM_TEXT, TARGET_COLOR if self.active else TEXT_COLOR

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.rect().adjusted(1, 1, -1, -1)
        bg, border, label_color, value_color = self.colors()
        p.setPen(border)
        p.setBrush(bg)
        p.drawRoundedRect(r, 6, 6)
        small, big = self._fonts()
        p.setFont(small)
        p.setPen(label_color)
        fm_s = QFontMetrics(small)
        p.drawText(r.adjusted(10, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   fm_s.elidedText(self.label.upper(), Qt.TextElideMode.ElideRight, r.width() - 70))
        p.setFont(big)
        p.setPen(value_color)
        p.drawText(r.adjusted(0, 0, -10, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                   self.value_text())
        p.end()


class PanelButton(PresetButton):
    """A button in the preset style with one centred bold label (Long Path, Turn, Stop)."""

    def __init__(self, label: str, tooltip: str = "", parent=None):
        super().__init__(label, 0.0, "", parent)
        self.setToolTip(tooltip)

    def _label_font(self) -> QFont:
        f = QFont(self.font())
        f.setBold(True)
        return f

    def content_width(self) -> int:
        return QFontMetrics(self._label_font()).horizontalAdvance(self.label) + 24

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.rect().adjusted(1, 1, -1, -1)
        bg, border, _, text_color = self.colors()
        p.setPen(border)
        p.setBrush(bg)
        p.drawRoundedRect(r, 6, 6)
        p.setFont(self._label_font())
        p.setPen(text_color)
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.label)
        p.end()


class LongPathButton(PanelButton):
    """The Long Path toggle above the presets: solid yellow while on."""

    def __init__(self, parent=None):
        super().__init__("Long Path", "Reverse the antenna: turn 180° from its current heading. "
                         "While on, later turns also go to the long path (Ctrl+L)", parent)
        self.setCheckable(True)

    def colors(self):
        if not self.isChecked():
            return super().colors()
        bg = LONG_PATH_COLOR.lighter(115) if self.underMouse() and not self.isDown() else LONG_PATH_COLOR
        dark = QColor(20, 20, 20)
        return bg, QPen(LONG_PATH_COLOR.darker(130), 2), dark, dark


class MoonTrackButton(PanelButton):
    """The Track Moon toggle: solid moon-silver while tracking."""

    def __init__(self, parent=None):
        super().__init__("Track Moon", "Keep the antenna on the moon: it turns again each time the "
                         "moon drifts a step (Main ▸ Setup…) away, and stops when the moon sets "
                         "(Ctrl+Shift+M)", parent)
        self.setCheckable(True)

    def colors(self):
        if not self.isChecked():
            return super().colors()
        bg = MOON_COLOR.lighter(110) if self.underMouse() and not self.isDown() else MOON_COLOR
        dark = QColor(20, 20, 20)
        return bg, QPen(MOON_COLOR.darker(140), 2), dark, dark


class PresetPanel(QWidget):
    """The Long Path toggle above a vertical stack of preset buttons, lower-right corner of a map."""

    def __init__(self, view: "BaseMapView"):
        super().__init__(view)
        self._view = view
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(4)
        # always exactly as big as the buttons: never stretched, so never spread apart
        self._lay.setSizeConstraint(QVBoxLayout.SizeConstraint.SetFixedSize)
        self.long_path = LongPathButton(self)
        self.long_path.clicked.connect(view.longPathToggled.emit)
        self._lay.addWidget(self.long_path)
        self.moon_point = PanelButton("Point at Moon", "Turn the antenna to the moon's azimuth now (Ctrl+M)",
                                      self)
        self.moon_point.clicked.connect(view.moonPointRequested.emit)
        self._lay.addWidget(self.moon_point)
        self.moon_track = MoonTrackButton(self)
        self.moon_track.clicked.connect(view.moonTrackToggled.emit)
        self._lay.addWidget(self.moon_track)
        self.set_show_moon(False)
        self._lay.addSpacing(4)
        self.buttons: list[PresetButton] = []
        self.set_presets([])

    def set_presets(self, presets: list[tuple[int, str, float]]):
        for b in self.buttons:
            # out of the layout now: deleteLater() alone leaves it there until the event loop
            # runs, and the panel would size itself around old and new buttons together
            self._lay.removeWidget(b)
            b.hide()
            b.setParent(None)
            b.deleteLater()
        self.buttons = []
        for slot, label, heading in presets:
            b = PresetButton(label, heading, f"Alt+{slot}", self)
            b.clicked.connect(lambda _=False, lb=label, h=heading: self._view.presetChosen.emit(lb, h))
            self._lay.addWidget(b)
            # show it now: Qt would show it only at the next event, and until then the layout
            # leaves it out, so the map placed the panel by its old height and the new
            # buttons hung off the bottom of the window
            b.show()
            self.buttons.append(b)
        self._fit_widths()

    def set_show_moon(self, on: bool):
        """The moon buttons are there only while View ▸ Moon is on."""
        self.moon_point.setVisible(on)
        self.moon_track.setVisible(on)
        if hasattr(self, "buttons"):
            self._fit_widths()

    def _fit_widths(self):
        every = [self.long_path, *self.buttons]
        if not self.moon_point.isHidden():
            every += [self.moon_point, self.moon_track]
        w = max(b.content_width() for b in every)
        for b in every:
            b.setFixedSize(w, b.sizeHint().height())
        self.adjustSize()

    def refresh(self, target_bearing: float | None):
        for b in self.buttons:
            b.set_active(target_bearing is not None
                         and abs((b.heading - target_bearing + 180.0) % 360.0 - 180.0) < 0.05)


class BaseMapView(QWidget):
    #: lat, lon, bearing (deg), distance (km) -- a left-click on the map
    pointClicked = pyqtSignal(float, float, float, float)
    #: right-click menu choice: lat, lon, short-path bearing, distance (km), long path?
    pathChosen = pyqtSignal(float, float, float, float, bool)
    #: lat, lon, bearing, distance -- NaNs when the cursor is off the map
    hoverChanged = pyqtSignal(float, float, float, float)
    #: label, heading -- a preset button was pressed
    presetChosen = pyqtSignal(str, float)
    #: the Long Path button was pressed: long path on?
    longPathToggled = pyqtSignal(bool)
    #: Point at Moon was pressed
    moonPointRequested = pyqtSignal()
    #: Track Moon was pressed: tracking on?
    moonTrackToggled = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumSize(420, 420)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.CrossCursor)

        self.lat0, self.lon0 = 0.0, 0.0
        self.has_location = False
        self.units = "km"
        self.map_data = None

        self.rotor_az: float | None = None
        self.rotor_connected = False
        self.target: tuple[float, float] | None = None
        self.target_bearing: float | None = None
        # long-path mode: the short path it replaced -- (bearing, (lat, lon) or None)
        self.short_path: tuple[float, tuple[float, float] | None] | None = None

        self._press_pos: QPointF | None = None
        self._last_drag_pos: QPointF | None = None
        self._dragging = False

        self.heard = None                       # wsjtx.HeardStations, when listening
        self.tx_target = ("", "")               # (call, 4-character grid) WSJT-X is calling

        self.show_greyline = False
        self.show_sun = True
        self.show_moon = False
        self.moon: geo.MoonInfo | None = None   # set by the app while View ▸ Moon is on
        self.moon_tracking = False
        self.beamwidth = 30.0                   # degrees, total: the wedge drawn around the heading
        self._night: QImage | None = None
        self._night_key = None
        self.aurora: "aurora.AuroraMap | None" = None   # set while View ▸ Aurora is on
        self.tropo: "tropo.TropoMap | None" = None      # set while View ▸ Tropo is on
        self._overlay_cache: dict[str, tuple] = {}       # name -> (key, QImage | None)

        self.zoom_control = ZoomControl(self)
        self.preset_panel = PresetPanel(self)
        self.control_panel: QWidget | None = None   # the app's Bearing/Grid/Stop panel, when on this view

    # ------------------------------------------------------- shared setters
    def set_location(self, lat: float, lon: float):
        self.lat0, self.lon0 = lat, lon
        self.has_location = True
        self.location_changed()

    def set_map(self, map_data):
        self.map_data = map_data
        self.map_changed()

    def set_rotor(self, az: float | None, connected: bool):
        self.rotor_az, self.rotor_connected = az, connected
        self.update()

    def set_target(self, lat: float | None, lon: float | None, bearing: float | None,
                   short_path: tuple[float, tuple[float, float] | None] | None = None):
        self.target = None if lat is None else (lat, lon)
        self.target_bearing = bearing
        self.short_path = short_path
        self.preset_panel.refresh(bearing)
        self.update()

    def set_beamwidth(self, degrees: float):
        self.beamwidth = float(degrees)
        self.update()

    def set_long_path(self, on: bool):
        self.preset_panel.long_path.setChecked(on)

    def set_aurora(self, m: "aurora.AuroraMap | None"):
        self.aurora = m
        self.update()

    def set_tropo(self, m: "tropo.TropoMap | None"):
        self.tropo = m
        self.update()

    def set_show_sun(self, on: bool):
        self.show_sun = on
        self.update()

    def set_show_moon(self, on: bool):
        self.show_moon = on
        self.preset_panel.set_show_moon(on)
        self._place_overlays()
        self.update()

    def set_moon(self, info: "geo.MoonInfo | None"):
        self.moon = info
        self.update()

    def set_moon_tracking(self, on: bool):
        self.moon_tracking = on
        self.preset_panel.moon_track.setChecked(on)
        self.update()

    def set_units(self, units: str):
        self.units = units
        self.update()

    def set_heard(self, heard):
        """Show the squares in a wsjtx.HeardStations (None hides them)."""
        self.heard = heard
        self.update()

    def set_tx_target(self, call: str, grid: str):
        """Mark the square WSJT-X is transmitting to (grid "" clears it)."""
        if (call, grid) != self.tx_target:
            self.tx_target = (call, grid)
            self.update()

    # ------------------------------------------------- heard grid squares
    @staticmethod
    def _square_corner(g: str) -> tuple[float, float]:
        """(lon_west, lat_south) of a 4-character grid square."""
        return ((ord(g[0]) - 65) * 20.0 - 180.0 + int(g[2]) * 2.0,
                (ord(g[1]) - 65) * 10.0 - 90.0 + int(g[3]) * 1.0)

    def tx_squares(self):
        """The square being transmitted to, in the form heard_squares() uses ([] if none)."""
        g = self.tx_target[1]
        if len(g) != 4:
            return []
        fill = QColor(TX_COLOR)
        fill.setAlpha(220)
        return [(None, *self._square_corner(g), fill, QPen(TX_COLOR, 2.5))]

    def heard_squares(self):
        """[(HeardSquare, lon_west, lat_south, fill QColor, outline QPen)], oldest first."""
        if self.heard is None:
            return []
        now, fade = time.time(), self.heard.fade_s
        out = []
        for sq in self.heard.squares(now).values():
            lon, lat = self._square_corner(sq.grid)
            k = 0.2 + 0.8 * sq.strength(now, fade)
            fill = QColor(HEARD_COLOR)
            fill.setAlpha(int((200 if sq.cq else 120) * k))
            edge = QColor(HEARD_COLOR)
            edge.setAlpha(int((255 if sq.cq else 170) * k))
            pen = QPen(edge, 2.5 if sq.cq else 1)
            out.append((sq, lon, lat, fill, pen))
        out.sort(key=lambda item: item[0].newest)
        return out

    def heard_tooltip(self, lat: float, lon: float) -> str:
        if self.heard is None:
            return ""
        g = geo.latlon_to_grid(lat, lon, 4)
        sq = self.heard.squares().get(g)
        call, tx_grid = self.tx_target
        tx = (f"<b style='color:{TX_COLOR.name()}'>Transmitting to {html.escape(call)}</b><br>"
              if tx_grid == g else "")
        if sq is None and not tx:
            return ""
        brg, dist = geo.bearing_distance(self.lat0, self.lon0, lat, lon)
        d = dist / geo.KM_PER_MILE if self.units == "mi" else dist
        if sq is None:
            return f"<b>{g}</b><br>{tx}bearing {brg:.0f}° · {d:,.0f} {self.units}"
        now = time.time()
        n = len(sq.spots)
        rows = []
        for s in sq.spots[:TOOLTIP_MAX_CALLS]:
            ago = now - s.when
            ago_txt = "just now" if ago < 60 else f"{int(ago // 60)} min ago"
            what = " ".join(x for x in (s.band, s.mode) if x)
            cq = "<b style='color:#c90'>CQ</b>" if s.cq else ""
            rows.append(f"<tr><td><b>{html.escape(s.call)}</b></td><td>{cq}</td>"
                        f"<td align='right'>{s.snr:+d} dB</td><td>{html.escape(what)}</td>"
                        f"<td>{ago_txt}</td></tr>")
        more = f"<br>… and {n - TOOLTIP_MAX_CALLS} more" if n > TOOLTIP_MAX_CALLS else ""
        return (f"<b>{g}</b> — heard {n} station{'s' if n != 1 else ''}<br>{tx}"
                f"bearing {brg:.0f}° · {d:,.0f} {self.units}"
                f"<table cellspacing='4'>{''.join(rows)}</table>{more}")

    # ------------------------------------------- hooks for the subclasses
    def location_changed(self):
        self.update()

    def map_changed(self):
        self.update()

    def screen_to_latlon(self, pos: QPointF) -> tuple[float, float] | None:
        raise NotImplementedError

    def zoom(self, factor: float, anchor: QPointF | None = None):
        """factor < 1 zooms in."""

    def reset_zoom(self):
        pass

    def view_state(self) -> dict:
        """Zoom and pan, to save on exit."""
        return {}

    def restore_view_state(self, d: dict):
        pass

    def is_zoomed(self) -> bool:
        return False

    def zoom_limits(self) -> tuple[bool, bool]:
        """(can zoom in, can zoom out)"""
        return False, False

    def set_presets(self, presets: list[tuple[int, str, float]]):
        self.preset_panel.set_presets(presets)
        self.preset_panel.refresh(self.target_bearing)
        self._place_overlays()

    def _place_overlays(self):
        zc = self.zoom_control
        zc.move(self.width() - zc.width() - 8, 8)
        pp = self.preset_panel
        pp.move(self.width() - pp.width() - 8, self.height() - pp.height() - 8)
        cp = self.control_panel
        if cp is not None:
            top = cp.corner.startswith("top")
            y = 8 if top else self.height() - cp.height() - 8
            if cp.corner.endswith("left"):
                x = 8
            else:   # right: beside the zoom buttons (top) or Long Path and presets (bottom)
                beside = zc if top else pp
                x = self.width() - beside.width() - 16 - cp.width()
            cp.move(max(8, x), y)

    def controls_at(self, corner: str) -> bool:
        cp = self.control_panel
        return cp is not None and cp.corner == corner

    def top_inset(self) -> int:
        """Pixels across the top taken by the control row, when it is on top of this view."""
        cp = self.control_panel
        return cp.height() + 8 if cp is not None and cp.corner.startswith("top") else 0

    def bottom_inset(self) -> int:
        """Pixels across the bottom taken by the control row, when it is at the bottom."""
        cp = self.control_panel
        return cp.height() + 8 if cp is not None and cp.corner.startswith("bottom") else 0

    def overlays_changed(self):
        """The control panel arrived, left or changed shape: re-lay out around it."""
        self._place_overlays()
        self.update()

    def resizeEvent(self, e):
        self._place_overlays()
        super().resizeEvent(e)

    def can_drag(self) -> bool:
        return False

    def drag_by(self, dx: float, dy: float):
        pass

    def drag_finished(self):
        pass

    def reset_hint(self) -> str:
        return "Press Home to reset the view"

    # --------------------------------------------------------- geometry
    def screen_to_geo(self, pos: QPointF):
        """(lat, lon, bearing, dist_km) for a widget point, or None."""
        ll = self.screen_to_latlon(pos)
        if ll is None:
            return None
        brg, dist = geo.bearing_distance(self.lat0, self.lon0, *ll)
        return ll[0], ll[1], brg, dist

    # ------------------------------------------------------------ grey line
    def set_show_greyline(self, on: bool):
        self.show_greyline = on
        self._night = self._night_key = None
        self.update()

    def screen_grid_latlon(self, px, py):
        """(lat, lon, valid) numpy arrays for widget pixel coordinate arrays. Per projection."""
        raise NotImplementedError

    def project(self, lat: float, lon: float) -> QPointF | None:
        """Widget point for a place, or None when it is off this map. Per projection."""
        raise NotImplementedError

    def projection_key(self):
        """Anything that changes when the projection on screen moves or zooms."""
        raise NotImplementedError

    def project_line_point(self, lat: float, lon: float) -> QPointF | None:
        """Like project(), for a vertex of a long line: views that clip by themselves may
        return points off screen so a line still runs out to the edge."""
        return self.project(lat, lon)

    def paint_greyline(self, p: QPainter, clip: QPainterPath | None = None):
        """Shade the night side of the Earth, fading through twilight (the grey line),
        draw the sunrise/sunset line and mark the point where the sun is overhead."""
        p.save()
        if clip is not None:
            p.setClipPath(clip)
        self.paint_night(p)
        self.paint_overlays(p)
        self.paint_sky(p)
        p.restore()

    def _greyline_sub(self) -> tuple[float, float]:
        """Subsolar point, to the minute (the shading is cached per minute too)."""
        return geo.subsolar_point(int(time.time() // 60) * 60.0)

    def paint_night(self, p: QPainter):
        """The night shading alone (computed per pixel, so it wraps by itself)."""
        if not self.show_greyline or not self.has_location:
            return
        minute = int(time.time() // 60)
        key = (self.width(), self.height(), self.projection_key(), minute)
        if key != self._night_key:
            self._night = self._render_night(geo.subsolar_point(minute * 60.0))
            self._night_key = key
        if self._night is not None:
            st = GREYLINE_STEP
            p.save()
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawImage(QRectF(-st / 2, -st / 2, self._night.width() * st, self._night.height() * st),
                        self._night)
            p.restore()

    def paint_sky(self, p: QPainter):
        """The sunrise/sunset line (with the grey line), the sun marker (View ▸ Sun) and the
        moon marker (View ▸ Moon), in the projection as it stands."""
        if not self.has_location:
            return
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.show_greyline or self.show_sun:
            sub = self._greyline_sub()
            if self.show_greyline:
                p.setPen(QPen(TERMINATOR_COLOR, 2))
                p.setBrush(Qt.BrushStyle.NoBrush)
                for poly in self._terminator_polylines(sub):
                    p.drawPolyline(poly)
            pt = self.project(*sub) if self.show_sun else None
            if pt is not None:
                self._paint_sun(p, pt)
        if self.show_moon and self.moon is not None:
            pt = self.project(*self.moon.sublunar)
            if pt is not None:
                self._paint_moon(p, pt)
        p.restore()

    def _paint_moon(self, p: QPainter, pt: QPointF, r: float = 7.0):
        """The moon, with its phase: lit side to the right while waxing (as seen from the north)."""
        m = self.moon
        p.setPen(QPen(QColor(0, 0, 0, 140), 1))
        p.setBrush(MOON_DARK)
        p.drawEllipse(pt, r, r)
        k = m.illuminated
        if k > 0.01:
            # lit half-disc on the sun's side, plus or minus a half-ellipse for the terminator
            sign = 1.0 if m.waxing else -1.0
            lit = QPainterPath()
            lit.moveTo(pt.x(), pt.y() - r)
            lit.arcTo(QRectF(pt.x() - r, pt.y() - r, 2 * r, 2 * r), 90.0, -180.0 * sign)
            e = abs(1.0 - 2.0 * k) * r                 # half-width of the terminator ellipse
            bulge = -sign if k > 0.5 else sign         # gibbous: bulges to the dark side
            lit.arcTo(QRectF(pt.x() - e, pt.y() - r, 2 * e, 2 * r), -90.0, 180.0 * bulge)
            lit.closeSubpath()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(MOON_COLOR)
            p.drawPath(lit)
        p.setPen(QPen(MOON_COLOR, 1.2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(pt, r + 0.5, r + 0.5)

    def moon_pen(self) -> QPen | None:
        """The pen for the line along the moon's azimuth: solid while the moon is up, faint
        and dashed while it is below the horizon. None when the moon isn't shown."""
        if not (self.show_moon and self.moon is not None and self.has_location):
            return None
        c = QColor(MOON_COLOR)
        if self.moon.el >= 0.0:
            c.setAlpha(200)
            return QPen(c, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        c.setAlpha(110)
        return QPen(c, 1.5, Qt.PenStyle.DashLine)

    def _terminator_polylines(self, sub: tuple[float, float]) -> list[QPolygonF]:
        """The terminator in screen space, split where it leaves the map or wraps at ±180°."""
        lines, cur, prev_lon = [], [], None
        for lat, lon in geo.terminator_points(*sub):
            pt = self.project_line_point(lat, lon)
            if pt is None or (prev_lon is not None and abs(lon - prev_lon) > 180.0):
                if len(cur) > 1:
                    lines.append(QPolygonF(cur))
                cur = []
            if pt is not None:
                cur.append(pt)
            prev_lon = lon
        if len(cur) > 1:
            lines.append(QPolygonF(cur))
        return lines

    def paint_overlays(self, p: QPainter):
        """The tropo and aurora forecasts (whichever are on), shaded per pixel (so they wrap
        by themselves). Tropo goes underneath: it covers more of the map."""
        self._paint_field(p, "tropo", self.tropo, tropo.sample, tropo.colours)
        self._paint_field(p, "aurora", self.aurora, aurora.sample, aurora.colours)

    def _paint_field(self, p: QPainter, name: str, data, sample, colours):
        if data is None or not self.has_location:
            return
        key = (self.width(), self.height(), self.projection_key(), id(data))
        cached = self._overlay_cache.get(name)
        if cached is None or cached[0] != key:
            cached = (key, self._render_field(data, sample, colours))
            self._overlay_cache[name] = cached
        img = cached[1]
        if img is not None:
            st = GREYLINE_STEP
            p.save()
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawImage(QRectF(-st / 2, -st / 2, img.width() * st, img.height() * st), img)
            p.restore()

    def _render_field(self, data, sample, colours) -> QImage | None:
        st = GREYLINE_STEP
        nx, ny = self.width() // st + 2, self.height() // st + 2
        if nx < 2 or ny < 2:
            return None
        px, py = np.meshgrid(np.arange(nx, dtype=np.float64) * st, np.arange(ny, dtype=np.float64) * st)
        lat, lon, valid = self.screen_grid_latlon(px, py)
        a, r, g, b = colours(sample(data, lat, lon))
        a[~valid] = r[~valid] = g[~valid] = b[~valid] = 0
        argb = np.ascontiguousarray((a << 24) | (r << 16) | (g << 8) | b)
        return QImage(argb.tobytes(), nx, ny, nx * 4, QImage.Format.Format_ARGB32_Premultiplied).copy()

    def _render_night(self, sub: tuple[float, float]) -> QImage | None:
        st = GREYLINE_STEP
        nx, ny = self.width() // st + 2, self.height() // st + 2
        if nx < 2 or ny < 2:
            return None
        px, py = np.meshgrid(np.arange(nx, dtype=np.float64) * st, np.arange(ny, dtype=np.float64) * st)
        lat, lon, valid = self.screen_grid_latlon(px, py)
        a = geo.night_fraction(geo.sun_elevation(lat, lon, *sub)) * NIGHT_ALPHA
        a[~valid] = 0
        a = a.astype(np.uint32)
        r, g, b = (np.uint32(c) * a // 255 for c in NIGHT_RGB)    # premultiplied
        argb = np.ascontiguousarray((a << 24) | (r << 16) | (g << 8) | b)
        return QImage(argb.tobytes(), nx, ny, nx * 4, QImage.Format.Format_ARGB32_Premultiplied).copy()

    def _paint_sun(self, p: QPainter, pt: QPointF):
        p.setPen(QPen(SUN_COLOR, 1.5))
        for i in range(8):
            a = i * math.pi / 4
            p.drawLine(QPointF(pt.x() + 8 * math.cos(a), pt.y() + 8 * math.sin(a)),
                       QPointF(pt.x() + 12 * math.cos(a), pt.y() + 12 * math.sin(a)))
        p.setPen(QPen(QColor(120, 80, 0), 1))
        p.setBrush(SUN_COLOR)
        p.drawEllipse(pt, 5.5, 5.5)

    # ---------------------------------------------------------- painting
    def paint_no_location(self, p: QPainter):
        p.setPen(TEXT_COLOR)
        p.setFont(QFont(self.font().family(), 14))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                   "Set your Maidenhead grid square in\nMain ▸ Setup… to centre the map on your station.")

    def paint_station(self, p: QPainter, pt: QPointF):
        p.setPen(QPen(Qt.GlobalColor.white, 2))
        p.setBrush(STATION_COLOR)
        p.drawEllipse(pt, 5, 5)

    def paint_crosshair(self, p: QPainter, pt: QPointF):
        p.setPen(QPen(TARGET_COLOR, 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(pt, 7, 7)
        x, y = pt.x(), pt.y()
        for a, b in (((x - 11, y), (x - 4, y)), ((x + 4, y), (x + 11, y)),
                     ((x, y - 11), (x, y - 4)), ((x, y + 4), (x, y + 11))):
            p.drawLine(QPointF(*a), QPointF(*b))

    def rotor_color(self) -> QColor:
        return ROTOR_COLOR if self.rotor_connected else OFFLINE

    def paint_hud(self, p: QPainter, title: str = ""):
        big = QFont(self.font())
        big.setPointSizeF(big.pointSizeF() * 1.9)
        big.setBold(True)
        small = QFont(self.font())
        fm_big, fm_small = QFontMetrics(big), QFontMetrics(small)

        rows = [("ROTOR", "—°" if self.rotor_az is None else f"{self.rotor_az:.0f}°", self.rotor_color())]
        if self.target_bearing is not None:
            rows.append(("TARGET", f"{self.target_bearing:.0f}°", TARGET_COLOR))
        note = ""          # a small line under the moon row: when it rises, while it's down
        if self.show_moon and self.moon is not None:
            m = self.moon
            tag = "TRACKING" if self.moon_tracking else ""
            if m.el >= 0.0:
                label = "  ·  ".join(x for x in ("MOON", f"EL {m.el:.0f}°", tag) if x)
                rows.append((label, f"{m.az:.0f}°", MOON_COLOR))
            else:
                dim = QColor(MOON_COLOR)
                dim.setAlpha(130)
                rows.append(("MOON  ·  BELOW HORIZON", f"{m.az:.0f}°", dim))
                if m.rise is not None:
                    t, az = m.rise
                    note = (f"rises {time.strftime('%H:%M', time.localtime(t))}"
                            f" ({time.strftime('%H:%MZ', time.gmtime(t))}) at {az:.0f}°")

        # translucent backing so the read-out stays legible over busy maps;
        # it sits below the control row when that is across the top
        top = self.top_inset() if self.controls_at("top-left") else 0
        h = len(rows) * (fm_big.height() + fm_small.height() + 4) + 10 + \
            (fm_small.height() + 2 if note else 0)
        w = max(fm_big.horizontalAdvance("888°"), fm_small.horizontalAdvance("TARGET"),
                *(fm_small.horizontalAdvance(r[0]) for r in rows), fm_small.horizontalAdvance(note)) + 20
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(16, 22, 28, 170))
        p.drawRoundedRect(6, 6 + top, w, h, 6, 6)

        x, y = 14, 12 + top + fm_small.ascent()
        for label, value, color in rows:
            p.setFont(small)
            p.setPen(DIM_TEXT)
            p.drawText(QPointF(x, y), label)
            p.setFont(big)
            p.setPen(color)
            p.drawText(QPointF(x, y + fm_big.ascent()), value)
            y += fm_big.height() + fm_small.height() + 4
        if note:
            p.setFont(small)
            p.setPen(DIM_TEXT)
            p.drawText(QPointF(x, y - 2), note)

        self.zoom_control.refresh(*self.zoom_limits(), self.is_zoomed())
        p.setFont(small)
        right = self.width() - self.zoom_control.width() - 14   # leave room for the zoom buttons
        if title:
            tw = fm_small.horizontalAdvance(title)
            ty = self.top_inset() if self.controls_at("top-right") else 0
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(16, 22, 28, 170))
            p.drawRoundedRect(right - tw - 16, 6 + ty, tw + 16, fm_small.height() + 8, 6, 6)
            p.setPen(DIM_TEXT)
            p.drawText(QPointF(right - tw - 8, 10 + ty + fm_small.ascent()), title)
        if self.is_zoomed():
            p.setPen(DIM_TEXT)
            bottom = self.bottom_inset() if self.controls_at("bottom-left") else 0
            p.drawText(QPointF(14, self.height() - 12 - bottom), self.reset_hint())

    # ------------------------------------------------------------- input
    def wheelEvent(self, e):
        steps = e.angleDelta().y() / 120.0
        if steps:
            self.zoom(0.8 ** steps, e.position())

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.zoom(0.8)
        elif k == Qt.Key.Key_Minus:
            self.zoom(1.25)
        elif k == Qt.Key.Key_Home:
            self.reset_zoom()
        elif self.can_drag() and k in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
            step = 60
            dx = {Qt.Key.Key_Left: step, Qt.Key.Key_Right: -step}.get(k, 0)
            dy = {Qt.Key.Key_Up: step, Qt.Key.Key_Down: -step}.get(k, 0)
            self.drag_by(dx, dy)
            self.drag_finished()
        else:
            super().keyPressEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._press_pos = e.position()
            self._last_drag_pos = e.position()
            self._dragging = False

    def mouseMoveEvent(self, e):
        if self._press_pos is not None and self.can_drag():
            if not self._dragging and (e.position() - self._press_pos).manhattanLength() >= DRAG_THRESHOLD:
                self._dragging = True
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
            if self._dragging:
                d = e.position() - self._last_drag_pos
                self._last_drag_pos = e.position()
                self.drag_by(d.x(), d.y())
                return
        hit = self.screen_to_geo(e.position()) if self.has_location else None
        nan = float("nan")
        self.hoverChanged.emit(*(hit or (nan, nan, nan, nan)))
        tip = self.heard_tooltip(hit[0], hit[1]) if hit else ""
        if tip:
            QToolTip.showText(e.globalPosition().toPoint(), tip, self)
        else:
            QToolTip.hideText()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or self._press_pos is None:
            return
        moved = (e.position() - self._press_pos).manhattanLength()
        was_dragging = self._dragging
        self._press_pos, self._dragging = None, False
        if was_dragging:
            self.setCursor(Qt.CursorShape.CrossCursor)
            self.drag_finished()
        elif moved < DRAG_THRESHOLD and self.has_location:
            hit = self.screen_to_geo(e.position())
            if hit:
                self.pointClicked.emit(*hit)

    def leaveEvent(self, _e):
        nan = float("nan")
        self.hoverChanged.emit(nan, nan, nan, nan)

    #: set by the main window: adds its own items (views, Always on top, Setup) to a menu
    window_menu = None

    def contextMenuEvent(self, e):
        """Right-click: turn to the point clicked (on the map), then the window's items."""
        hit = self.screen_to_geo(QPointF(e.pos())) if self.has_location else None
        menu = QMenu(self)
        a_sp = a_lp = None
        if hit:
            lat, lon, brg, dist = hit
            lp = (brg + 180.0) % 360.0
            a_sp = menu.addAction(f"Turn to short path  {brg:.0f}°")
            a_lp = menu.addAction(f"Turn to long path  {lp:.0f}°")
        if self.window_menu is not None:
            if hit:
                menu.addSeparator()
            self.window_menu(menu)
        if menu.isEmpty():
            return
        chosen = menu.exec(e.globalPos())
        if hit and chosen in (a_sp, a_lp):
            self.pathChosen.emit(lat, lon, brg, dist, chosen is a_lp)
