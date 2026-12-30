import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from rotor_control.app import MainWindow  # noqa: E402
from rotor_control.callsign import CallInfo  # noqa: E402
from rotor_control.lookupwindow import LookupWindow, _web_url  # noqa: E402
from rotor_control.settings import Settings  # noqa: E402

app = QApplication.instance() or QApplication([])

REC = {"call": "AA7BQ", "fname": "FRED L", "name": "LLOYD", "addr2": "PHOENIX", "state": "AZ",
       "country": "United States", "grid": "DM32af", "lat": "34.23", "lon": "-112.34", "cqzone": "3",
       "lotw": "1", "eqsl": "0", "_subexp": ""}


class LookupWindowTests(unittest.TestCase):
    def cards(self, w):
        return {w._grid.itemAt(i).widget().layout().itemAt(0).widget().text()
                for i in range(w._grid.count())}

    def test_record_fills_header_and_cards(self):
        w = LookupWindow()
        w.show_results([("QRZ.com", REC, "")], station=(42.5, -71.0), units="mi")
        self.assertEqual(w.call.text(), "AA7BQ")
        self.assertEqual(w.name.text(), "FRED L LLOYD")
        self.assertIn("PHOENIX, AZ", w.address.text())
        self.assertTrue({"GRID", "BEARING", "DISTANCE", "CQ ZONE", "QSL"} <= self.cards(w))
        self.assertEqual(w.photo.text(), "")                # the default silhouette instead
        self.assertFalse(w.photo.pixmap().isNull())
        self.assertEqual(w.photo.toolTip(), "No photo")

    def test_nickname_is_shown_once(self):
        w = LookupWindow()
        rec = {"call": "K1ABC", "fname": "Robert", "name": "Smith", "nickname": "Bob"}
        w.show_results([("QRZ.com", rec | {"name_fmt": 'Robert "Bob" Smith'}, "")])
        self.assertEqual(w.name.text(), 'Robert "Bob" Smith')
        w.show_results([("QRZ.com", rec, "")])                                  # no formatted name from QRZ
        self.assertEqual(w.name.text(), 'Robert "Bob" Smith')

    def test_next_record_replaces_the_last(self):
        w = LookupWindow()
        w.show_results([("QRZ.com", REC, "")])
        w.show_results([("QRZ.com", {"call": "K1ABC", "country": "United States",
                                     "_subexp": "non-subscriber"}, "")])
        self.assertEqual(self.cards(w), set())
        self.assertIn("no XML subscription", w.note.text())

    def test_error(self):
        w = LookupWindow()
        w.show_results([("QRZ.com", None, "Not found: ZZ9ZZ")], "ZZ9ZZ")
        self.assertEqual(w.call.text(), "ZZ9ZZ")
        self.assertIn("Not found", w.note.text())

    def test_sources_are_combined(self):
        w = LookupWindow()
        hamdb = {"call": "AA7BQ", "name": "FRED LLOYD", "addr1": "1 MAIN ST", "addr2": "MESA", "state": "AZ",
                 "grid": "DM43", "class": "Extra", "status": "Active"}
        w.show_results([("HamDB.org", hamdb, ""), ("QRZ.com", REC, "")])
        self.assertEqual(w.name.text(), "FRED LLOYD")
        self.assertIn("1 MAIN ST\nMESA, AZ", w.address.text())      # not half of each address
        self.assertNotIn("PHOENIX", w.address.text())
        self.assertTrue({"LICENCE CLASS", "LICENCE STATUS", "CQ ZONE", "QSL"} <= self.cards(w))
        self.assertIn("From HamDB.org, QRZ.com", w.note.text())
        self.assertIn("hamdb.org/AA7BQ", w.links.text())

    def test_errors_beside_an_answer(self):
        w = LookupWindow()
        w.show_results([("QRZ.com", None, "login failed"), ("HamQTH", None, "Callsign not found"),
                        ("HamDB.org", REC, "")], pending=False)
        self.assertIn("QRZ.com: login failed", w.note.text())
        self.assertNotIn("HamQTH", w.note.text())            # not knowing the call is no news

    def test_nobody_was_asked(self):
        w = LookupWindow()
        w.show_results([], "W1AW/MM", notes="maritime mobile, so no fixed location")
        self.assertIn("maritime", w.note.text())

    def test_only_web_links(self):
        self.assertEqual(_web_url("www.example.com"), "https://www.example.com")
        self.assertEqual(_web_url("example.com:8080/x"), "https://example.com:8080/x")
        self.assertEqual(_web_url("http://example.com"), "http://example.com")
        self.assertEqual(_web_url("file:///etc/passwd"), "")
        self.assertEqual(_web_url("javascript:alert(1)"), "")


class AppTests(unittest.TestCase):
    """The View option works without QRZ.com, and late QRZ.com details are added."""

    @classmethod
    def setUpClass(cls):
        q = Settings.qsettings()
        q.clear()
        q.sync()
        Settings(grid="FN42la", auto_connect=False, use_cty=False).save()
        cls.w = MainWindow()

    @classmethod
    def tearDownClass(cls):
        cls.w.close()
        cls.w.deleteLater()

    def test_window_follows_the_lookup(self):
        w = self.w
        self.assertTrue(w.act_lookup_window.isEnabled())
        w.act_lookup_window.setChecked(True)
        self.assertFalse(w.lookup_window.isVisible())        # nothing to show yet
        with mock.patch.object(w.callsigns, "lookup", return_value=7) as lookup:
            w.turn_to_call("AA7BQ", turn=False)
        self.assertTrue(lookup.call_args.kwargs["qrz_details"])
        self.assertTrue(w.lookup_window.isVisible())
        hamdb = {"call": "AA7BQ", "name": "FRED LLOYD", "grid": "DM32"}
        w._on_lookup_record(7, "HamDB.org", hamdb, "")
        self.assertEqual(w.lookup_window.name.text(), "")    # shown once the lookup is done
        with mock.patch.object(w.callsigns, "qrz_pending", return_value=True):
            w._on_call_found(7, CallInfo("AA7BQ", grid="DM32", source="HamDB.org"), "")
        self.assertEqual(w.lookup_window.name.text(), "FRED LLOYD")
        self.assertIn("Asking QRZ.com", w.lookup_window.note.text())
        w._on_lookup_record(7, "QRZ.com", REC, "")
        self.assertIn("From HamDB.org, QRZ.com", w.lookup_window.note.text())
        self.assertNotIn("Asking", w.lookup_window.note.text())
        w.act_lookup_window.setChecked(False)
        self.assertFalse(w.lookup_window.isVisible())
        w.act_lookup_window.setChecked(True)                 # the last lookup is still there
        self.assertTrue(w.lookup_window.isVisible())


if __name__ == "__main__":
    unittest.main()
