"""View ▸ Callsign lookup window: everything the lookup sources returned for the last
callsign looked up, photo included, in the same dark style as the maps."""

from __future__ import annotations

import html
import math
import re

from PyQt6.QtCore import QRectF, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPixmap
from PyQt6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PyQt6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from . import geo
from .basemap import DIM_TEXT, TARGET_COLOR, TEXT_COLOR
from .style import BG_COLOR
from .callsign import AGENT, TIMEOUT_MS, merge_records

PHOTO_SIZE = 240
TITLE = "Callsign lookup"
#: a station's page on each service that has one; QRZ.com's is always offered
_PAGES = {"QRZ.com": "https://www.qrz.com/db/{call}", "HamQTH": "https://www.hamqth.com/{call}",
          "Callook.info": "https://callook.info/{call}", "HamDB.org": "https://hamdb.org/{call}"}

_BOX_STYLE = ("QFrame#card { background: rgba(16, 22, 28, 200); border: 1px solid rgba(255, 255, 255, 60);"
              " border-radius: 6px; }")
_LINK_STYLE = f"color: {TARGET_COLOR.name()};"

#: where the source got the coordinates ("geoloc")
_GEOLOC = {"user": "set by the operator", "geocode": "from the address", "grid": "from the grid square",
           "zip": "from the ZIP code", "state": "from the state", "dxcc": "from the country",
           "none": "unknown"}


def _yes_no(v: str) -> str:
    return {"1": "Yes", "0": "No"}.get(v, v)


def _web_url(url: str) -> str:
    """A web address as a station typed it, with https:// if it has no scheme; "" if not http(s)."""
    url = url.strip()
    if url and not re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:(?!\d)", url):
        url = "https://" + url
    return url if url.lower().startswith(("http://", "https://")) else ""


def _link(url: str, text: str | None = None) -> str:
    return (f'<a style="{_LINK_STYLE} text-decoration: none;" href="{html.escape(url)}">'
            f"{html.escape(text or url)}</a>")


class LookupWindow(QWidget):
    """One window, reused: show_lookup() while asking, then show_results()."""

    #: the user closed the window (the app turns the View menu option off)
    closed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent, Qt.WindowType.Window)
        self.setWindowTitle(TITLE)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)  # don't take focus from the map
        self.resize(640, 560)
        self.setStyleSheet(f"LookupWindow, QScrollArea, QWidget#page {{ background: {BG_COLOR.name()}; }}"
                           f"QLabel {{ color: {TEXT_COLOR.name()}; background: transparent; }}" + _BOX_STYLE)
        self._net = QNetworkAccessManager(self)
        self._net.finished.connect(self._image_done)
        self._image_url = ""

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        page = QWidget()
        page.setObjectName("page")
        scroll.setWidget(page)
        self._lay = QVBoxLayout(page)
        self._lay.setContentsMargins(16, 16, 16, 16)
        self._lay.setSpacing(12)

        # --- header: photo, then call, name, address, links
        header = QHBoxLayout()
        header.setSpacing(16)
        self.photo = QLabel()
        self.photo.setFixedSize(PHOTO_SIZE, PHOTO_SIZE)
        self.photo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.photo.setObjectName("card")
        self.photo.setStyleSheet(f"QLabel#card {{ background: rgba(16, 22, 28, 200); "
                                 f"color: {DIM_TEXT.name()};"
                                 " border: 1px solid rgba(255, 255, 255, 60); border-radius: 6px; }")
        header.addWidget(self.photo, 0, Qt.AlignmentFlag.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(4)
        self.call = QLabel()
        f = QFont(self.font())
        f.setPointSizeF(f.pointSizeF() * 2.4)
        f.setBold(True)
        self.call.setFont(f)
        self.call.setStyleSheet(f"color: {TARGET_COLOR.name()};")
        self.name = QLabel()
        f = QFont(self.font())
        f.setPointSizeF(f.pointSizeF() * 1.3)
        f.setBold(True)
        self.name.setFont(f)
        self.address = QLabel()
        self.address.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.links = QLabel()
        self.links.setOpenExternalLinks(True)
        self.links.setTextFormat(Qt.TextFormat.RichText)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet(f"color: {DIM_TEXT.name()};")
        for w in (self.call, self.name, self.address, self.links, self.note):
            w.setWordWrap(True)
            text.addWidget(w)
        text.addStretch(1)
        header.addLayout(text, 1)
        self._lay.addLayout(header)

        # --- the rest, as cards in a grid
        self._grid = QGridLayout()
        self._grid.setSpacing(6)
        self._lay.addLayout(self._grid)
        self._lay.addStretch(1)
        self.show_message("Look up a callsign in the Call box to see what the lookup sources have on it.")

    # ------------------------------------------------------------- states
    def _clear(self):
        while self._grid.count():
            w = self._grid.takeAt(0).widget()
            if w is not None:
                w.hide()                    # gone now; deleteLater() only acts on the next event
                w.setParent(None)
                w.deleteLater()
        for w in (self.call, self.name, self.address, self.links, self.note):
            w.clear()
        self._image_url = ""
        self.photo.setPixmap(QPixmap())
        self.photo.setText("")
        self.photo.setToolTip("")

    def show_message(self, text: str, call: str = ""):
        self._clear()
        self.call.setText(call)
        self.note.setText(text)
        self.setWindowTitle(f"{TITLE} — {call}" if call else TITLE)

    def show_lookup(self, call: str):
        self.show_message("Looking up…", call)

    def show_results(self, results: list[tuple[str, dict[str, str] | None, str]], call: str = "",
                     station: tuple[float, float] | None = None, units: str = "km",
                     notes: str = "", pending: bool = False):
        """results: (source, record or None, error) from each source asked, in order; station:
        our (lat, lon) for the bearing and distance; notes: why, if there are no results at
        all; pending: QRZ.com is still to answer."""
        sources = [source for source, rec, _ in results if rec]
        # a source that merely doesn't know the call matters only if none does
        errors = [f"{source}: {error}" for source, rec, error in results if not rec
                  and not (sources and re.match(r"(callsign )?not found", error, re.IGNORECASE))]
        if not sources:
            self.show_message("\n".join(errors) or notes or "Not found", call)
            return
        rec = merge_records([rec for _, rec, _ in results if rec])
        self._clear()
        g = rec.get
        call = g("call", call).upper()
        self.setWindowTitle(f"{TITLE} — {call}")
        self.call.setText(call)
        # name_fmt already has the nickname in it: First "Nick" Last
        nick = f'"{g("nickname")}"' if g("nickname") else ""
        name = g("name_fmt") or " ".join(x for x in (g("fname", ""), nick, g("name", "")) if x)
        self.name.setText(name)
        parts = (g("addr2", "") + ("," if g("state") else ""), g("state", ""), g("zip", ""))
        town = " ".join(x for x in parts if x)
        lines = [x for x in (g("attn"), g("addr1"), town.strip(" ,"), g("country")) if x]
        self.address.setText("\n".join(lines))
        quoted = QUrl.toPercentEncoding(call).data().decode()
        links = [_link(page.format(call=quoted), f"{source} page") for source, page in _PAGES.items()
                 if source == "QRZ.com" or source in sources]
        if g("email"):
            links.append(_link(f"mailto:{g('email')}", g("email")))
        if _web_url(g("url", "")):
            links.append(_link(_web_url(g("url")), "Website"))
        self.links.setText("&nbsp;&nbsp;·&nbsp;&nbsp;".join(links))
        notes_shown = ["From " + ", ".join(sources)] + errors
        if g("_subexp") == "non-subscriber":
            notes_shown.append("This QRZ.com account has no XML subscription, so QRZ gives only the "
                               "name and country: no grid square, photo or other details.")
        if pending:
            notes_shown.append("Asking QRZ.com for more…")
        self.note.setText("\n".join(notes_shown))

        cards: list[tuple[str, str]] = []
        lat, lon = _num(g("lat")), _num(g("lon"))
        if (lat is None or lon is None) and g("grid") and geo.is_valid_grid(g("grid")):
            lat, lon = geo.grid_to_latlon(g("grid"))
        if g("grid"):
            cards.append(("Grid", g("grid")))
        if station is not None and lat is not None and lon is not None:
            b, d = geo.bearing_distance(station[0], station[1], lat, lon)
            d = d / geo.KM_PER_MILE if units == "mi" else d
            cards.append(("Bearing", f"{b:.0f}°  (long path {(b + 180) % 360:.0f}°)"))
            cards.append(("Distance", f"{d:,.0f} {units}"))
        if lat is not None and lon is not None:
            where = f"{abs(lat):.3f}°{'N' if lat >= 0 else 'S'}  {abs(lon):.3f}°{'E' if lon >= 0 else 'W'}"
            src = _GEOLOC.get(g("geoloc", ""), "")
            cards.append(("Location", where + (f"  ({src})" if src else "")))
        for label, key in (("County", "county"), ("DXCC", "dxcc"), ("CQ zone", "cqzone"),
                           ("ITU zone", "ituzone"), ("IOTA", "iota"), ("Licence class", "class"),
                           ("Licence status", "status"),
                           ("Licence codes", "codes"), ("Licensed", "efdate"), ("Expires", "expdate"),
                           ("Trustee", "trustee"),
                           ("Previous call", "p_call"), ("Aliases", "aliases"), ("QSL manager", "qslmgr"),
                           ("Time zone", "timezone"), ("UTC offset", "gmtoffset"), ("Born", "born"),
                           ("Profile views", "u_views"), ("Updated", "moddate")):
            if g(key):
                cards.append((label, g(key)))
        qsl = [f"{n} {_yes_no(g(k))}" for n, k in (("LoTW", "lotw"), ("eQSL", "eqsl"), ("Paper", "mqsl"))
               if g(k)]
        if qsl:
            cards.append(("QSL", "   ".join(qsl)))
        for i, (label, value) in enumerate(cards):
            self._grid.addWidget(_card(label, value), i // 3, i % 3)
        for col in range(3):
            self._grid.setColumnStretch(col, 1)

        if _web_url(g("image", "")):
            self.photo.setText("Loading photo…")
            self._image_url = _web_url(g("image"))
            req = QNetworkRequest(QUrl(self._image_url))
            req.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, AGENT)
            req.setTransferTimeout(TIMEOUT_MS)
            self._net.get(req)
        else:
            self._show_default_photo("No photo")

    # ------------------------------------------------------------- photo
    def _image_done(self, reply: QNetworkReply):
        reply.deleteLater()
        if reply.request().url().toString() != self._image_url:
            return                                  # a photo for an earlier lookup
        img = QImage()
        failed = reply.error() != QNetworkReply.NetworkError.NoError
        if failed or not img.loadFromData(bytes(reply.readAll())):
            self._show_default_photo("Photo unavailable")
            return
        pm = QPixmap.fromImage(img).scaled(PHOTO_SIZE - 8, PHOTO_SIZE - 8, Qt.AspectRatioMode.KeepAspectRatio,
                                           Qt.TransformationMode.SmoothTransformation)
        self.photo.setPixmap(pm)

    def _show_default_photo(self, why: str):
        self.photo.setText("")
        self.photo.setPixmap(default_photo(PHOTO_SIZE - 8, self.devicePixelRatioF()))
        self.photo.setToolTip(why)

    def closeEvent(self, e):
        self.closed.emit()
        super().closeEvent(e)


def default_photo(size: int, dpr: float = 1.0) -> QPixmap:
    """A muted, generic head-and-shoulders silhouette for a callsign with no photo."""
    pm = QPixmap(round(size * dpr), round(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    d = size * 0.86                                     # the disc behind the figure
    disc = QRectF((size - d) / 2, (size - d) / 2, d, d)
    clip = QPainterPath()
    clip.addEllipse(disc)
    p.setClipPath(clip)
    back, figure = QColor(DIM_TEXT), QColor(DIM_TEXT)
    back.setAlpha(22)
    figure.setAlpha(60)
    p.fillRect(disc, back)
    p.setBrush(figure)
    cx, r = size / 2, d * 0.19                          # head
    head_cy = disc.top() + d * 0.38
    p.drawEllipse(QRectF(cx - r, head_cy - r, 2 * r, 2 * r))
    w = d * 0.72                                        # shoulders, cut off by the disc
    top = head_cy + r + d * 0.05
    p.drawRoundedRect(QRectF(cx - w / 2, top, w, d), w * 0.45, w * 0.45)
    p.end()
    return pm


def _num(s) -> float | None:
    try:
        v = float(s)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _card(label: str, value: str) -> QFrame:
    """A small grey label over a bold value, in the map controls' box style."""
    box = QFrame()
    box.setObjectName("card")
    lay = QVBoxLayout(box)
    lay.setContentsMargins(10, 6, 10, 6)
    lay.setSpacing(1)
    name = QLabel(label.upper())
    f = QFont(name.font())
    f.setPointSizeF(f.pointSizeF() * 0.85)
    name.setFont(f)
    name.setStyleSheet(f"color: {DIM_TEXT.name()};")
    val = QLabel(value)
    f = QFont(val.font())
    f.setBold(True)
    val.setFont(f)
    val.setWordWrap(True)
    val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    lay.addWidget(name)
    lay.addWidget(val)
    return box
