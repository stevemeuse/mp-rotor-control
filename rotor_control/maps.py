"""World map sources.

Every map is first turned into an *equirectangular texture* (a plain
longitude/latitude image, 360 x 180 degrees). The map widget then reprojects
that texture into the azimuthal-equidistant view centred on the station.

Supported map files (put extra ones in ~/.local/share/mp-rotor-control/maps):

* ``*.geojson`` / ``*.json``  - vector polygons (e.g. Natural Earth data).
  Drawn as land fill with outlines.
* ``*.jpg`` / ``*.jpeg`` / ``*.png`` - any equirectangular (plate carrée)
  world image covering -180..180 longitude and 90..-90 latitude, 2:1 aspect.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, QStandardPaths, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QTransform

PACKAGE_MAP_DIR = Path(__file__).resolve().parent.parent / "maps"
VECTOR_EXT = {".geojson", ".json"}
RASTER_EXT = {".jpg", ".jpeg", ".png"}

OCEAN = QColor("#0d2b45")
LAND = QColor("#3c6e47")
BORDER = QColor("#a9d4a0")


def user_map_dir() -> Path:
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
    return Path(base) / "mp-rotor-control" / "maps"


def system_map_dirs() -> list[Path]:
    dirs = [PACKAGE_MAP_DIR, Path("/usr/share/mp-rotor-control/maps"),
            Path("/usr/local/share/mp-rotor-control/maps")]
    legacy = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)) \
        / "rotor-control" / "maps"           # folder used before the rename to MP Rotor Control
    return dirs + [legacy, user_map_dir()]


@dataclass(frozen=True)
class MapFile:
    path: Path

    @property
    def title(self) -> str:
        # "ne_50m_admin_0_countries.geojson" -> nice title via sidecar or name
        meta = self.path.with_suffix(self.path.suffix + ".title")
        if meta.exists():
            return meta.read_text().strip()
        return self.path.stem.replace("_", " ").title()


def discover_maps() -> list[MapFile]:
    seen: dict[str, MapFile] = {}
    for d in system_map_dirs():
        if not d.is_dir():
            continue
        for p in sorted(d.iterdir()):
            if p.suffix.lower() in VECTOR_EXT | RASTER_EXT and p.is_file():
                seen.setdefault(p.name, MapFile(p))
    return sorted(seen.values(), key=lambda m: m.title.lower())


OVERLAY_DIR = PACKAGE_MAP_DIR / "overlays"
LAKE = QColor("#14466e")
STATE = QColor(255, 255, 255, 90)


class MapData:
    """A loaded map: vector paths (in lon/lat coordinates) or an equirectangular image.

    Vector paths are kept in geographic coordinates (x = lon, y = lat) so every
    view can draw them sharply at any scale by supplying its own QTransform.
    """

    def __init__(self, path: Path, polys=None, lines=None, image: QImage | None = None):
        self.path = path
        self.polys: list[QPainterPath] = polys or []
        self.lines: list[QPainterPath] = lines or []
        self.image = image
        self._texture: QImage | None = None

    @property
    def is_raster(self) -> bool:
        return self.image is not None

    def draw(self, p: QPainter, to_device: QTransform, *, lakes: bool = True, states: bool = False,
             line_width: float = 1.0):
        """Paint the map through a lon/lat -> device transform."""
        p.save()
        if self.image is not None:
            w, h = self.image.width(), self.image.height()
            # image pixel (u, v) -> lon/lat -> device
            img_to_geo = QTransform(360.0 / w, 0, 0, -180.0 / h, -180.0, 90.0)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.setTransform(img_to_geo * to_device)
            p.drawImage(0, 0, self.image)
        else:
            p.fillRect(p.window(), OCEAN)
            p.setTransform(to_device)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(LAND)
            for pp in self.polys:
                p.drawPath(pp)
            if lakes:
                p.setBrush(LAKE)
                for pp in overlay("lakes").polys:
                    p.drawPath(pp)
            pen = QPen(BORDER, line_width)
            pen.setCosmetic(True)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            for pp in self.polys + self.lines:
                p.drawPath(pp)
        if states:
            p.setTransform(to_device)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            pen = QPen(STATE, max(0.8, line_width * 0.8))
            pen.setCosmetic(True)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            for pp in overlay("states_provinces").lines:
                p.drawPath(pp)
        p.restore()

    def texture(self, width: int = 4096) -> QImage:
        """Equirectangular ARGB32 world image (used by the great-circle view)."""
        if self._texture is None:
            if self.image is not None:
                self._texture = self.image.convertToFormat(QImage.Format.Format_ARGB32)
            else:
                height = width // 2
                img = QImage(width, height, QImage.Format.Format_ARGB32)
                img.fill(OCEAN)
                p = QPainter(img)
                t = QTransform(width / 360.0, 0, 0, -height / 180.0, width / 2.0, height / 2.0)
                self.draw(p, t, line_width=max(1.0, width / 4096.0))
                p.end()
                self._texture = img
        return self._texture


def load_map(path: str | os.PathLike) -> MapData:
    p = Path(path)
    if p.suffix.lower() in RASTER_EXT:
        img = QImage(str(p))
        if img.isNull():
            raise ValueError(f"Could not read image {p}")
        return MapData(p, image=img.convertToFormat(QImage.Format.Format_ARGB32))
    with open(p, encoding="utf-8") as f:
        data = json.load(f)
    polys, lines = _geojson_paths(data)
    if not polys and not lines:
        raise ValueError(f"No polygons or lines found in {p}")
    return MapData(p, polys, lines)


_overlays: dict[str, MapData] = {}


def overlay(name: str) -> MapData:
    """Bundled overlay layers (lakes, states_provinces); empty if missing."""
    if name not in _overlays:
        try:
            _overlays[name] = load_map(OVERLAY_DIR / f"{name}.geojson")
        except (OSError, ValueError):
            _overlays[name] = MapData(OVERLAY_DIR / f"{name}.geojson")
    return _overlays[name]


def _geojson_paths(data) -> tuple[list[QPainterPath], list[QPainterPath]]:
    def add_line(path: QPainterPath, pts, close: bool):
        if len(pts) < (3 if close else 2):
            return
        path.moveTo(QPointF(pts[0][0], pts[0][1]))
        for lon, lat, *_ in pts[1:]:
            path.lineTo(QPointF(lon, lat))
        if close:
            path.closeSubpath()

    polys: list[QPainterPath] = []
    lines: list[QPainterPath] = []
    for feat in _iter_features(data):
        geom = feat.get("geometry") or {}
        gtype, coords = geom.get("type"), geom.get("coordinates")
        if gtype in ("Polygon", "MultiPolygon"):
            pp = QPainterPath()
            pp.setFillRule(Qt.FillRule.OddEvenFill)
            for poly in ([coords] if gtype == "Polygon" else coords):
                for ring in poly:
                    add_line(pp, ring, True)
            polys.append(pp)
        elif gtype in ("LineString", "MultiLineString"):
            lp = QPainterPath()
            for line in ([coords] if gtype == "LineString" else coords):
                add_line(lp, line, False)
            lines.append(lp)
    return polys, lines


def _iter_features(data):
    t = data.get("type")
    if t == "FeatureCollection":
        yield from data.get("features", [])
    elif t == "Feature":
        yield data
    elif t:
        yield {"geometry": data}


class CountryIndex:
    """Point-in-polygon lookup of country names (for hover / click feedback)."""

    def __init__(self, path: Path | None = None):
        self._items: list[tuple[str, "QRectF", QPainterPath]] = []
        path = path or PACKAGE_MAP_DIR / "countries_simple.geojson"
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        for feat in _iter_features(data):
            name = (feat.get("properties") or {}).get("name") or ""
            geom = feat.get("geometry") or {}
            polys = {"Polygon": [geom.get("coordinates")],
                     "MultiPolygon": geom.get("coordinates")}.get(geom.get("type"))
            if not name or not polys:
                continue
            pp = QPainterPath()
            pp.setFillRule(Qt.FillRule.OddEvenFill)
            for poly in polys:
                for ring in poly:
                    if len(ring) < 3:
                        continue
                    pp.moveTo(QPointF(ring[0][0], ring[0][1]))
                    for lon, lat, *_ in ring[1:]:
                        pp.lineTo(QPointF(lon, lat))
                    pp.closeSubpath()
            self._items.append((name, pp.boundingRect(), pp))

    def lookup(self, lat: float, lon: float) -> str:
        pt = QPointF(lon, lat)
        for name, bbox, pp in self._items:
            if bbox.contains(pt) and pp.contains(pt):
                return name
        return ""
