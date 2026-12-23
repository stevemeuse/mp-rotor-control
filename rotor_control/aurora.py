"""Aurora forecast from NOAA's Space Weather Prediction Center (public domain).

SWPC's OVATION model gives, for every whole degree of latitude and longitude, the
probability (percent) of seeing aurora there about half an hour to an hour ahead:

    https://services.swpc.noaa.gov/json/ovation_aurora_latest.json

    {"Observation Time": "2026-12-11T21:47:00Z", "Forecast Time": "2026-12-11T22:47:00Z",
     "Data Format": "[Longitude, Latitude, Aurora]",
     "coordinates": [[0, -90, 3], [0, -89, 0], ...]}       # lon 0..359, lat -90..90

It is refreshed about every five minutes; we fetch it every ten while the overlay is on.

The planetary Kp index (how disturbed the Earth's magnetic field is, 0 to 9) comes along
with it, from SWPC's running estimate, which has one entry a minute, oldest first:

    https://services.swpc.noaa.gov/json/planetary_k_index_1m.json

    [{"time_tag": "2026-12-23T16:47:00", "kp_index": 3, "estimated_kp": 2.67, "kp": "3M"}, ...]
"""

from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import numpy as np
from PyQt6.QtCore import QObject, QTimer, QUrl, pyqtSignal
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from . import __version__

URL = "https://services.swpc.noaa.gov/json/ovation_aurora_latest.json"
KP_URL = "https://services.swpc.noaa.gov/json/planetary_k_index_1m.json"
REFRESH_MS = 10 * 60 * 1000
KP_REFRESH_MS = 5 * 60 * 1000        # a small file (about 30 kB)
KP_MAX_AGE_S = 60 * 60               # an estimate older than this isn't shown as current
RETRY_MS = 2 * 60 * 1000             # after a failed download
TIMEOUT_MS = 30 * 1000
#: below this probability (percent) nothing is drawn
MIN_PERCENT = 3.0


@dataclass
class AuroraMap:
    grid: np.ndarray            # (181, 360) float32 percent, [lat + 90, lon % 360]
    observed: str               # ISO times as SWPC gives them
    forecast: str
    fetched: float              # time.time() when downloaded

    def forecast_hhmm(self) -> str:
        """"22:47Z" from the forecast time, or "" if it can't be read."""
        t = self.forecast
        return f"{t[11:16]}Z" if len(t) >= 16 and t[13] == ":" else ""


def parse_ovation(data: bytes) -> AuroraMap:
    """Read SWPC's ovation_aurora_latest.json. Raises ValueError if it isn't that."""
    try:
        d = json.loads(data)
        pts = np.asarray(d["coordinates"], dtype=np.float64)
    except (ValueError, KeyError, TypeError) as e:
        raise ValueError(f"not an OVATION aurora file ({e})") from None
    if pts.ndim != 2 or pts.shape[1] != 3 or len(pts) < 1000:
        raise ValueError("not an OVATION aurora file (unexpected coordinates)")
    lon = np.round(pts[:, 0]).astype(int) % 360
    lat = np.round(pts[:, 1]).astype(int)
    ok = (lat >= -90) & (lat <= 90)
    grid = np.zeros((181, 360), dtype=np.float32)
    grid[lat[ok] + 90, lon[ok]] = np.clip(pts[ok, 2], 0.0, 100.0)
    return AuroraMap(grid, str(d.get("Observation Time", "")), str(d.get("Forecast Time", "")), time.time())


@dataclass
class KpIndex:
    value: float                # 0.00 to 9.00, in thirds
    time: datetime              # UTC

    def age_s(self) -> float:
        return (datetime.now(timezone.utc) - self.time).total_seconds()

    def level(self) -> int:
        """The whole Kp it counts as: 2.67 is "3-", so 3, and 4.67 ("5-") is 5, which is
        where NOAA's G1 storm level starts."""
        return math.floor(self.value + 0.5)


def parse_kp(data: bytes) -> KpIndex:
    """The newest estimate in SWPC's planetary_k_index_1m.json. Raises ValueError if there is none."""
    try:
        rows = json.loads(data)
    except ValueError as e:
        raise ValueError(f"not a Kp index file ({e})") from None
    for row in reversed(rows if isinstance(rows, list) else []):
        try:
            value = float(row["estimated_kp"])
            when = datetime.strptime(row["time_tag"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
        except (KeyError, TypeError, ValueError):
            continue                          # a minute without an estimate
        if 0.0 <= value <= 9.0:
            return KpIndex(value, when)
    raise ValueError("not a Kp index file (no estimates in it)")


def sample(m: AuroraMap, lat, lon):
    """Aurora probability (percent) at lat/lon -- floats or numpy arrays -- interpolated
    between the whole-degree grid points."""
    lat = np.clip(np.asarray(lat, dtype=np.float64) + 90.0, 0.0, 180.0)
    lon = np.mod(np.asarray(lon, dtype=np.float64), 360.0)
    y0 = np.minimum(np.floor(lat).astype(int), 179)
    x0 = np.floor(lon).astype(int) % 360
    x1 = (x0 + 1) % 360
    fy, fx = lat - y0, lon - np.floor(lon)
    g = m.grid
    top = g[y0, x0] * (1 - fx) + g[y0, x1] * fx
    bot = g[y0 + 1, x0] * (1 - fx) + g[y0 + 1, x1] * fx
    return top * (1 - fy) + bot * fy


def colours(percent) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Premultiplied (a, r, g, b) uint32 arrays for aurora probabilities: faint green at
    a few percent, through yellow, to red at 90% and over."""
    p = np.asarray(percent, dtype=np.float32)
    t = np.clip((p - MIN_PERCENT) / (90.0 - MIN_PERCENT), 0.0, 1.0)
    lo = t < 0.5
    u = np.where(lo, t * 2.0, (t - 0.5) * 2.0)
    #            green (40, 220, 110) -> yellow (255, 225, 40) -> red (255, 50, 50)
    r = np.where(lo, 40 + u * 215, 255.0)
    g = np.where(lo, 220 + u * 5, 225 - u * 175)
    b = np.where(lo, 110 - u * 70, 40 + u * 10)
    # fade in from nothing at MIN_PERCENT, so the edges of the oval are soft, not blocky
    a = np.clip((p - MIN_PERCENT) / 30.0, 0.0, 1.0) ** 0.8 * 185.0
    a = a.astype(np.uint32)
    return (a, *(np.asarray(c, dtype=np.float32).astype(np.uint32) * a // 255 for c in (r, g, b)))


class _Feed(QObject):
    """Downloads one SWPC file now and every `refresh_ms` while started."""

    updated = pyqtSignal(object)      # what parse() returns
    failed = pyqtSignal(str)
    url = ""
    refresh_ms = REFRESH_MS

    @staticmethod
    def parse(data: bytes):
        raise NotImplementedError

    def __init__(self, parent=None):
        super().__init__(parent)
        self._net = QNetworkAccessManager(self)
        self._timer = QTimer(self, singleShot=True, timeout=self.fetch)
        self._reply: QNetworkReply | None = None
        self.latest = None                    # the last good parse() result
        self.error = ""

    @property
    def running(self) -> bool:
        return self._timer.isActive() or self._reply is not None

    @property
    def downloading(self) -> bool:
        return self._reply is not None

    def start(self):
        if not self.running:
            self.fetch()

    def stop(self):
        self._timer.stop()
        if self._reply is not None:
            reply, self._reply = self._reply, None
            reply.abort()
            reply.deleteLater()

    def fetch(self):
        if self._reply is not None:
            return
        req = QNetworkRequest(QUrl(self.url))
        req.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, f"MP-Rotor-Control/{__version__}")
        req.setTransferTimeout(TIMEOUT_MS)
        self._reply = self._net.get(req)
        self._reply.finished.connect(self._done)

    def _done(self):
        reply, self._reply = self._reply, None
        if reply is None:                     # stopped while downloading
            return
        try:
            if reply.error() != QNetworkReply.NetworkError.NoError:
                raise ValueError(reply.errorString())
            m = self.parse(bytes(reply.readAll()))
        except ValueError as e:
            self.error = str(e)
            self._timer.start(RETRY_MS)
            self.failed.emit(self.error)
            return
        finally:
            reply.deleteLater()
        self.latest, self.error = m, ""
        self._timer.start(self.refresh_ms)
        self.updated.emit(m)


class AuroraFeed(_Feed):
    """The OVATION forecast: `latest` is an AuroraMap."""

    url = URL
    parse = staticmethod(parse_ovation)


class KpFeed(_Feed):
    """The estimated planetary Kp: `latest` is a KpIndex."""

    url = KP_URL
    refresh_ms = KP_REFRESH_MS
    parse = staticmethod(parse_kp)


def percent_at(m: AuroraMap | None, lat: float, lon: float) -> float:
    if m is None or math.isnan(lat):
        return 0.0
    return float(sample(m, lat, lon))
