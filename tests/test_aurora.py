import json
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np  # noqa: E402

from rotor_control import aurora  # noqa: E402


def ovation(values: dict | None = None) -> bytes:
    """A small OVATION-style file: every point 0 except those in values {(lon, lat): pct}."""
    values = values or {}
    coords = [[lon, lat, values.get((lon, lat), 0)] for lon in range(360) for lat in range(-90, 91)]
    return json.dumps({"Observation Time": "2026-12-11T21:47:00Z", "Forecast Time": "2026-12-11T22:47:00Z",
                       "Data Format": "[Longitude, Latitude, Aurora]", "coordinates": coords,
                       "type": "MultiPoint"}).encode()


class AuroraTests(unittest.TestCase):
    def test_parse_and_sample(self):
        m = aurora.parse_ovation(ovation({(19, 70): 40, (20, 70): 80, (212, 65): 30}))
        self.assertEqual(m.grid.shape, (181, 360))
        self.assertEqual(m.forecast_hhmm(), "22:47Z")
        self.assertAlmostEqual(float(aurora.sample(m, 70, 20)), 80.0)
        self.assertAlmostEqual(float(aurora.sample(m, 70, 19.5)), 60.0)      # between grid points
        self.assertAlmostEqual(float(aurora.sample(m, 65, -148)), 30.0)      # west longitudes wrap
        self.assertAlmostEqual(float(aurora.sample(m, 0, 0)), 0.0)
        self.assertAlmostEqual(float(aurora.sample(m, 90, 359.5)), 0.0)     # edges don't overflow
        self.assertAlmostEqual(aurora.percent_at(m, 65, -148), 30.0)
        self.assertEqual(aurora.percent_at(None, 65, -148), 0.0)

    def test_rejects_other_files(self):
        for bad in (b"", b"<html>", b'{"coordinates": [[1, 2]]}', b'{"x": 1}', b"[1, 2, 3]"):
            with self.assertRaises(ValueError):
                aurora.parse_ovation(bad)

    def test_colours_fade_in(self):
        a, r, g, b = aurora.colours(np.array([0.0, aurora.MIN_PERCENT, 10.0, 50.0, 100.0]))
        self.assertEqual(int(a[0]), 0)
        self.assertEqual(int(a[1]), 0)                                       # nothing at the threshold
        self.assertTrue(0 < a[2] < a[3] <= a[4] <= 255)
        self.assertTrue((r <= a).all() and (g <= a).all() and (b <= a).all())   # premultiplied
        self.assertGreater(int(g[2]), int(r[2]))                             # low: green
        self.assertGreater(int(r[4]), int(g[4]))                             # high: red
