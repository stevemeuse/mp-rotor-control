"""Behaviour shared by every map view: station/rotor/target state, the heading
read-out, and mouse handling (click = turn, drag = pan, wheel = zoom,
right-click = short/long path)."""

from __future__ import annotations

import html
import math
import time

from PyQt6.QtCore import QPointF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QFont, QFontMetrics, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QAbstractButton, QMenu, QToolButton, QToolTip, QVBoxLayout, QWidget

from . import geo

ROTOR_COLOR = QColor("#ff9f1c")
TARGET_COLOR = QColor("#3ad6ff")
STATION_COLOR = QColor("#e63946")
TEXT_COLOR = QColor("#e8eef2")
DIM_TEXT = QColor(200, 210, 220)
BG_COLOR = QColor("#10161c")
OFFLINE = QColor(150, 150, 150)
HEARD_COLOR = QColor(255, 221, 0)          # grid squares heard via WSJT-X
TOOLTIP_MAX_CALLS = 12

DRAG_THRESHOLD = 6


def _icon(kind: str, size: int = 18) -> QIcon:
    """Draw the zoom-control glyphs ourselves so they look the same on every desktop/font."""
    icon = QIcon()
    for mode, color in ((QIcon.Mode.Normal, QColor("#e8eef2")), (QIcon.Mode.Disabled, QColor(255, 255, 255, 70))):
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

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.rect().adjusted(1, 1, -1, -1)
        if self.isDown():
            bg = QColor(255, 159, 28, 150)
        elif self.underMouse():
            bg = QColor(48, 62, 76, 230)
        else:
            bg = QColor(16, 22, 28, 200)
        border = QPen(TARGET_COLOR, 2) if self.active else QPen(QColor(255, 255, 255, 60), 1)
        p.setPen(border)
        p.setBrush(bg)
        p.drawRoundedRect(r, 6, 6)
        small, big = self._fonts()
        p.setFont(small)
        p.setPen(DIM_TEXT)
        fm_s = QFontMetrics(small)
        p.drawText(r.adjusted(10, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   fm_s.elidedText(self.label.upper(), Qt.TextElideMode.ElideRight, r.width() - 70))
        p.setFont(big)
        p.setPen(TARGET_COLOR if self.active else TEXT_COLOR)
        p.drawText(r.adjusted(0, 0, -10, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                   f"{self.heading:.0f}°")
        p.end()


class PresetPanel(QWidget):
    """Vertical stack of preset buttons in the lower-right corner of a map."""

    def __init__(self, view: "BaseMapView"):
        super().__init__(view)
        self._view = view
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(4)
        self.buttons: list[PresetButton] = []
        self.hide()

    def set_presets(self, presets: list[tuple[int, str, float]]):
        for b in self.buttons:
            b.deleteLater()
        self.buttons = []
        for slot, label, heading in presets:
            b = PresetButton(label, heading, f"Alt+{slot}", self)
            b.clicked.connect(lambda _=False, lb=label, h=heading: self._view.presetChosen.emit(lb, h))
            self._lay.addWidget(b)
            self.buttons.append(b)
        if self.buttons:
            w = max(b.content_width() for b in self.buttons)
            for b in self.buttons:
                b.setFixedSize(w, b.sizeHint().height())
        self.adjustSize()
        self.setVisible(bool(self.buttons))

    def refresh(self, target_bearing: float | None):
        for b in self.buttons:
            b.set_active(target_bearing is not None
                         and abs((b.heading - target_bearing + 180.0) % 360.0 - 180.0) < 0.05)


class BaseMapView(QWidget):
    #: lat, lon, bearing (deg), distance (km). lat/lon are NaN for a bare bearing (long path).
    pointClicked = pyqtSignal(float, float, float, float)
    #: lat, lon, bearing, distance -- NaNs when the cursor is off the map
    hoverChanged = pyqtSignal(float, float, float, float)
    #: label, heading -- a preset button was pressed
    presetChosen = pyqtSignal(str, float)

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

        self._press_pos: QPointF | None = None
        self._last_drag_pos: QPointF | None = None
        self._dragging = False

        self.heard = None                       # wsjtx.HeardStations, when listening

        self.zoom_control = ZoomControl(self)
        self.preset_panel = PresetPanel(self)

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

    def set_target(self, lat: float | None, lon: float | None, bearing: float | None):
        self.target = None if lat is None else (lat, lon)
        self.target_bearing = bearing
        self.preset_panel.refresh(bearing)
        self.update()

    def set_units(self, units: str):
        self.units = units
        self.update()

    def set_heard(self, heard):
        """Show the squares in a wsjtx.HeardStations (None hides them)."""
        self.heard = heard
        self.update()

    # ------------------------------------------------- heard grid squares
    def heard_squares(self):
        """[(HeardSquare, lon_west, lat_south, fill QColor, outline QPen)], oldest first."""
        if self.heard is None:
            return []
        now, fade = time.time(), self.heard.fade_s
        out = []
        for sq in self.heard.squares(now).values():
            g = sq.grid
            lon = (ord(g[0]) - 65) * 20.0 - 180.0 + int(g[2]) * 2.0
            lat = (ord(g[1]) - 65) * 10.0 - 90.0 + int(g[3]) * 1.0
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
        if sq is None:
            return ""
        now = time.time()
        brg, dist = geo.bearing_distance(self.lat0, self.lon0, lat, lon)
        d = dist / geo.KM_PER_MILE if self.units == "mi" else dist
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
        return (f"<b>{g}</b> — heard {n} station{'s' if n != 1 else ''}<br>"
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

        # translucent backing so the read-out stays legible over busy maps
        h = len(rows) * (fm_big.height() + fm_small.height() + 4) + 10
        w = max(fm_big.horizontalAdvance("888°"), fm_small.horizontalAdvance("TARGET")) + 20
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(16, 22, 28, 170))
        p.drawRoundedRect(6, 6, w, h, 6, 6)

        x, y = 14, 12 + fm_small.ascent()
        for label, value, color in rows:
            p.setFont(small)
            p.setPen(DIM_TEXT)
            p.drawText(QPointF(x, y), label)
            p.setFont(big)
            p.setPen(color)
            p.drawText(QPointF(x, y + fm_big.ascent()), value)
            y += fm_big.height() + fm_small.height() + 4

        self.zoom_control.refresh(*self.zoom_limits(), self.is_zoomed())
        p.setFont(small)
        right = self.width() - self.zoom_control.width() - 14   # leave room for the zoom buttons
        if title:
            tw = fm_small.horizontalAdvance(title)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(16, 22, 28, 170))
            p.drawRoundedRect(right - tw - 16, 6, tw + 16, fm_small.height() + 8, 6, 6)
            p.setPen(DIM_TEXT)
            p.drawText(QPointF(right - tw - 8, 10 + fm_small.ascent()), title)
        if self.is_zoomed():
            p.setPen(DIM_TEXT)
            p.drawText(QPointF(14, self.height() - 12), self.reset_hint())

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

    def contextMenuEvent(self, e):
        hit = self.screen_to_geo(QPointF(e.pos())) if self.has_location else None
        if not hit:
            return
        lat, lon, brg, dist = hit
        lp = (brg + 180.0) % 360.0
        menu = QMenu(self)
        a_sp = QAction(f"Turn to short path  {brg:.0f}°", menu)
        a_lp = QAction(f"Turn to long path  {lp:.0f}°", menu)
        menu.addAction(a_sp)
        menu.addAction(a_lp)
        chosen = menu.exec(e.globalPos())
        if chosen is a_sp:
            self.pointClicked.emit(lat, lon, brg, dist)
        elif chosen is a_lp:
            self.pointClicked.emit(float("nan"), float("nan"), lp,
                                   2 * math.pi * geo.EARTH_RADIUS_KM - dist)
