import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QPointF  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from rotor_control.compactview import (CompactView, EmptyPresetButton, bearing_from_center,  # noqa: E402
                                      readout_half_angle, readout_up)
from rotor_control.settings import MAX_PRESETS  # noqa: E402

app = QApplication.instance() or QApplication([])


class CompassTests(unittest.TestCase):
    def test_bearing_from_center(self):
        for dx, dy, want in ((0, -1, 0), (1, 0, 90), (0, 1, 180), (-1, 0, 270), (1, -1, 45)):
            self.assertAlmostEqual(bearing_from_center(dx, dy), want)

    def test_click_turns_to_the_bearing_clicked(self):
        v = CompactView()
        v.resize(800, 260)
        v.show()
        QApplication.processEvents()
        rose = v.compass
        c = QPointF(rose.width() / 2, rose.height() / 2)
        r = min(rose.width(), rose.height()) / 2 - 10
        self.assertAlmostEqual(rose.bearing_at(QPointF(c.x() + r, c.y())), 90.0)
        self.assertAlmostEqual(rose.bearing_at(QPointF(c.x(), c.y() + r)), 180.0)
        self.assertIsNone(rose.bearing_at(QPointF(c.x() + 3 * r, c.y())))   # off the card
        self.assertIsNone(rose.bearing_at(c))                                 # dead centre
        v.hide()


class ReadoutPlacementTests(unittest.TestCase):
    HALF = 53.0          # the default compass size

    def test_moves_up_only_when_the_needle_crosses_it(self):
        for az, up in ((0, False), (110, False), (126, False), (128, True), (180, True), (232, True),
                       (235, False), (300, False), (None, False)):
            self.assertEqual(readout_up(az, False, self.HALF), up, az)

    def test_stays_up_until_well_clear(self):
        for az, up in ((115, True), (113, True), (111, False), (245, True), (249, False)):
            self.assertEqual(readout_up(az, True, self.HALF), up, az)

    def test_wobbling_reading_at_the_edge_moves_it_once(self):
        up, flips = False, 0
        for az in (126, 128, 126, 129, 127, 128, 126, 127, 129, 126):
            new = readout_up(az, up, self.HALF)
            flips += new != up
            up = new
        self.assertEqual(flips, 1)

    def test_sweep_through_the_south_moves_it_twice(self):
        up, flips = False, 0
        for az in range(60, 301):            # 60° to 300° the long way round, via south
            new = readout_up(az, up, self.HALF)
            flips += new != up
            up = new
        self.assertEqual((flips, up), (2, False))

    def test_half_angle_from_the_geometry(self):
        self.assertAlmostEqual(readout_half_angle(91, 54, 26), 53.0, places=0)
        self.assertLess(readout_half_angle(150, 54, 26), readout_half_angle(91, 54, 26))   # bigger: narrower
        self.assertEqual(readout_half_angle(20, 54, 26), 180.0)                            # tiny: always up


class LongPathTests(unittest.TestCase):
    def test_short_path_kept_while_on_the_long_path(self):
        v = CompactView()
        v.set_long_path(True)
        v.set_target(None, None, 200.0, (20.0, None))       # long path 200°, from short path 20°
        self.assertEqual(v.compass.short_path_bearing, 20.0)
        self.assertEqual(v.compass.target_bearing, 200.0)
        v.set_long_path(False)
        v.set_target(None, None, 20.0)                      # back on the short path
        self.assertIsNone(v.compass.short_path_bearing)


class CompactPresetTests(unittest.TestCase):
    def test_all_eight_slots_shown_with_unused_ones_empty(self):
        v = CompactView()
        v.set_presets([(1, "EU", 55.0), (3, "VK", 245.0)])
        bs = v.preset_buttons
        self.assertEqual(len(bs), MAX_PRESETS)
        self.assertEqual([b.label for b in bs[:3]], ["EU", "Alt+2", "VK"])
        self.assertIsInstance(bs[1], EmptyPresetButton)
        self.assertEqual(len({b.width() for b in bs}), 1)       # one width for the whole grid

    def test_preset_lights_when_it_is_the_target(self):
        v = CompactView()
        v.set_presets([(1, "EU", 55.0)])
        v.set_target(None, None, 55.0)
        self.assertEqual([b.active for b in v.preset_buttons], [True] + [False] * (MAX_PRESETS - 1))

    def test_preset_click_emits_its_heading(self):
        v = CompactView()
        v.set_presets([(2, "SA", 180.0)])
        got = []
        v.presetChosen.connect(lambda lb, h: got.append((lb, h)))
        v.preset_buttons[1].click()
        v.preset_buttons[0].click()            # empty slot: nothing
        self.assertEqual(got, [("SA", 180.0)])


class CompactMoonTests(unittest.TestCase):
    def test_moon_buttons_follow_view_moon(self):
        v = CompactView()
        self.assertTrue(v.moon_point.isHidden())
        v.set_show_moon(True)
        self.assertFalse(v.moon_point.isHidden())
        self.assertFalse(v.moon_track.isHidden())


if __name__ == "__main__":
    unittest.main()
