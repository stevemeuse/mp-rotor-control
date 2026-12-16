"""Compact view: a small horizontal window with no map. On the left a compass rose (click
it to turn) with the Bearing box below; in the middle the eight preset slots; on the right
the Call and Grid boxes and the rotor buttons (Long Path, Stop, Park, Auto and the moon
buttons)."""

from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen, QPolygonF
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from . import geo
from .basemap import (DIM_TEXT, LONG_PATH_COLOR, MOON_COLOR, OFFLINE, ROTOR_COLOR, SHORT_PATH_COLOR,
                      TARGET_COLOR, TEXT_COLOR, LongPathButton, MoonTrackButton, PanelButton, PresetButton)
from .style import BG_COLOR
from .controlpanel import AutoButton, BearingEdit, FieldBox, _big_font, call_box, grid_validator
from .settings import MAX_PRESETS

#: rows of preset slots; the slots fill the first column top to bottom, then the second
PRESET_ROWS = 4


#: the read-out goes back below the centre only once the needle is this far clear of it
READOUT_HYSTERESIS_DEG = 15.0
#: room kept between the needle (3 px wide, with an arrowhead) and the read-out's edge
READOUT_MARGIN_PX = 4.0


def readout_half_angle(radius: float, w: float, h: float) -> float:
    """How far (degrees) either side of straight down the needle still crosses a read-out of
    w x h centred 0.4 * radius below the centre: the ray must clear the corners of its top edge."""
    near = 0.4 * radius - h / 2.0                 # distance from the centre to its top edge
    if near <= 0:
        return 180.0                               # the read-out covers the centre: always in the way
    return math.degrees(math.atan2(w / 2.0 + READOUT_MARGIN_PX, near))


def readout_up(az: float | None, up_now: bool, half_angle: float,
               hysteresis: float = READOUT_HYSTERESIS_DEG) -> bool:
    """Should the heading read-out sit above the centre? Only when the needle would cross it
    below; and once up it stays up until the needle is `hysteresis` degrees clear, so a
    reading that wobbles at the edge, or a turn that grazes it, doesn't make it jump."""
    if az is None:
        return False
    from_south = abs((az - 180.0 + 180.0) % 360.0 - 180.0)    # 0 = pointing straight down
    if up_now:
        return from_south <= half_angle + hysteresis
    return from_south < half_angle


def bearing_from_center(dx: float, dy: float) -> float:
    """Compass bearing (0 = up/north, clockwise) of a point dx right and dy down of the centre."""
    return math.degrees(math.atan2(dx, -dy)) % 360.0


class CompassRose(QWidget):
    """A compass card with the rotor heading as a needle from the centre, the target as a
    dashed line, and the beamwidth as a faint wedge. A click turns the antenna there."""

    #: bearing (whole degrees) -- a click on the rose
    bearingClicked = pyqtSignal(float)
    #: bearing under the cursor, NaN when it leaves the rose
    hoverBearing = pyqtSignal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumSize(150, 150)
        self.rotor_az: float | None = None
        self.rotor_connected = False
        self.target_bearing: float | None = None
        #: on the long path: the short-path bearing it replaced, drawn faintly, as on the maps
        self.short_path_bearing: float | None = None
        self.long_path = False
        self.beamwidth = 30.0
        self.moon: geo.MoonInfo | None = None
        self._hover: float | None = None
        self._readout_up = False                  # the heading read-out is above the centre

    def sizeHint(self) -> QSize:
        return QSize(190, 190)

    # ---------------------------------------------------------- geometry
    def _center_radius(self) -> tuple[QPointF, float]:
        r = min(self.width(), self.height()) / 2.0 - 4.0
        return QPointF(self.width() / 2.0, self.height() / 2.0), max(r, 10.0)

    def _point(self, c: QPointF, bearing: float, r: float) -> QPointF:
        a = math.radians(bearing)
        return QPointF(c.x() + r * math.sin(a), c.y() - r * math.cos(a))

    def bearing_at(self, pos: QPointF) -> float | None:
        """The bearing under pos, or None outside the rose or right on its centre."""
        c, r = self._center_radius()
        dx, dy = pos.x() - c.x(), pos.y() - c.y()
        d = math.hypot(dx, dy)
        if d > r or d < 3.0:
            return None
        return bearing_from_center(dx, dy)

    # ------------------------------------------------------------- mouse
    def mouseMoveEvent(self, e):
        b = self.bearing_at(e.position())
        self.setCursor(Qt.CursorShape.CrossCursor if b is not None else Qt.CursorShape.ArrowCursor)
        if b != self._hover:
            self._hover = b
            self.hoverBearing.emit(float("nan") if b is None else b)
            self.update()

    def leaveEvent(self, e):
        if self._hover is not None:
            self._hover = None
            self.hoverBearing.emit(float("nan"))
            self.update()
        super().leaveEvent(e)

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        b = self.bearing_at(e.position())
        if b is not None:
            self.bearingClicked.emit(float(round(b) % 360))

    # ------------------------------------------------------------- paint
    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        c, r = self._center_radius()

        # the card
        p.setPen(QPen(QColor(255, 255, 255, 90), 1.5))
        p.setBrush(QColor(24, 33, 42))
        p.drawEllipse(c, r, r)

        # beamwidth wedge around the rotor heading
        if self.rotor_az is not None:
            half = min(180.0, max(1.0, self.beamwidth)) / 2.0
            color = QColor(ROTOR_COLOR if self.rotor_connected else OFFLINE)
            color.setAlpha(45)
            path = QPainterPath(c)
            box = QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r)
            # Qt angles: 0 = 3 o'clock, counter-clockwise; bearings: 0 = 12 o'clock, clockwise
            path.arcTo(box, 90.0 - (self.rotor_az - half), -2 * half)
            path.closeSubpath()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawPath(path)

        # ticks every 5°, longer every 10° and 30°
        for deg in range(0, 360, 5):
            if deg % 30 == 0:
                length, pen = 0.12 * r, QPen(QColor(255, 255, 255, 170), 1.6)
            elif deg % 10 == 0:
                length, pen = 0.07 * r, QPen(QColor(255, 255, 255, 120), 1.2)
            else:
                length, pen = 0.04 * r, QPen(QColor(255, 255, 255, 70), 1.0)
            p.setPen(pen)
            p.drawLine(self._point(c, deg, r - 1), self._point(c, deg, r - 1 - length))

        # N E S W and the 30° numbers
        small = QFont(self.font())
        small.setPointSizeF(max(6.0, small.pointSizeF() * 0.8))
        bold = QFont(self.font())
        bold.setBold(True)
        for deg in range(0, 360, 30):
            cardinal = {0: "N", 90: "E", 180: "S", 270: "W"}.get(deg)
            p.setFont(bold if cardinal else small)
            p.setPen(TEXT_COLOR if cardinal else DIM_TEXT)
            at = self._point(c, deg, r * 0.72)
            p.drawText(QRectF(at.x() - 20, at.y() - 10, 40, 20), Qt.AlignmentFlag.AlignCenter,
                       cardinal or str(deg))

        # the moon on the rim, dim while it is below the horizon
        if self.moon is not None:
            mc = QColor(MOON_COLOR)
            if self.moon.el < 0.0:
                mc.setAlpha(90)
            p.setPen(QPen(QColor(20, 20, 20), 1))
            p.setBrush(mc)
            p.drawEllipse(self._point(c, self.moon.az, r - 0.2 * r), 0.05 * r, 0.05 * r)

        # where the cursor would turn the antenna
        if self._hover is not None:
            p.setPen(QPen(QColor(255, 255, 255, 110), 1, Qt.PenStyle.DotLine))
            p.drawLine(c, self._point(c, self._hover, r))

        # the original short path, faint, while the antenna is on the long path
        if self.short_path_bearing is not None:
            p.setPen(QPen(SHORT_PATH_COLOR, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(c, self._point(c, self.short_path_bearing, r))

        # the target: dashed, yellow in long-path mode
        if self.target_bearing is not None:
            tc = LONG_PATH_COLOR if self.long_path else TARGET_COLOR
            p.setPen(QPen(tc, 2, Qt.PenStyle.DashLine))
            p.drawLine(c, self._point(c, self.target_bearing, r))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(tc)
            tip = self._point(c, self.target_bearing, r)
            p.drawPolygon(QPolygonF([tip, self._point(c, self.target_bearing - 4, r + 7),
                                     self._point(c, self.target_bearing + 4, r + 7)]))

        # the rotor needle from the centre
        needle = ROTOR_COLOR if self.rotor_connected else OFFLINE
        if self.rotor_az is not None:
            p.setPen(QPen(needle, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            end = self._point(c, self.rotor_az, r * 0.9)
            p.drawLine(c, end)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(needle)
            p.drawPolygon(QPolygonF([self._point(c, self.rotor_az, r * 0.98),
                                     self._point(c, self.rotor_az - 5, r * 0.84),
                                     self._point(c, self.rotor_az + 5, r * 0.84)]))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(needle)
        p.drawEllipse(c, 4, 4)

        # the heading read-out: below the centre, unless the needle would run through it
        big = _big_font(self.font())
        text = "—" if self.rotor_az is None else f"{self.rotor_az:.0f}°"
        fm = QFontMetrics(big)
        w, h = fm.horizontalAdvance("359°") + 14, fm.height() + 4
        self._readout_up = readout_up(self.rotor_az, self._readout_up, readout_half_angle(r, w, h))
        cy = c.y() + (-r * 0.4 if self._readout_up else r * 0.4)
        pill = QRectF(c.x() - w / 2, cy - h / 2, w, h)
        p.setBrush(QColor(16, 22, 28, 215))
        p.setPen(QPen(QColor(255, 255, 255, 60), 1))
        p.drawRoundedRect(pill, 6, 6)
        p.setFont(big)
        p.setPen(needle if self.rotor_az is not None else DIM_TEXT)
        p.drawText(pill, Qt.AlignmentFlag.AlignCenter, text)
        p.end()


class EmptyPresetButton(PresetButton):
    """An unused preset slot: a dimmed box with its Alt+N shortcut, and nothing to click."""

    def __init__(self, slot: int, parent=None):
        super().__init__(f"Alt+{slot}", 0.0, "", parent)
        self.setToolTip(f"Preset {slot} is not set: add it in Main ▸ Setup… ▸ Presets")
        self.setCursor(Qt.CursorShape.ArrowCursor)

    def value_text(self) -> str:
        return "—"

    def colors(self):
        dim = QColor(DIM_TEXT)
        dim.setAlpha(90)
        return QColor(16, 22, 28, 110), QPen(QColor(255, 255, 255, 30), 1), dim, dim


class CompactView(QWidget):
    """The compact layout. The main window wires its signals to the same actions as the maps."""

    title = "Compact"

    bearingClicked = pyqtSignal(float)      # a click on the compass rose
    hoverBearing = pyqtSignal(float)        # the bearing under the cursor, NaN off the rose
    turnBearing = pyqtSignal()              # Enter in the Bearing box
    turnGrid = pyqtSignal()                 # Enter in the Grid box, or its Turn button
    turnCall = pyqtSignal()                 # Enter in the Call box, or its Turn button
    presetChosen = pyqtSignal(str, float)   # label, heading
    longPathToggled = pyqtSignal(bool)
    stop = pyqtSignal()
    park = pyqtSignal()
    autoClicked = pyqtSignal(bool)
    moonPointRequested = pyqtSignal()
    moonTrackToggled = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.target_bearing: float | None = None

        # --- left: compass and Bearing box
        self.compass = CompassRose()
        self.compass.bearingClicked.connect(self.bearingClicked)
        self.compass.hoverBearing.connect(self.hoverBearing)
        self.bearing_box = BearingEdit()
        self.bearing_box.setToolTip("Bearing to turn to, in degrees. Up/Down or the mouse wheel "
                                    "step it (Shift for 10°). Press Enter to turn.")
        self.bearing_box.setFixedWidth(QFontMetrics(_big_font(self.font())).horizontalAdvance("359°") + 4)
        self.bearing_box.returnPressed.connect(self.turnBearing)
        self.bearing_field = FieldBox("Bearing", self.bearing_box)
        left = QVBoxLayout()
        left.setSpacing(6)
        left.addWidget(self.compass, 1)
        left.addWidget(self.bearing_field, 0, Qt.AlignmentFlag.AlignHCenter)

        # --- middle: the eight preset slots
        self._presets_lay = QGridLayout()
        self._presets_lay.setSpacing(4)
        self.preset_buttons: list[PresetButton] = []

        # --- right: Call and Grid boxes and the rotor buttons
        self.call_box = call_box()
        self.call_box.returnPressed.connect(self.turnCall)
        self.call_box.textEdited.connect(lambda _t: self.call_field.set_error(False))
        # Call and Grid values in the light blue of the target line (and of the sister projects)
        self.call_field = FieldBox("Call", self.call_box, value_color=TARGET_COLOR)
        turn_c = PanelButton("Turn", "Look up this callsign and turn the antenna toward it")
        turn_c.clicked.connect(self.turnCall)
        self.grid_box = QLineEdit()
        self.grid_box.setPlaceholderText("JN18eu")
        self.grid_box.setToolTip("Maidenhead grid square to point at (6 characters, e.g. JN18eu). "
                                 "Press Enter to turn.")
        self.grid_box.setMaxLength(8)
        self.grid_box.setValidator(grid_validator(self))
        self.grid_box.setFixedWidth(QFontMetrics(_big_font(self.font())).horizontalAdvance("FN42la00") + 4)
        self.grid_box.returnPressed.connect(self.turnGrid)
        self.grid_box.textEdited.connect(lambda _t: self.grid_field.set_error(False))
        self.grid_field = FieldBox("Grid", self.grid_box, value_color=TARGET_COLOR)
        turn_g = PanelButton("Turn", "Turn the antenna toward the centre of this grid square")
        turn_g.clicked.connect(self.turnGrid)
        self.long_path = LongPathButton()
        self.long_path.clicked.connect(self.longPathToggled)
        stop = PanelButton("Stop", "Stop the rotor (Esc)")
        stop.clicked.connect(self.stop)
        park = PanelButton("Park", "Park: turn the antenna to the parking direction set in "
                           "Main ▸ Setup… (Ctrl+P)")
        park.clicked.connect(self.park)
        self.auto = AutoButton()
        self.auto.label = "Auto"
        self.auto.clicked.connect(self.autoClicked)
        self.moon_point = PanelButton("Point at Moon", "Turn the antenna to the moon's azimuth now (Ctrl+M)")
        self.moon_point.clicked.connect(self.moonPointRequested)
        self.moon_track = MoonTrackButton()
        self.moon_track.clicked.connect(self.moonTrackToggled)

        h = self.grid_field.height()
        rows = ((self.call_field, turn_c), (self.grid_field, turn_g), (self.long_path, stop),
                (park, self.auto), (self.moon_point, self.moon_track))
        w = max([self.grid_field.sizeHint().width(), self.call_field.sizeHint().width()]
                + [b.content_width() for row in rows[2:] for b in row])
        buttons = QGridLayout()
        buttons.setSpacing(4)
        for r, row in enumerate(rows):
            for col, b in enumerate(row):
                b.setFixedSize(w, h)
                buttons.addWidget(b, r, col)
        self.set_show_moon(False)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(16)
        lay.addLayout(left, 1)
        lay.addLayout(self._presets_lay)
        lay.addLayout(buttons)
        for i in (1, 2):
            lay.setAlignment(lay.itemAt(i).layout(), Qt.AlignmentFlag.AlignVCenter)
        self.set_presets([])

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), BG_COLOR)
        p.end()

    # ------------------------------------------------- what the app sets
    def set_rotor(self, az: float | None, connected: bool):
        self.compass.rotor_az, self.compass.rotor_connected = az, connected
        self.compass.update()

    @property
    def rotor_az(self) -> float | None:
        return self.compass.rotor_az

    def set_target(self, lat, lon, bearing: float | None, short_path=None):
        self.target_bearing = bearing
        self.compass.target_bearing = bearing
        self.compass.short_path_bearing = None if short_path is None else short_path[0] % 360.0
        self.compass.update()
        self._refresh_presets()

    def set_long_path(self, on: bool):
        self.long_path.setChecked(on)
        self.compass.long_path = on
        self.compass.update()

    def set_beamwidth(self, degrees: float):
        self.compass.beamwidth = float(degrees)
        self.compass.update()

    def set_show_moon(self, on: bool):
        self.moon_point.setVisible(on)
        self.moon_track.setVisible(on)

    def set_moon(self, info: geo.MoonInfo | None):
        self.compass.moon = info
        self.compass.update()

    def set_moon_tracking(self, on: bool):
        self.moon_track.setChecked(on)

    def set_presets(self, presets: list[tuple[int, str, float]]):
        """presets: (slot 1-8, label, heading) for the slots in use; the rest are shown empty."""
        for b in self.preset_buttons:
            self._presets_lay.removeWidget(b)
            b.setParent(None)
            b.deleteLater()
        by_slot = {slot: (label, heading) for slot, label, heading in presets}
        self.preset_buttons = []
        for slot in range(1, MAX_PRESETS + 1):
            if slot in by_slot:
                label, heading = by_slot[slot]
                b = PresetButton(label, heading, f"Alt+{slot}")
                b.clicked.connect(lambda _=False, lb=label, hd=heading: self.presetChosen.emit(lb, hd))
            else:
                b = EmptyPresetButton(slot)
            self.preset_buttons.append(b)
        w = max(b.content_width() for b in self.preset_buttons)
        for i, b in enumerate(self.preset_buttons):
            b.setFixedSize(w, b.sizeHint().height())
            self._presets_lay.addWidget(b, i % PRESET_ROWS, i // PRESET_ROWS)
        self._refresh_presets()

    def _refresh_presets(self):
        t = self.target_bearing
        for b in self.preset_buttons:
            b.set_active(not isinstance(b, EmptyPresetButton) and t is not None
                         and abs((b.heading - t + 180.0) % 360.0 - 180.0) < 0.05)
