"""Geodesy helpers: Maidenhead locators, great-circle bearing/distance and the
azimuthal equidistant projection used by the map.

All angles in the public API are in degrees unless the name says otherwise.
The Earth is treated as a sphere, which is accurate to well under a degree of
bearing -- far better than any antenna beamwidth.
"""

from __future__ import annotations

import math
import re

EARTH_RADIUS_KM = 6371.0088
KM_PER_MILE = 1.609344

_GRID_RE = re.compile(r"^[A-R]{2}[0-9]{2}([A-X]{2}([0-9]{2})?)?$", re.IGNORECASE)


def is_valid_grid(grid: str) -> bool:
    """True for a 4, 6 or 8 character Maidenhead locator."""
    return bool(_GRID_RE.match(grid.strip()))


def normalize_grid(grid: str) -> str:
    """Conventional capitalisation: 'fn42LA' -> 'FN42la'."""
    g = grid.strip()
    return g[:2].upper() + g[2:4] + g[4:6].lower() + g[6:8]


def grid_to_latlon(grid: str) -> tuple[float, float]:
    """Return the (lat, lon) of the *centre* of a Maidenhead square.

    >>> lat, lon = grid_to_latlon("FN42la")
    >>> round(lat, 3), round(lon, 3)
    (42.021, -71.042)
    """
    g = grid.strip()
    if not is_valid_grid(g):
        raise ValueError(f"Invalid Maidenhead locator: {grid!r}")
    g = g[:2].upper() + g[2:4] + g[4:6].lower() + g[6:8]

    lon = (ord(g[0]) - ord("A")) * 20.0 - 180.0
    lat = (ord(g[1]) - ord("A")) * 10.0 - 90.0
    lon += int(g[2]) * 2.0
    lat += int(g[3]) * 1.0
    lon_size, lat_size = 2.0, 1.0
    if len(g) >= 6:
        lon += (ord(g[4]) - ord("a")) * (5.0 / 60.0)
        lat += (ord(g[5]) - ord("a")) * (2.5 / 60.0)
        lon_size, lat_size = 5.0 / 60.0, 2.5 / 60.0
    if len(g) == 8:
        lon += int(g[6]) * (0.5 / 60.0)
        lat += int(g[7]) * (0.25 / 60.0)
        lon_size, lat_size = 0.5 / 60.0, 0.25 / 60.0
    return lat + lat_size / 2.0, lon + lon_size / 2.0


def latlon_to_grid(lat: float, lon: float, length: int = 6) -> str:
    """Return the Maidenhead locator (4, 6 or 8 chars) containing a point."""
    lon = ((lon + 180.0) % 360.0)
    lat = min(max(lat + 90.0, 0.0), 179.999999)
    out = chr(ord("A") + int(lon // 20)) + chr(ord("A") + int(lat // 10))
    lon %= 20
    lat %= 10
    out += str(int(lon // 2)) + str(int(lat // 1))
    if length >= 6:
        lon = (lon % 2) * 60.0  # minutes
        lat = (lat % 1) * 60.0
        out += chr(ord("a") + int(lon // 5)) + chr(ord("a") + int(lat // 2.5))
        if length >= 8:
            out += str(int((lon % 5) // 0.5)) + str(int((lat % 2.5) // 0.25))
    return out


def bearing_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> tuple[float, float]:
    """Initial great-circle bearing (0-360, true north) and distance in km."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    brg = (math.degrees(math.atan2(y, x)) + 360.0) % 360.0
    # haversine for numerical stability at short range
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1 - a)))
    return brg, c * EARTH_RADIUS_KM


def destination(lat: float, lon: float, bearing: float, dist_rad: float) -> tuple[float, float]:
    """Point reached travelling dist_rad (angular distance, radians) from a point."""
    p1, l1, th = math.radians(lat), math.radians(lon), math.radians(bearing)
    p2 = math.asin(math.sin(p1) * math.cos(dist_rad) + math.cos(p1) * math.sin(dist_rad) * math.cos(th))
    l2 = l1 + math.atan2(math.sin(th) * math.sin(dist_rad) * math.cos(p1),
                         math.cos(dist_rad) - math.sin(p1) * math.sin(p2))
    lon2 = (math.degrees(l2) + 540.0) % 360.0 - 180.0
    return math.degrees(p2), lon2


def inverse_azeq_grid(lat0: float, lon0: float, xs, ys):
    """Vectorised inverse azimuthal-equidistant projection.

    xs, ys are numpy arrays of projected coordinates in *radians of arc*
    (x east, y north) about the centre (lat0, lon0). Returns (lat, lon, valid)
    arrays in degrees; valid is False beyond the antipode (c > pi).
    """
    import numpy as np

    c = np.hypot(xs, ys)
    az = np.arctan2(xs, ys)
    p1 = math.radians(lat0)
    sin_p1, cos_p1 = math.sin(p1), math.cos(p1)
    sin_c, cos_c = np.sin(c), np.cos(c)
    sin_p2 = np.clip(sin_p1 * cos_c + cos_p1 * sin_c * np.cos(az), -1.0, 1.0)
    lat = np.degrees(np.arcsin(sin_p2))
    lon = lon0 + np.degrees(np.arctan2(np.sin(az) * sin_c * cos_p1, cos_c - sin_p1 * sin_p2))
    lon = (lon + 540.0) % 360.0 - 180.0
    return lat, lon, c <= math.pi


def destination_grid(lat: float, lon: float, bearings, dists_rad):
    """Vectorised destination(): every bearing (degrees) x every angular distance (radians).
    Returns (lat, lon) numpy arrays of shape (len(bearings), len(dists_rad))."""
    import numpy as np

    th = np.radians(np.asarray(bearings, dtype=np.float64))[:, np.newaxis]
    d = np.asarray(dists_rad, dtype=np.float64)[np.newaxis, :]
    p1, l1 = math.radians(lat), math.radians(lon)
    sin_p2 = np.clip(math.sin(p1) * np.cos(d) + math.cos(p1) * np.sin(d) * np.cos(th), -1.0, 1.0)
    p2 = np.arcsin(sin_p2)
    l2 = l1 + np.arctan2(np.sin(th) * np.sin(d) * math.cos(p1), np.cos(d) - math.sin(p1) * sin_p2)
    return np.degrees(p2), (np.degrees(l2) + 540.0) % 360.0 - 180.0


def great_circle_points(lat: float, lon: float, bearing: float, max_km: float,
                        step_km: float = 40.0) -> list[tuple[float, float]]:
    """Points (lat, lon) along a great circle starting at a point on a bearing."""
    n = max(2, int(math.ceil(max_km / step_km)) + 1)
    pts = []
    for i in range(n):
        d = min(max_km, i * step_km) / EARTH_RADIUS_KM
        pts.append(destination(lat, lon, bearing, d))
    return pts


HALF_CIRCUMFERENCE_KM = math.pi * EARTH_RADIUS_KM


# ------------------------------------------------------------------ the sun
#: twilight depth (degrees below the horizon) over which the night shading fades in;
#: 12° is nautical twilight -- the band where the "grey line" is
TWILIGHT_DEG = 12.0


def subsolar_point(unix_time: float) -> tuple[float, float]:
    """(lat, lon) where the sun is directly overhead at a UNIX time (UTC seconds).

    Low-precision solar position from the US Naval Observatory's approximation:
    good to about 0.1 degree over this century, far finer than the grey line itself.
    """
    d = unix_time / 86400.0 + 2440587.5 - 2451545.0        # days since J2000.0
    g = math.radians((357.529 + 0.98560028 * d) % 360.0)   # mean anomaly
    q = (280.459 + 0.98564736 * d) % 360.0                 # mean longitude
    ecl_lon = math.radians(q + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g))
    obliquity = math.radians(23.439 - 0.00000036 * d)
    ra = math.degrees(math.atan2(math.cos(obliquity) * math.sin(ecl_lon), math.cos(ecl_lon)))
    dec = math.degrees(math.asin(math.sin(obliquity) * math.sin(ecl_lon)))
    gmst = (280.46061837 + 360.98564736629 * d) % 360.0    # Greenwich sidereal time, degrees
    lon = (ra - gmst + 540.0) % 360.0 - 180.0
    return dec, lon


def sun_elevation(lat, lon, sub_lat: float, sub_lon: float):
    """Sun elevation in degrees at (lat, lon) -- floats or numpy arrays -- given the
    subsolar point. Ignores refraction (about half a degree at the horizon)."""
    import numpy as np

    la, sla = np.radians(lat), math.radians(sub_lat)
    s = (np.sin(la) * math.sin(sla)
         + np.cos(la) * math.cos(sla) * np.cos(np.radians(np.asarray(lon) - sub_lon)))
    return np.degrees(np.arcsin(np.clip(s, -1.0, 1.0)))


def terminator_points(sub_lat: float, sub_lon: float, step_deg: float = 0.5) -> list[tuple[float, float]]:
    """The sunrise/sunset line: points (lat, lon) 90° from the subsolar point, in order
    around the circle (closed: the last point repeats the first)."""
    n = int(round(360.0 / step_deg))
    return [destination(sub_lat, sub_lon, i * step_deg, math.pi / 2) for i in range(n + 1)]


def night_fraction(elevation):
    """0 in daylight, rising through twilight to 1 in full night. It darkens quickly just
    past the sunrise/sunset line, then eases into full night."""
    import numpy as np

    t = np.clip(-np.asarray(elevation) / TWILIGHT_DEG, 0.0, 1.0)
    return 1.0 - (1.0 - t) ** 3                             # cubic ease-out
