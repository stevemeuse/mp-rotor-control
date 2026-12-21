"""--profile: a second copy with its own settings, heard squares and window title."""

import os
import subprocess
import sys
import unittest
from pathlib import Path

from PyQt6.QtWidgets import QApplication

from rotor_control import settings_base
from rotor_control.app import MainWindow
from rotor_control.settings import LEGACY_NAME, Settings

ROOT = Path(__file__).resolve().parent.parent
app = QApplication.instance() or QApplication([])


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(settings_base.set_profile, "")
        for name in ("", "vhf"):
            settings_base.set_profile(name)
            q = Settings.qsettings()
            q.clear()
            q.sync()
        settings_base.set_profile("")

    def test_profile_settings_heard_file_and_title(self):
        Settings(grid="FN42la", auto_connect=False).save()
        plain = MainWindow._heard_file()
        settings_base.set_profile("vhf")
        # a .conf file, a registry key or a .plist, by platform
        self.assertIn("mp-rotor-control-vhf", Settings.qsettings().fileName())
        self.assertEqual(MainWindow._heard_file(), plain.with_name("heard-vhf.json"))
        self.assertEqual(Settings.load().grid, Settings().grid)      # its own, from the defaults
        Settings(grid="FN31pr", auto_connect=False).save()
        w = MainWindow()
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.close)
        self.assertEqual(w.windowTitle(), "MP Rotor Control — FN31pr [vhf]")
        settings_base.set_profile("")
        self.assertEqual(Settings.load().grid, "FN42la")

    def test_legacy_settings_never_go_into_a_profile(self):
        from PyQt6.QtCore import QSettings
        old = QSettings(LEGACY_NAME, LEGACY_NAME)
        old.setValue("grid", "IO91wm")
        old.sync()
        self.addCleanup(lambda: (old.clear(), old.sync()))
        settings_base.set_profile("vhf")
        self.assertFalse(Settings.migrate_legacy())
        self.assertFalse(Settings.qsettings().contains("grid"))

    def test_bad_name_is_refused(self):
        r = subprocess.run([sys.executable, "-m", "rotor_control", "--profile", "../x"], cwd=ROOT,
                           capture_output=True, text=True, timeout=30,
                           env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
        self.assertEqual(r.returncode, 2)
        self.assertIn("--profile", r.stderr)


if __name__ == "__main__":
    unittest.main()
