import unittest
from pathlib import Path

from PyQt6.QtCore import QCoreApplication, QEventLoop, QTimer

from rotor_control import callsign as cs
from rotor_control.cty import CtyDat, prefix_part
from rotor_control.settings import Settings

QRZ_LOGIN = b"""<?xml version="1.0" encoding="utf-8" ?>
<QRZDatabase version="1.36" xmlns="http://xmldata.qrz.com">
<Session><Key>2331uf894c4bd29f3923f3bacf02c532d7bd9</Key><Count>123</Count>
<SubExp>Wed Jan 1 12:34:03 2027</SubExp><GMTime>Sun Aug 16 03:51:47 2026</GMTime></Session>
</QRZDatabase>"""

QRZ_SUBSCRIBER = b"""<?xml version="1.0" encoding="utf-8" ?>
<QRZDatabase version="1.36" xmlns="http://xmldata.qrz.com">
<Callsign><call>AA7BQ</call><fname>FRED L</fname><name>LLOYD</name><addr2>PHOENIX</addr2>
<state>AZ</state><country>United States</country><lat>34.23456</lat><lon>-112.34356</lon>
<grid>DM32af</grid></Callsign>
<Session><Key>2331uf894c4bd29f3923f3bacf02c532d7bd9</Key></Session>
</QRZDatabase>"""

QRZ_NON_SUBSCRIBER = b"""<?xml version="1.0" encoding="utf-8" ?>
<QRZDatabase version="1.36" xmlns="http://xmldata.qrz.com">
<Callsign><call>AA7BQ</call><fname>FRED L</fname><name>LLOYD</name>
<country>United States</country></Callsign>
<Session><Key>abc</Key><SubExp>non-subscriber</SubExp></Session>
</QRZDatabase>"""

QRZ_ERROR = b"""<?xml version="1.0" encoding="utf-8" ?>
<QRZDatabase version="1.36" xmlns="http://xmldata.qrz.com">
<Session><Error>Username/password incorrect </Error></Session>
</QRZDatabase>"""

HAMQTH = b"""<?xml version="1.0"?>
<HamQTH version="2.8" xmlns="https://www.hamqth.com">
<search><callsign>ok7mt</callsign><nick>Petr</nick><qth>Neratovice</qth><country>Czech Republic</country>
<grid>jo70fh</grid><latitude>50.25</latitude><longitude>14.50</longitude></search>
</HamQTH>"""

HAMQTH_NOT_FOUND = b"""<?xml version="1.0"?>
<HamQTH version="2.8" xmlns="https://www.hamqth.com">
<session><error>Callsign not found</error></session>
</HamQTH>"""

CALLOOK = b"""{"status": "VALID", "current": {"callsign": "W1AW"}, "name": "ARRL HQ OPERATORS CLUB",
 "address": {"line1": "225 MAIN ST", "line2": "NEWINGTON, CT 06111"},
 "location": {"latitude": "41.714707", "longitude": "-72.728411", "gridsquare": "FN31pr"}}"""

HAMDB = b"""{"hamdb":{"version":"1","callsign":{"call":"VE3XYZ","class":"","expires":"","status":"",
 "grid":"FN25dj","lat":"45.4","lon":"-75.7","fname":"Alex Q.","mi":"","name":"Sample",
 "suffix":"","addr1":"1 Example St","addr2":"Ottawa","state":"ON","zip":"K1A0A1","country":"Canada"},
 "messages":{"status":"OK"}}}"""

HAMDB_NOT_FOUND = b"""{"hamdb":{"version":"1","callsign":{"call":"NOT_FOUND","grid":"NOT_FOUND",
 "lat":"NOT_FOUND","lon":"NOT_FOUND","fname":"NOT_FOUND","name":"NOT_FOUND","addr2":"NOT_FOUND",
 "state":"NOT_FOUND","country":"NOT_FOUND"},"messages":{"status":"NOT_FOUND"}}}"""

CTY = """Fed. Rep. of Germany:     14:  28:  EU:   51.00:   -10.00:    -1.0:  DL:
    DA,DB,DC,DD,DE,DF,DG,DH,DI,DJ,DK,DL,DM,DN,DO,DP,DQ,DR,Y2,=DA0BHV/LGT;
United States:            05:  08:  NA:   37.60:    91.87:     5.0:  K:
    AA,AB,K,N,W,=KL4RL(4),AA0(4)[7];
Alaska:                   01:  01:  NA:   61.40:   148.87:     8.0:  KL:
    AL,KL,NL,WL,=W1AW/KL7<64.80/147.70>;
"""


class CallTests(unittest.TestCase):
    def test_home_call_and_prefix(self):
        self.assertEqual(cs.home_call("DL/W1AW"), "W1AW")
        self.assertEqual(cs.home_call("W1AW/P"), "W1AW")
        self.assertEqual(prefix_part("DL/W1AW"), "DL")
        self.assertEqual(prefix_part("W1AW/DL"), "DL")
        self.assertEqual(prefix_part("W1AW/P"), "W1AW")
        self.assertEqual(prefix_part("W1AW/4"), "W1AW")
        self.assertIsNone(prefix_part("W1AW/MM"))

    def test_plausible(self):
        self.assertTrue(cs.is_plausible_call("W1AW"))
        self.assertTrue(cs.is_plausible_call("VP2E/W1ABC"))
        self.assertFalse(cs.is_plausible_call("HELLO"))
        self.assertFalse(cs.is_plausible_call(""))

    def test_looks_us(self):
        for call, us in (("W1AW", True), ("KH6ABC", True), ("AA1A", True), ("AM1A", False),
                         ("DL1ABC", False), ("N1ABC/4", True)):
            self.assertEqual(cs.looks_us(call), us, call)


class ParserTests(unittest.TestCase):
    def test_qrz_login(self):
        key, err, info = cs.parse_qrz(QRZ_LOGIN)
        self.assertEqual(key, "2331uf894c4bd29f3923f3bacf02c532d7bd9")
        self.assertEqual((err, info), ("", None))

    def test_qrz_subscriber_has_grid(self):
        _, _, info = cs.parse_qrz(QRZ_SUBSCRIBER)
        self.assertEqual((info.call, info.grid, info.name, info.qth),
                         ("AA7BQ", "DM32af", "FRED L LLOYD", "PHOENIX, AZ"))
        self.assertAlmostEqual(info.lat, 34.23456)

    def test_qrz_non_subscriber_has_no_grid(self):
        _, _, info = cs.parse_qrz(QRZ_NON_SUBSCRIBER)
        self.assertEqual(info.grid, "")
        self.assertEqual(info.country, "United States")

    def test_qrz_error(self):
        key, err, info = cs.parse_qrz(QRZ_ERROR)
        self.assertEqual((key, info), ("", None))
        self.assertIn("incorrect", err)

    def test_hamqth(self):
        _, _, info = cs.parse_hamqth(HAMQTH)
        self.assertEqual((info.call, info.grid, info.qth), ("OK7MT", "JO70fh", "Neratovice"))
        _, err, info = cs.parse_hamqth(HAMQTH_NOT_FOUND)
        self.assertIsNone(info)
        self.assertEqual(err, "Callsign not found")

    def test_callook(self):
        info = cs.parse_callook(CALLOOK)
        self.assertEqual((info.call, info.grid, info.qth), ("W1AW", "FN31pr", "NEWINGTON, CT"))
        self.assertIsNone(cs.parse_callook(b'{"status": "INVALID"}'))

    def test_hamdb(self):
        info = cs.parse_hamdb(HAMDB)
        self.assertEqual((info.call, info.grid, info.name, info.qth, info.country, info.source),
                         ("VE3XYZ", "FN25dj", "Alex Q. Sample", "Ottawa, ON", "Canada", "HamDB.org"))
        self.assertIsNone(cs.parse_hamdb(HAMDB_NOT_FOUND))
        self.assertIsNone(cs.parse_hamdb(b"[]"))


class HamdbLookupTests(unittest.TestCase):
    def run_lookup(self, call, replies, **sources):
        """Look `call` up with canned replies ({part of the URL: body}); -> (URLs, info, notes)."""
        app = QCoreApplication.instance() or QCoreApplication([])  # noqa: F841
        lk = cs.CallsignLookup(lambda *a: None)
        lk.sources = cs.Sources(use_cty=False, **sources)
        urls, got = [], []

        def get(url, job, name, handle):
            urls.append(url.toString())
            handle(next(body for part, body in replies.items() if part in urls[-1]))
        lk._get = get
        loop = QEventLoop()
        lk.finished.connect(lambda rid, info, notes: (got.append((info, notes)), loop.quit()))
        lk.lookup(call)
        QTimer.singleShot(2000, loop.quit)
        loop.exec()
        return urls, *got[0]

    def test_off_by_default(self):
        self.assertFalse(cs.Sources().use_hamdb)
        self.assertFalse(Settings().use_hamdb)
        self.assertEqual(self.run_lookup("VE3XYZ", {})[0], [])

    def test_looks_up_the_home_call(self):
        urls, info, _ = self.run_lookup("VE3XYZ/P", {"hamdb": HAMDB}, use_hamdb=True)
        self.assertEqual(urls, ["https://api.hamdb.org/v1/VE3XYZ/json/mp-rotor-control"])
        self.assertEqual(info.grid, "FN25dj")

    def test_only_asked_when_callook_does_not_know(self):
        urls, info, _ = self.run_lookup("W1AW", {"callook": CALLOOK}, use_hamdb=True)
        self.assertEqual((len(urls), info.source), (1, "Callook.info"))
        urls, info, notes = self.run_lookup(
            "W1AW", {"callook": b'{"status": "INVALID"}', "hamdb": HAMDB_NOT_FOUND}, use_hamdb=True)
        self.assertEqual((len(urls), info), (2, None))
        self.assertIn("HamDB.org: not found", notes)


class FirstSourceTests(unittest.TestCase):
    """Sources.first, and the QRZ.com record when another source answers first."""

    def run_lookup(self, replies, qrz_details=False, **sources):
        """-> the events in order: ("ask", source), ("rec", source, call, error) and
        ("found", source, pending)."""
        app = QCoreApplication.instance() or QCoreApplication([])  # noqa: F841
        lk = cs.CallsignLookup(lambda *a: "secret")
        lk._keys["qrz"] = "key"
        lk.sources = cs.Sources(qrz_user="me", use_cty=False, use_hamdb=True, **sources)
        events = []

        def get(url, job, name, handle):
            events.append(("ask", name))
            body = replies[name]
            if body is None:
                lk._fail(job, name, "timed out")
            else:
                handle(body)
        lk._get = get
        lk.finished.connect(lambda rid, info, notes: events.append(
            ("found", info and info.source, lk.qrz_pending(rid))))
        lk.record.connect(lambda rid, source, rec, err: events.append(
            ("rec", source, rec and rec["call"], err)))
        loop = QEventLoop()
        lk.lookup("W1AW", qrz_details=qrz_details)
        QTimer.singleShot(50, loop.quit)
        loop.exec()
        return events

    def test_usual_order(self):
        self.assertEqual(self.run_lookup({"QRZ.com": QRZ_SUBSCRIBER}, qrz_details=True),
                         [("ask", "QRZ.com"), ("rec", "QRZ.com", "AA7BQ", ""), ("found", "QRZ.com", False)])

    def test_chosen_source_goes_first(self):
        self.assertEqual(self.run_lookup({"HamDB.org": HAMDB}, first="hamdb"),
                         [("ask", "HamDB.org"), ("rec", "HamDB.org", "VE3XYZ", ""),
                          ("found", "HamDB.org", False)])

    def test_the_others_follow_in_order(self):
        events = self.run_lookup({"HamDB.org": HAMDB_NOT_FOUND, "QRZ.com": QRZ_NON_SUBSCRIBER,
                                  "Callook.info": CALLOOK}, first="hamdb", qrz_details=True)
        self.assertEqual([e[1] for e in events if e[0] == "ask"], ["HamDB.org", "QRZ.com", "Callook.info"])
        self.assertEqual(events[-1], ("found", "Callook.info", False))

    def test_a_source_that_is_off_is_not_used(self):
        events = self.run_lookup({"QRZ.com": QRZ_SUBSCRIBER}, first="hamqth")
        self.assertEqual(events[0], ("ask", "QRZ.com"))

    def test_qrz_details_follow_the_answer(self):
        self.assertEqual(self.run_lookup({"HamDB.org": HAMDB, "QRZ.com": QRZ_SUBSCRIBER},
                                         first="hamdb", qrz_details=True),
                         [("ask", "HamDB.org"), ("rec", "HamDB.org", "VE3XYZ", ""),
                          ("found", "HamDB.org", True), ("ask", "QRZ.com"), ("rec", "QRZ.com", "AA7BQ", "")])

    def test_qrz_details_report_a_network_error(self):
        events = self.run_lookup({"HamDB.org": HAMDB, "QRZ.com": None}, first="hamdb", qrz_details=True)
        self.assertEqual(events[-1], ("rec", "QRZ.com", None, "timed out"))
        self.assertEqual(sum(e[0] == "found" for e in events), 1)


class QrzRecordTests(unittest.TestCase):
    def test_record_has_every_field_and_the_subscription(self):
        rec = cs.qrz_record(QRZ_SUBSCRIBER)
        self.assertEqual((rec["call"], rec["grid"], rec["addr2"]), ("AA7BQ", "DM32af", "PHOENIX"))
        self.assertEqual(rec["_subexp"], "")
        self.assertEqual(cs.qrz_record(QRZ_NON_SUBSCRIBER)["_subexp"], "non-subscriber")
        self.assertIsNone(cs.qrz_record(QRZ_ERROR))


class OtherRecordTests(unittest.TestCase):
    """The other services' replies under QRZ.com's field names."""

    def test_hamdb(self):
        rec = cs.hamdb_record(HAMDB)
        self.assertEqual((rec["name"], rec["addr1"], rec["zip"], rec["grid"]),
                         ("Alex Q. Sample", "1 Example St", "K1A0A1", "FN25dj"))
        self.assertNotIn("expdate", rec)
        us = HAMDB.replace(b"Canada", b"United States").replace(b'"class":""', b'"class":"G"')
        us = us.replace(b'"status":""', b'"status":"A"').replace(b'"expires":""', b'"expires":"02/26/2031"')
        rec = cs.hamdb_record(us)
        self.assertEqual((rec["class"], rec["status"], rec["expdate"]), ("General", "Active", "2031-02-26"))
        self.assertIsNone(cs.hamdb_record(HAMDB_NOT_FOUND))

    def test_callook(self):
        rec = cs.callook_record(CALLOOK)
        self.assertEqual((rec["addr1"], rec["addr2"], rec["state"], rec["zip"]),
                         ("225 MAIN ST", "NEWINGTON", "CT", "06111"))
        self.assertIsNone(cs.callook_record(b'{"status": "INVALID"}'))

    def test_hamqth(self):
        rec = cs.hamqth_record(HAMQTH)
        self.assertEqual((rec["call"], rec["name_fmt"], rec["addr2"], rec["grid"]),
                         ("OK7MT", "Petr", "Neratovice", "JO70fh"))
        ahead = HAMQTH.replace(
            b"</search>", b"<utc_offset>-1</utc_offset><lotw>?</lotw><eqsl>Y</eqsl></search>")
        rec = cs.hamqth_record(ahead)
        self.assertEqual((rec["gmtoffset"], rec["eqsl"]), ("+1", "1"))
        self.assertNotIn("lotw", rec)
        self.assertIsNone(cs.hamqth_record(HAMQTH_NOT_FOUND))

    def test_a_country_is_not_a_grid_square(self):
        rec = cs.info_record(cs.country_info("DL1ABC", CtyDat(CTY).lookup("DL1ABC")))
        self.assertEqual((rec["country"], rec["geoloc"]), ("Fed. Rep. of Germany", "dxcc"))
        self.assertNotIn("grid", rec)


class FileTests(unittest.TestCase):
    def test_call3(self):
        db = cs.Call3("// comment\n2E0APZ,IO91,,,\nBADLINE\nW1AW,FN31PR,EME,,\nX1X,ZZ99,,,\n")
        self.assertEqual(db.lookup("2E0APZ").grid, "IO91")
        self.assertEqual(db.lookup("W1AW/P").grid, "FN31pr")       # portable: the home call
        self.assertIsNone(db.lookup("X1X"))                         # not a real grid
        self.assertIsNone(db.lookup("K1ABC"))

    def test_cty(self):
        db = CtyDat(CTY)
        de = db.lookup("DL1ABC")
        self.assertEqual(de.name, "Fed. Rep. of Germany")
        self.assertEqual((de.lat, de.lon), (51.0, 10.0))           # cty.dat's west-positive flipped
        info = cs.country_info("DL1ABC", de)
        self.assertTrue(info.approximate)
        self.assertEqual((info.call, info.country, info.source, info.grid),
                         ("DL1ABC", "Fed. Rep. of Germany", "cty.dat", "JO51"))
        self.assertEqual(db.lookup("DL/W1AW").name, "Fed. Rep. of Germany")
        self.assertEqual(db.lookup("KL7ABC").name, "Alaska")    # longest prefix wins over K
        self.assertEqual(db.lookup("W1AW").name, "United States")
        special = db.lookup("W1AW/KL7")                            # =whole call with its own <lat/lon>
        self.assertEqual((special.name, special.lat, special.lon), ("Alaska", 64.8, -147.7))
        self.assertIsNone(db.lookup("W1AW/MM"))
        self.assertIsNone(db.lookup("9X1X"))


class CountryLookupTests(unittest.TestCase):
    """cty.dat as the last source, through the whole chain."""

    def run_lookup(self, call, db):
        app = QCoreApplication.instance() or QCoreApplication([])  # noqa: F841
        lk = cs.CallsignLookup(lambda *a: None)
        asked = []
        lk.cty.load = lambda: db is not None
        lk.cty.refresh = lambda force=False: asked.append(force)
        lk.cty._db = db
        lk.sources = cs.Sources(use_callook=False, use_hamdb=False, use_cty=True)
        got, loop = [], QEventLoop()
        lk.finished.connect(lambda rid, info, notes: (got.append((info, notes)), loop.quit()))
        lk.lookup(call)
        QTimer.singleShot(2000, loop.quit)
        loop.exec()
        return *got[0], asked

    def test_country_is_the_answer(self):
        info, _, asked = self.run_lookup("DL1ABC", CtyDat(CTY))
        self.assertEqual((info.country, info.lat, info.lon, info.approximate),
                         ("Fed. Rep. of Germany", 51.0, 10.0, True))
        self.assertEqual(asked, [])

    def test_unknown_prefix(self):
        info, notes, _ = self.run_lookup("9X1X", CtyDat(CTY))
        self.assertIsNone(info)
        self.assertIn("no country for that prefix", notes)

    def test_no_file_yet_downloads_one(self):
        info, notes, asked = self.run_lookup("DL1ABC", None)
        self.assertIsNone(info)
        self.assertIn("downloading", notes)
        self.assertEqual(asked, [False])

    def test_us_kg4_calls_are_not_guantanamo_bay(self):
        db = CtyDat(CTY + "Guantanamo Bay: 08: 11: NA: 20.00: 75.00: 5.0: KG4:\n    KG4;\n")
        self.assertEqual(self.run_lookup("KG4ABC", db)[0].country, "United States")
        self.assertEqual(self.run_lookup("KG4AB", db)[0].country, "Guantanamo Bay")


class SetupCountryFileTests(unittest.TestCase):
    def test_update_now_says_how_it_went(self):
        from PyQt6.QtWidgets import QApplication, QWidget

        from rotor_control.setup_dialog import SetupDialog
        app = QApplication.instance() or QApplication([])  # noqa: F841
        parent = QWidget()
        parent.callsigns = cs.CallsignLookup(lambda *a: None, parent)
        cty, asked = parent.callsigns.cty, []
        cty.refresh = lambda force=False: asked.append(force)
        dlg = SetupDialog(Settings(), parent)
        dlg.cty_update.click()
        self.assertEqual(asked, [True])
        self.assertIn("Downloading", dlg.cty_info.text())
        cty.failed.emit("Could not download the country file: no network")
        self.assertIn("no network", dlg.cty_info.text())
        cty._loaded = (Path(__file__), 0.0)
        cty.updated.emit()
        self.assertIn(f"Using {Path(__file__)}", dlg.cty_info.text())


class NonInteractiveLookupTests(unittest.TestCase):
    def test_wsjtx_lookups_never_ask_for_a_password(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QCoreApplication.instance() or QCoreApplication([])  # noqa: F841
        asked = []
        lk = cs.CallsignLookup(lambda service, user, interactive: asked.append(interactive) or None)
        lk.sources = cs.Sources(qrz_user="someone", use_callook=False, use_cty=False)
        got = []
        loop = QEventLoop()
        lk.finished.connect(lambda rid, info, notes: (got.append(notes), loop.quit()))
        lk.lookup("W1AW", interactive=False)
        QTimer.singleShot(2000, loop.quit)
        loop.exec()
        self.assertEqual(asked, [False])
        self.assertIn("skipped, no saved password", got[0])


if __name__ == "__main__":
    unittest.main()
