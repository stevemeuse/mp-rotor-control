import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPointF  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from rotor_control import geo  # noqa: E402
from rotor_control.regions import REGIONS  # noqa: E402
from rotor_control.regionview import RegionView  # noqa: E402

app = QApplication.instance() or QApplication([])


class RegionViewTests(unittest.TestCase):
    def make(self, key):
        v = RegionView(next(r for r in REGIONS if r.key == key))
        v.resize(1000, 800)
        v.fit()
        v.set_location(*geo.grid_to_latlon("FN42la"))
        return v

    def test_fit_shows_whole_region(self):
        for r in REGIONS:
            v = self.make(r.key)
            for lat, lon in ((r.lat_min, r.lon_min), (r.lat_max, r.lon_max)):
                pt = v.to_screen(lat, lon)
                self.assertTrue(-1 <= pt.x() <= 1001 and -1 <= pt.y() <= 801, (r.key, pt))

    def test_screen_roundtrip(self):
        v = self.make("north_america")
        for lat, lon in ((42.02, -71.04), (19.4, -99.1), (61.2, -149.9)):
            back = v.screen_to_latlon(v.to_screen(lat, lon))
            self.assertAlmostEqual(back[0], lat, places=6)
            self.assertAlmostEqual(back[1], lon, places=6)

    def test_click_on_paris_from_fn42_gives_55(self):
        v = self.make("western_europe")
        hit = v.screen_to_geo(v.to_screen(48.857, 2.352))
        self.assertAlmostEqual(hit[2], 55.5, delta=0.5)
        self.assertEqual(geo.latlon_to_grid(hit[0], hit[1], 4), "JN18")

    def test_zoom_keeps_anchor_fixed(self):
        v = self.make("north_america")
        anchor = v.to_screen(42.02, -71.04)
        for _ in range(8):
            v.zoom(0.8, anchor)
        lat, lon = v.screen_to_latlon(anchor)
        self.assertAlmostEqual(lat, 42.02, places=6)
        self.assertAlmostEqual(lon, -71.04, places=6)

    def test_drag_pans(self):
        v = self.make("western_europe")
        before = v.screen_to_latlon(QPointF(500, 400))
        v.drag_by(100, 0)
        after = v.screen_to_latlon(QPointF(600, 400))
        self.assertAlmostEqual(before[1], after[1], places=6)

    def test_great_circle_path_reaches_paris(self):
        lat0, lon0 = geo.grid_to_latlon("FN42la")
        brg, dist = geo.bearing_distance(lat0, lon0, 48.857, 2.352)
        end = geo.great_circle_points(lat0, lon0, brg, dist)[-1]
        self.assertAlmostEqual(end[0], 48.857, places=3)
        self.assertAlmostEqual(end[1], 2.352, places=3)


if __name__ == "__main__":
    unittest.main()
