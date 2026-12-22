import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from rotor_control.qrzwindow import QrzWindow  # noqa: E402

app = QApplication.instance() or QApplication([])

REC = {"call": "AA7BQ", "fname": "FRED L", "name": "LLOYD", "addr2": "PHOENIX", "state": "AZ",
       "country": "United States", "grid": "DM32af", "lat": "34.23", "lon": "-112.34", "cqzone": "3",
       "lotw": "1", "eqsl": "0", "_subexp": ""}


class QrzWindowTests(unittest.TestCase):
    def cards(self, w):
        return {w._grid.itemAt(i).widget().layout().itemAt(0).widget().text()
                for i in range(w._grid.count())}

    def test_record_fills_header_and_cards(self):
        w = QrzWindow()
        w.show_record(REC, station=(42.5, -71.0), units="mi")
        self.assertEqual(w.call.text(), "AA7BQ")
        self.assertEqual(w.name.text(), "FRED L LLOYD")
        self.assertIn("PHOENIX, AZ", w.address.text())
        self.assertTrue({"GRID", "BEARING", "DISTANCE", "CQ ZONE", "QSL"} <= self.cards(w))
        self.assertEqual(w.photo.text(), "")                # the default silhouette instead
        self.assertFalse(w.photo.pixmap().isNull())
        self.assertEqual(w.photo.toolTip(), "No photo on QRZ.com")

    def test_nickname_is_shown_once(self):
        w = QrzWindow()
        rec = {"call": "K1ABC", "fname": "Robert", "name": "Smith", "nickname": "Bob"}
        w.show_record(rec | {"name_fmt": 'Robert "Bob" Smith'})
        self.assertEqual(w.name.text(), 'Robert "Bob" Smith')
        w.show_record(rec)                                  # no formatted name from QRZ
        self.assertEqual(w.name.text(), 'Robert "Bob" Smith')

    def test_next_record_replaces_the_last(self):
        w = QrzWindow()
        w.show_record(REC)
        w.show_record({"call": "K1ABC", "country": "United States", "_subexp": "non-subscriber"})
        self.assertEqual(self.cards(w), set())
        self.assertIn("no XML subscription", w.note.text())

    def test_error(self):
        w = QrzWindow()
        w.show_record(None, "Not found: ZZ9ZZ", "ZZ9ZZ")
        self.assertEqual(w.call.text(), "ZZ9ZZ")
        self.assertIn("Not found", w.note.text())


if __name__ == "__main__":
    unittest.main()
