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



class SetupAndMenuTests(unittest.TestCase):
    """Setup's Theme choice, the right-click window items and Help ▸ User guide."""

    @classmethod
    def setUpClass(cls):
        q = Settings.qsettings()
        q.clear()
        q.sync()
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

    def test_setup_theme_matches_the_menu_and_applies(self):
        from unittest import mock

        from rotor_control import app as app_module
        from rotor_control.setup_dialog import SetupDialog
        self.w.set_theme("dark")
        dlg = SetupDialog(self.w.settings, self.w)
        self.assertEqual(dlg.theme.currentData(), "dark")
        dlg.close()

        def choose_light(dialog):
            dialog.theme.setCurrentIndex(dialog.theme.findData("light"))
            dialog._accept()
            return True
        with mock.patch.object(app_module.SetupDialog, "exec", choose_light), \
                mock.patch.object(self.w, "connect_rotor"):
            self.w.open_setup()
        self.assertEqual(self.w.settings.theme, "light")
        self.assertEqual(self.theme.mode, "light")
        self.assertTrue(self.w.theme_actions["light"].isChecked())
        self.assertFalse(is_dark(app.palette()))

    def test_right_click_window_items(self):
        from PyQt6.QtWidgets import QMenu
        menu = QMenu()
        self.w._add_window_items(menu)
        texts = [a.text().replace("&", "") for a in menu.actions()]
        self.assertEqual(texts, ["Views", "Always on top", "Setup…"])
        views = menu.actions()[0].menu().actions()
        self.assertEqual(views, list(self.w.view_actions.values()))
        self.assertIs(menu.actions()[1], self.w.act_top)
        for v in self.w.views:
            self.assertEqual(v.window_menu, self.w._add_window_items)

    def test_f1_opens_the_user_guide(self):
        from PyQt6.QtGui import QKeySequence
        from PyQt6.QtWidgets import QTextBrowser
        guide = self.menu_action("Help", "User guide")
        self.assertEqual(guide.shortcut(), QKeySequence(QKeySequence.StandardKey.HelpContents))
        guide.trigger()
        dlg = self.w._mp_user_guide
        self.assertIn("MP Rotor Control", dlg.findChild(QTextBrowser).toPlainText())
        dlg.close()

    def menu_action(self, menu_title, text):
        for a in self.w.menuBar().actions():
            if a.text().replace("&", "") == menu_title:
                for b in a.menu().actions():
                    if b.text().replace("&", "") == text:
                        return b
        self.fail(f"no {menu_title} ▸ {text}")


if __name__ == "__main__":
    unittest.main()
