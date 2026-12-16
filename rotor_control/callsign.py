"""Callsign lookup: from a callsign to a grid square (or at least a country) to turn to.

Sources, tried in this order until one gives a grid square:

1. QRZ.com XML data service -- username + password; grid squares only for subscribers
2. HamQTH.com XML service    -- free account; grid when the operator has entered one
3. Callook.info              -- free, no account; US (FCC) callsigns only
4. CALL3.TXT                 -- offline "CALL,GRID,..." list (WSJT / JTDX)
5. cty.dat                   -- the DXCC country from the prefix: aims at the country's
                                middle, so the result is only approximate

Names, QTH and country from a source with no grid (e.g. QRZ without a subscription)
are kept for the status bar while the later sources are tried."""

from __future__ import annotations

import json
import re
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable
from urllib.parse import quote, urlencode

from PyQt6.QtCore import QObject, QStandardPaths, QTimer, QUrl, pyqtSignal
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from . import __version__, geo

AGENT = f"MP-Rotor-Control/{__version__}"
TIMEOUT_MS = 10_000

QRZ_URL = "https://xmldata.qrz.com/xml/current/"
HAMQTH_URL = "https://www.hamqth.com/xml.php"
CALLOOK_URL = "https://callook.info/{call}/json"
CTY_URL = "https://www.country-files.com/cty/cty.dat"
#: a downloaded cty.dat older than this is refreshed (the file changes every few weeks)
CTY_MAX_AGE_DAYS = 30

#: the bits after a "/" that say how, not where, a station is operating
_PORTABLE = {"P", "M", "A", "B", "QRP", "LH", "LGT", "R", "J", "AE", "AG"}
_MARITIME = {"MM", "AM"}


@dataclass
class CallInfo:
    call: str
    grid: str = ""                   # "" when the source didn't know
    lat: float | None = None
    lon: float | None = None
    name: str = ""
    qth: str = ""
    country: str = ""
    source: str = ""
    approximate: bool = False        # only the middle of the country (cty.dat)

    def describe(self) -> str:
        """e.g. "W1AW, ARRL HQ Operators Club, Newington CT, via Callook.info"."""
        bits = [self.call] + [b for b in (self.name, self.qth or self.country) if b]
        return ", ".join(bits) + (f", via {self.source}" if self.source else "")


# ----------------------------------------------------------------- callsigns
def normalize_call(text: str) -> str:
    return re.sub(r"\s+", "", text or "").upper()


def is_plausible_call(call: str) -> bool:
    """Letters and digits (with "/" parts), at least one digit: enough to bother a server."""
    return bool(re.fullmatch(r"[A-Z0-9]{1,8}(/[A-Z0-9]{1,8}){0,2}", call)) and any(c.isdigit() for c in call)


def home_call(call: str) -> str:
    """The station's own callsign in a portable call: DL/W1AW, W1AW/P and W1AW/4 -> W1AW."""
    parts = [p for p in call.split("/") if p]
    if len(parts) <= 1:
        return call
    return max(parts, key=len)


def prefix_part(call: str) -> str | None:
    """What decides the country: the call itself, or the prefix in DL/W1AW and W1AW/DL.
    None for /MM and /AM, which are in no country."""
    parts = [p for p in call.split("/") if p]
    if any(p in _MARITIME for p in parts):
        return None
    parts = [p for p in parts if p not in _PORTABLE and not (len(p) == 1 and p.isdigit())]
    if not parts:
        return None
    if len(parts) == 1:
        return parts[0]
    return min(parts, key=len)         # the short part is the location prefix


def looks_us(call: str) -> bool:
    """A US-style callsign (K, N, W, AA-AL), the only kind Callook.info knows."""
    return bool(re.match(r"^(A[A-L]|[KNW][A-Z]?)\d", home_call(call)))


def _grid_ok(g: str) -> str:
    g = (g or "").strip()
    return geo.normalize_grid(g) if g and geo.is_valid_grid(g) else ""


def _float(s) -> float | None:
    try:
        v = float(s)
    except (TypeError, ValueError):
        return None
    return v if v == v else None


def _xml_fields(data: bytes) -> dict[str, dict[str, str]]:
    """Flatten <Root><Section><tag>text</tag>... into {section: {tag: text}}, lower-case,
    namespaces dropped."""
    root = ET.fromstring(data)
    out: dict[str, dict[str, str]] = {}
    for section in root:
        name = section.tag.split("}")[-1].lower()
        out[name] = {child.tag.split("}")[-1].lower(): (child.text or "").strip() for child in section}
    return out


# ------------------------------------------------------------------- parsers
def parse_qrz(data: bytes) -> tuple[str, str, CallInfo | None]:
    """A QRZ.com XML reply -> (session key, error, info). Without a subscription the
    Callsign section has no grid or coordinates."""
    f = _xml_fields(data)
    session = f.get("session", {})
    c = f.get("callsign")
    info = None
    if c:
        lat, lon = _float(c.get("lat")), _float(c.get("lon"))
        qth = ", ".join(x for x in (c.get("addr2", ""), c.get("state", "")) if x)
        name = " ".join(x for x in (c.get("fname", ""), c.get("name", "")) if x)
        info = CallInfo(call=c.get("call", "").upper(), grid=_grid_ok(c.get("grid", "")), lat=lat, lon=lon,
                        name=name, qth=qth, country=c.get("country", ""), source="QRZ.com")
    return session.get("key", ""), session.get("error", ""), info


def qrz_record(data: bytes) -> dict[str, str] | None:
    """Every field of the Callsign section of a QRZ.com reply (lower-case tag -> text), with
    the subscription state as "_subexp" ("non-subscriber" without one). None if no callsign."""
    f = _xml_fields(data)
    c = f.get("callsign")
    if not c:
        return None
    rec = {k: v for k, v in c.items() if v}
    rec["_subexp"] = f.get("session", {}).get("subexp", "")
    return rec


def parse_hamqth(data: bytes) -> tuple[str, str, CallInfo | None]:
    """A HamQTH reply -> (session id, error, info)."""
    f = _xml_fields(data)
    session = f.get("session", {})
    s = f.get("search")
    info = None
    if s:
        info = CallInfo(call=s.get("callsign", "").upper(), grid=_grid_ok(s.get("grid", "")),
                        lat=_float(s.get("latitude")), lon=_float(s.get("longitude")),
                        name=s.get("nick", "") or s.get("adr_name", ""), qth=s.get("qth", ""),
                        country=s.get("country", ""), source="HamQTH")
    return session.get("session_id", ""), session.get("error", ""), info


def parse_callook(data: bytes) -> CallInfo | None:
    d = json.loads(data.decode("utf-8", "replace"))
    if not isinstance(d, dict) or d.get("status") != "VALID":
        return None
    loc = d.get("location") or {}
    addr = d.get("address") or {}
    qth = re.sub(r"\s+\d{5}(-\d{4})?$", "", addr.get("line2", "") or "")    # drop the ZIP code
    return CallInfo(call=(d.get("current") or {}).get("callsign", "").upper(),
                    grid=_grid_ok(loc.get("gridsquare", "")),
                    lat=_float(loc.get("latitude")), lon=_float(loc.get("longitude")),
                    name=d.get("name") or "", qth=qth, country="United States",
                    source="Callook.info")


# ------------------------------------------------------------------ CALL3.TXT
class Call3:
    """CALL3.TXT: "CALL,GRID,..." lines, "//" comments (WSJT, JTDX)."""

    def __init__(self, text: str):
        self.grids: dict[str, str] = {}
        for line in text.splitlines():
            if line.startswith("//") or "," not in line:
                continue
            fields = line.split(",")
            call, grid = normalize_call(fields[0]), _grid_ok(fields[1])
            if call and grid:
                self.grids[call] = grid

    def lookup(self, call: str) -> CallInfo | None:
        for c in dict.fromkeys((call, home_call(call))):
            if c in self.grids:
                return CallInfo(call=c, grid=self.grids[c], source="CALL3.TXT")
        return None


# -------------------------------------------------------------------- cty.dat
@dataclass
class Entity:
    name: str
    lat: float
    lon: float           # east positive (cty.dat itself has west positive)


class CtyDat:
    """The AD1C country file: entity header lines, then the prefixes and "=whole calls"
    that belong to it, each perhaps with its own <lat/lon>."""

    def __init__(self, text: str):
        self.prefixes: dict[str, tuple[Entity, float, float]] = {}
        self.calls: dict[str, tuple[Entity, float, float]] = {}
        for record in text.split(";"):
            if ":" not in record:
                continue
            head, _, aliases = record.rpartition(":")
            f = [x.strip() for x in head.split(":")]
            if len(f) < 8:
                continue
            try:
                ent = Entity(f[0], float(f[4]), -float(f[5]))
            except ValueError:
                continue
            for raw in aliases.split(","):
                raw = raw.strip()
                if not raw:
                    continue
                lat, lon = ent.lat, ent.lon
                m = re.search(r"<(-?[\d.]+)/(-?[\d.]+)>", raw)
                if m:
                    lat, lon = float(m.group(1)), -float(m.group(2))
                key = re.sub(r"[(\[<{~].*", "", raw)
                if key.startswith("="):
                    self.calls[key[1:].upper()] = (ent, lat, lon)
                else:
                    self.prefixes[key.upper()] = (ent, lat, lon)
        self._longest = max((len(p) for p in self.prefixes), default=0)

    def lookup(self, call: str) -> CallInfo | None:
        hit = self.calls.get(call)
        if hit is None:
            pre = prefix_part(call)
            if pre is None:
                return None
            for n in range(min(len(pre), self._longest), 0, -1):
                hit = self.prefixes.get(pre[:n])
                if hit:
                    break
        if hit is None:
            return None
        ent, lat, lon = hit
        return CallInfo(call=call, grid=geo.latlon_to_grid(lat, lon, 4), lat=lat, lon=lon,
                        country=ent.name, source="cty.dat", approximate=True)


def cty_download_path() -> Path:
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation)
    return Path(base) / "mp-rotor-control" / "cty.dat"


def cty_candidates() -> list[Path]:
    """Where a cty.dat may be: our own download, then copies other ham programs installed."""
    data = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation))
    return [cty_download_path(), Path("/usr/share/hamradio-files/cty.dat"), Path("/usr/share/wsjtx/cty.dat"),
            data / "WSJT-X" / "cty.dat", data / "JTDX" / "cty.dat"]


def newest_cty() -> Path | None:
    found = [p for p in cty_candidates() if p.is_file()]
    return max(found, key=lambda p: p.stat().st_mtime) if found else None


def call3_candidates() -> list[Path]:
    """CALL3.TXT files WSJT-X or JTDX keep, offered in Setup."""
    data = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation))
    return [p for p in (data / "JTDX" / "CALL3.TXT", data / "WSJT-X" / "CALL3.TXT") if p.is_file()]


class _FileCache:
    """Parse a file once, again only when it changes."""

    def __init__(self, kind):
        self.kind = kind
        self._key = None
        self._value = None

    def get(self, path: Path | None):
        if path is None or not path.is_file():
            return None
        key = (str(path), path.stat().st_mtime)
        if key != self._key:
            try:
                self._value = self.kind(path.read_text(encoding="latin-1"))
            except OSError:
                self._value = None
            self._key = key
        return self._value


# --------------------------------------------------------------------- lookup
@dataclass
class Sources:
    """Which sources to use, as set up in Main ▸ Setup… ▸ Callsign lookup."""
    qrz_user: str = ""
    hamqth_user: str = ""
    use_callook: bool = True
    call3_file: str = ""
    use_cty: bool = True


class _Job:
    def __init__(self, rid: int, call: str, steps: list, interactive: bool = True):
        self.rid, self.call, self.steps = rid, call, steps
        self.interactive = interactive            # may ask the user for a password
        self.partial: CallInfo | None = None      # names etc. from a source with no grid
        self.notes: list[str] = []                # why sources didn't help, for the status bar
        self.retried = False


class CallsignLookup(QObject):
    """Runs one lookup at a time; a new one supersedes the last."""

    #: request id, the best result (None if nothing at all), notes on what went wrong
    finished = pyqtSignal(int, object, str)
    #: "qrz" or "hamqth" refused the username or password
    loginFailed = pyqtSignal(str)
    #: the QRZ.com step finished: request id, the full record (or None), an error ("" if none)
    qrzRecord = pyqtSignal(int, object, str)

    def __init__(self, password: Callable[[str, str], str | None], parent=None):
        """password(service, user, interactive) gives the password for "qrz" / "hamqth", or
        None; it may ask the user only when interactive is True."""
        super().__init__(parent)
        self._password = password
        self._net = QNetworkAccessManager(self)
        self._rid = 0
        self._starting: _Job | None = None
        self._keys: dict[str, str] = {}            # service -> session key
        self._call3 = _FileCache(Call3)
        self._cty = _FileCache(CtyDat)
        self.sources = Sources()
        self._cty_reply: QNetworkReply | None = None
        #: replies in flight -> (job, source name, what to do with the body)
        self._pending: dict[QNetworkReply, tuple[_Job, str, Callable[[bytes], None]]] = {}
        self._net.finished.connect(self._reply_done)

    # ---------------------------------------------------------- public
    def lookup(self, call: str, interactive: bool = True) -> int:
        """Start looking `call` up. interactive=False (e.g. for WSJT-X selections) never asks
        for a password: a service without a saved one is skipped."""
        self._rid += 1
        s = self.sources
        steps = []
        if s.qrz_user:
            steps.append(self._qrz)
        if s.hamqth_user:
            steps.append(self._hamqth)
        if s.use_callook and looks_us(call):
            steps.append(self._callook)
        if s.call3_file:
            steps.append(self._call3_step)
        if s.use_cty:
            steps.append(self._cty_step)
        if any(p in _MARITIME for p in call.split("/")):
            steps = []                               # at sea or in the air: no address will do
        job = _Job(self._rid, call, steps, interactive)
        if not steps and any(p in _MARITIME for p in call.split("/")):
            job.notes.append("maritime or aeronautical mobile, so no fixed location")
        # start on the next turn of the event loop, so even an instant answer (a local file)
        # comes after the caller has the request id
        self._starting = job
        QTimer.singleShot(0, self._start)
        return job.rid

    def _start(self):
        job, self._starting = self._starting, None
        if job is not None:
            self._next(job)

    def forget_session(self, service: str):
        """Log in again next time (the username or password changed)."""
        self._keys.pop(service, None)

    def cty_path(self) -> Path | None:
        return newest_cty()

    def refresh_cty(self, force: bool = False):
        """Download cty.dat from country-files.com when ours is missing or old."""
        newest = newest_cty()
        fresh = newest is not None and time.time() - newest.stat().st_mtime < CTY_MAX_AGE_DAYS * 86400
        if (fresh and not force) or self._cty_reply is not None:
            return
        self._cty_reply = self._net.get(self._request(QUrl(CTY_URL)))

    def _cty_done(self, reply: QNetworkReply):
        self._cty_reply = None
        if reply.error() != QNetworkReply.NetworkError.NoError:
            return
        data = bytes(reply.readAll())
        if b"United States" not in data:           # not a cty.dat after all
            return
        p = cty_download_path()
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(".tmp")
            tmp.write_bytes(data)
            tmp.replace(p)
        except OSError:
            pass

    def _reply_done(self, reply: QNetworkReply):
        """Every reply ends here (QNetworkAccessManager.finished)."""
        reply.deleteLater()
        if reply is self._cty_reply:
            self._cty_done(reply)
            return
        entry = self._pending.pop(reply, None)
        if entry is None:
            return
        job, name, handle = entry
        if job.rid != self._rid:
            return
        if reply.error() != QNetworkReply.NetworkError.NoError:
            self._step_done(job, None, f"{name}: {reply.errorString()}")
            return
        try:
            handle(bytes(reply.readAll()))
        except (ET.ParseError, ValueError, UnicodeDecodeError) as e:
            self._step_done(job, None, f"{name}: unexpected reply ({e})")

    # ------------------------------------------------------- the chain
    def _next(self, job: _Job):
        if job.rid != self._rid:
            return                                   # a newer lookup took over
        if not job.steps:
            self.finished.emit(job.rid, job.partial, "; ".join(job.notes))
            return
        job.retried = False
        job.steps.pop(0)(job)

    def _step_done(self, job: _Job, info: CallInfo | None, note: str = ""):
        if job.rid != self._rid:
            return
        if note:
            job.notes.append(note)
        if info is not None:
            if not info.grid and info.lat is not None and info.lon is not None and not info.approximate:
                info = replace(info, grid=geo.latlon_to_grid(info.lat, info.lon, 6))
            if job.partial is not None:            # fill in what the new source didn't say
                p = job.partial
                info = replace(info, name=info.name or p.name, qth=info.qth or p.qth,
                               country=info.country or p.country)
            if info.grid and not info.approximate:
                self.finished.emit(job.rid, info, "; ".join(job.notes))
                return
            if info.approximate:
                # cty.dat is the last source: report it, with any names found earlier
                self.finished.emit(job.rid, info, "; ".join(job.notes))
                return
            job.partial = info
        self._next(job)

    def _request(self, url: QUrl) -> QNetworkRequest:
        req = QNetworkRequest(url)
        req.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, AGENT)
        req.setTransferTimeout(TIMEOUT_MS)
        return req

    def _get(self, url: QUrl, job: _Job, name: str, handle: Callable[[bytes], None]):
        self._pending[self._net.get(self._request(url))] = (job, name, handle)

    @staticmethod
    def _url(base: str, **params) -> QUrl:
        return QUrl.fromEncoded((base + "?" + urlencode(params, quote_via=quote)).encode("ascii"))

    # ------------------------------------------------------------- QRZ
    def _qrz(self, job: _Job):
        user = self.sources.qrz_user
        key = self._keys.get("qrz")
        if not key:
            pw = self._password("qrz", user, job.interactive)
            if not pw:
                why = "no password" if job.interactive else "skipped, no saved password"
                self.qrzRecord.emit(job.rid, None, why)
                self._step_done(job, None, f"QRZ.com: {why}")
                return

            def logged_in(data: bytes):
                k, err, _ = parse_qrz(data)
                if not k:
                    self.loginFailed.emit("qrz")
                    self.qrzRecord.emit(job.rid, None, err or "login failed")
                    self._step_done(job, None, f"QRZ.com: {err or 'login failed'}")
                    return
                self._keys["qrz"] = k
                self._qrz(job)
            self._get(self._url(QRZ_URL, username=user, password=pw, agent=AGENT), job, "QRZ.com", logged_in)
            return

        def got(data: bytes):
            _, err, info = parse_qrz(data)
            if info is None and err and "session" in err.lower() and not job.retried:
                job.retried = True                  # timed out: log in again, once
                self._keys.pop("qrz", None)
                self._qrz(job)
                return
            self.qrzRecord.emit(job.rid, qrz_record(data), "" if info else (err or "not found"))
            if info is None:
                self._step_done(job, None, "QRZ.com: " + (err or "not found"))
                return
            note = ("" if info.grid
                    else "QRZ.com has no grid square for it (grids need a QRZ XML subscription)")
            self._step_done(job, info, note)
        self._get(self._url(QRZ_URL, s=key, callsign=home_call(job.call)), job, "QRZ.com", got)

    # ---------------------------------------------------------- HamQTH
    def _hamqth(self, job: _Job):
        user = self.sources.hamqth_user
        sid = self._keys.get("hamqth")
        if not sid:
            pw = self._password("hamqth", user, job.interactive)
            if not pw:
                self._step_done(job, None, "HamQTH: " + ("no password" if job.interactive
                                                          else "skipped, no saved password"))
                return

            def logged_in(data: bytes):
                k, err, _ = parse_hamqth(data)
                if not k:
                    self.loginFailed.emit("hamqth")
                    self._step_done(job, None, f"HamQTH: {err or 'login failed'}")
                    return
                self._keys["hamqth"] = k
                self._hamqth(job)
            self._get(self._url(HAMQTH_URL, u=user, p=pw), job, "HamQTH", logged_in)
            return

        def got(data: bytes):
            _, err, info = parse_hamqth(data)
            if info is None and err and "session" in err.lower() and not job.retried:
                job.retried = True
                self._keys.pop("hamqth", None)
                self._hamqth(job)
                return
            if info is None:
                self._step_done(job, None, "HamQTH: " + (err or "not found"))
                return
            self._step_done(job, info, "" if info.grid else "HamQTH has no grid square for it")
        self._get(self._url(HAMQTH_URL, id=sid, callsign=home_call(job.call), prg="MP-Rotor-Control"),
                  job, "HamQTH", got)

    # --------------------------------------------------------- Callook
    def _callook(self, job: _Job):
        def got(data: bytes):
            info = parse_callook(data)
            self._step_done(job, info, "" if info else "Callook.info: not found")
        url = QUrl.fromEncoded(CALLOOK_URL.format(call=quote(home_call(job.call))).encode("ascii"))
        self._get(url, job, "Callook.info", got)

    # ------------------------------------------------- the local files
    def _call3_step(self, job: _Job):
        db = self._call3.get(Path(self.sources.call3_file))
        info = db.lookup(job.call) if db else None
        self._step_done(job, info, "" if db else "CALL3.TXT: file not found")

    def _cty_step(self, job: _Job):
        db = self._cty.get(newest_cty())
        if db is None:
            self.refresh_cty()
            self._step_done(job, None, "no cty.dat yet (downloading)")
            return
        info = db.lookup(job.call)
        self._step_done(job, info, "" if info else "cty.dat: no country for that prefix")
