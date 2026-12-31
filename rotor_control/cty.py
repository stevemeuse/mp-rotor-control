# Vendored from mp-common 0.6.0 (sha256 8d5aac3c7d07b6a0): edit it there, then run `make sync-common`.
"""From a callsign to its DXCC entity, using AD1C's country file (cty.dat).

``CtyDat`` parses the file; ``CountryFile`` finds the newest copy on this computer, downloads
a fresh one from country-files.com when that is old, and answers lookups:

    countries = CountryFile("mp-noun-noun", __version__)
    countries.refresh()                      # downloads only when needed
    countries.lookup("DL1ABC")               # -> Country("Fed. Rep. of Germany", 230, ...)

cty.dat has no DXCC numbers, which are what logging programs store, so they are here
(``DXCC_NUMBERS``), keyed by the file's main prefix for each entity.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path

from PyQt6.QtCore import QObject, QStandardPaths, QUrl, pyqtSignal
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

CTY_URL = "https://www.country-files.com/cty/cty.dat"
#: a cty.dat older than this is refreshed (the file changes every few weeks)
MAX_AGE_DAYS = 30
TIMEOUT_MS = 30_000
#: a real cty.dat has about 346 entities; a web page or half a download has far fewer
MIN_ENTITIES = 300

#: ADIF DXCC entity number for each main prefix in cty.dat, from AD1C's cty.csv. The six
#: that count only for the CQ WAE award (4U1V, GM/s, IG9, IT9, JW/b, TA1) have the number
#: of the DXCC entity they belong to.
DXCC_NUMBERS = {k: int(v) for k, v in (item.split(":") for item in """
    1A:246 1S:247 3A:260 3B6:4 3B8:165 3B9:207 3C:49 3C0:195 3D2:176 3D2/c:489 3D2/r:460 3DA:468
    3V:474 3W:293 3X:107 3Y/b:24 3Y/p:199 4J:18 4L:75 4O:514 4S:315 4U1I:117 4U1U:289 4U1V:206
    4W:511 4X:336 5A:436 5B:215 5H:470 5N:450 5R:438 5T:444 5U:187 5V:483 5W:190 5X:286 5Z:430
    6W:456 6Y:82 7O:492 7P:432 7Q:440 7X:400 8P:62 8Q:159 8R:129 9A:497 9G:424 9H:257 9J:482 9K:348
    9L:458 9M2:299 9M6:46 9N:369 9Q:414 9U:404 9V:381 9X:454 9Y:90 A2:402 A3:160 A4:370 A5:306
    A6:391 A7:376 A9:304 AP:372 BS7:506 BV:386 BV9P:505 BY:318 C2:157 C3:203 C5:422 C6:60 C9:181
    CE:112 CE0X:217 CE0Y:47 CE0Z:125 CE9:13 CM:70 CN:446 CP:104 CT:272 CT3:256 CU:149 CX:144 CY0:211
    CY9:252 D2:401 D4:409 D6:411 DL:230 DU:375 E3:51 E4:510 E5/n:191 E5/s:234 E6:188 E7:501 EA:281
    EA6:21 EA8:29 EA9:32 EI:245 EK:14 EL:434 EP:330 ER:179 ES:52 ET:53 EU:27 EX:135 EY:262 EZ:280
    F:227 FG:79 FH:169 FJ:516 FK:162 FK/c:512 FM:84 FO:175 FO/a:508 FO/c:36 FO/m:509 FP:277 FR:453
    FS:213 FT/g:99 FT/j:124 FT/t:276 FT/w:41 FT/x:131 FT/z:10 FW:298 FY:63 G:223 GD:114 GI:265
    GJ:122 GM:279 GM/s:279 GU:106 GW:294 H4:185 H40:507 HA:239 HB:287 HB0:251 HC:120 HC8:71 HH:78
    HI:72 HK:116 HK0/a:216 HK0/m:161 HL:137 HP:88 HR:80 HS:387 HV:295 HZ:378 I:248 IG9:248 IS:225
    IT9:248 J2:382 J3:77 J5:109 J6:97 J7:95 J8:98 JA:339 JD/m:177 JD/o:192 JT:363 JW:259 JW/b:259
    JX:118 JY:342 K:291 KG4:105 KH0:166 KH1:20 KH2:103 KH3:123 KH4:174 KH5:197 KH6:110 KH7K:138
    KH8:9 KH8/s:515 KH9:297 KL:6 KP1:182 KP2:285 KP4:202 KP5:43 LA:266 LU:100 LX:254 LY:146 LZ:212
    OA:136 OD:354 OE:206 OH:224 OH0:5 OJ0:167 OK:503 OM:504 ON:209 OX:237 OY:222 OZ:221 P2:163 P4:91
    P5:344 PA:263 PJ2:517 PJ4:520 PJ5:519 PJ7:518 PY:108 PY0F:56 PY0S:253 PY0T:273 PZ:140 R1FJ:61
    S0:302 S2:305 S5:499 S7:379 S9:219 SM:284 SP:269 ST:466 SU:478 SV:236 SV/a:180 SV5:45 SV9:40
    T2:282 T30:301 T31:31 T32:48 T33:490 T5:232 T7:278 T8:22 TA:390 TA1:390 TF:242 TG:76 TI:308
    TI9:37 TJ:406 TK:214 TL:408 TN:412 TR:420 TT:410 TU:428 TY:416 TZ:442 UA:54 UA2:126 UA9:15
    UK:292 UN:130 UR:288 V2:94 V3:66 V4:249 V5:464 V6:173 V7:168 V8:345 VE:1 VK:150 VK0H:111
    VK0M:153 VK9C:38 VK9L:147 VK9M:171 VK9N:189 VK9W:303 VK9X:35 VP2E:12 VP2M:96 VP2V:65 VP5:89
    VP6:172 VP6/d:513 VP8:141 VP8/g:235 VP8/h:241 VP8/o:238 VP8/s:240 VP9:64 VQ9:33 VR:321 VU:324
    VU4:11 VU7:142 XE:50 XF4:204 XT:480 XU:312 XW:143 XX9:152 XZ:309 YA:3 YB:327 YI:333 YJ:158
    YK:384 YL:145 YN:86 YO:275 YS:74 YU:296 YV:148 YV0:17 Z2:452 Z3:502 Z6:522 Z8:521 ZA:7 ZB:233
    ZC4:283 ZD7:250 ZD8:205 ZD9:274 ZF:69 ZK3:270 ZL:170 ZL7:34 ZL8:133 ZL9:16 ZP:132 ZS:462 ZS8:201
""".split())}

#: the bits after a "/" that say how, not where, a station is operating
_PORTABLE = {"P", "M", "A", "B", "QRP", "LH", "LGT", "R", "J", "AE", "AG"}
_MARITIME = {"MM", "AM"}
#: KG4 is Guantanamo Bay only with a two-letter suffix; KG4A and KG4ABC are in the US
_US_KG4 = re.compile(r"^KG4([A-Z]|[A-Z]{3})$")


@dataclass(frozen=True)
class Country:
    name: str            # as in cty.dat, e.g. "Fed. Rep. of Germany"
    dxcc: int            # ADIF entity number, 0 if this program doesn't know it (a new entity)
    prefix: str          # the main prefix, e.g. "DL"
    continent: str       # "EU", "NA", ...
    lat: float           # the middle of the country, or of the part this call is in
    lon: float           # east positive (cty.dat itself has west positive)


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


class CtyDat:
    """The country file: entity header lines, then the prefixes and "=whole calls" that
    belong to each, perhaps with their own <lat/lon> and {continent}."""

    def __init__(self, text: str):
        self.prefixes: dict[str, Country] = {}
        self.calls: dict[str, Country] = {}
        self.entities = 0
        for record in text.split(";"):
            head, _, aliases = record.rpartition(":")
            f = [x.strip() for x in head.split(":")]
            if len(f) < 8:
                continue
            main = f[7].lstrip("*")
            try:
                lat, lon = float(f[4]), -float(f[5])
            except ValueError:
                continue
            self.entities += 1
            for raw in aliases.split(","):
                raw = raw.strip()
                if not raw:
                    continue
                here, cont = (lat, lon), f[3]
                if m := re.search(r"<(-?[\d.]+)/(-?[\d.]+)>", raw):
                    here = float(m.group(1)), -float(m.group(2))
                if m := re.search(r"\{(\w\w)\}", raw):
                    cont = m.group(1)
                country = Country(f[0], DXCC_NUMBERS.get(main, 0), main, cont, *here)
                key = re.sub(r"[(\[<{~].*", "", raw).upper()
                if key.startswith("="):
                    self.calls[key[1:]] = country
                else:
                    self.prefixes[key] = country
        self._longest = max((len(p) for p in self.prefixes), default=0)

    def lookup(self, call: str) -> Country | None:
        call = call.strip().upper()
        if call in self.calls:
            return self.calls[call]
        pre = prefix_part(call)
        if pre is None:
            return None
        if _US_KG4.match(pre):
            pre = "K"
        for n in range(min(len(pre), self._longest), 0, -1):
            if pre[:n] in self.prefixes:
                return self.prefixes[pre[:n]]
        return None


class CountryFile(QObject):
    """The newest cty.dat on this computer, kept fresh by downloading."""

    #: another file is in use: earlier lookups may now give something else
    updated = pyqtSignal()
    #: a download didn't work: a sentence for the status bar (the old file stays in use)
    failed = pyqtSignal(str)

    def __init__(self, app: str, version: str, parent=None):
        super().__init__(parent)
        self.app, self.version = app, version
        self.url = CTY_URL
        self._net = QNetworkAccessManager(self)
        self._reply: QNetworkReply | None = None
        self._db: CtyDat | None = None
        self._loaded: tuple[Path, float] | None = None     # the file in use and its time
        self.load()

    # ---- the file ----------------------------------------------------------
    def data_dir(self) -> Path:
        return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.GenericDataLocation))

    def download_path(self) -> Path:
        return self.data_dir() / self.app / "cty.dat"

    def candidates(self) -> list[Path]:
        """Where a cty.dat may be: downloads by any MP app, then other ham programs' copies."""
        data = self.data_dir()
        return [self.download_path(), *sorted(data.glob("mp-*/cty.dat")),
                Path("/usr/share/hamradio-files/cty.dat"), Path("/usr/share/wsjtx/cty.dat"),
                data / "WSJT-X" / "cty.dat", data / "JTDX" / "cty.dat"]

    def load(self) -> bool:
        """Use the newest good file; True if there is one."""
        found = []
        for p in self.candidates():
            try:
                found.append((p.stat().st_mtime, p))
            except OSError:
                continue
        for mtime, path in sorted(found, reverse=True):
            if self._loaded == (path, mtime):
                return True
            try:
                db = CtyDat(path.read_text(encoding="latin-1"))
            except OSError:
                continue
            if db.entities < MIN_ENTITIES:
                continue
            self._db, self._loaded = db, (path, mtime)
            self.updated.emit()
            return True
        return self._db is not None

    @property
    def path(self) -> Path | None:
        return self._loaded[0] if self._loaded else None

    # ---- lookups -----------------------------------------------------------
    @property
    def ready(self) -> bool:
        """False until there is a file: then lookup() can't tell "no country" from "no file"."""
        return self._db is not None

    def lookup(self, call: str) -> Country | None:
        return self._db.lookup(call) if self._db else None

    # ---- downloading -------------------------------------------------------
    def refresh(self, force: bool = False) -> bool:
        """Download a new copy if the newest one is old (or missing). True if one started."""
        self.load()
        fresh = self._loaded is not None and time.time() - self._loaded[1] < MAX_AGE_DAYS * 86400
        if (fresh and not force) or self._reply is not None:
            return False
        req = QNetworkRequest(QUrl(self.url))
        req.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, f"{self.app}/{self.version}")
        req.setTransferTimeout(TIMEOUT_MS)
        self._reply = self._net.get(req)
        self._reply.finished.connect(self._downloaded)
        return True

    def _downloaded(self):
        reply, self._reply = self._reply, None
        error = reply.error() != QNetworkReply.NetworkError.NoError
        reason, data = reply.errorString(), bytes(reply.readAll())
        reply.deleteLater()
        if error:
            self.failed.emit(f"Could not download the country file: {reason}")
        elif CtyDat(data.decode("latin-1")).entities < MIN_ENTITIES:
            self.failed.emit("Could not download the country file: the server sent something else")
        else:
            path = self.download_path()
            tmp = path.with_suffix(".tmp")
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp.write_bytes(data)
                tmp.replace(path)
            except OSError as e:
                self.failed.emit(f"Could not save the country file: {e}")
            else:
                self.load()
