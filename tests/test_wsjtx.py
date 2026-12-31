import os
import socket
import struct
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QCoreApplication, QEventLoop  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from rotor_control import wsjtx  # noqa: E402
from rotor_control.wsjtx import (Decode, HeardStations, Status, WsprDecode,  # noqa: E402
                                 call_and_grid, parse_datagram)

app = QApplication.instance() or QApplication([])


# --- a minimal QDataStream writer, following NetworkMessage.hpp -------------
def utf8(s):
    if s is None:
        return struct.pack(">I", 0xFFFFFFFF)
    b = s.encode()
    return struct.pack(">I", len(b)) + b


def header(kind, client="WSJT-X", schema=3):
    return struct.pack(">III", wsjtx.MAGIC, schema, kind) + utf8(client)


def status(dial_hz, mode="FT8", client="WSJT-X", dx_call="", dx_grid="", tx=False):
    return (header(1, client) + struct.pack(">Q", dial_hz) + utf8(mode) + utf8(dx_call) + utf8("-10")
            + utf8("FT8") + bytes([tx]) + b"\x00\x00" + struct.pack(">ii", 1500, 1500) + utf8("N1JFU")
            + utf8("FN42") + utf8(dx_grid) + b"\x00" + utf8("") + b"\x00\x00")


def decode(message, snr=-12, mode="~", low=False, client="WSJT-X"):
    return (header(2, client) + b"\x01" + struct.pack(">Iid", 43_215_000, snr, 0.2)
            + struct.pack(">I", 1200) + utf8(mode) + utf8(message) + bytes([low, 0]))


def wspr(call, grid, freq=14_097_050, snr=-22):
    return (header(10) + b"\x01" + struct.pack(">Iid", 1000, snr, 0.5) + struct.pack(">Qi", freq, 0)
            + utf8(call) + utf8(grid) + struct.pack(">i", 37) + b"\x00")


class ParseTests(unittest.TestCase):
    def test_decode(self):
        m = parse_datagram(decode("CQ K1ABC FN42", snr=-7))
        self.assertEqual(m, Decode("WSJT-X", True, -7, "~", "CQ K1ABC FN42", False, False,
                                   time_ms=43_215_000, delta_time=0.2, delta_hz=1200))

    def test_status_and_wspr(self):
        self.assertEqual(parse_datagram(status(14_074_000)), Status("WSJT-X", 14_074_000, "FT8"))
        self.assertEqual(parse_datagram(wspr("G4XYZ", "IO91wm")),
                         WsprDecode("WSJT-X", True, -22, 14_097_050, "G4XYZ", "IO91wm", False))

    def test_junk_is_ignored(self):
        good = decode("CQ K1ABC FN42")
        for bad in (b"", b"hello world", good[:-20], struct.pack(">I", 12345) + good[4:],
                    header(5) + b"\x00" * 30):                # QSO Logged: not used
            self.assertIsNone(parse_datagram(bad))

    def test_null_strings(self):
        msg = header(2, None) + b"\x01" + struct.pack(">IidI", 0, 0, 0.0, 0) + utf8(None) + utf8("x")
        self.assertEqual(parse_datagram(msg + b"\x00\x00").client, "")


class MessageTextTests(unittest.TestCase):
    def test_grids(self):
        cases = {
            "CQ K1ABC FN42": ("K1ABC", "FN42", True),
            "CQ DX K1ABC FN42": ("K1ABC", "FN42", True),
            "CQ POTA VE3XYZ/P FN03": ("VE3XYZ/P", "FN03", True),
            "W9XYZ K1ABC FN42": ("K1ABC", "FN42", False),
            "W9XYZ K1ABC R FN42": ("K1ABC", "FN42", False),
            "<PJ4/K1ABC> W9XYZ EN52": ("W9XYZ", "EN52", False),
            "QRZ G4ABC IO91": ("G4ABC", "IO91", True),
            "cq k1abc fn42 a1": ("K1ABC", "FN42", True),
        }
        for text, want in cases.items():
            self.assertEqual(call_and_grid(text), want, text)

    def test_no_grid(self):
        for text in ("W9XYZ K1ABC -12", "W9XYZ K1ABC R-05", "W9XYZ K1ABC RR73", "W9XYZ K1ABC RRR",
                     "W9XYZ K1ABC 73", "TNX FOR QSO 73", "CQ <...> FN42", "", "CQ"):
            self.assertIsNone(call_and_grid(text), text)


class HeardTests(unittest.TestCase):
    def test_status_labels_band_and_mode(self):
        h, bands = HeardStations(), {}
        h.handle(parse_datagram(status(7_074_000)), bands)
        spot = h.handle(parse_datagram(decode("CQ K1ABC FN42")), bands)
        self.assertEqual((spot.band, spot.mode, spot.cq), ("40m", "FT8", True))
        # without a status message the mode code is translated
        spot = HeardStations().handle(parse_datagram(decode("W1AW K2XYZ FN31", mode="+")), {})
        self.assertEqual((spot.band, spot.mode), ("", "FT4"))

    def test_low_confidence_is_skipped(self):
        self.assertIsNone(HeardStations().handle(parse_datagram(decode("CQ K1ABC FN42", low=True)), {}))

    def test_squares_group_calls_and_fade(self):
        h, now = HeardStations(fade_minutes=10), 1_000_000.0
        h.handle(parse_datagram(decode("CQ K1ABC FN42")), {}, now=now - 300)
        h.handle(parse_datagram(decode("W9XYZ K1DEF FN42")), {}, now=now - 60)
        h.handle(parse_datagram(wspr("G4XYZ", "IO91wm")), {}, now=now - 30)
        sq = h.squares(now)
        self.assertEqual(sorted(sq), ["FN42", "IO91"])
        self.assertEqual([s.call for s in sq["FN42"].spots], ["K1DEF", "K1ABC"])   # newest first
        self.assertTrue(sq["FN42"].cq)
        self.assertAlmostEqual(sq["FN42"].strength(now, h.fade_s), 0.9)
        self.assertFalse(h.expire(now))
        self.assertTrue(h.expire(now + 301))          # K1ABC is now 10 min + 1 s old
        self.assertEqual([s.call for s in h.squares(now + 301)["FN42"].spots], ["K1DEF"])

    def test_same_call_moves(self):
        h = HeardStations()
        h.handle(parse_datagram(decode("CQ K1ABC FN42")), {})
        h.handle(parse_datagram(decode("CQ K1ABC FN43")), {})
        self.assertEqual(list(h.squares()), ["FN43"])

    def test_bands(self):
        self.assertEqual(wsjtx.band_name(50_313_000), "6m")
        self.assertEqual(wsjtx.band_name(1_840_000), "160m")
        self.assertEqual(wsjtx.band_name(99_000_000), "")

    def test_multicast_check(self):
        self.assertTrue(wsjtx.is_multicast("239.255.0.1"))
        self.assertTrue(wsjtx.is_multicast("224.0.0.73"))
        for bad in ("127.0.0.1", "240.0.0.1", "239.255.0", "239.256.0.1", ""):
            self.assertFalse(wsjtx.is_multicast(bad), bad)


class ListenerTests(unittest.TestCase):
    def _free_port(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        return port

    def test_udp_round_trip(self):
        heard = HeardStations()
        lst = wsjtx.WsjtxListener(heard)
        port = self._free_port()
        self.assertTrue(lst.start(port), lst.state)
        got = []
        lst.spotted.connect(got.append)
        tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        tx.sendto(status(14_074_000), ("127.0.0.1", port))
        tx.sendto(decode("CQ JA1ABC PM95"), ("127.0.0.1", port))
        tx.sendto(b"not wsjt-x", ("127.0.0.1", port))
        tx.close()
        deadline = time.time() + 3
        while not got and time.time() < deadline:
            QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 50)
        lst.stop()
        self.assertEqual([(s.call, s.grid, s.band) for s in got], [("JA1ABC", "PM95", "20m")])
        self.assertFalse(lst.listening)


class MapPaintTests(unittest.TestCase):
    def test_views_paint_and_tooltip(self):
        from rotor_control import geo
        from rotor_control.mapview import WorldView
        from rotor_control.regions import REGIONS
        from rotor_control.regionview import RegionView
        h = HeardStations()
        h.handle(parse_datagram(decode("CQ K1ABC FN31")), {})
        h.handle(parse_datagram(decode("W1AW G4XYZ IO91")), {})
        for v in (WorldView(), RegionView(REGIONS[0])):
            v.resize(800, 700)
            v.set_location(*geo.grid_to_latlon("FN42la"))
            v.set_heard(h)
            items = v.heard_squares()
            self.assertEqual(len(items), 2)
            cq = next(i for i in items if i[0].grid == "FN31")
            other = next(i for i in items if i[0].grid == "IO91")
            self.assertGreater(cq[4].widthF(), other[4].widthF())   # CQ squares: bold outline
            self.assertGreater(cq[3].alpha(), other[3].alpha())
            v.grab()                                          # paints without errors
            tip = v.heard_tooltip(*geo.grid_to_latlon("FN31pr"))
            self.assertIn("K1ABC", tip)
            self.assertIn("CQ", tip)
            self.assertEqual(v.heard_tooltip(*geo.grid_to_latlon("FN42la")), "")

    def test_tx_square(self):
        from rotor_control import geo
        from rotor_control.basemap import TX_COLOR
        from rotor_control.mapview import WorldView
        from rotor_control.regions import REGIONS
        from rotor_control.regionview import RegionView
        h = HeardStations()
        h.handle(parse_datagram(decode("CQ K1ABC FN31")), {})
        for v in (WorldView(), RegionView(REGIONS[0])):
            v.resize(800, 700)
            v.set_location(*geo.grid_to_latlon("FN42la"))
            v.set_heard(h)
            self.assertEqual(v.tx_squares(), [])
            v.set_tx_target("K1ABC", "FN31")
            (_none, lon, lat, fill, pen), = v.tx_squares()
            self.assertEqual((lon, lat), (-74.0, 41.0))
            self.assertEqual(pen.color().rgb(), TX_COLOR.rgb())
            v.grab()
            self.assertIn("Transmitting to K1ABC", v.heard_tooltip(*geo.grid_to_latlon("FN31pr")))
            v.set_tx_target("JA1XYZ", "PM95")                 # a square nobody was heard in
            tip = v.heard_tooltip(*geo.grid_to_latlon("PM95"))
            self.assertIn("Transmitting to JA1XYZ", tip)
            self.assertIn("bearing", tip)
            v.set_tx_target("", "")
            self.assertEqual(v.tx_squares(), [])


if __name__ == "__main__":
    unittest.main()


class TxTargetTests(unittest.TestCase):
    def test_status_carries_tx_enabled(self):
        self.assertTrue(parse_datagram(status(14_074_000, tx=True)).tx_enabled)
        self.assertFalse(parse_datagram(status(14_074_000)).tx_enabled)

    def test_tx_target_follows_tx_enable_and_grid(self):
        lst = wsjtx.WsjtxListener(HeardStations())
        got = []
        lst.txChanged.connect(lambda *a: got.append(a))
        lst.feed(status(14_074_000, dx_call="K1ABC", dx_grid="FN31"))             # selected, Tx off
        lst.feed(status(14_074_000, dx_call="K1ABC", dx_grid="FN31pr", tx=True))  # calling him
        lst.feed(status(14_074_000, dx_call="K1ABC", dx_grid="FN31pr", tx=True))  # repeat: nothing
        lst.feed(status(14_074_000, dx_call="JA1XYZ", tx=True))                   # no grid yet
        lst.feed(status(14_074_000, dx_call="JA1XYZ", dx_grid="PM95", tx=True))
        lst.feed(status(7_074_000, dx_call="G4ABC", dx_grid="IO91", tx=True, client="JTDX"))
        lst.feed(status(7_074_000, dx_call="G4ABC", dx_grid="IO91", client="JTDX"))  # JTDX stops
        lst.feed(status(14_074_000, dx_call="JA1XYZ", dx_grid="PM95"))            # Tx off
        self.assertEqual(got, [("K1ABC", "FN31"), ("", ""), ("JA1XYZ", "PM95"), ("G4ABC", "IO91"),
                               ("JA1XYZ", "PM95"), ("", "")])

    def test_stop_clears_tx_target(self):
        lst = wsjtx.WsjtxListener(HeardStations())
        lst.feed(status(14_074_000, dx_call="K1ABC", dx_grid="FN31", tx=True))
        self.assertEqual(lst.tx_target, ("K1ABC", "FN31"))
        lst.stop()
        self.assertEqual(lst.tx_target, ("", ""))


class DxSelectionTests(unittest.TestCase):
    def test_status_carries_dx_call_and_grid(self):
        m = parse_datagram(status(14_074_000, dx_call="k1abc", dx_grid="FN31"))
        self.assertEqual((m.dx_call, m.dx_grid), ("K1ABC", "FN31"))

    def test_short_status_has_no_dx(self):
        short = header(1) + struct.pack(">Q", 14_074_000) + utf8("FT8")
        m = parse_datagram(short)
        self.assertEqual((m.mode, m.dx_call, m.dx_grid), ("FT8", "", ""))

    def test_listener_signals_changes_only(self):
        lst = wsjtx.WsjtxListener(HeardStations())
        got = []
        lst.dxSelected.connect(lambda *a: got.append(a))
        lst.feed(status(14_074_000, dx_call="K1ABC", dx_grid="FN31"))
        lst.feed(status(14_074_000, dx_call="K1ABC", dx_grid="FN31"))      # repeat: nothing
        lst.feed(status(14_074_000, dx_call="JA1XYZ", dx_grid=""))
        lst.feed(status(14_074_000, dx_call="JA1XYZ", dx_grid="PM95"))     # Lookup found the grid
        lst.feed(status(14_074_000, dx_call="G4ABC", dx_grid="IO91", client="JTDX"))
        lst.feed(status(14_074_000))                                       # cleared after the QSO
        self.assertEqual(got, [("WSJT-X", "K1ABC", "FN31"), ("WSJT-X", "JA1XYZ", ""),
                               ("WSJT-X", "JA1XYZ", "PM95"), ("JTDX", "G4ABC", "IO91"),
                               ("WSJT-X", "", "")])
        self.assertEqual(lst.current_dx, None)


class BandTests(unittest.TestCase):
    def test_bands_from_several_copies(self):
        def hb(client):
            return header(0, client) + struct.pack(">I", 3) + utf8("2.7.0") + utf8("")
        lst = wsjtx.WsjtxListener(HeardStations())
        changes = []
        lst.bandsChanged.connect(lambda: changes.append(1))
        self.assertEqual(parse_datagram(hb("JTDX")), wsjtx.Heartbeat("JTDX"))
        lst.feed(hb("WSJT-X"))                               # no band known yet: nothing
        self.assertEqual(lst.active_bands(900), [])
        lst.feed(status(14_074_000, client="WSJT-X"))
        lst.feed(status(50_313_000, client="WSJT-X - 6m"))
        lst.feed(status(7_074_000, client="JTDX"))
        lst.feed(decode("CQ K1ABC FN42", client="JTDX"))
        self.assertEqual(lst.active_bands(900), ["40m", "20m", "6m"])
        self.assertEqual(len(changes), 3)
        # 20 minutes on, only the 6m copy is still sending heartbeats
        later = time.time() + 1200
        lst.band_seen["6m"] = later
        self.assertEqual(lst.active_bands(900, now=later), ["6m"])
        lst.feed(hb("WSJT-X"))                               # a heartbeat brings 20m back
        self.assertEqual(lst.active_bands(900), ["20m", "6m"])


class SaveHeardTests(unittest.TestCase):
    def test_round_trip_skips_faded(self):
        now = time.time()
        h = HeardStations(15)
        h.add(wsjtx.Spot("K1ABC", "FN31", -10, "FT8", "20m", True, now - 60))
        h.add(wsjtx.Spot("OLD1", "EM10", -15, "FT8", "20m", False, now - 3600))
        h2 = HeardStations(15)
        self.assertEqual(h2.from_list(h.to_list(), now=now), 1)
        self.assertEqual(list(h2.squares(now)), ["FN31"])
        self.assertEqual(h2.from_list("junk"), 0)
        self.assertEqual(h2.from_list([{"call": "X"}]), 0)
