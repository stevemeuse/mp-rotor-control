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


class PresetPanelTests(unittest.TestCase):
    def test_reapplying_presets_keeps_buttons_tight(self):
        # Setup > OK re-applies the presets on every map, including the hidden ones. The old
        # buttons must not stretch the panel, or the new ones spread out to fill it.
        v = RegionView(REGIONS[0])
        v.resize(1000, 800)
        presets = [(1, "EU", 55.0), (2, "SA", 180.0), (3, "VK", 245.0)]
        v.set_presets(presets)
        fresh = v.preset_panel.height()
        for again in (presets, presets[:1], presets):      # same, fewer, more again
            v.set_presets(again)
        pp = v.preset_panel
        self.assertEqual(pp.height(), fresh)
        ys = [b.y() for b in [pp.long_path, *pp.buttons]]
        gaps = [b - a for a, b in zip(ys[1:], ys[2:])]
        self.assertEqual(len(set(gaps)), 1, ys)              # presets evenly and tightly stacked
        self.assertEqual(gaps[0], pp.buttons[0].height() + 4)

    def test_new_presets_on_a_shown_map_stay_inside_it(self):
        # Setup > OK on the visible map: the panel must grow upward from the bottom corner.
        # New buttons used to stay hidden until the next event, so the panel was placed by
        # its old height and the presets hung off the bottom of the window.
        v = RegionView(REGIONS[0])
        v.resize(1000, 800)
        v.show()
        QApplication.processEvents()
        v.set_presets([(1, "EU", 55.0), (2, "SA", 180.0), (3, "VK", 245.0)])
        pp = v.preset_panel
        self.assertTrue(all(b.isVisible() for b in pp.buttons))
        self.assertEqual(pp.geometry().bottom() + 1, v.height() - 8)
        v.hide()


class WrapTests(unittest.TestCase):
    """Regional maps wrap east-west: no edge at ±180°, and panning can go on forever."""

    def make(self, key):
        v = RegionView(next(r for r in REGIONS if r.key == key))
        v.resize(1000, 800)
        v.fit()
        v.set_location(*geo.grid_to_latlon("FN42la"))
        return v

    def test_no_edge_at_the_date_line(self):
        v = self.make("asia_pacific")
        # just east of 180° (Fiji / Tonga longitudes) is a real place, not off the map
        lat, lon = v.screen_to_latlon(v.to_screen(-18.0, 181.5))
        self.assertAlmostEqual(lat, -18.0, places=6)
        self.assertAlmostEqual(lon, -178.5, places=6)

    def test_pan_round_the_world(self):
        v = self.make("western_europe")
        centre = QPointF(500, 400)
        start = v.screen_to_latlon(centre)
        world_px = 360.0 * v.ppd * v.kx
        for _ in range(3):                          # three times round, westward
            v.drag_by(world_px, 0)
        back = v.screen_to_latlon(centre)
        self.assertAlmostEqual(back[0], start[0], places=6)
        self.assertAlmostEqual(back[1], start[1], places=6)

    def test_copies_cover_the_screen(self):
        v = self.make("asia_pacific")
        v.drag_by(-400, 0)                          # look east, across 180°
        shifts = v._copies()
        self.assertIn(0.0, shifts)
        self.assertIn(360.0, shifts)
        for x in range(0, 1001, 50):                # every column shows some copy of the globe
            lat, lon = v._unwrapped_latlon(QPointF(x, 400))
            self.assertTrue(any(-180.0 <= lon - s <= 180.0 for s in shifts), (x, lon, shifts))

    def test_zoom_anchor_holds_across_the_date_line(self):
        v = self.make("asia_pacific")
        v.drag_by(-400, 0)
        anchor = QPointF(900, 300)
        before = v.screen_to_latlon(anchor)
        for _ in range(5):
            v.zoom(0.8, anchor)
        after = v.screen_to_latlon(anchor)
        self.assertAlmostEqual(after[0], before[0], places=6)
        self.assertAlmostEqual(after[1], before[1], places=6)


class BeamTests(unittest.TestCase):
    """The shaded beam must cover the beam at every heading and zoom, over the pole too
    (it used to vanish for some headings: the outline was mangled before filling)."""

    def test_beam_is_filled(self):
        import math
        from PyQt6.QtGui import QColor
        from rotor_control.regionview import BEAM_STEP
        v = RegionView(next(r for r in REGIONS if r.key == "north_america"))
        v.resize(1000, 800)
        v.set_location(*geo.grid_to_latlon("FN42la"))
        v.set_beamwidth(15)
        for ppd in (12.0, 120.0, 1200.0):
            v.ppd = ppd
            v.clat, v.clon = v.lat0, v.lon0
            st = v.to_screen(v.lat0, v.lon0)
            for az in range(0, 360, 15):
                v.rotor_az = float(az)
                img = v._render_beam(QColor("#ff9f1c"))
                checked = 0
                for d_km in (20, 150, 1000, 3000):
                    lat, lon = geo.destination(v.lat0, v.lon0, az + 3.0, d_km / geo.EARTH_RADIUS_KM)
                    p = v.to_screen(lat, lon)
                    off = not (0 <= p.x() < 1000 and 0 <= p.y() < 800)
                    if off or math.hypot(p.x() - st.x(), p.y() - st.y()) < 15:
                        continue
                    checked += 1
                    alpha = img.pixel(round(p.x() / BEAM_STEP), round(p.y() / BEAM_STEP)) >> 24
                    self.assertGreater(alpha, 0, (ppd, az, d_km))
                # and well outside the beam stays clear
                lat, lon = geo.destination(v.lat0, v.lon0, az + 40.0, 300 / geo.EARTH_RADIUS_KM)
                p = v.to_screen(lat, lon)
                if 0 <= p.x() < 1000 and 0 <= p.y() < 800:
                    self.assertEqual(img.pixel(round(p.x() / BEAM_STEP), round(p.y() / BEAM_STEP)) >> 24, 0)
