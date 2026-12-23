import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication  # noqa: E402

from rotor_control import aurora  # noqa: E402
from rotor_control.app import MainWindow, kp_style  # noqa: E402
from rotor_control.settings import Settings  # noqa: E402

app = QApplication.instance() or QApplication([])


def row(when: str, kp) -> dict:
    return {"time_tag": when, "kp_index": 2, "estimated_kp": kp, "kp": "2P"}


class KpParseTests(unittest.TestCase):
    def test_newest_estimate(self):
        k = aurora.parse_kp(json.dumps([row("2026-12-23T16:46:00", 2.0),
                                        row("2026-12-23T16:47:00", 2.67)]).encode())
        self.assertEqual(k.value, 2.67)
        self.assertEqual(k.time, datetime(2026, 12, 23, 16, 47, tzinfo=timezone.utc))

    def test_skips_minutes_without_one(self):
        k = aurora.parse_kp(json.dumps([row("2026-12-23T16:45:00", 3.33), row("2026-12-23T16:46:00", None),
                                        row("2026-12-23T16:47:00", -1), {}, None]).encode())
        self.assertEqual(k.value, 3.33)

    def test_rejects_other_files(self):
        for bad in (b"", b"<html>", b"[]", b"{}", b"3", b"[1, 2]", b'[{"time_tag": "x", "estimated_kp": 2}]'):
            with self.assertRaises(ValueError):
                aurora.parse_kp(bad)

    def test_levels(self):
        now = datetime.now(timezone.utc)
        for value, level in ((0.0, 0), (2.33, 2), (2.67, 3), (4.33, 4), (4.67, 5),
                             (5.33, 5), (5.67, 6), (9.0, 9)):
            self.assertEqual(aurora.KpIndex(value, now).level(), level, value)

    def test_colours_by_level(self):
        styles = [kp_style(n) for n in range(10)]
        self.assertEqual(len(set(styles)), 4)
        self.assertEqual(len(set(styles[0:3])), 1)
        self.assertEqual(len(set(styles[3:5])), 1)
        self.assertEqual(len(set(styles[6:])), 1)


class KpLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        q = Settings.qsettings()
        q.clear()
        q.sync()
        Settings(grid="FN42la", auto_connect=False).save()
        cls.w = MainWindow()

    @classmethod
    def tearDownClass(cls):
        cls.w.close()
        cls.w.deleteLater()

    def setUp(self):
        for feed in (self.w.aurora, self.w.kp):       # no downloads
            p = mock.patch.object(feed, "fetch")
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.show, False)
        self.w.kp.latest, self.w.kp.error = None, ""

    def show(self, on: bool):
        self.w.settings.show_aurora = on
        self.w._apply_aurora(on)

    def test_follows_the_overlay(self):
        self.assertEqual(self.w.kp_label.text(), "")
        self.show(True)
        self.w.kp.fetch.assert_called_once()
        self.assertEqual(self.w.kp_label.text().strip(), "Kp = ?")
        self.w.kp.latest = k = aurora.KpIndex(6.0, datetime.now(timezone.utc))
        self.w.kp.updated.emit(k)
        self.assertEqual(self.w.kp_label.text().strip(), "Kp = 6.00")
        self.assertEqual(self.w.kp_label.styleSheet(), kp_style(6))
        self.show(False)
        self.assertEqual(self.w.kp_label.text(), "")
        self.assertEqual(self.w.kp_label.styleSheet(), "")      # no empty red block left behind

    def test_failed_refresh_keeps_a_recent_value_only(self):
        self.show(True)
        now = datetime.now(timezone.utc)
        self.w.kp.error = "no network"
        self.w.kp.latest = aurora.KpIndex(3.33, now - timedelta(minutes=20))
        self.w.kp.failed.emit("no network")
        self.assertEqual(self.w.kp_label.text().strip(), "Kp = 3.33")
        self.assertIn("no network", self.w.kp_label.toolTip())
        self.w.kp.latest = aurora.KpIndex(3.33, now - timedelta(hours=2))
        self.w.kp.failed.emit("no network")
        self.assertEqual(self.w.kp_label.text().strip(), "Kp = ?")
        self.assertIn("no network", self.w.kp_label.toolTip())
