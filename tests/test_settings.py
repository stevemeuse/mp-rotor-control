import unittest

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


class AppearanceTests(unittest.TestCase):
    def test_default_is_the_desktops_own_look(self):
        self.assertEqual(Settings().appearance, "system")

    def test_every_choice_has_a_menu_bar_style(self):
        from rotor_control.app import _MENU_BAR_STYLES, APPEARANCES
        self.assertEqual({k for k, _ in APPEARANCES}, set(_MENU_BAR_STYLES))
        self.assertEqual(_MENU_BAR_STYLES["system"], "")          # System: Qt's native menu bar


if __name__ == "__main__":
    unittest.main()
