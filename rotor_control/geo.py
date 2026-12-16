"""Geodesy helpers: Maidenhead locators, great-circle bearing/distance and the
azimuthal equidistant projection used by the map.

All angles in the public API are in degrees unless the name says otherwise.
The Earth is treated as a sphere, which is accurate to well under a degree of
bearing -- far better than any antenna beamwidth.
"""

from __future__ import annotations

import math
import re
from typing import NamedTuple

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


def bearing_grid(lat0: float, lon0: float, lat, lon):
    """Vectorised initial great-circle bearing (0-360) from one point to arrays of points."""
    import numpy as np

    p1 = math.radians(lat0)
    p2 = np.radians(lat)
    dl = np.radians(np.asarray(lon) - lon0)
    y = np.sin(dl) * np.cos(p2)
    x = math.cos(p1) * np.sin(p2) - math.sin(p1) * np.cos(p2) * np.cos(dl)
    return (np.degrees(np.arctan2(y, x)) + 360.0) % 360.0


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


# ----------------------------------------------------------------- the moon
#: how often the moon is sampled when searching for moonrise (seconds)
_MOONRISE_STEP_S = 600.0


def _days_since_j2000(unix_time: float) -> float:
    return unix_time / 86400.0 + 2440587.5 - 2451545.0


def _gmst_deg(d: float) -> float:
    """Greenwich mean sidereal time in degrees, d days after J2000.0."""
    return (280.46061837 + 360.98564736629 * d) % 360.0


def _sun_ecliptic_lon(d: float) -> float:
    g = math.radians((357.529 + 0.98560028 * d) % 360.0)
    q = (280.459 + 0.98564736 * d) % 360.0
    return (q + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g)) % 360.0


def moon_ecliptic(unix_time: float) -> tuple[float, float, float]:
    """Geocentric ecliptic longitude, latitude (degrees) and distance (km) of the moon.

    The Astronomical Almanac's low-precision formulae: good to about 0.3° in longitude
    and 0.2° in latitude, far finer than any amateur antenna's beam.
    """
    t = _days_since_j2000(unix_time) / 36525.0           # Julian centuries

    def s(a, b):
        return math.sin(math.radians((a + b * t) % 360.0))

    def c(a, b):
        return math.cos(math.radians((a + b * t) % 360.0))

    lon = (218.32 + 481267.881 * t
           + 6.29 * s(135.0, 477198.87) - 1.27 * s(259.3, -413335.36)
           + 0.66 * s(235.7, 890534.22) + 0.21 * s(269.9, 954397.74)
           - 0.19 * s(357.5, 35999.05) - 0.11 * s(186.5, 966404.03)) % 360.0
    lat = (5.13 * s(93.3, 483202.02) + 0.28 * s(228.2, 960400.89)
           - 0.28 * s(318.3, 6003.15) - 0.17 * s(217.6, -407332.21))
    parallax = (0.9508 + 0.0518 * c(135.0, 477198.87) + 0.0095 * c(259.3, -413335.36)
                + 0.0078 * c(235.7, 890534.22) + 0.0028 * c(269.9, 954397.74))
    return lon, lat, EARTH_RADIUS_KM / math.sin(math.radians(parallax))


def _moon_vector(unix_time: float) -> tuple[float, float, float]:
    """The moon's geocentric position in Earth radii, equatorial frame fixed to the Earth
    (x towards lon 0 on the equator, z towards the north pole)."""
    d = _days_since_j2000(unix_time)
    lon, lat, dist = moon_ecliptic(unix_time)
    lam, beta = math.radians(lon), math.radians(lat)
    eps = math.radians(23.439 - 0.00000036 * d)
    xe = math.cos(beta) * math.cos(lam)
    ye = math.cos(beta) * math.sin(lam)
    ze = math.sin(beta)
    # ecliptic -> equatorial (celestial), then turn by sidereal time to Earth-fixed
    x, y, z = xe, ye * math.cos(eps) - ze * math.sin(eps), ye * math.sin(eps) + ze * math.cos(eps)
    g = math.radians(_gmst_deg(d))
    x, y = x * math.cos(g) + y * math.sin(g), -x * math.sin(g) + y * math.cos(g)
    r = dist / EARTH_RADIUS_KM
    return x * r, y * r, z * r


def sublunar_point(unix_time: float) -> tuple[float, float]:
    """(lat, lon) where the moon is directly overhead."""
    x, y, z = _moon_vector(unix_time)
    return math.degrees(math.atan2(z, math.hypot(x, y))), math.degrees(math.atan2(y, x))


def moon_az_el(lat: float, lon: float, unix_time: float) -> tuple[float, float]:
    """The moon's azimuth (0-360, true north) and elevation (degrees) seen from a place
    on the Earth's surface. Topocentric: it allows for the observer being one Earth
    radius off the centre, which moves the moon by up to a degree. No refraction."""
    mx, my, mz = _moon_vector(unix_time)
    p, lam = math.radians(lat), math.radians(lon)
    ox, oy, oz = math.cos(p) * math.cos(lam), math.cos(p) * math.sin(lam), math.sin(p)
    x, y, z = mx - ox, my - oy, mz - oz
    east = -math.sin(lam) * x + math.cos(lam) * y
    north = -math.sin(p) * math.cos(lam) * x - math.sin(p) * math.sin(lam) * y + math.cos(p) * z
    up = ox * x + oy * y + oz * z
    az = (math.degrees(math.atan2(east, north)) + 360.0) % 360.0
    return az, math.degrees(math.atan2(up, math.hypot(east, north)))


def moon_phase(unix_time: float) -> tuple[float, bool]:
    """(illuminated fraction 0-1, waxing?) of the moon."""
    elong = (moon_ecliptic(unix_time)[0] - _sun_ecliptic_lon(_days_since_j2000(unix_time))) % 360.0
    return (1.0 - math.cos(math.radians(elong))) / 2.0, elong < 180.0


def moon_next_crossing(lat: float, lon: float, unix_time: float, rising: bool,
                       within_h: float = 36.0) -> tuple[float, float] | None:
    """The next moonrise (rising=True) or moonset after a time: (unix time, azimuth), or
    None if there isn't one within the window (possible near the poles)."""
    def el(t):
        return moon_az_el(lat, lon, t)[1]

    t0, e0 = unix_time, el(unix_time)
    end = unix_time + within_h * 3600.0
    while t0 < end:
        t1 = t0 + _MOONRISE_STEP_S
        e1 = el(t1)
        if (e0 < 0.0 <= e1) if rising else (e0 >= 0.0 > e1):
            a, b = t0, t1
            for _ in range(20):                          # bisect to well under a second
                m = (a + b) / 2.0
                if (el(m) < 0.0) == rising:
                    a = m
                else:
                    b = m
            return b, moon_az_el(lat, lon, b)[0]
        t0, e0 = t1, e1
    return None


class MoonInfo(NamedTuple):
    """Where the moon is, seen from the station."""
    az: float                                # degrees true
    el: float                                # degrees above the horizon (negative: below)
    sublunar: tuple[float, float]            # (lat, lon) where it is overhead
    illuminated: float                       # fraction of the disc lit, 0-1
    waxing: bool
    rise: tuple[float, float] | None         # next moonrise (unix time, azimuth) while it's down


def moon_info(lat: float, lon: float, unix_time: float) -> MoonInfo:
    az, el = moon_az_el(lat, lon, unix_time)
    frac, waxing = moon_phase(unix_time)
    rise = moon_next_crossing(lat, lon, unix_time, rising=True) if el < 0.0 else None
    return MoonInfo(az, el, sublunar_point(unix_time), frac, waxing, rise)
