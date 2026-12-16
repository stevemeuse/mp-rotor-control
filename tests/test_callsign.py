import unittest

from rotor_control import callsign as cs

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
        self.assertEqual(cs.prefix_part("DL/W1AW"), "DL")
        self.assertEqual(cs.prefix_part("W1AW/DL"), "DL")
        self.assertEqual(cs.prefix_part("W1AW/P"), "W1AW")
        self.assertEqual(cs.prefix_part("W1AW/4"), "W1AW")
        self.assertIsNone(cs.prefix_part("W1AW/MM"))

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


class QrzRecordTests(unittest.TestCase):
    def test_record_has_every_field_and_the_subscription(self):
        rec = cs.qrz_record(QRZ_SUBSCRIBER)
        self.assertEqual((rec["call"], rec["grid"], rec["addr2"]), ("AA7BQ", "DM32af", "PHOENIX"))
        self.assertEqual(rec["_subexp"], "")
        self.assertEqual(cs.qrz_record(QRZ_NON_SUBSCRIBER)["_subexp"], "non-subscriber")
        self.assertIsNone(cs.qrz_record(QRZ_ERROR))


class FileTests(unittest.TestCase):
    def test_call3(self):
        db = cs.Call3("// comment\n2E0APZ,IO91,,,\nBADLINE\nW1AW,FN31PR,EME,,\nX1X,ZZ99,,,\n")
        self.assertEqual(db.lookup("2E0APZ").grid, "IO91")
        self.assertEqual(db.lookup("W1AW/P").grid, "FN31pr")       # portable: the home call
        self.assertIsNone(db.lookup("X1X"))                         # not a real grid
        self.assertIsNone(db.lookup("K1ABC"))

    def test_cty(self):
        db = cs.CtyDat(CTY)
        de = db.lookup("DL1ABC")
        self.assertEqual(de.country, "Fed. Rep. of Germany")
        self.assertEqual((de.lat, de.lon), (51.0, 10.0))           # cty.dat's west-positive flipped
        self.assertTrue(de.approximate)
        self.assertEqual(db.lookup("DL/W1AW").country, "Fed. Rep. of Germany")
        self.assertEqual(db.lookup("KL7ABC").country, "Alaska")    # longest prefix wins over K
        self.assertEqual(db.lookup("W1AW").country, "United States")
        special = db.lookup("W1AW/KL7")                            # =whole call with its own <lat/lon>
        self.assertEqual((special.country, special.lat, special.lon), ("Alaska", 64.8, -147.7))
        self.assertIsNone(db.lookup("W1AW/MM"))
        self.assertIsNone(db.lookup("9X1X"))




class NonInteractiveLookupTests(unittest.TestCase):
    def test_wsjtx_lookups_never_ask_for_a_password(self):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtCore import QCoreApplication, QEventLoop, QTimer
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
