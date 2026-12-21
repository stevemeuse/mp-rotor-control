"""Azimuthal-equidistant world map centred on the station.

In this projection every straight line through the centre is a great circle,
so the rotor heading is drawn as a simple straight line, and the bearing to
any point is just its angle from "up".
"""

from __future__ import annotations

import math

import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPainterPath, QPen, QPolygonF

from . import geo
from .basemap import SHORT_PATH_COLOR, TARGET_COLOR, TEXT_COLOR, BaseMapView
from .style import BG_COLOR, SPACE_COLOR

RING_COLOR = QColor(255, 255, 255, 70)

MIN_RANGE_RAD = 300.0 / geo.EARTH_RADIUS_KM   # most zoomed-in: 300 km to the edge


class WorldView(BaseMapView):
    title = "World (great-circle)"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.range_rad = math.pi        # angular distance from centre to circle edge
        self.show_rings = True
        self._tex: np.ndarray | None = None   # (H, W) uint32 ARGB
        self._image: QImage | None = None
        self._image_key = None
        self._rerender = QTimer(self, singleShot=True, interval=40, timeout=self._render_projection)

    # ------------------------------------------------------------ setters
    def location_changed(self):
        self._schedule()

    def map_changed(self):
        img = self.map_data.texture()
        w, h, bpl = img.width(), img.height(), img.bytesPerLine()
        ptr = img.constBits()
        ptr.setsize(bpl * h)  # PyQt hands back a size-less sip.voidptr
        arr = np.frombuffer(ptr, dtype=np.uint8, count=bpl * h).reshape(h, bpl)
        self._tex = arr[:, : w * 4].copy().view(np.uint32).reshape(h, w)
        self._schedule()

    def set_show_rings(self, on: bool):
        self.show_rings = on
        self.update()

    def reset_zoom(self):
        self.range_rad = math.pi
        self._schedule()

    def view_state(self) -> dict:
        return {"range": self.range_rad}

    def restore_view_state(self, d: dict):
        try:
            self.range_rad = min(math.pi, max(MIN_RANGE_RAD, float(d["range"])))
        except (KeyError, TypeError, ValueError):
            return
        self._schedule()

    def is_zoomed(self) -> bool:
        return self.range_rad < math.pi - 1e-6

    def reset_hint(self) -> str:
        return "Zoomed — press Home or double-click the centre to reset"

    def zoom_limits(self) -> tuple[bool, bool]:
        return self.range_rad > MIN_RANGE_RAD * 1.0001, self.range_rad < math.pi - 1e-6

    def zoom(self, factor: float, anchor=None):
        self.range_rad = min(math.pi, max(MIN_RANGE_RAD, self.range_rad * factor))
        self._schedule()

    # --------------------------------------------------------- geometry
    def _radius(self) -> float:
        free = self.height() - self.top_inset() - self.bottom_inset()
        return max(50.0, min(self.width(), free) / 2.0 - 34.0)

    def _center(self) -> QPointF:
        # the globe sits in the space the control row leaves free, above or below it
        return QPointF(self.width() / 2.0, (self.height() + self.top_inset() - self.bottom_inset()) / 2.0)

    def _rad_per_px(self) -> float:
        return self.range_rad / self._radius()

    def screen_to_geo(self, pos: QPointF):
        """Return (lat, lon, bearing, dist_km) for a widget point, or None."""
        c = self._center()
        s = self._rad_per_px()
        x, y = (pos.x() - c.x()) * s, (c.y() - pos.y()) * s
        dist = math.hypot(x, y)
        if dist > self.range_rad or dist > math.pi:
            return None
        bearing = (math.degrees(math.atan2(x, y)) + 360.0) % 360.0
        lat, lon = geo.destination(self.lat0, self.lon0, bearing, dist)
        return lat, lon, bearing, dist * geo.EARTH_RADIUS_KM

    def geo_to_screen(self, lat: float, lon: float) -> QPointF | None:
        brg, dkm = geo.bearing_distance(self.lat0, self.lon0, lat, lon)
        d = dkm / geo.EARTH_RADIUS_KM
        if d > self.range_rad:
            return None
        r = d / self._rad_per_px()
        c = self._center()
        a = math.radians(brg)
        return QPointF(c.x() + r * math.sin(a), c.y() - r * math.cos(a))

    def screen_grid_latlon(self, px, py):
        c = self._center()
        s = self._rad_per_px()
        xs, ys = (px - c.x()) * s, (c.y() - py) * s
        lat, lon, valid = geo.inverse_azeq_grid(self.lat0, self.lon0, xs, ys)
        return lat, lon, valid & (np.hypot(xs, ys) <= self.range_rad)

    def project(self, lat: float, lon: float) -> QPointF | None:
        return self.geo_to_screen(lat, lon)

    def projection_key(self):
        return self.lat0, self.lon0, self.range_rad, self.top_inset(), self.bottom_inset()

    def overlays_changed(self):
        super().overlays_changed()
        self._schedule()           # the globe may have moved or changed size

    def _edge_point(self, bearing: float, radius: float | None = None) -> QPointF:
        r = self._radius() if radius is None else radius
        c = self._center()
        a = math.radians(bearing)
        return QPointF(c.x() + r * math.sin(a), c.y() - r * math.cos(a))

    # ---------------------------------------------------------- rendering
    def _schedule(self):
        self._rerender.start()
        self.update()

    def resizeEvent(self, e):
        self._schedule()
        super().resizeEvent(e)

    def showEvent(self, e):
        # Switching to this view: render at the real size now rather than flashing
        # a stretched copy of the image made while the view was hidden.
        self._render_projection()
        super().showEvent(e)

    def _render_projection(self):
        if self._tex is None:
            return
        R = int(self._radius())
        key = (R, self.lat0, self.lon0, self.range_rad, id(self._tex))
        if key == self._image_key:
            return
        size = 2 * R + 1
        s = self.range_rad / R
        idx = np.arange(size, dtype=np.float64) - R
        xs = idx[np.newaxis, :] * s
        ys = -idx[:, np.newaxis] * s
        xs, ys = np.broadcast_arrays(xs, ys)
        lat, lon, valid = geo.inverse_azeq_grid(self.lat0, self.lon0, xs, ys)
        inside = np.hypot(xs, ys) <= self.range_rad + s * 0.5
        th, tw = self._tex.shape
        tx = ((lon + 180.0) * (tw / 360.0)).astype(np.int32) % tw
        ty = np.clip(((90.0 - lat) * (th / 180.0)).astype(np.int32), 0, th - 1)
        out = self._tex[ty, tx] | np.uint32(0xFF000000)
        out[~(valid & inside)] = 0
        out = np.ascontiguousarray(out)
        buf = out.tobytes()
        img = QImage(buf, size, size, size * 4, QImage.Format.Format_ARGB32_Premultiplied)
        self._image = img.copy()  # detach from the temporary buffer
        self._image_key = key
        self.update()

    def _ring_step_km(self) -> float:
        span = self.range_rad * geo.EARTH_RADIUS_KM / (geo.KM_PER_MILE if self.units == "mi" else 1.0)
        raw = span / 4.0
        mag = 10 ** math.floor(math.log10(raw))
        for m in (1, 2, 2.5, 5, 10):
            if m * mag >= raw:
                return m * mag
        return 10 * mag

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), BG_COLOR)
        c, R = self._center(), self._radius()

        # globe
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(SPACE_COLOR)
        p.drawEllipse(c, R, R)
        if self._image is not None:
            ir = (self._image.width() - 1) / 2.0
            target = QRectF(c.x() - R, c.y() - R, 2 * R + 1, 2 * R + 1)
            if abs(ir - R) > 0.5:  # stale image while a new one renders: just scale it
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawImage(target, self._image)

        if not self.has_location:
            self.paint_no_location(p)
            p.end()
            return

        globe = QPainterPath()
        globe.addEllipse(c, R, R)
        self.paint_greyline(p, globe)
        self._paint_heard(p, R)
        self._paint_rings(p, c, R)
        self._paint_azimuth_scale(p, c, R)
        pen = self.moon_pen()
        if pen is not None:                 # the moon's azimuth: a straight line from the centre
            p.setPen(pen)
            p.drawLine(c, self._edge_point(self.moon.az))
        self._paint_target(p, c, R)
        self._paint_rotor(p, c, R)

        self.paint_station(p, c)
        self.paint_hud(p)
        p.end()

    def _paint_heard(self, p: QPainter, R: float):
        # Each 2°x1° square, projected: sample its edges so the shape bends correctly.
        steps = [i / 4.0 for i in range(4)]
        # the square being transmitted to goes last, on top
        for _sq, lon, lat, fill, pen in [*self.heard_squares(), *self.tx_squares()]:
            edge = ([(lat, lon + 2.0 * f) for f in steps]
                    + [(lat + f, lon + 2.0) for f in steps]
                    + [(lat + 1.0, lon + 2.0 - 2.0 * f) for f in steps]
                    + [(lat + 1.0 - f, lon) for f in steps])
            pts = [self.geo_to_screen(a, b) for a, b in edge]
            if any(pt is None for pt in pts):
                continue                    # (partly) outside the zoomed range
            poly = QPolygonF(pts)
            box = poly.boundingRect()
            if box.width() > R or box.height() > R:
                continue                    # torn apart near the antipode
            if max(box.width(), box.height()) < 8:
                # too small to see as a shape at this zoom: mark it with a dot instead
                dot = QColor(fill)
                dot.setAlpha(min(255, fill.alpha() + 60))
                p.setPen(QPen(QColor(0, 0, 0, 120), 1))
                p.setBrush(dot)
                r = 4.5 if pen.widthF() > 1 else 3.5
                p.drawEllipse(box.center(), r, r)
                continue
            p.setPen(pen)
            p.setBrush(fill)
            p.drawPolygon(poly)

    def _paint_rings(self, p: QPainter, c: QPointF, R: float):
        if not self.show_rings:
            return
        step = self._ring_step_km()
        unit_km = geo.KM_PER_MILE if self.units == "mi" else 1.0
        px_per_unit = unit_km / geo.EARTH_RADIUS_KM / self._rad_per_px()
        pen = QPen(RING_COLOR, 1, Qt.PenStyle.DashLine)
        p.setBrush(Qt.BrushStyle.NoBrush)
        f = QFont(self.font())
        f.setPointSizeF(max(7.0, f.pointSizeF() * 0.85))
        p.setFont(f)
        d = step
        while d * px_per_unit < R - 4:
            r = d * px_per_unit
            p.setPen(pen)
            p.drawEllipse(c, r, r)
            p.setPen(QColor(255, 255, 255, 150))
            lbl = f"{d:,.0f} {self.units}"
            pt = self._edge_point(135, r)
            p.drawText(QPointF(pt.x() + 3, pt.y() - 3), lbl)
            d += step

    def _paint_azimuth_scale(self, p: QPainter, c: QPointF, R: float):
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(255, 255, 255, 160), 1.5))
        p.drawEllipse(c, R, R)
        fm = QFontMetrics(self.font())
        for deg in range(0, 360, 5):
            inner = R - (10 if deg % 30 == 0 else 6 if deg % 10 == 0 else 3)
            p.setPen(QPen(QColor(255, 255, 255, 200 if deg % 10 == 0 else 110), 1.2))
            p.drawLine(self._edge_point(deg, inner), self._edge_point(deg, R))
            if deg % 30 == 0:
                label = {0: "N", 90: "E", 180: "S", 270: "W"}.get(deg, str(deg))
                pt = self._edge_point(deg, R + 16)
                w = fm.horizontalAdvance(label)
                p.setPen(TEXT_COLOR)
                p.drawText(QPointF(pt.x() - w / 2, pt.y() + fm.ascent() / 2 - 1), label)

    def _paint_rotor(self, p: QPainter, c: QPointF, R: float):
        if self.rotor_az is None:
            return
        color = self.rotor_color()
        end = self._edge_point(self.rotor_az)
        # soft beam wedge, the antenna's beamwidth wide, for orientation at a glance
        half = self.beamwidth / 2.0
        n = max(2, math.ceil(self.beamwidth / 2.0))
        wedge = QPolygonF([c] + [self._edge_point(self.rotor_az - half + i * self.beamwidth / n)
                                 for i in range(n + 1)])
        beam = QColor(color)
        beam.setAlpha(40)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(beam)
        p.drawPolygon(wedge)
        p.setPen(QPen(color, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(c, end)
        # arrow head at the rim
        a = math.radians(self.rotor_az)
        ux, uy = math.sin(a), -math.cos(a)
        tip = end
        base = QPointF(tip.x() - ux * 16, tip.y() - uy * 16)
        left = QPointF(base.x() + uy * 7, base.y() - ux * 7)
        right = QPointF(base.x() - uy * 7, base.y() + ux * 7)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawPolygon(QPolygonF([tip, left, right]))

    def _paint_target(self, p: QPainter, c: QPointF, R: float):
        if self.target_bearing is None:
            return
        if self.short_path is not None:
            brg, place = self.short_path
            end = self.geo_to_screen(*place) if place is not None else None
            p.setPen(QPen(SHORT_PATH_COLOR, 3))
            p.drawLine(c, end if end is not None else self._edge_point(brg))
        pen = QPen(TARGET_COLOR, 2, Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.drawLine(c, self._edge_point(self.target_bearing))
        if self.target is not None:
            pt = self.geo_to_screen(*self.target)
            if pt is not None:
                self.paint_crosshair(p, pt)

    # ------------------------------------------------------------- input
    def mouseDoubleClickEvent(self, e):
        if (e.position() - self._center()).manhattanLength() < 20:
            self.reset_zoom()
