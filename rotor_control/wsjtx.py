# Vendored from mp-common 0.6.0 (sha256 3bad4cd6dddbc020): edit it there, then run `make sync-common`.
"""Listen for WSJT-X style UDP broadcasts: who is heard, on which band, in which square.

WSJT-X, JTDX and MSHV send these messages to a UDP "server" address
(Settings ▸ Reporting ▸ UDP Server in WSJT-X, default 127.0.0.1:2237).
The wire format is documented in WSJT-X's NetworkMessage.hpp: a big-endian
Qt QDataStream with a magic number, a schema number, a message type and the
sending program's id, followed by the type's fields.

The messages used are:
  0  Heartbeat   -- sent every 15 s: the program (and so its band) is still there
  1  Status      -- dial frequency and mode, to label spots with a band; and the
                    DX Call / DX Grid boxes, filled when you double-click a decode;
                    and Tx Enable, so the square being called can be shown
  2  Decode      -- FT8/FT4/JT65/... text such as "CQ K1ABC FN42"
  10 WSPRDecode  -- WSPR spots, which carry the grid in their own field

Two views of what is heard: ``spotted`` / ``HeardStations`` is about grid squares, so only
messages with a grid count; ``decoded`` gives every live decode whose sender is known.

Nothing is ever sent, except by ``WsjtxListener.reply()``: message 4, Reply, which is the
same as double-clicking a CQ in WSJT-X, and so can make the station transmit.
"""

from __future__ import annotations

import re
import struct
import time
from dataclasses import dataclass, field

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtNetwork import QAbstractSocket, QHostAddress, QNetworkInterface, QUdpSocket

MAGIC = 0xADBCCBDA
HEARTBEAT, STATUS, DECODE, REPLY, WSPR_DECODE = 0, 1, 2, 4, 10
SCHEMA = 2                      # for what we send: understood by every WSJT-X since 1.6
DEFAULT_PORT = 2237

# The single-character mode codes WSJT-X puts in Decode messages.
MODE_CODES = {"~": "FT8", "+": "FT4", "#": "JT65", "@": "JT9", "$": "JT4", "&": "MSK144",
              ":": "Q65", "`": "FST4", "%": "JT9"}

_BANDS = [  # (low kHz, high kHz, name)
    (135, 138, "2200m"), (472, 479, "630m"), (1800, 2000, "160m"), (3500, 4000, "80m"),
    (5250, 5450, "60m"), (7000, 7300, "40m"), (10100, 10150, "30m"), (14000, 14350, "20m"),
    (18068, 18168, "17m"), (21000, 21450, "15m"), (24890, 24990, "12m"), (28000, 29700, "10m"),
    (50000, 54000, "6m"), (70000, 71000, "4m"), (144000, 148000, "2m"), (222000, 225000, "1.25m"),
    (420000, 450000, "70cm"), (902000, 928000, "33cm"), (1240000, 1300000, "23cm"),
    (2300000, 2450000, "13cm"), (3300000, 3500000, "9cm"), (5650000, 5925000, "6cm"),
    (10000000, 10500000, "3cm"), (24000000, 24250000, "1.25cm"),
]

_GRID4 = re.compile(r"^[A-R]{2}[0-9]{2}$")
_GRID6 = re.compile(r"^[A-R]{2}[0-9]{2}[A-X]{2}$", re.IGNORECASE)
_CALL = re.compile(r"^[A-Z0-9/]{3,13}$")
#: every callsign has a letter, then a digit, and ends in a letter: K1ABC, 3DA0RU, TM100A
_REAL_CALL = re.compile(r"[A-Z][0-9]+[A-Z0-9]*[A-Z]$")
_AP_MARK = re.compile(r"^(a[0-9]|\?)$")     # decoder annotations sometimes appended to the text


def band_name(freq_hz: int) -> str:
    khz = freq_hz / 1000.0
    for lo, hi, name in _BANDS:
        if lo <= khz <= hi:
            return name
    return ""


# ------------------------------------------------------------------ decoding
class _Reader:
    """Reads QDataStream (Qt 5.x) values from a byte string."""

    def __init__(self, data: bytes):
        self.data, self.pos = data, 0

    def _take(self, fmt: str):
        size = struct.calcsize(fmt)
        if self.pos + size > len(self.data):
            raise ValueError("truncated message")
        (v,) = struct.unpack_from(fmt, self.data, self.pos)
        self.pos += size
        return v

    def u8(self) -> int:
        return self._take(">B")

    def boolean(self) -> bool:
        return bool(self._take(">B"))

    def u32(self) -> int:
        return self._take(">I")

    def i32(self) -> int:
        return self._take(">i")

    def u64(self) -> int:
        return self._take(">Q")

    def double(self) -> float:
        return self._take(">d")

    def utf8(self) -> str:
        n = self.u32()
        if n == 0xFFFFFFFF:            # null QByteArray
            return ""
        if self.pos + n > len(self.data):
            raise ValueError("truncated string")
        s = self.data[self.pos:self.pos + n].decode("utf-8", "replace")
        self.pos += n
        return s


@dataclass
class Status:
    client: str
    dial_hz: int
    mode: str
    dx_call: str = ""
    dx_grid: str = ""
    tx_enabled: bool = False


@dataclass
class Heartbeat:
    client: str


@dataclass
class Decode:
    client: str
    new: bool
    snr: int
    mode: str
    message: str
    low_confidence: bool
    off_air: bool           # from playing back a .wav file
    time_ms: int = 0        # since midnight UTC
    delta_time: float = 0.0
    delta_hz: int = 0       # audio frequency

    @property
    def can_reply(self) -> bool:
        """WSJT-X acts on a Reply only for a CQ or QRZ."""
        return self.message.startswith(("CQ ", "QRZ "))


@dataclass
class WsprDecode:
    client: str
    new: bool
    snr: int
    freq_hz: int
    call: str
    grid: str
    off_air: bool


def parse_datagram(data: bytes):
    """Return a Heartbeat, Status, Decode or WsprDecode for a WSJT-X datagram, or None
    for anything else (other message types, other programs, or damaged packets)."""
    r = _Reader(data)
    try:
        if r.u32() != MAGIC:
            return None
        r.u32()                         # schema: 2 and 3 share the layout of these fields
        kind = r.u32()
        client = r.utf8()
        if kind == HEARTBEAT:
            return Heartbeat(client)
        if kind == STATUS:
            st = Status(client, r.u64(), r.utf8())
            try:
                st.dx_call = r.utf8().strip().upper()
                r.utf8()                # report
                r.utf8()                # Tx mode
                tx_enabled = r.boolean()
                r.boolean()             # transmitting
                r.boolean()             # decoding
                r.u32()                 # Rx DF
                r.u32()                 # Tx DF
                r.utf8()                # DE call
                r.utf8()                # DE grid
                st.dx_grid = r.utf8().strip()
                st.tx_enabled = tx_enabled
            except ValueError:          # an older or shorter Status: no DX fields
                st.dx_call = st.dx_grid = ""
                st.tx_enabled = False
            return st
        if kind == DECODE:
            new = r.boolean()
            time_ms = r.u32()
            snr = r.i32()
            delta_time = r.double()
            delta_hz = r.u32()
            mode = r.utf8()
            message = r.utf8()
            low = r.boolean() if r.pos < len(data) else False
            off_air = r.boolean() if r.pos < len(data) else False
            return Decode(client, new, snr, mode, message, low, off_air, time_ms, delta_time, delta_hz)
        if kind == WSPR_DECODE:
            new = r.boolean()
            r.u32()                     # time
            snr = r.i32()
            r.double()                  # delta time
            freq = r.u64()
            r.i32()                     # drift
            call = r.utf8()
            grid = r.utf8()
            r.i32()                     # power (dBm)
            off_air = r.boolean() if r.pos < len(data) else False
            return WsprDecode(client, new, snr, freq, call, grid, off_air)
    except ValueError:
        return None
    return None


def _utf8(s: str) -> bytes:
    b = s.encode("utf-8")
    return struct.pack(">I", len(b)) + b


def encode_reply(d: Decode) -> bytes:
    """The Reply message for a decode. WSJT-X looks for exactly this decode in its Band
    Activity window, so every field goes back as it came."""
    return (struct.pack(">III", MAGIC, SCHEMA, REPLY) + _utf8(d.client)
            + struct.pack(">IidI", d.time_ms, d.snr, d.delta_time, d.delta_hz)
            + _utf8(d.mode) + _utf8(d.message) + struct.pack(">?B", d.low_confidence, 0))


def _is_call(word: str) -> bool:
    return bool(_CALL.match(word)) and not _GRID4.match(word) and any(
        _REAL_CALL.search(part) for part in word.split("/"))


def sender(message: str) -> tuple[str, bool] | None:
    """Who sent a decoded message, with or without a grid: (callsign, is_cq).

    None for free text, telemetry, and senders WSJT-X shows only as <...>.

    >>> sender("W9XYZ K1ABC -12")
    ('K1ABC', False)
    >>> sender("CQ DX K1ABC FN42")
    ('K1ABC', True)
    """
    text = message.upper()
    if text.startswith("TU; "):                     # RTTY Roundup: "TU; W9XYZ K1ABC 579 MA"
        text = text[4:]
    words = text.split()
    if "RR73;" in words[1:2]:                       # DXpedition: "K1ABC RR73; W9XYZ <KH1/KH7Z> -08"
        call = words[3].strip("<>") if len(words) > 3 else ""
        return (call, False) if _is_call(call) else None
    if len(words) < 2:
        return None
    if words[0] in ("CQ", "QRZ", "CQDX"):
        # one word may come between: "CQ DX", "CQ POTA", "CQ 290"
        for w in words[1:3]:
            if _is_call(w.strip("<>")):
                return w.strip("<>"), True
        return None
    if words[0] == "DE":                            # "DE K1ABC FN42"
        call = words[1].strip("<>")
        return (call, False) if _is_call(call) else None
    to, call = words[0], words[1].strip("<>")
    if (to == "<...>" or _is_call(to.strip("<>"))) and _is_call(call):
        return call, False
    return None


def call_and_grid(message: str) -> tuple[str, str, bool] | None:
    """Find who sent a decoded message and their 4-character grid.

    Returns (callsign, grid, is_cq) or None when the message carries no grid
    (signal reports, RR73, 73, free text...).

    >>> call_and_grid("CQ K1ABC FN42")
    ('K1ABC', 'FN42', True)
    >>> call_and_grid("W9XYZ K1ABC FN42")
    ('K1ABC', 'FN42', False)
    """
    words = [w for w in message.upper().split() if not _AP_MARK.match(w.lower())]
    if len(words) < 2:
        return None
    grid = words[-1]
    if not _GRID4.match(grid) or grid == "RR73":    # RR73 is a sign-off, not a square
        return None
    i = len(words) - 2
    if words[i] == "R" and i > 0:                   # "W9XYZ K1ABC R FN42" (contest exchanges)
        i -= 1
    call = words[i].strip("<>")
    if not _CALL.match(call) or not re.search(r"[0-9]", call) or not re.search(r"[A-Z]", call):
        return None
    if call in ("CQ", "QRZ", "DE"):
        return None
    return call, grid, words[0] in ("CQ", "QRZ")


# -------------------------------------------------------------- heard store
@dataclass
class Spot:
    call: str
    grid: str           # as reported: 4 or 6 characters
    snr: int
    mode: str
    band: str
    cq: bool
    when: float = field(default_factory=time.time)


@dataclass
class Heard:
    """One live decode with a known sender (see WsjtxListener.decoded)."""
    call: str
    grid: str           # 4 characters, or "" when this message has none
    band: str           # "" until the program's first Status message
    mode: str
    snr: int
    cq: bool
    client: str         # the WSJT-X it came from
    decode: Decode      # the message itself, for reply()
    when: float = field(default_factory=time.time)


@dataclass
class HeardSquare:
    grid: str           # 4-character square, e.g. "FN42"
    spots: list[Spot]   # newest first, one per callsign
    newest: float
    cq: bool            # anyone in here called CQ within the fade window

    def strength(self, now: float, fade_s: float) -> float:
        """1.0 when just heard, falling to 0.0 at the end of the fade window."""
        return max(0.0, min(1.0, 1.0 - (now - self.newest) / fade_s))


class HeardStations:
    """Grid squares heard recently, each fading out over `fade_minutes`."""

    def __init__(self, fade_minutes: float = 15.0):
        self.fade_minutes = fade_minutes
        self._spots: dict[str, Spot] = {}      # callsign -> latest spot

    @property
    def fade_s(self) -> float:
        return max(60.0, self.fade_minutes * 60.0)

    def add(self, spot: Spot):
        self._spots[spot.call] = spot

    def to_list(self) -> list[dict]:
        """The spots, for saving (see from_list)."""
        return [vars(s).copy() for s in self._spots.values()]

    def from_list(self, items, now: float | None = None) -> int:
        """Add saved spots back, skipping any that have faded out since. Returns how many."""
        now = time.time() if now is None else now
        n = 0
        for d in items if isinstance(items, list) else []:
            try:
                s = Spot(str(d["call"]), str(d["grid"]), int(d["snr"]), str(d["mode"]), str(d["band"]),
                         bool(d["cq"]), float(d["when"]))
            except (KeyError, TypeError, ValueError):
                continue
            if now - s.when < self.fade_s:
                self.add(s)
                n += 1
        return n

    def clear(self):
        self._spots.clear()

    def expire(self, now: float | None = None) -> bool:
        """Drop spots older than the fade window; True if anything was dropped."""
        now = time.time() if now is None else now
        old = [c for c, s in self._spots.items() if now - s.when >= self.fade_s]
        for c in old:
            del self._spots[c]
        return bool(old)

    def __len__(self):
        return len(self._spots)

    def squares(self, now: float | None = None) -> dict[str, HeardSquare]:
        now = time.time() if now is None else now
        out: dict[str, HeardSquare] = {}
        for s in sorted(self._spots.values(), key=lambda s: -s.when):
            if now - s.when >= self.fade_s:
                continue
            g = s.grid[:4].upper()
            sq = out.get(g)
            if sq is None:
                out[g] = HeardSquare(g, [s], s.when, s.cq)
            else:
                sq.spots.append(s)
                sq.cq = sq.cq or s.cq
        return out

    def handle(self, msg, bands: dict[str, tuple[str, str]], now: float | None = None) -> Spot | None:
        """Record a parsed message. `bands` maps client id -> (band, mode) from its
        latest Status message. Returns the new Spot, if the message made one."""
        now = time.time() if now is None else now
        if isinstance(msg, Status):
            bands[msg.client] = (band_name(msg.dial_hz), msg.mode)
            return None
        if isinstance(msg, Decode):
            if msg.low_confidence:
                return None
            found = call_and_grid(msg.message)
            if not found:
                return None
            call, grid, cq = found
            band, status_mode = bands.get(msg.client, ("", ""))
            mode = status_mode or MODE_CODES.get(msg.mode.strip(), msg.mode.strip())
            spot = Spot(call, grid, msg.snr, mode, band, cq, now)
        elif isinstance(msg, WsprDecode):
            call = msg.call.strip("<>").upper()
            if not _CALL.match(call) or not (_GRID4.match(msg.grid[:4].upper()) and
                                             (len(msg.grid) == 4 or _GRID6.match(msg.grid))):
                return None
            spot = Spot(call, msg.grid, msg.snr, "WSPR", band_name(msg.freq_hz), False, now)
        else:
            return None
        self.add(spot)
        return spot


# ----------------------------------------------------------------- listener
def is_multicast(addr: str) -> bool:
    parts = addr.strip().split(".")
    if len(parts) != 4 or not all(p.isdigit() and 0 <= int(p) <= 255 for p in parts):
        return False
    return 224 <= int(parts[0]) <= 239


class WsjtxListener(QObject):
    """Binds a UDP port (optionally joining a multicast group) and emits spots."""

    #: a new station/grid was heard
    spotted = pyqtSignal(object)
    #: any station was heard, with or without a grid: a Heard. Not for doubtful decodes, old
    #: ones sent again, or .wav playback, so each is a station on the air now
    decoded = pyqtSignal(object)
    #: human-readable listener state for the status bar
    stateChanged = pyqtSignal(str)
    #: a band started sending (one stops being listed by active_bands() after a while)
    bandsChanged = pyqtSignal()
    #: the DX Call / DX Grid in a WSJT-X/JTDX changed: client id, call, grid (either may be "")
    dxSelected = pyqtSignal(str, str, str)
    #: the square being transmitted to changed: (call, 4-character grid), both "" for none
    txChanged = pyqtSignal(str, str)

    def __init__(self, heard: HeardStations, parent=None):
        super().__init__(parent)
        self.heard = heard
        self.bands: dict[str, tuple[str, str]] = {}
        self.dx: dict[str, tuple[str, str]] = {}      # client id -> (DX call, DX grid)
        #: the most recent DX selection in any client: (client, call, grid), or None
        self.current_dx: tuple[str, str, str] | None = None
        #: client id -> (DX call, 4-character DX grid) while its Tx Enable is on with a grid
        self.tx: dict[str, tuple[str, str]] = {}
        #: the station transmitted to most recently, in any client: (call, grid) or ("", "")
        self.tx_target: tuple[str, str] = ("", "")
        #: band -> when anything last arrived from a client tuned to it (time.time())
        self.band_seen: dict[str, float] = {}
        #: client id -> the address and port its messages come from, for reply()
        self.peers: dict[str, tuple[QHostAddress, int]] = {}
        self.sock: QUdpSocket | None = None
        self.state = "off"
        self.port = 0
        self.group = ""

    def start(self, port: int, group: str = "") -> bool:
        self.stop()
        self.port, self.group = port, group.strip()
        sock = QUdpSocket(self)
        mode = (QAbstractSocket.BindFlag.ShareAddress | QAbstractSocket.BindFlag.ReuseAddressHint)
        if not sock.bind(QHostAddress(QHostAddress.SpecialAddress.AnyIPv4), port, mode):
            self._set_state(f"WSJT-X: cannot listen on UDP {port} ({sock.errorString()})")
            sock.deleteLater()
            return False
        if self.group:
            addr = QHostAddress(self.group)
            joined = False
            for iface in QNetworkInterface.allInterfaces():
                flags = iface.flags()
                # The loopback interface too, though Linux doesn't mark it as able to
                # multicast: WSJT-X sends there unless another interface is chosen.
                if (flags & QNetworkInterface.InterfaceFlag.IsUp
                        and flags & (QNetworkInterface.InterfaceFlag.CanMulticast
                                     | QNetworkInterface.InterfaceFlag.IsLoopBack)):
                    joined = sock.joinMulticastGroup(addr, iface) or joined
            joined = sock.joinMulticastGroup(addr) or joined
            if not joined:
                self._set_state(f"WSJT-X: cannot join multicast group {self.group} "
                                f"({sock.errorString()})")
                sock.deleteLater()
                return False
        sock.readyRead.connect(self._read)
        self.sock = sock
        where = f"{self.group}:{port}" if self.group else f"UDP {port}"
        self._set_state(f"WSJT-X: listening on {where}")
        return True

    def stop(self):
        if self.sock is not None:
            self.sock.close()
            self.sock.deleteLater()
            self.sock = None
        self.peers.clear()
        self.tx.clear()
        self._set_tx_target(("", ""))
        self._set_state("off")

    def active_bands(self, within_s: float, now: float | None = None) -> list[str]:
        """Bands anything arrived on in the last within_s seconds, lowest frequency first."""
        now = time.time() if now is None else now
        for b in [b for b, t in self.band_seen.items() if now - t > within_s]:
            del self.band_seen[b]
        order = {name: i for i, (_lo, _hi, name) in enumerate(_BANDS)}
        return sorted(self.band_seen, key=lambda b: order.get(b, len(order)))

    @property
    def listening(self) -> bool:
        return self.sock is not None

    def _set_state(self, s: str):
        self.state = s
        self.stateChanged.emit(s)

    def reply(self, d: Decode) -> bool:
        """Have the WSJT-X that made this decode answer it, as a double-click there would.
        False if it can't be: not a CQ or QRZ, or that WSJT-X hasn't been heard from.
        WSJT-X ignores it, without saying so, unless "Accept UDP requests" is on."""
        peer = self.peers.get(d.client)
        if self.sock is None or peer is None or not d.can_reply:
            return False
        data = encode_reply(d)
        return self.sock.writeDatagram(data, *peer) == len(data)

    def feed(self, data: bytes, peer: tuple[QHostAddress, int] | None = None) -> Spot | None:
        """Handle one datagram (also used by the tests)."""
        msg = parse_datagram(data)
        if msg is None:
            return None
        if peer is not None:
            self.peers[msg.client] = peer
        if isinstance(msg, Status):
            self.bands[msg.client] = (band_name(msg.dial_hz), msg.mode)
        band = self.bands.get(msg.client, ("", ""))[0]
        if band:
            if band not in self.band_seen:
                self.band_seen[band] = time.time()
                self.bandsChanged.emit()
            self.band_seen[band] = time.time()
        if isinstance(msg, Status):
            sel = (msg.dx_call, msg.dx_grid)
            if self.dx.get(msg.client) != sel:
                self.dx[msg.client] = sel
                self.current_dx = (msg.client, *sel) if msg.dx_call else None
                self.dxSelected.emit(msg.client, *sel)
            self._note_tx(msg)
        if isinstance(msg, Decode) and msg.new and not (msg.off_air or msg.low_confidence):
            who = sender(msg.message)
            if who is not None:
                found = call_and_grid(msg.message)
                band, mode = self.bands.get(msg.client, ("", ""))
                self.decoded.emit(Heard(
                    who[0], found[1] if found and found[0] == who[0] else "", band,
                    mode or MODE_CODES.get(msg.mode.strip(), msg.mode.strip()), msg.snr, who[1],
                    msg.client, msg))
        spot = self.heard.handle(msg, self.bands)
        if spot is not None:
            self.spotted.emit(spot)
        return spot

    def _note_tx(self, st: Status):
        """Keep track of who each client is calling: Tx Enable on, a DX Call and a DX Grid."""
        grid = st.dx_grid[:4].upper()
        if st.tx_enabled and st.dx_call and _GRID4.match(grid):
            target = (st.dx_call, grid)
            if self.tx.get(st.client) != target:
                self.tx[st.client] = target
                self._set_tx_target(target)            # the newest call wins
        elif self.tx.pop(st.client, None) is not None:
            # this client stopped: fall back to another one still calling, if any
            self._set_tx_target(next(reversed(self.tx.values()), ("", "")))

    def _set_tx_target(self, target: tuple[str, str]):
        if target != self.tx_target:
            self.tx_target = target
            self.txChanged.emit(*target)

    def _read(self):
        while self.sock is not None and self.sock.hasPendingDatagrams():
            dg = self.sock.receiveDatagram()
            self.feed(bytes(dg.data()), (dg.senderAddress(), dg.senderPort()))
