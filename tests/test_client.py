"""RotorClient against a fake rotctld on the network: polling, moves, stop, errors,
timeouts and reconnecting."""

import socketserver
import threading
import time
import unittest

import tests  # noqa: F401  (offscreen Qt, throwaway config folder)
from PyQt6.QtCore import QEventLoop, QTimer  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from rotor_control.hamlib import RotorClient  # noqa: E402

app = QApplication.instance() or QApplication([])

CAPS = "Caps dump for model: 1\nModel name:\tDummy\nMin Azimuth:\t-180.00\nMax Azimuth:\t180.00\n"


class FakeRotctld(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self):
        self.log: list[str] = []
        self.az = 42.5
        self.move_delay = 0.0          # seconds a +P takes to answer
        self.move_code = 0             # RPRT for +P
        self.silent: set[str] = set()  # commands never answered
        self.hang_up_after_pos = False
        self.connections = 0
        super().__init__(("127.0.0.1", 0), Handler)


class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        srv: FakeRotctld = self.server
        srv.connections += 1
        for raw in self.rfile:
            cmd = raw.decode().strip()
            srv.log.append(cmd)
            if cmd in srv.silent:
                continue
            if cmd == "+p":
                reply = f"get_pos:\nAzimuth: {srv.az:.2f}\nElevation: 0.00\nRPRT 0\n"
            elif cmd.startswith("+P "):
                time.sleep(srv.move_delay)
                srv.az = float(cmd.split()[1])
                reply = f"set_pos: {cmd[3:]}\nRPRT {srv.move_code}\n"
            elif cmd == "+\\dump_caps":
                reply = "dump_caps:\n" + CAPS + "RPRT 0\n"
            else:
                reply = f"{cmd[1:]}:\nRPRT 0\n"
            try:
                self.wfile.write(reply.encode())
            except OSError:
                return
            if cmd == "+p" and srv.hang_up_after_pos:
                srv.hang_up_after_pos = False
                return


def run_for(seconds: float) -> None:
    loop = QEventLoop()
    QTimer.singleShot(int(seconds * 1000), loop.quit)
    loop.exec()


def run_until(cond, seconds: float = 5.0) -> bool:
    deadline = time.monotonic() + seconds
    while not cond() and time.monotonic() < deadline:
        run_for(0.02)
    return cond()


class RotorClientTests(unittest.TestCase):
    def setUp(self):
        self.srv = FakeRotctld()
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.rotor = RotorClient()
        self.rotor.poll_ms = 100
        self.addCleanup(self.rotor.stop)
        self.positions: list[float] = []
        self.errors: list[str] = []
        self.links: list[bool] = []
        self.rotor.positionChanged.connect(lambda az, _el: self.positions.append(az))
        self.rotor.errorOccurred.connect(self.errors.append)
        self.rotor.connectedChanged.connect(self.links.append)

    def connect(self):
        self.rotor.start_network("127.0.0.1", self.srv.server_address[1])
        self.assertTrue(run_until(lambda: self.positions), "no position read")

    def test_connects_reads_caps_and_polls_position(self):
        self.connect()
        self.assertTrue(self.rotor.is_connected)
        self.assertEqual(self.links[0], True)
        self.assertEqual(self.srv.log[0], "+\\dump_caps")
        self.assertAlmostEqual(self.positions[0], 42.5)
        self.assertEqual((self.rotor.caps.min_az, self.rotor.caps.max_az), (-180.0, 180.0))
        n = len(self.positions)
        run_for(0.5)
        self.assertGreater(len(self.positions), n)        # keeps polling

    def test_move_uses_the_rotors_azimuth_range(self):
        self.connect()
        self.rotor.set_azimuth(270)
        self.assertTrue(run_until(lambda: any(c.startswith("+P ") for c in self.srv.log)))
        self.assertIn("+P -90.0 0", self.srv.log)

    def test_rapid_moves_send_only_the_latest(self):
        self.connect()
        self.srv.move_delay = 0.4
        self.rotor.set_azimuth(10)
        self.assertTrue(run_until(lambda: "+P 10.0 0" in self.srv.log))
        self.rotor.set_azimuth(20)
        self.rotor.set_azimuth(30)
        self.assertTrue(run_until(lambda: "+P 30.0 0" in self.srv.log))
        self.assertNotIn("+P 20.0 0", self.srv.log)

    def test_stop_jumps_ahead_of_a_queued_move(self):
        self.connect()
        self.srv.move_delay = 0.4
        self.rotor.set_azimuth(10)
        self.assertTrue(run_until(lambda: "+P 10.0 0" in self.srv.log))
        self.rotor.set_azimuth(50)
        self.rotor.stop_rotor()
        self.assertTrue(run_until(lambda: "+S" in self.srv.log))
        run_for(0.6)
        self.assertNotIn("+P 50.0 0", self.srv.log)      # stop cancels the move still queued

    def test_refused_move_is_reported(self):
        self.connect()
        self.srv.move_code = -1
        self.rotor.set_azimuth(90)
        self.assertTrue(run_until(lambda: self.errors))
        self.assertIn("Move failed", self.errors[0])
        self.assertIn("-1", self.errors[0])

    def test_reconnects_when_rotctld_hangs_up(self):
        self.rotor.RECONNECT_MS = 100
        self.rotor._reconnect.setInterval(100)
        self.srv.hang_up_after_pos = True
        self.connect()
        self.assertTrue(run_until(lambda: self.links.count(True) >= 2))
        self.assertIn(False, self.links)
        self.assertGreaterEqual(self.srv.connections, 2)

    def test_unanswered_command_drops_the_link_and_reconnects(self):
        self.connect()
        self.rotor.RECONNECT_MS = 100
        self.rotor._reconnect.setInterval(100)
        self.rotor.DEAD_MS = 300
        self.srv.move_delay = 0
        self.srv.silent.add("+P 77.0 0")
        self.rotor.set_azimuth(77)
        self.assertTrue(run_until(lambda: self.errors))
        self.assertIn("'move'", self.errors[0])
        self.assertTrue(run_until(lambda: self.links.count(True) >= 2))

    def test_stop_disconnects(self):
        self.connect()
        self.rotor.stop()
        self.assertFalse(self.rotor.is_connected)
        self.assertEqual(self.links[-1], False)
        n = len(self.srv.log)
        run_for(0.4)
        self.assertEqual(len(self.srv.log), n)             # no more polling


if __name__ == "__main__":
    unittest.main()
