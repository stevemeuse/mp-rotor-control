"""Hamlib integration.

The program always talks to the rotor through the rotctld TCP protocol:

* Serial mode  - we launch a private ``rotctld`` bound to 127.0.0.1 with the
  chosen model / serial device / baud rate and connect to it.
* Network mode - we connect to an existing ``rotctld`` (local or remote).

The list of supported controllers comes straight from the installed Hamlib
(``rotctl --list``), so it always matches the user's Hamlib version.
"""

from __future__ import annotations

import re
import shutil
import socket
import subprocess
from collections import deque
from dataclasses import dataclass
from functools import lru_cache

from PyQt6.QtCore import QObject, QProcess, QTimer, pyqtSignal
from PyQt6.QtNetwork import QAbstractSocket, QTcpSocket

DEFAULT_ROTCTLD_PORT = 4533
DUMMY_MODEL = 1          # Hamlib's simulated rotor: needs no serial device


@dataclass(frozen=True)
class RotorModel:
    number: int
    manufacturer: str
    model: str
    status: str

    @property
    def label(self) -> str:
        return f"{self.manufacturer} {self.model}  (#{self.number}, {self.status})"


@dataclass
class ModelCaps:
    min_az: float = 0.0
    max_az: float = 360.0
    min_baud: int | None = None
    max_baud: int | None = None


def hamlib_available() -> bool:
    return shutil.which("rotctl") is not None and shutil.which("rotctld") is not None


def hamlib_version() -> str:
    try:
        out = subprocess.run(["rotctl", "--version"], capture_output=True, text=True, timeout=5).stdout
        return out.splitlines()[0].strip() if out else "unknown"
    except (OSError, subprocess.SubprocessError):
        return "not installed"


@lru_cache(maxsize=1)
def list_rotor_models() -> list[RotorModel]:
    """Parse ``rotctl -l``. Columns are fixed-width-ish; parse defensively."""
    try:
        out = subprocess.run(["rotctl", "-l"], capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    lines = out.splitlines()
    if not lines:
        return []
    header = lines[0]
    # Use header column offsets: "Rot #  Mfg   Model   Version   Status   Macro"
    try:
        c_mfg = header.index("Mfg")
        c_model = header.index("Model")
        c_ver = header.index("Version")
        c_status = header.index("Status")
        c_macro = header.index("Macro")
    except ValueError:
        return []
    models: list[RotorModel] = []
    for line in lines[1:]:
        m = re.match(r"\s*(\d+)", line)
        if not m:
            continue
        models.append(RotorModel(
            number=int(m.group(1)),
            manufacturer=line[c_mfg:c_model].strip(),
            model=line[c_model:c_ver].strip(),
            status=line[c_status:c_macro].strip(),
        ))
    return models


@lru_cache(maxsize=256)
def model_caps(number: int) -> ModelCaps:
    """Read azimuth limits and serial speed range from ``rotctl -m N -u``."""
    caps = ModelCaps()
    try:
        out = subprocess.run(["rotctl", "-m", str(number), "-u"],
                             capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return caps
    caps_from_dump(out, caps)
    return caps


def caps_from_dump(text: str, caps: ModelCaps | None = None) -> ModelCaps:
    caps = caps or ModelCaps()
    if m := re.search(r"Min Azimuth:\s*(-?[\d.]+)", text):
        caps.min_az = float(m.group(1))
    if m := re.search(r"Max Azimuth:\s*(-?[\d.]+)", text):
        caps.max_az = float(m.group(1))
    if m := re.search(r"Serial speed:\s*(\d+)\.\.(\d+)", text):
        caps.min_baud, caps.max_baud = int(m.group(1)), int(m.group(2))
    return caps


def azimuth_for_rotor(bearing: float, caps: ModelCaps) -> float:
    """Map a 0-360 compass bearing into the rotor's accepted azimuth range."""
    b = bearing % 360.0
    for candidate in (b, b - 360.0, b + 360.0):
        if caps.min_az <= candidate <= caps.max_az:
            return candidate
    # e.g. 359.95 on a 0..359.9 rotor: clamp to the nearest limit
    return min(max(b, caps.min_az), caps.max_az)


def free_local_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class RotorClient(QObject):
    """Asynchronous rotctld client with optional managed rotctld process.

    Commands use Hamlib's extended response protocol (``+`` prefix) so every
    reply is terminated by an ``RPRT n`` line, which makes framing trivial.
    """

    connectedChanged = pyqtSignal(bool)
    positionChanged = pyqtSignal(float, float)  # azimuth, elevation
    statusMessage = pyqtSignal(str)
    errorOccurred = pyqtSignal(str)

    POLL_MS = 1000
    CMD_TIMEOUT_MS = 6000
    RECONNECT_MS = 3000

    def __init__(self, parent=None):
        super().__init__(parent)
        self._sock = QTcpSocket(self)
        self._sock.connected.connect(self._on_connected)
        self._sock.disconnected.connect(self._on_disconnected)
        self._sock.readyRead.connect(self._on_ready_read)
        self._sock.errorOccurred.connect(self._on_socket_error)

        self._proc: QProcess | None = None
        self._proc_log = ""
        self._host = "127.0.0.1"
        self._port = DEFAULT_ROTCTLD_PORT
        self._want_connected = False
        self._connected = False

        self._queue: deque[tuple[str, str]] = deque()  # (kind, command line)
        self._inflight: tuple[str, str] | None = None
        self._buf = b""
        self._reply: list[str] = []

        self.caps = ModelCaps()
        self.description = ""

        self._poll = QTimer(self, interval=self.POLL_MS, timeout=self._queue_poll)
        self._cmd_timer = QTimer(self, singleShot=True, interval=self.CMD_TIMEOUT_MS,
                                 timeout=self._on_cmd_timeout)
        self._reconnect = QTimer(self, singleShot=True, interval=self.RECONNECT_MS,
                                 timeout=self._try_connect)

    # ------------------------------------------------------------------ API
    @property
    def is_connected(self) -> bool:
        return self._connected

    def start_serial(self, model: int, device: str, baud: int):
        """Launch a private rotctld for a locally attached controller."""
        self.stop()
        if not hamlib_available():
            self.errorOccurred.emit("Hamlib's rotctld was not found. Install the hamlib "
                                    "utilities package (e.g. 'libhamlib-utils' or 'hamlib').")
            return
        self.caps = model_caps(model)
        port = free_local_port()
        self._proc = QProcess(self)
        self._proc_log = ""
        self._proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self._proc.readyReadStandardOutput.connect(self._on_proc_output)
        self._proc.finished.connect(self._on_proc_finished)
        if model == DUMMY_MODEL:   # simulated: never touch a real port
            args = ["-m", str(model), "-T", "127.0.0.1", "-t", str(port)]
            self.description = "Hamlib dummy rotor (simulation)"
        else:
            args = ["-m", str(model), "-r", device, "-s", str(baud), "-T", "127.0.0.1", "-t", str(port)]
            self.description = f"model {model} on {device} @ {baud}"
        self.statusMessage.emit("Starting rotctld " + " ".join(args))
        self._proc.start("rotctld", args)
        self._begin("127.0.0.1", port, initial_delay_ms=500)

    def start_network(self, host: str, port: int):
        """Connect to an already running rotctld."""
        self.stop()
        self.caps = ModelCaps(0.0, 360.0)
        self.description = f"rotctld at {host}:{port}"
        self._begin(host, port)

    def stop(self):
        self._want_connected = False
        self._poll.stop()
        self._reconnect.stop()
        self._cmd_timer.stop()
        self._queue.clear()
        self._inflight = None
        if self._sock.state() != QAbstractSocket.SocketState.UnconnectedState:
            self._sock.abort()
        if self._proc is not None:
            proc, self._proc = self._proc, None
            proc.finished.disconnect(self._on_proc_finished)
            proc.terminate()
            if not proc.waitForFinished(1500):
                proc.kill()
                proc.waitForFinished(1000)
            proc.deleteLater()
        self._set_connected(False)

    def set_azimuth(self, bearing: float):
        """Point the antenna at a compass bearing (degrees true)."""
        az = azimuth_for_rotor(bearing, self.caps)
        # Replace any queued-but-unsent move so rapid clicks don't pile up.
        self._queue = deque(c for c in self._queue if c[0] != "move")
        self._queue.append(("move", f"+P {az:.1f} 0"))
        self._pump()

    def stop_rotor(self):
        self._queue = deque(c for c in self._queue if c[0] != "move")
        self._queue.appendleft(("stop", "+S"))
        self._pump()

    # ------------------------------------------------------------ internals
    def _begin(self, host: str, port: int, initial_delay_ms: int = 0):
        self._host, self._port = host, port
        self._want_connected = True
        self._reconnect.start(initial_delay_ms) if initial_delay_ms else self._try_connect()

    def _try_connect(self):
        if not self._want_connected or self._sock.state() != QAbstractSocket.SocketState.UnconnectedState:
            return
        self.statusMessage.emit(f"Connecting to rotctld at {self._host}:{self._port} ...")
        self._sock.connectToHost(self._host, self._port)

    def _set_connected(self, value: bool):
        if value != self._connected:
            self._connected = value
            self.connectedChanged.emit(value)

    def _on_connected(self):
        self._buf, self._reply, self._inflight = b"", [], None
        self._set_connected(True)
        self.statusMessage.emit(f"Connected: {self.description}")
        if self._proc is None:
            self._queue.append(("caps", "+\\dump_caps"))
        self._queue_poll()
        self._poll.start()

    def _on_disconnected(self):
        self._poll.stop()
        self._cmd_timer.stop()
        self._inflight = None
        self._set_connected(False)
        if self._want_connected:
            self.statusMessage.emit("Lost connection to rotctld; retrying ...")
            self._reconnect.start(self.RECONNECT_MS)

    def _on_socket_error(self, _err):
        if self._want_connected and not self._connected:
            self.statusMessage.emit(f"rotctld not reachable at {self._host}:{self._port} "
                                    f"({self._sock.errorString()}); retrying ...")
            self._sock.abort()
            self._reconnect.start(self.RECONNECT_MS)

    def _queue_poll(self):
        if not any(k == "pos" for k, _ in self._queue) and (self._inflight or ("", ""))[0] != "pos":
            self._queue.append(("pos", "+p"))
        self._pump()

    def _pump(self):
        if not self._connected or self._inflight or not self._queue:
            return
        self._inflight = self._queue.popleft()
        self._reply = []
        self._sock.write((self._inflight[1] + "\n").encode())
        self._cmd_timer.start()

    def _on_ready_read(self):
        self._buf += bytes(self._sock.readAll())
        while b"\n" in self._buf:
            raw, self._buf = self._buf.split(b"\n", 1)
            line = raw.decode(errors="replace").strip()
            if not line:
                continue
            self._reply.append(line)
            if line.startswith("RPRT"):
                self._finish_reply()

    def _finish_reply(self):
        self._cmd_timer.stop()
        kind = self._inflight[0] if self._inflight else ""
        reply, self._reply, self._inflight = self._reply, [], None
        code = int(reply[-1].split()[1]) if len(reply[-1].split()) > 1 else 0
        text = "\n".join(reply)
        if code != 0:
            what = {"move": "Move", "stop": "Stop", "pos": "Position query"}.get(kind, kind)
            self.errorOccurred.emit(f"{what} failed: Hamlib error {code}")
        elif kind == "pos":
            az = re.search(r"Azimuth:\s*(-?[\d.]+)", text)
            el = re.search(r"Elevation:\s*(-?[\d.]+)", text)
            if az:
                self.positionChanged.emit(float(az.group(1)) % 360.0, float(el.group(1)) if el else 0.0)
        elif kind == "caps":
            self.caps = caps_from_dump(text, ModelCaps(0.0, 360.0))
        self._pump()

    def _on_cmd_timeout(self):
        kind = self._inflight[0] if self._inflight else "?"
        self.errorOccurred.emit(f"rotctld did not answer the '{kind}' command; reconnecting")
        self._inflight = None
        self._sock.abort()
        self._on_disconnected()

    def _on_proc_output(self):
        if self._proc is None:
            return
        out = bytes(self._proc.readAllStandardOutput()).decode(errors="replace")
        # rotctld dumps its whole debug trace when it fails; keep it for the error report.
        self._proc_log = (self._proc_log + out)[-8000:]

    def _on_proc_finished(self, code, _status):
        self._on_proc_output()  # drain anything still buffered
        reason = ""
        lines = [ln.strip() for ln in reversed(self._proc_log.splitlines())
                 if ln.strip() and "Report bugs" not in ln and "open failed#" not in ln]
        for pattern in (r"Unable|Permission|denied|No such|busy", r"timeout|timed out", r"error|failed"):
            hit = next((ln for ln in lines if re.search(pattern, ln, re.I)), None)
            if hit:
                reason = re.sub(r"^\S+?(\(\d+\))?:\s*", "", hit)
                break
        self._want_connected = False
        self._reconnect.stop()
        self._sock.abort()
        self._set_connected(False)
        self._proc = None
        self.errorOccurred.emit(f"rotctld exited (code {code})" + (f": {reason}" if reason else "") +
                                ".\n\nCheck the serial device, baud rate and rotor model, that you are in the "
                                "'dialout' group, and that no other program (such as another rotctld) "
                                "is already using the port.")
