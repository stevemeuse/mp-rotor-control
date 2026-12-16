"""Tropospheric propagation (tropo) forecast, worked out from NOAA's GFS weather model.

VHF/UHF signals bend back towards the ground when the air's radio refractivity N falls
quickly with height -- typically warm, dry air sitting on cool, moist air. Normally N
falls about 40 units per kilometre. A steeper fall bends signals further:

    -79 N/km or steeper    super-refraction: enhanced range ("a lift")
    -157 N/km or steeper   ducting: signals follow the Earth's curve, often for 1000 km+

From GFS temperature, humidity and height at 2 m and on the pressure levels from
1000 to 700 hPa (the lowest ~3 km), we take the steepest fall in N between neighbouring
levels above the ground at each grid point. NOMADS lets us download just those fields:

    https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p50.pl?dir=/gfs.YYYYMMDD/HH/atmos
        &file=gfs.tHHz.pgrb2full.0p50.fFFF&var_TMP=on&var_RH=on&...

about 8 MB for the whole world at half a degree. GFS runs every six hours and each run
forecasts in three-hour steps, so we show the step nearest the present time.

The model's levels are a few hundred metres apart, so thin ducts (in particular the
shallow "evaporation ducts" over the sea) are smoothed away or missed: this shows where
conditions favour tropo, not a guarantee of a path.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import numpy as np
from PyQt6.QtCore import QObject, QThread, QTimer, QUrl, pyqtSignal
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from . import __version__, grib

BASE = "https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p50.pl"
LEVELS_HPA = (1000, 975, 950, 925, 900, 850, 800, 750, 700)
CHECK_MS = 30 * 60 * 1000            # how often to see whether a newer step is due
RETRY_MS = 10 * 60 * 1000            # after a failed download
TIMEOUT_MS = 90 * 1000
PUBLISH_DELAY_H = 3.5                # a GFS run's first steps appear on NOMADS about this long after
MAX_LAYER_BASE_M = 3000.0            # look at layers starting below this height above ground
#: pressure levels closer to the ground than this are skipped: over high ground a level a few
#: metres up gives a layer so thin its gradient is mostly noise (speckle over the map)
MIN_LEVEL_M = 100.0

NORMAL = -40.0                       # N/km, the standard atmosphere
ENHANCED = -79.0                     # N/km: super-refraction from here down
DUCTING = -157.0                     # N/km: trapping (dM/dh < 0)
#: the shading starts a little short of ENHANCED and is solid by DEEP
SHADE_FROM = -70.0
DEEP = -400.0

# GRIB2 parameter keys (discipline, category, number)
TMP, RH, HGT, PRES = (0, 0, 0), (0, 1, 1), (0, 3, 5), (0, 3, 0)


@dataclass
class TropoMap:
    grid: np.ndarray            # (nlat, nlon) float32: steepest dN/dh, N/km; rows north to south
    lat0: float                 # latitude of grid[0]
    lon0: float                 # longitude of grid[:, 0], 0..360
    dlat: float
    dlon: float
    run: datetime               # GFS run (UTC)
    valid: datetime             # time the forecast is for (UTC)
    fetched: float

    def valid_hhmm(self) -> str:
        return self.valid.strftime("%H:%MZ")

    def run_text(self) -> str:
        return f"{self.run:%Y-%m-%d %H}Z run +{int((self.valid - self.run).total_seconds() // 3600)} h"


# ----------------------------------------------------------------- physics
def saturation_hpa(t_k):
    """Saturation vapour pressure over water (Buck 1996), hPa."""
    t = np.asarray(t_k, dtype=np.float64) - 273.15
    return 6.1121 * np.exp((18.678 - t / 234.5) * (t / (257.14 + t)))


def refractivity(p_hpa, t_k, rh_pct):
    """Radio refractivity N (ITU-R P.453): 77.6/T * (P + 4810 e / T)."""
    t = np.asarray(t_k, dtype=np.float64)
    e = np.clip(np.asarray(rh_pct, dtype=np.float64), 0.0, 100.0) / 100.0 * saturation_hpa(t)
    return 77.6 / t * (np.asarray(p_hpa, dtype=np.float64) + 4810.0 * e / t)


def steepest_gradient(fields: list[grib.Field]) -> tuple[np.ndarray, grib.Field]:
    """Steepest fall of N with height (N/km, most negative) over the lowest few km at
    each grid point, from GFS fields read from a NOMADS download. Also returns one field,
    for its grid and times."""
    by = {f.key: f for f in fields}

    def get(param, surface, level):
        f = by.get((*param, surface, float(level)))
        if f is None:
            raise grib.GribError(f"the GFS download has no {param} at level {surface}/{level}")
        return f

    ground_z = get(HGT, 1, 0).values.astype(np.float64)
    # bottom level: 2 m above ground
    heights = [np.full_like(ground_z, 2.0)]
    ns = [refractivity(get(PRES, 1, 0).values / 100.0, get(TMP, 103, 2).values, get(RH, 103, 2).values)]
    for hpa in LEVELS_HPA:                     # upwards
        z = get(HGT, 100, hpa * 100).values - ground_z
        heights.append(z)
        ns.append(refractivity(float(hpa), get(TMP, 100, hpa * 100).values, get(RH, 100, hpa * 100).values))
    h = np.stack(heights)                       # (levels, nlat, nlon) metres above ground
    n = np.stack(ns)
    above = h > MIN_LEVEL_M                     # GFS extrapolates levels that are underground
    above[0] = True

    steepest = np.full(ground_z.shape, NORMAL)
    # each layer runs from a level to the next one above the ground over it; the 2 m level
    # pairs with the lowest pressure level that's above ground
    lower_h, lower_n = h[0], n[0]
    for k in range(1, len(h)):
        ok = above[k] & (lower_h < MAX_LAYER_BASE_M)
        with np.errstate(invalid="ignore", divide="ignore"):
            g = (n[k] - lower_n) / ((h[k] - lower_h) / 1000.0)
        steepest = np.where(ok & (g < steepest), g, steepest)
        lower_h = np.where(above[k], h[k], lower_h)
        lower_n = np.where(above[k], n[k], lower_n)
    return steepest.astype(np.float32), get(HGT, 1, 0)


def parse_gfs(data: bytes) -> TropoMap:
    """A TropoMap from a NOMADS GFS download. Raises ValueError if it isn't one."""
    if data[:4] != b"GRIB":
        raise ValueError("NOAA sent something other than GFS data" +
                         (" (the forecast isn't published yet)" if b"not yet available" in data else ""))
    try:
        grid, f = steepest_gradient(grib.read(data))
    except grib.GribError as e:
        raise ValueError(str(e)) from None
    y, mo, d, hh, mi = f.ref_time
    run = datetime(y, mo, d, hh, mi, tzinfo=timezone.utc)
    return TropoMap(grid, f.lat0, f.lon0, f.dlat, f.dlon, run, run + timedelta(hours=f.forecast_hours),
                    time.time())


# ------------------------------------------------------------ which file
def latest_run(now: datetime, back: int = 0) -> datetime:
    """The GFS run that should be on NOMADS by `now`; `back` steps to earlier runs."""
    t = now - timedelta(hours=PUBLISH_DELAY_H)
    run = t.replace(hour=t.hour // 6 * 6, minute=0, second=0, microsecond=0)
    return run - timedelta(hours=6 * back)


def forecast_step(run: datetime, now: datetime) -> int:
    """The forecast hour (a multiple of 3) of `run` nearest to `now`."""
    hours = (now - run).total_seconds() / 3600.0
    return max(0, int(math.floor(hours / 3.0 + 0.5)) * 3)


def url(run: datetime, step: int) -> str:
    hh = f"{run.hour:02d}"
    q = [f"dir=%2Fgfs.{run:%Y%m%d}%2F{hh}%2Fatmos", f"file=gfs.t{hh}z.pgrb2full.0p50.f{step:03d}",
         "var_TMP=on", "var_RH=on", "var_HGT=on", "var_PRES=on",
         "lev_surface=on", "lev_2_m_above_ground=on"]
    q += [f"lev_{hpa}_mb=on" for hpa in LEVELS_HPA]
    return BASE + "?" + "&".join(q)


# ------------------------------------------------------------ sampling
def sample(m: TropoMap, lat, lon):
    """Steepest dN/dh (N/km) at lat/lon -- floats or numpy arrays -- interpolated."""
    g = m.grid
    nlat, nlon = g.shape
    y = np.clip((m.lat0 - np.asarray(lat, dtype=np.float64)) / m.dlat, 0.0, nlat - 1.0)
    x = np.mod(np.asarray(lon, dtype=np.float64) - m.lon0, 360.0) / m.dlon
    y0 = np.minimum(np.floor(y).astype(int), nlat - 2)
    if nlon * m.dlon >= 359.999:               # the whole world: wrap round
        x0 = np.floor(x).astype(int) % nlon
        x1 = (x0 + 1) % nlon
    else:                                      # part of it (tests): hold the edge values
        x = np.clip(x, 0.0, nlon - 1.0)
        x0 = np.minimum(np.floor(x).astype(int), nlon - 2)
        x1 = x0 + 1
    fy, fx = y - y0, x - np.floor(x)
    top = g[y0, x0] * (1 - fx) + g[y0, x1] * fx
    bot = g[y0 + 1, x0] * (1 - fx) + g[y0 + 1, x1] * fx
    return top * (1 - fy) + bot * fy


def colours(gradient) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Premultiplied (a, r, g, b) uint32 arrays: nothing for a normal atmosphere, fading in
    as soft yellow for super-refraction, orange at the ducting threshold, to magenta for
    very strong ducting."""
    gr = np.asarray(gradient, dtype=np.float32)
    # 0 at ENHANCED, 1 at DUCTING, 2 at DEEP
    t = np.where(gr > DUCTING, (ENHANCED - gr) / (ENHANCED - DUCTING),
                 1.0 + (DUCTING - gr) / (DUCTING - DEEP))
    t = np.clip(t, 0.0, 2.0)
    lo = t < 1.0
    u = np.where(lo, t, t - 1.0)
    #            yellow (255, 230, 80) -> orange (255, 140, 30) -> magenta (230, 40, 200)
    r = np.where(lo, 255.0, 255 - u * 25)
    g = np.where(lo, 230 - u * 90, 140 - u * 100)
    b = np.where(lo, 80 - u * 50, 30 + u * 170)
    a = np.clip((SHADE_FROM - gr) / (SHADE_FROM - DUCTING), 0.0, 1.0) ** 0.8 * 170.0
    a = a.astype(np.uint32)
    return (a, *(np.asarray(c, dtype=np.float32).astype(np.uint32) * a // 255 for c in (r, g, b)))


def describe(gradient: float) -> str:
    """"ducting", "enhanced" or "" for a dN/dh value."""
    if gradient <= DUCTING:
        return "ducting"
    if gradient <= ENHANCED:
        return "enhanced"
    return ""


def gradient_at(m: TropoMap | None, lat: float, lon: float) -> float:
    if m is None or math.isnan(lat):
        return NORMAL
    return float(sample(m, lat, lon))


# ----------------------------------------------------------- download
class _Parser(QThread):
    """Decoding a download takes a few tenths of a second: do it off the GUI thread."""

    def __init__(self, data: bytes, parent=None):
        super().__init__(parent)
        self.data = data
        self.result: TropoMap | None = None
        self.error = ""

    def run(self):
        try:
            self.result = parse_gfs(self.data)
        except ValueError as e:
            self.error = str(e)
        except Exception as e:                 # never let a bad file take the app down
            self.error = f"couldn't read the GFS data ({e})"
        self.data = b""


class TropoFeed(QObject):
    """Keeps the forecast step nearest the present time while started: checks every
    CHECK_MS and downloads only when a newer run or a different step is due."""

    updated = pyqtSignal(object)      # TropoMap
    failed = pyqtSignal(str)

    def __init__(self, parent=None, clock=None):
        super().__init__(parent)
        self._net = QNetworkAccessManager(self)
        self._timer = QTimer(self, singleShot=True, timeout=self.fetch)
        self._reply: QNetworkReply | None = None
        self._parser: _Parser | None = None
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._back = 0                        # how many runs back we're trying
        self._missing: tuple[datetime, float] | None = None   # newest run found unpublished, and when
        self.latest: TropoMap | None = None
        self.error = ""

    @property
    def running(self) -> bool:
        return self._timer.isActive() or self._reply is not None or self._parser is not None

    def start(self):
        if not self.running:
            self.fetch()

    def stop(self):
        self._timer.stop()
        if self._reply is not None:
            reply, self._reply = self._reply, None
            reply.abort()
            reply.deleteLater()
        if self._parser is not None:
            self._parser.finished.disconnect()
            self._parser.wait()
            self._parser.deleteLater()
            self._parser = None

    def _target(self, back: int) -> tuple[datetime, int]:
        now = self._clock()
        run = latest_run(now, back)
        return run, forecast_step(run, now)

    def _up_to_date(self) -> bool:
        """True if what we have is the step nearest now from the newest run we can get."""
        have = self.latest
        if have is None or self.error:
            return False
        run, step = self._target(0)
        valid = run + timedelta(hours=step)
        if have.valid != valid:
            return False
        if have.run >= run:
            return True
        # we fell back to an older run because this one wasn't out: ask again after a while
        return (self._missing is not None and self._missing[0] == run
                and time.time() - self._missing[1] < 3600)

    def fetch(self):
        if self._reply is not None or self._parser is not None:
            return
        if self._back == 0 and self._up_to_date():
            self._timer.start(CHECK_MS)
            return
        run, step = self._target(self._back)
        req = QNetworkRequest(QUrl(url(run, step)))
        req.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, f"MP-Rotor-Control/{__version__}")
        req.setTransferTimeout(TIMEOUT_MS)
        self._reply = self._net.get(req)
        self._reply.finished.connect(self._downloaded)

    def _downloaded(self):
        reply, self._reply = self._reply, None
        if reply is None:
            return
        try:
            status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            data = bytes(reply.readAll())
            if reply.error() != QNetworkReply.NetworkError.NoError and status != 403:
                self._fail(reply.errorString())
                return
        finally:
            reply.deleteLater()
        if status == 403 or data[:4] != b"GRIB":
            # NOMADS answers 403 for a run that isn't published yet: try the one before
            if self._back == 0:
                self._missing = (self._target(0)[0], time.time())
            if self._back < 2:
                self._back += 1
                self.fetch()
            else:
                self._fail("NOAA's GFS forecast isn't available right now")
            return
        self._parser = _Parser(data, self)
        self._parser.finished.connect(self._parsed)
        self._parser.start()

    def _parsed(self):
        p, self._parser = self._parser, None
        if p is None:
            return
        p.deleteLater()
        if p.result is None:
            self._fail(p.error)
            return
        self.latest, self.error, self._back = p.result, "", 0
        self._timer.start(CHECK_MS)
        self.updated.emit(p.result)

    def _fail(self, message: str):
        self.error, self._back = message, 0
        self._timer.start(RETRY_MS)
        self.failed.emit(message)
