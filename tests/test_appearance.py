import unittest

from PyQt6.QtGui import QPalette
from PyQt6.QtWidgets import QApplication

from rotor_control import appearance

app = QApplication.instance() or QApplication([])


class DecisionTests(unittest.TestCase):
    def test_portal_preference_wins(self):
        self.assertTrue(appearance.prefers_dark(1, "Mint-Y-Aqua"))
        self.assertFalse(appearance.prefers_dark(2, "Mint-Y-Dark-Aqua"))

    def test_without_a_preference_the_theme_name_decides(self):
        self.assertTrue(appearance.prefers_dark(0, "Mint-Y-Dark-Aqua"))
        self.assertTrue(appearance.prefers_dark(None, "Adwaita-dark"))
        self.assertFalse(appearance.prefers_dark(None, "Mint-Y-Aqua"))
        self.assertFalse(appearance.prefers_dark(None, ""))

    def test_effective_mode(self):
        self.assertEqual(appearance.effective("dark", False), "dark")
        self.assertEqual(appearance.effective("light", True), "light")
        self.assertEqual(appearance.effective("system", True), "dark")
        self.assertEqual(appearance.effective("system", False), "light")


class PaletteTests(unittest.TestCase):
    def test_dark_palette_is_dark_with_light_text(self):
        p = appearance.dark_palette()
        self.assertLess(p.color(QPalette.ColorRole.Window).lightness(), 60)
        self.assertGreater(p.color(QPalette.ColorRole.WindowText).lightness(), 200)
        # Setup's grey hints use palette(mid): readable on the dark window
        self.assertGreater(p.color(QPalette.ColorRole.Mid).lightness(), 120)


if __name__ == "__main__":
    unittest.main()
