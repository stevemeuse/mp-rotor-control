import sys
import unittest

import tests  # noqa: F401  (offscreen Qt, throwaway config folder)

from rotor_control.settings import MAX_PRESETS, Settings


class PresetTests(unittest.TestCase):
    def test_slots_keep_their_numbers(self):
        s = Settings()
        s.preset_slots = [("Europe", 45), ("  ", 10), ("Japan", 330.04), ("Long label here!!", 720)]
        self.assertEqual(s.presets, [(1, "Europe", 45.0), (3, "Japan", 330.0), (4, "Long label h", 0.0)])
        self.assertEqual(len(s.preset_slots), MAX_PRESETS)

    def test_max_eight(self):
        s = Settings()
        s.preset_slots = [(f"P{i}", i * 10) for i in range(12)]
        self.assertEqual([p[0] for p in s.presets], list(range(1, MAX_PRESETS + 1)))

    def test_corrupt_json_is_ignored(self):
        s = Settings()
        s.presets_json = "{not json"
        self.assertEqual(s.presets, [])
        s.presets_json = '[["ok", 90], ["bad"], [null, "x"], ["fine", 10]]'
        self.assertEqual(s.presets, [(1, "ok", 90.0), (4, "fine", 10.0)])


class ThemeSettingTests(unittest.TestCase):
    def setUp(self):
        q = Settings.qsettings()
        q.clear()
        q.sync()

    def test_defaults(self):
        self.assertEqual(Settings().theme, "system")
        self.assertFalse(Settings().always_on_top)

    def test_old_appearance_setting_is_carried_over(self):
        q = Settings.qsettings()
        q.setValue("appearance", "dark")
        q.sync()
        self.assertEqual(Settings.load().theme, "dark")

    def test_bad_old_value_means_system(self):
        q = Settings.qsettings()
        q.setValue("appearance", "purple")
        q.sync()
        self.assertEqual(Settings.load().theme, "system")

    def test_new_setting_wins_over_old(self):
        q = Settings.qsettings()
        q.setValue("appearance", "dark")
        q.setValue("theme", "light")
        q.sync()
        self.assertEqual(Settings.load().theme, "light")

    def test_old_qrz_window_setting_is_carried_over(self):
        q = Settings.qsettings()
        q.setValue("show_qrz_window", True)
        q.setValue("qrz_window_geometry", "abc")
        q.sync()
        s = Settings.load()
        self.assertEqual((s.show_lookup_window, s.lookup_window_geometry), (True, "abc"))
        s.show_lookup_window = False
        s.save()
        self.assertFalse(Settings.load().show_lookup_window)

    def test_round_trip(self):
        Settings(theme="dark", always_on_top=True, grid="FN42la").save()
        s = Settings.load()
        self.assertEqual((s.theme, s.always_on_top, s.grid), ("dark", True, "FN42la"))

    # On Windows and macOS QSettings uses the registry or a plist and ignores XDG_CONFIG_HOME;
    # the tests run there only on CI's throwaway machines.
    @unittest.skipUnless(sys.platform.startswith("linux"), "QSettings ignores XDG_CONFIG_HOME here")
    def test_settings_are_in_the_throwaway_folder(self):
        import os
        self.assertTrue(Settings.qsettings().fileName().startswith(os.environ["XDG_CONFIG_HOME"]))



class PasswordTests(unittest.TestCase):
    def test_keyring_entries_keep_their_names(self):
        """Saved QRZ.com / HamQTH passwords stay where earlier versions put them."""
        from rotor_control import credentials
        from rotor_control.settings import PASSWORDS
        self.assertEqual(PASSWORDS.keyring_service("qrz"), "mp-rotor-control/qrz")
        self.assertIsNone(credentials.keyring)                 # tests never touch the real one

if __name__ == "__main__":
    unittest.main()
