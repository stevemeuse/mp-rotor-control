"""View ▸ Theme, Always on top and the Main menu, in the real window."""

import unittest

import tests  # noqa: F401  (offscreen Qt, throwaway config folder)
from PyQt6.QtWidgets import QApplication  # noqa: E402

from rotor_control.app import MainWindow  # noqa: E402
from rotor_control.settings import Settings  # noqa: E402
from rotor_control.theme import ThemeManager, is_dark  # noqa: E402

app = QApplication.instance() or QApplication([])


def settle():
    for _ in range(5):
        app.processEvents()


class WindowThemeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        q = Settings.qsettings()
        q.clear()
        q.sync()
        # a grid square, so Setup doesn't open by itself; no rotor to connect to
        Settings(grid="FN42la", auto_connect=False).save()
        cls.theme = ThemeManager(app)
        cls.theme.set_mode("light")
        cls.w = MainWindow(cls.theme)

    @classmethod
    def tearDownClass(cls):
        cls.theme.set_mode("light")
        cls.w.close()
        cls.w.deleteLater()
        settle()

    def menu(self, title):
        for a in self.w.menuBar().actions():
            if a.text().replace("&", "") == title:
                return a.menu()
        self.fail(f"no {title} menu")

    def test_theme_menu_order_and_switching(self):
        view = self.menu("View")
        theme = [a for a in view.actions() if a.text().replace("&", "") == "Theme"][0].menu()
        self.assertEqual([a.text().replace("&", "") for a in theme.actions()], ["System", "Light", "Dark"])
        self.w.set_theme("dark")
        self.assertTrue(is_dark(app.palette()))
        self.assertEqual(Settings.load().theme, "dark")
        self.w.set_theme("light")
        self.assertFalse(is_dark(app.palette()))
        self.w.set_theme("purple")
        self.assertEqual(self.w.settings.theme, "system")
        self.assertTrue(self.w.theme_actions["system"].isChecked())

    def test_always_on_top_is_saved(self):
        self.w.act_top.setChecked(True)
        self.assertTrue(Settings.load().always_on_top)
        self.w.act_top.setChecked(False)
        self.assertFalse(Settings.load().always_on_top)

    def test_main_menu_follows_the_style_guide(self):
        texts = [a.text().replace("&", "") for a in self.menu("Main").actions() if a.text()]
        self.assertIn("Quit", texts)
        self.assertNotIn("Exit", texts)
        keys = [k.toString() for k in self.w.act_connect.shortcuts()]
        self.assertEqual(keys, ["Ctrl+Shift+R", "Ctrl+K"])


if __name__ == "__main__":
    unittest.main()
