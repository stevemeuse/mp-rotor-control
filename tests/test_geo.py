import math
import unittest

from rotor_control import geo
from rotor_control.hamlib import ModelCaps, azimuth_for_rotor, caps_from_dump


class GridTests(unittest.TestCase):
    def test_fn42la_centre(self):
        lat, lon = geo.grid_to_latlon("FN42la")
        self.assertAlmostEqual(lat, 42.0208, places=3)
        self.assertAlmostEqual(lon, -71.0417, places=3)

    def test_case_insensitive_and_roundtrip(self):
        for g in ("FN42LA", "fn42la", "JO62qm", "QF56od", "AA00aa", "RR99xx", "IO91wm"):
            lat, lon = geo.grid_to_latlon(g)
            self.assertEqual(geo.latlon_to_grid(lat, lon).upper(), g.upper())

    def test_validation(self):
        for g in ("FN42", "FN42la", "FN42la12"):
            self.assertTrue(geo.is_valid_grid(g))
        for g in ("", "FN4", "FN42l", "ZZ42la", "FN42zz", "hello!"):
            self.assertFalse(geo.is_valid_grid(g))


class BearingTests(unittest.TestCase):
    def test_fn42la_to_france_is_about_55(self):
        lat, lon = geo.grid_to_latlon("FN42la")
        brg, _ = geo.bearing_distance(lat, lon, 46.6, 2.4)    # centre of France
        self.assertTrue(48 <= brg <= 60, brg)
        brg, dist = geo.bearing_distance(lat, lon, 48.857, 2.352)  # Paris
        self.assertAlmostEqual(brg, 55.5, delta=1.0)  # original spec: FN42la to France is ~55 degrees
        self.assertAlmostEqual(dist, 5540, delta=60)

    def test_cardinal(self):
        self.assertAlmostEqual(geo.bearing_distance(0, 0, 10, 0)[0], 0.0, places=6)
        self.assertAlmostEqual(geo.bearing_distance(0, 0, 0, 10)[0], 90.0, places=6)
        self.assertAlmostEqual(geo.bearing_distance(0, 0, -10, 0)[0], 180.0, places=6)
        self.assertAlmostEqual(geo.bearing_distance(0, 0, 0, -10)[0], 270.0, places=6)

    def test_destination_inverts_bearing(self):
        lat0, lon0 = geo.grid_to_latlon("FN42la")
        for brg in range(0, 360, 17):
            for dkm in (100, 5000, 15000):
                lat, lon = geo.destination(lat0, lon0, brg, dkm / geo.EARTH_RADIUS_KM)
                b2, d2 = geo.bearing_distance(lat0, lon0, lat, lon)
                self.assertAlmostEqual((b2 - brg + 180) % 360 - 180, 0, places=6)
                self.assertAlmostEqual(d2, dkm, delta=0.01)

    def test_vector_inverse_matches_scalar(self):
        import numpy as np
        lat0, lon0 = 42.02, -71.04
        brgs = np.radians(np.array([0, 55, 200, 300.0]))
        c = np.array([0.1, 0.87, 2.0, 3.0])
        lat, lon, valid = geo.inverse_azeq_grid(lat0, lon0, c * np.sin(brgs), c * np.cos(brgs))
        for i in range(4):
            elat, elon = geo.destination(lat0, lon0, math.degrees(brgs[i]), c[i])
            self.assertAlmostEqual(lat[i], elat, places=6)
            self.assertAlmostEqual(lon[i], elon, places=6)
        self.assertTrue(valid.all())


class RotorRangeTests(unittest.TestCase):
    def test_rt21_range(self):
        caps = ModelCaps(0.0, 359.9)
        self.assertEqual(azimuth_for_rotor(55, caps), 55)
        self.assertEqual(azimuth_for_rotor(359.95, caps), 359.9)
        self.assertEqual(azimuth_for_rotor(360, caps), 0)

    def test_plus_minus_180_rotor(self):
        caps = ModelCaps(-180.0, 180.0)
        self.assertEqual(azimuth_for_rotor(270, caps), -90)
        self.assertEqual(azimuth_for_rotor(90, caps), 90)

    def test_caps_parse(self):
        caps = caps_from_dump("Serial speed:\t\t4800..4800 bauds\n"
                              "Min Azimuth:\t\t0.00\nMax Azimuth:\t\t359.90\n")
        self.assertEqual((caps.min_az, caps.max_az, caps.min_baud, caps.max_baud), (0.0, 359.9, 4800, 4800))


if __name__ == "__main__":
    unittest.main()


class SunTests(unittest.TestCase):
    @staticmethod
    def _utc(*args):
        from datetime import datetime, timezone
        return datetime(*args, tzinfo=timezone.utc).timestamp()

    def test_solstices_and_equinox_declination(self):
        lat, _ = geo.subsolar_point(self._utc(2026, 6, 21, 8, 24))     # June solstice
        self.assertAlmostEqual(lat, 23.44, delta=0.1)
        lat, _ = geo.subsolar_point(self._utc(2026, 12, 21, 20, 50))   # December solstice
        self.assertAlmostEqual(lat, -23.44, delta=0.1)
        lat, _ = geo.subsolar_point(self._utc(2026, 3, 20, 14, 46))    # March equinox
        self.assertAlmostEqual(lat, 0.0, delta=0.1)

    def test_longitude_follows_noon(self):
        # at 12:00 UTC the sun is near Greenwich, off by the equation of time (< ~4.5°)
        _, lon = geo.subsolar_point(self._utc(2026, 4, 15, 12, 0))
        self.assertLess(abs(lon), 4.5)
        # early November, equation of time about +16 min: sun crosses 0° near 11:44 UTC
        _, lon = geo.subsolar_point(self._utc(2026, 11, 3, 11, 44))
        self.assertLess(abs(lon), 0.5)
        # it moves west 15° an hour
        _, lon = geo.subsolar_point(self._utc(2026, 4, 15, 18, 0))
        self.assertAlmostEqual(lon, -90.0, delta=4.5)

    def test_elevation_and_night(self):
        self.assertAlmostEqual(float(geo.sun_elevation(10.0, 20.0, 10.0, 20.0)), 90.0, places=4)
        self.assertAlmostEqual(float(geo.sun_elevation(-10.0, -160.0, 10.0, 20.0)), -90.0, places=4)
        self.assertEqual(float(geo.night_fraction(5.0)), 0.0)
        self.assertEqual(float(geo.night_fraction(-20.0)), 1.0)
        self.assertAlmostEqual(float(geo.night_fraction(-6.0)), 0.875)
        self.assertGreater(float(geo.night_fraction(-3.0)), 0.5)   # dark soon after sunset

    def test_terminator_is_on_the_horizon(self):
        sub = geo.subsolar_point(self._utc(2026, 12, 10, 15, 40))
        pts = geo.terminator_points(*sub, step_deg=5)
        self.assertEqual(len(pts), 73)
        for lat, lon in pts:
            self.assertAlmostEqual(float(geo.sun_elevation(lat, lon, *sub)), 0.0, places=6)


class DestinationGridTests(unittest.TestCase):
    def test_matches_scalar_destination(self):
        lat0, lon0 = geo.grid_to_latlon("FN42la")
        bearings, dists = [0.0, 55.0, 200.0, 330.0], [0.0, 0.3, 1.2, 3.0]
        lat, lon = geo.destination_grid(lat0, lon0, bearings, dists)
        self.assertEqual(lat.shape, (4, 4))
        for i, b in enumerate(bearings):
            for j, d in enumerate(dists):
                elat, elon = geo.destination(lat0, lon0, b, d)
                self.assertAlmostEqual(float(lat[i, j]), elat, places=9)
                self.assertAlmostEqual((float(lon[i, j]) - elon + 180.0) % 360.0 - 180.0, 0.0, places=9)


class MoonTests(unittest.TestCase):
    @staticmethod
    def _utc(*ymdhm):
        import calendar
        return float(calendar.timegm((*ymdhm, 0)))

    def test_matches_meeus_example(self):
        # Meeus, Astronomical Algorithms, example 47.a: 1992 April 12, 0h TD (UT is 59 s earlier)
        lon, lat, dist = geo.moon_ecliptic(self._utc(1992, 4, 12, 0, 0) - 59)
        self.assertAlmostEqual(lon, 133.162655, delta=0.3)
        self.assertAlmostEqual(lat, -3.229126, delta=0.2)
        self.assertAlmostEqual(dist, 368409.7, delta=2000)

    def test_phases(self):
        full, _ = geo.moon_phase(self._utc(2024, 1, 25, 17, 54))     # full moon
        new, _ = geo.moon_phase(self._utc(2024, 1, 11, 11, 57))      # new moon
        self.assertGreater(full, 0.99)
        self.assertLess(new, 0.01)
        self.assertTrue(geo.moon_phase(self._utc(2024, 1, 18, 3, 52))[1])    # first quarter: waxing
        self.assertFalse(geo.moon_phase(self._utc(2024, 2, 2, 23, 18))[1])   # last quarter: waning
        self.assertAlmostEqual(geo.moon_phase(self._utc(2024, 1, 18, 3, 52))[0], 0.5, delta=0.03)

    def test_overhead_at_the_sublunar_point(self):
        t = self._utc(2026, 12, 11, 18, 0)
        lat, lon = geo.sublunar_point(t)
        self.assertGreater(geo.moon_az_el(lat, lon, t)[1], 89.9)

    def test_parallax_lowers_the_moon_near_the_horizon(self):
        # seen from the surface the moon sits up to about a degree lower than from the centre
        t = self._utc(2026, 12, 11, 18, 0)
        slat, slon = geo.sublunar_point(t)
        lat, lon = geo.destination(slat, slon, 0.0, math.radians(85.0))   # geocentric elevation 5°
        _, el = geo.moon_az_el(lat, lon, t)
        self.assertGreater(5.0 - el, 0.7)
        self.assertLess(5.0 - el, 1.1)

    def test_rise_and_set(self):
        lat, lon = geo.grid_to_latlon("FN42la")
        t = self._utc(2026, 12, 11, 19, 0)
        rise = geo.moon_next_crossing(lat, lon, t, rising=True)
        sett = geo.moon_next_crossing(lat, lon, t, rising=False)
        self.assertIsNotNone(rise)
        self.assertIsNotNone(sett)
        for when, _az in (rise, sett):
            self.assertGreater(when, t)
            self.assertAlmostEqual(geo.moon_az_el(lat, lon, when)[1], 0.0, delta=0.01)
        self.assertLess(geo.moon_az_el(lat, lon, rise[0] - 600)[1], 0.0)
        self.assertGreater(geo.moon_az_el(lat, lon, rise[0] + 600)[1], 0.0)
        self.assertLess(rise[1], 180.0)        # rises in the east
        self.assertGreater(sett[1], 180.0)     # sets in the west

    def test_info_gives_rise_only_while_down(self):
        lat, lon = geo.grid_to_latlon("FN42la")
        for h in range(0, 24, 3):
            info = geo.moon_info(lat, lon, self._utc(2026, 12, 11, h, 0))
            self.assertEqual(info.rise is None, info.el >= 0.0)
