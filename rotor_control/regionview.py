"""Regional map (North America, Western Europe, Asia / Pacific, ...) with a Maidenhead grid.

Projection: equidistant cylindrical with the region's mid-latitude as the
standard parallel (x = lon * cos(lat_ref), y = lat). Maidenhead fields,
squares and subsquares are lon/lat rectangles, so they stay rectangles here,
which makes the grid easy to read. The rotor heading and the target are drawn
as true great-circle paths from the station.
"""

from __future__ import annotations

import math

import numpy as np

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import (QColor, QFont, QFontMetrics, QImage, QPainter, QPen, QPixmap, QPolygonF,
                         QTransform)

from . import geo
from .basemap import SHORT_PATH_COLOR, STATION_COLOR, TARGET_COLOR, BaseMapView
from .style import BG_COLOR
from .maps import OCEAN
from .regions import Region

FIELD_LINE = QColor(255, 214, 102, 210)
SQUARE_LINE = QColor(255, 255, 255, 80)
SUBSQ_LINE = QColor(255, 255, 255, 40)
LABEL = QColor(255, 255, 255, 215)
WATERMARK = QColor(255, 214, 102, 75)
OWN_SQUARE = QColor(230, 57, 70, 55)

BEAM_STEP = 2                     # the beam's shading is worked out every this many pixels
MAX_PX_PER_DEG = 2400.0          # about 45 m per pixel at most
FIELD_W, FIELD_H = 20.0, 10.0
SQ_W, SQ_H = 2.0, 1.0
SUB_W, SUB_H = 5.0 / 60.0, 2.5 / 60.0


class RegionView(BaseMapView):
    def __init__(self, region: Region, parent=None):
        super().__init__(parent)
        self.region = region
        self.title = region.title
        self.kx = math.cos(math.radians(region.center[0]))
        self.clat, self.clon = region.center
        self.ppd = 10.0                   # pixels per degree of latitude
        self._fitted = True
        self.show_grid = True
        self.show_states = True

        self._base: QPixmap | None = None
        self._base_key = None
        self._base_transform: QTransform | None = None
        self._rerender = QTimer(self, singleShot=True, interval=60, timeout=self._render_base)
        self._beam_key = None                   # what the cached beam image was drawn for
        self._beam_img: QImage | None = None
        self._shift = 0.0                       # longitude offset of the copy being painted

    # ------------------------------------------------------------ options
    def set_show_grid(self, on: bool):
        self.show_grid = on
        self.update()

    def set_show_states(self, on: bool):
        self.show_states = on
        self._invalidate()

    def map_changed(self):
        self._invalidate()

    # -------------------------------------------------------- projection
    # The map wraps east-west: the world is drawn once per copy that is on screen, side by
    # side. While a copy is painted, self._shift is its offset in degrees of longitude, and
    # to_screen(), transform() and _visible() all work in that copy. clon is never wrapped
    # back into -180..180 (that would move the cached base map), so it can run on forever.

    def transform(self) -> QTransform:
        """lon/lat -> widget pixels (for the copy being painted)."""
        sx = self.ppd * self.kx
        return QTransform(sx, 0, 0, -self.ppd,
                          self.width() / 2.0 - (self.clon - self._shift) * sx,
                          self.height() / 2.0 + self.clat * self.ppd)

    def to_screen(self, lat: float, lon: float) -> QPointF:
        return QPointF(self.width() / 2.0 + (lon + self._shift - self.clon) * self.ppd * self.kx,
                       self.height() / 2.0 - (lat - self.clat) * self.ppd)

    def _unwrapped_latlon(self, pos: QPointF) -> tuple[float, float]:
        """(lat, lon) under a widget point, lon not wrapped (it continues past ±180)."""
        return (self.clat - (pos.y() - self.height() / 2.0) / self.ppd,
                self.clon + (pos.x() - self.width() / 2.0) / (self.ppd * self.kx))

    def screen_to_latlon(self, pos: QPointF):
        lat, lon = self._unwrapped_latlon(pos)
        if not -90.0 <= lat <= 90.0:
            return None
        return lat, (lon + 180.0) % 360.0 - 180.0

    def screen_grid_latlon(self, px, py):
        lon = self.clon + (px - self.width() / 2.0) / (self.ppd * self.kx)
        lat = self.clat - (py - self.height() / 2.0) / self.ppd
        return lat, (lon + 180.0) % 360.0 - 180.0, (lat >= -90.0) & (lat <= 90.0)

    def _copies(self) -> list[float]:
        """Longitude offsets of the copies of the world that are (partly) on screen."""
        w2 = self.width() / 2.0 / (self.ppd * self.kx)
        k0 = math.ceil((self.clon - w2 - 180.0) / 360.0)
        k1 = math.floor((self.clon + w2 + 180.0) / 360.0)
        return [360.0 * k for k in range(k0, k1 + 1)]

    def project(self, lat: float, lon: float) -> QPointF | None:
        pt = self.to_screen(lat, lon)
        return pt if self.rect().adjusted(-12, -12, 12, 12).contains(pt.toPoint()) else None

    def projection_key(self):
        return self.clat, self.clon, self.ppd

    def project_line_point(self, lat: float, lon: float) -> QPointF | None:
        return self.to_screen(lat, lon)          # the painter clips to the widget

    def _visible(self):
        """(lon_min, lon_max, lat_min, lat_max) of the widget within the copy being painted,
        clamped to the globe."""
        w2 = self.width() / 2.0 / (self.ppd * self.kx)
        h2 = self.height() / 2.0 / self.ppd
        c = self.clon - self._shift
        return (max(-180.0, c - w2), min(180.0, c + w2),
                max(-90.0, self.clat - h2), min(90.0, self.clat + h2))

    # ------------------------------------------------------ zoom and pan
    def fit(self):
        r = self.region
        margin = 0.97
        self.ppd = margin * min(self.width() / ((r.lon_max - r.lon_min) * self.kx),
                                self.height() / (r.lat_max - r.lat_min))
        self.clat, self.clon = r.center
        self._fitted = True
        self._invalidate()

    def reset_zoom(self):
        self.fit()

    def view_state(self) -> dict:
        if self._fitted:
            return {"fitted": True}
        return {"fitted": False, "ppd": self.ppd, "clat": self.clat, "clon": self.clon}

    def restore_view_state(self, d: dict):
        try:
            if d.get("fitted", True):
                return
            ppd, clat, clon = float(d["ppd"]), float(d["clat"]), float(d["clon"])
        except (AttributeError, KeyError, TypeError, ValueError):
            return
        self.ppd = min(MAX_PX_PER_DEG, max(0.5, ppd))
        self.clat, self.clon = clat, (clon + 180.0) % 360.0 - 180.0
        self._clamp_center()
        self._fitted = False
        self._invalidate()

    def is_zoomed(self) -> bool:
        return not self._fitted

    def reset_hint(self) -> str:
        return "Drag to pan, wheel to zoom — press Home to show the whole region"

    def _fit_ppd(self) -> float:
        r = self.region
        return min(self.width() / ((r.lon_max - r.lon_min) * self.kx),
                   self.height() / (r.lat_max - r.lat_min))

    def zoom_limits(self) -> tuple[bool, bool]:
        return self.ppd < MAX_PX_PER_DEG * 0.9999, self.ppd > self._fit_ppd() * 0.5001

    def zoom(self, factor: float, anchor: QPointF | None = None):
        anchor = anchor or QPointF(self.width() / 2.0, self.height() / 2.0)
        before = self._unwrapped_latlon(anchor)
        new_ppd = min(MAX_PX_PER_DEG, max(self._fit_ppd() * 0.5, self.ppd / factor))
        if abs(new_ppd - self.ppd) < 1e-9:
            return
        self.ppd = new_ppd
        # keep the point under the cursor fixed
        self.clon = before[1] - (anchor.x() - self.width() / 2.0) / (self.ppd * self.kx)
        self.clat = before[0] + (anchor.y() - self.height() / 2.0) / self.ppd
        self._clamp_center()
        self._fitted = False
        self._invalidate()

    def can_drag(self) -> bool:
        return True

    def drag_by(self, dx: float, dy: float):
        self.clon -= dx / (self.ppd * self.kx)
        self.clat += dy / self.ppd
        self._clamp_center()
        self._fitted = False
        self._invalidate()

    def _clamp_center(self):
        # east-west is unlimited (the map wraps); north-south stops near the poles
        self.clat = min(85.0, max(-85.0, self.clat))

    def resizeEvent(self, e):
        if self._fitted:
            self.fit()
        else:
            self._invalidate()
        super().resizeEvent(e)

    def showEvent(self, e):
        if self._fitted:
            self.fit()
        self._render_base()
        super().showEvent(e)

    # ------------------------------------------------------- base layer
    def _invalidate(self):
        self._rerender.start()
        self.update()

    def _render_base(self):
        if self.map_data is None or self.width() < 2:
            return
        key = (self.width(), self.height(), self.clat, self.clon, self.ppd, id(self.map_data),
               self.show_states, self.devicePixelRatioF())
        if key == self._base_key:
            return
        dpr = self.devicePixelRatioF()
        pm = QPixmap(int(self.width() * dpr), int(self.height() * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(BG_COLOR)
        p = QPainter(pm)
        for self._shift in self._copies():
            t = self.transform()
            # ocean only where the globe is (beyond the poles stays background)
            globe = t.mapRect(QRectF(-180.0, -90.0, 360.0, 180.0))
            p.setClipRect(globe)
            p.fillRect(globe, OCEAN)
            self.map_data.draw(p, t, lakes=True, states=self.show_states,
                               line_width=1.0 if self.ppd < 40 else 1.4)
        self._shift = 0.0
        p.end()
        self._base, self._base_key, self._base_transform = pm, key, self.transform()
        self.update()

    # ----------------------------------------------------------- painting
    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), BG_COLOR)
        if self._base is not None:
            t = self.transform()
            if self._base_transform != t:
                # stale while panning / zooming: show it moved/scaled until the re-render lands
                inv, ok = self._base_transform.inverted()
                if ok:
                    p.setTransform(inv * t)
                    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                self._rerender.start()
            p.drawPixmap(0, 0, self._base)
            p.resetTransform()
        elif self.map_data is not None:
            self._rerender.start()

        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.paint_night(p)                  # per pixel, so it wraps by itself: once
        self.paint_overlays(p)               # likewise (tropo, aurora)
        for self._shift in self._copies():  # everything else once per copy of the world
            self.paint_sky(p)
            if self.has_location:
                self._paint_own_square(p)
            self._paint_heard(p)
            if self.show_grid:
                self._paint_grid(p)
            if self.has_location:
                pen = self.moon_pen()
                if pen is not None:         # the moon's azimuth, as a great circle
                    p.setPen(pen)
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    for poly in self._gc_polylines(self.moon.az, geo.HALF_CIRCUMFERENCE_KM):
                        p.drawPolyline(poly)
                self._paint_target(p)
        self._shift = 0.0
        if self.has_location:
            self._paint_beam(p)              # per pixel, so it wraps by itself: once
            for self._shift in self._copies():
                self._paint_rotor(p)
                st = self.to_screen(self.lat0, self.lon0)
                if self.rect().contains(st.toPoint()):
                    self.paint_station(p, st)
            self._shift = 0.0
        if not self.has_location:
            self.paint_no_location(p)
            p.end()
            return
        self.paint_hud(p, self.title)
        p.end()

    # ------------------------------------------------------- Maidenhead
    def _paint_own_square(self, p: QPainter):
        g = geo.latlon_to_grid(self.lat0, self.lon0, 6)
        lon0 = (ord(g[0]) - 65) * FIELD_W - 180 + int(g[2]) * SQ_W
        lat0 = (ord(g[1]) - 65) * FIELD_H - 90 + int(g[3]) * SQ_H
        rect = QRectF(self.to_screen(lat0 + SQ_H, lon0), self.to_screen(lat0, lon0 + SQ_W))
        p.fillRect(rect, OWN_SQUARE)
        sub_px = SUB_W * self.ppd * self.kx
        if sub_px >= 10:
            slon = lon0 + (ord(g[4]) - 97) * SUB_W
            slat = lat0 + (ord(g[5]) - 97) * SUB_H
            p.setPen(QPen(STATION_COLOR, 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(self.to_screen(slat + SUB_H, slon), self.to_screen(slat, slon + SUB_W)))

    def _paint_heard(self, p: QPainter):
        lon_a, lon_b, lat_a, lat_b = self._visible()
        # the square being transmitted to goes last, on top
        for _sq, lon, lat, fill, pen in [*self.heard_squares(), *self.tx_squares()]:
            if lon + SQ_W < lon_a or lon > lon_b or lat + SQ_H < lat_a or lat > lat_b:
                continue
            rect = QRectF(self.to_screen(lat + SQ_H, lon), self.to_screen(lat, lon + SQ_W))
            p.fillRect(rect, fill)
            inset = pen.widthF() / 2
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(rect.adjusted(inset, inset, -inset, -inset))

    def _paint_grid(self, p: QPainter):
        lon_a, lon_b, lat_a, lat_b = self._visible()
        if lon_b <= lon_a or lat_b <= lat_a:
            return
        sx = self.ppd * self.kx
        sq_px, sub_px, field_px = SQ_W * sx, SUB_W * sx, FIELD_W * sx

        def lines(step_w, step_h, color, width):
            pen = QPen(color, width)
            p.setPen(pen)
            top, bottom = self.to_screen(lat_b, 0).y(), self.to_screen(lat_a, 0).y()
            left, right = self.to_screen(0, lon_a).x(), self.to_screen(0, lon_b).x()
            k0 = math.ceil((lon_a + 180.0) / step_w - 1e-9)
            k1 = math.floor((lon_b + 180.0) / step_w + 1e-9)
            for k in range(k0, k1 + 1):
                x = self.to_screen(0, -180.0 + k * step_w).x()
                p.drawLine(QPointF(x, top), QPointF(x, bottom))
            k0 = math.ceil((lat_a + 90.0) / step_h - 1e-9)
            k1 = math.floor((lat_b + 90.0) / step_h + 1e-9)
            for k in range(k0, k1 + 1):
                y = self.to_screen(-90.0 + k * step_h, 0).y()
                p.drawLine(QPointF(left, y), QPointF(right, y))

        if sub_px >= 10:
            lines(SUB_W, SUB_H, SUBSQ_LINE, 1)
        if sq_px >= 6:
            lines(SQ_W, SQ_H, SQUARE_LINE, 1)
        lines(FIELD_W, FIELD_H, FIELD_LINE, 1.6)

        # Labels: the finest readable level gets corner labels; its parent a watermark.
        if sub_px >= 26:
            self._watermarks(p, SQ_W, SQ_H, 4)
            self._corner_labels(p, SUB_W, SUB_H, 6, short=True)
        elif sq_px >= 30:
            self._watermarks(p, FIELD_W, FIELD_H, 2)
            self._corner_labels(p, SQ_W, SQ_H, 4, short=sq_px < 48)
        elif field_px >= 30:
            self._watermarks(p, FIELD_W, FIELD_H, 2, strong=True)

    def _cells(self, w: float, h: float):
        """Yield (lon_sw, lat_sw) of every visible grid cell of size w x h."""
        lon_a, lon_b, lat_a, lat_b = self._visible()
        i0, i1 = math.floor((lon_a + 180.0) / w + 1e-9), math.ceil((lon_b + 180.0) / w - 1e-9)
        j0, j1 = math.floor((lat_a + 90.0) / h + 1e-9), math.ceil((lat_b + 90.0) / h - 1e-9)
        for i in range(max(0, i0), min(int(round(360 / w)), i1)):
            for j in range(max(0, j0), min(int(round(180 / h)), j1)):
                yield -180.0 + i * w, -90.0 + j * h

    def _corner_labels(self, p: QPainter, w: float, h: float, length: int, short: bool):
        cell_h = h * self.ppd
        f = QFont(self.font())
        f.setPixelSize(int(max(9, min(15, cell_h * 0.24))))
        f.setBold(length == 2)
        p.setFont(f)
        fm = QFontMetrics(f)
        for lon, lat in self._cells(w, h):
            grid = geo.latlon_to_grid(lat + h / 2, lon + w / 2, max(4, length))[:length]
            text = grid[length - 2:] if short else grid
            pt = self.to_screen(lat + h, lon)
            tx, ty = pt.x() + 3, pt.y() + 2 + fm.ascent()
            tw = fm.horizontalAdvance(text)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 90))
            p.drawRoundedRect(QRectF(tx - 2, pt.y() + 2, tw + 4, fm.height()), 2, 2)
            p.setPen(LABEL)
            p.drawText(QPointF(tx, ty), text)

    def _watermarks(self, p: QPainter, w: float, h: float, length: int, strong: bool = False):
        cell_w, cell_h = w * self.ppd * self.kx, h * self.ppd
        f = QFont(self.font())
        f.setBold(True)
        f.setPixelSize(int(max(12, min(160, cell_h * 0.32, cell_w * 0.22))))
        p.setFont(f)
        p.setPen(QColor(255, 214, 102, 170) if strong else WATERMARK)
        for lon, lat in self._cells(w, h):
            text = geo.latlon_to_grid(lat + h / 2, lon + w / 2, max(4, length))[:length]
            r = QRectF(self.to_screen(lat + h, lon), self.to_screen(lat, lon + w))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)

    # ----------------------------------------------------- great circles
    def _gc_polylines(self, bearing: float, max_km: float) -> list[QPolygonF]:
        step = max(5.0, min(60.0, 4.0 / self.ppd * 111.0))   # ~4 px between samples
        pts = geo.great_circle_points(self.lat0, self.lon0, bearing, max_km, step)
        out, cur, prev_lon = [], QPolygonF(), None
        for lat, lon in pts:
            if prev_lon is not None and abs(lon - prev_lon) > 180.0:   # crossed the date line
                if cur.size() > 1:
                    out.append(cur)
                cur = QPolygonF()
            cur.append(self.to_screen(lat, lon))
            prev_lon = lon
        if cur.size() > 1:
            out.append(cur)
        return out

    def _paint_beam(self, p: QPainter):
        """The beam: every pixel whose bearing from the station is within half the beamwidth
        of the rotor heading, shaded. Worked out per pixel (like the night shading), so it
        is exact at any zoom, over the poles and across the 180° meridian."""
        if self.rotor_az is None:
            return
        color = self.rotor_color()
        key = (self.rotor_az, self.beamwidth, self.lat0, self.lon0, self.width(), self.height(),
               self.projection_key(), color.rgba())
        if key != self._beam_key:
            self._beam_img = self._render_beam(color)
            self._beam_key = key
        if self._beam_img is not None:
            st = BEAM_STEP
            p.save()
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawImage(QRectF(-st / 2, -st / 2, self._beam_img.width() * st, self._beam_img.height() * st),
                        self._beam_img)
            p.restore()

    def _render_beam(self, color: QColor) -> QImage | None:
        st = BEAM_STEP
        nx, ny = self.width() // st + 2, self.height() // st + 2
        if nx < 2 or ny < 2:
            return None
        px, py = np.meshgrid(np.arange(nx, dtype=np.float32) * st, np.arange(ny, dtype=np.float32) * st)
        lat, lon, valid = self.screen_grid_latlon(px, py)
        brg = geo.bearing_grid(self.lat0, self.lon0, lat, lon)
        inside = valid & (np.abs((brg - self.rotor_az + 180.0) % 360.0 - 180.0) <= self.beamwidth / 2.0)
        a = np.where(inside, np.uint32(40), np.uint32(0))
        # premultiplied
        r, g, b = (np.uint32(c) * a // 255 for c in (color.red(), color.green(), color.blue()))
        argb = np.ascontiguousarray((a << 24) | (r << 16) | (g << 8) | b)
        return QImage(argb.tobytes(), nx, ny, nx * 4, QImage.Format.Format_ARGB32_Premultiplied).copy()

    def _paint_rotor(self, p: QPainter):
        if self.rotor_az is None:
            return
        color = self.rotor_color()
        # the beam's edges: faint great circles either side (the fill is _paint_beam's)
        edge = QColor(color)
        edge.setAlpha(110)
        p.setPen(QPen(edge, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        for side in (-0.5, 0.5):
            for poly in self._gc_polylines(self.rotor_az + side * self.beamwidth, geo.HALF_CIRCUMFERENCE_KM):
                p.drawPolyline(poly)
        halo = QColor(0, 0, 0, 110)
        lines = self._gc_polylines(self.rotor_az, geo.HALF_CIRCUMFERENCE_KM)
        for pen in (QPen(halo, 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap),
                    QPen(color, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)):
            p.setPen(pen)
            for poly in lines:
                p.drawPolyline(poly)
        # direction chevrons every ~1000 km so the beam direction is obvious
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        for d in range(500, int(geo.HALF_CIRCUMFERENCE_KM), 1000):
            a = geo.destination(self.lat0, self.lon0, self.rotor_az, d / geo.EARTH_RADIUS_KM)
            b = geo.destination(self.lat0, self.lon0, self.rotor_az, (d + 20) / geo.EARTH_RADIUS_KM)
            pa, pb = self.to_screen(*a), self.to_screen(*b)
            if not self.rect().contains(pa.toPoint()) or abs(a[1] - b[1]) > 180:
                continue
            dx, dy = pb.x() - pa.x(), pb.y() - pa.y()
            n = math.hypot(dx, dy) or 1.0
            ux, uy = dx / n, dy / n
            tip = QPointF(pa.x() + ux * 9, pa.y() + uy * 9)
            base = QPointF(pa.x() - ux * 5, pa.y() - uy * 5)
            p.drawPolygon(QPolygonF([tip, QPointF(base.x() + uy * 6, base.y() - ux * 6),
                                     QPointF(base.x() - uy * 6, base.y() + ux * 6)]))

    def _paint_target(self, p: QPainter):
        if self.target_bearing is None:
            return
        if self.short_path is not None:
            brg, place = self.short_path
            sp_dist = (geo.bearing_distance(self.lat0, self.lon0, *place)[1] if place is not None
                       else geo.HALF_CIRCUMFERENCE_KM)
            p.setPen(QPen(SHORT_PATH_COLOR, 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            for poly in self._gc_polylines(brg, sp_dist):
                p.drawPolyline(poly)
        if self.target is not None:
            _, dist = geo.bearing_distance(self.lat0, self.lon0, *self.target)
        else:
            dist = geo.HALF_CIRCUMFERENCE_KM
        p.setPen(QPen(TARGET_COLOR, 2, Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        for poly in self._gc_polylines(self.target_bearing, dist):
            p.drawPolyline(poly)
        if self.target is not None:
            self.paint_crosshair(p, self.to_screen(*self.target))
