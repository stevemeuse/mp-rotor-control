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
        caps = caps_from_dump("Serial speed:\t\t4800..4800 bauds\nMin Azimuth:\t\t0.00\nMax Azimuth:\t\t359.90\n")
        self.assertEqual((caps.min_az, caps.max_az, caps.min_baud, caps.max_baud), (0.0, 359.9, 4800, 4800))


if __name__ == "__main__":
    unittest.main()
