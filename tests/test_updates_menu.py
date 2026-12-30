"""The update check is wired in: Help menu item, Setup checkbox, on by default."""

import unittest

from PyQt6.QtWidgets import QApplication

from rotor_control.app import MainWindow
from rotor_control.settings import Settings
from rotor_control.setup_dialog import SetupDialog

app = QApplication.instance() or QApplication([])


class UpdateWiringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        q = Settings.qsettings()
        q.clear()
        q.sync()
        # a grid square, so Setup doesn't open by itself; no rotor to connect to
        Settings(grid="FN42la", auto_connect=False).save()
        cls.w = MainWindow()

    @classmethod
    def tearDownClass(cls):
        cls.w.close()
        cls.w.deleteLater()

    def test_on_by_default(self):
        self.assertTrue(Settings().check_updates)

    def test_help_menu_item(self):
        help_items = [a.text() for a in self.w.menuBar().actions()[-1].menu().actions()]
        self.assertIn("Check for &updates…", help_items)
        self.assertLess(help_items.index("Check for &updates…"), len(help_items) - 1)  # before About

    def test_updates_follow_the_current_settings(self):
        saved = self.w.settings
        self.w.settings = Settings(check_updates=False)
        try:
            self.assertFalse(self.w.updates.due())
        finally:
            self.w.settings = saved

    def test_setup_checkbox(self):
        d = SetupDialog(Settings(grid="FN42la"), self.w)
        self.assertTrue(d.check_updates.isChecked())
        d.check_updates.setChecked(False)
        d._accept()                                     # OK: validates, then fills in the settings
        self.assertFalse(d._s.check_updates)

    def test_hamdb_checkbox_reaches_the_lookup(self):
        d = SetupDialog(Settings(grid="FN42la"), self.w)
        self.assertFalse(d.use_hamdb.isChecked())
        d.use_hamdb.setChecked(True)
        d._accept()
        self.assertTrue(d._s.use_hamdb)
        saved = self.w.settings
        self.w.settings = d._s
        try:
            self.w._apply_lookup_sources()
            self.assertTrue(self.w.callsigns.sources.use_hamdb)
        finally:
            self.w.settings = saved
            self.w._apply_lookup_sources()

    def test_look_up_first_in(self):
        d = SetupDialog(Settings(grid="FN42la"), self.w)

        def choose(key):
            d.lookup_first.setCurrentIndex(d.lookup_first.findData(key))
        self.assertEqual(d.lookup_first.currentData(), "")
        qrz = d.lookup_first.model().item(d.lookup_first.findData("qrz"))
        self.assertFalse(qrz.isEnabled())                   # no username yet
        d.lookup_accounts["qrz"][0].setText("me")
        self.assertTrue(qrz.isEnabled())
        choose("hamdb")
        self.assertTrue(d.use_hamdb.isChecked())            # choosing it turns it on
        d.use_hamdb.setChecked(False)
        self.assertEqual(d.lookup_first.currentData(), "")  # and off again: back to automatic
        choose("hamdb")
        d._accept()
        self.assertEqual((d._s.lookup_first, d._s.use_hamdb), ("hamdb", True))
        d = SetupDialog(d._s, self.w)
        self.assertEqual(d.lookup_first.currentData(), "hamdb")


if __name__ == "__main__":
    unittest.main()
