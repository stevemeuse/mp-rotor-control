"""The Bearing / Grid / Stop controls, drawn on the map in the same style as the preset
buttons: dark translucent rounded boxes, a small grey label and a big bold value."""

from __future__ import annotations

from PyQt6.QtCore import QRegularExpression, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QRegularExpressionValidator
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QLineEdit, QWidget

from .basemap import DIM_TEXT, TARGET_COLOR, TEXT_COLOR, PanelButton
from .style import BAD_COLOR, GOOD_COLOR

#: the A button while automatic positioning is on
AUTO_COLOR = GOOD_COLOR

ERROR_COLOR = BAD_COLOR

def _edit_style(color: QColor) -> str:
    return ("QLineEdit { background: transparent; border: none; padding: 0; color: %s;"
            " selection-background-color: #2f6d8a; }" % color.name())


def _big_font(base: QFont) -> QFont:
    f = QFont(base)
    f.setPointSizeF(f.pointSizeF() * 1.45)
    f.setBold(True)
    return f


def grid_validator(parent) -> QRegularExpressionValidator:
    """Accepts a Maidenhead locator as it is typed: up to 8 characters."""
    return QRegularExpressionValidator(
        QRegularExpression(r"^[A-Ra-r]{0,2}([0-9]{0,2}([A-Xa-x]{0,2}([0-9]{0,2})?)?)?$"), parent)


def call_box(parent=None) -> QLineEdit:
    """A callsign entry: letters, digits and "/", shown upper-case."""
    box = QLineEdit(parent)
    box.setPlaceholderText("W1AW")
    box.setMaxLength(14)
    box.setValidator(QRegularExpressionValidator(QRegularExpression(r"^[A-Za-z0-9/]{0,14}$"), box))
    box.textEdited.connect(lambda t: box.setText(t.upper()) if t != t.upper() else None)
    box.setToolTip("Callsign to point at: it is looked up (QRZ.com, HamQTH, Callook.info, HamDB.org, "
                   "CALL3.TXT or its country; see Main ▸ Setup… ▸ Callsign lookup) and the antenna turns to "
                   "its grid square. Press Enter to turn. Ctrl+F jumps here.")
    box.setFixedWidth(QFontMetrics(_big_font(box.font())).horizontalAdvance("DL/W1ABC") + 4)
    return box


class FieldBox(QWidget):
    """A preset-style box holding a grey label and an editable bold value, white unless
    value_color says otherwise."""

    def __init__(self, label: str, editor: QLineEdit, parent=None, value_color: QColor | None = None):
        super().__init__(parent)
        self.editor = editor
        self.error = False
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 0, 10, 0)
        lay.setSpacing(4)
        name = QLabel(label.upper())
        name.setStyleSheet(f"color: {DIM_TEXT.name()}; background: transparent;")
        lay.addWidget(name)
        lay.addStretch(1)
        editor.setFont(_big_font(self.font()))
        editor.setStyleSheet(_edit_style(value_color or TEXT_COLOR))
        editor.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        editor.setFrame(False)
        lay.addWidget(editor)
        editor.setTextMargins(0, 0, 0, 0)
        editor.setContentsMargins(0, 0, 0, 0)
        self.setFixedHeight(QFontMetrics(editor.font()).height() + 10)
        editor.installEventFilter(self)

    def set_error(self, on: bool):
        if on != self.error:
            self.error = on
            self.update()

    def eventFilter(self, obj, e):
        if e.type() in (e.Type.FocusIn, e.Type.FocusOut):
            self.update()
        return False

    def mousePressEvent(self, e):
        if isinstance(self.editor, BearingEdit):
            was = self.editor.hasFocus()
            self.editor.setFocus(Qt.FocusReason.MouseFocusReason)
            if was and self.editor._settled():
                self.editor.start_fresh()
            return
        self.editor.setFocus()
        self.editor.selectAll()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.rect().adjusted(1, 1, -1, -1)
        if self.error:
            pen = QPen(ERROR_COLOR, 2)
        elif self.editor.hasFocus():
            pen = QPen(TARGET_COLOR, 1.5)
        else:
            pen = QPen(QColor(255, 255, 255, 60), 1)
        p.setPen(pen)
        p.setBrush(QColor(48, 62, 76, 230) if self.editor.hasFocus() else QColor(16, 22, 28, 200))
        p.drawRoundedRect(r, 6, 6)
        p.end()


class BearingEdit(QLineEdit):
    """Whole degrees 0-359, shown as "55°" like the presets. Up/Down arrows and the mouse
    wheel step it, wrapping round.

    Clicking (or tabbing) into it empties it, for a fresh bearing to be typed, with the old
    one shown greyed as a placeholder. Left empty, it is still the old bearing: value()
    says so, and leaving the box (or Enter) puts it back."""

    #: focus reasons that mean "the user came here to type": not a window regaining focus
    _CLEAR_ON = (Qt.FocusReason.MouseFocusReason, Qt.FocusReason.TabFocusReason,
                 Qt.FocusReason.BacktabFocusReason, Qt.FocusReason.ShortcutFocusReason)

    def __init__(self, parent=None):
        super().__init__("0°", parent)
        self.setValidator(QRegularExpressionValidator(
            QRegularExpression(r"^(3[0-5][0-9]|[12]?[0-9]{1,2})?°?$"), self))
        self.setMaxLength(4)
        self._previous = 0                    # the bearing before the box was emptied
        self.editingFinished.connect(lambda: self.setValue(self.value()))

    def value(self) -> int:
        if not self.text().strip():
            return self._previous
        try:
            return int(self.text().rstrip("°")) % 360
        except ValueError:
            return self._previous

    def start_fresh(self):
        """Empty the box for a new bearing, keeping the old one as the greyed placeholder."""
        if self.text():
            self._previous = self.value()
            self.setPlaceholderText(f"{self._previous}°")
            self.clear()

    def _settled(self) -> bool:
        """Showing a finished bearing ("270°"), not one being typed ("27")."""
        return bool(self.text()) and self.text() == f"{self.value()}°"

    def focusInEvent(self, e):
        super().focusInEvent(e)
        if e.reason() in self._CLEAR_ON:
            self.start_fresh()

    def mousePressEvent(self, e):
        # already focused (e.g. after Enter): a click on a finished bearing starts afresh too,
        # but a click while typing only moves the cursor
        if self.hasFocus() and self._settled():
            self.start_fresh()
        super().mousePressEvent(e)

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        if not self.text().strip():
            self.setValue(self._previous)     # nothing typed: the old bearing again

    def setValue(self, v: float):
        self._previous = int(round(v)) % 360
        self.setText(f"{self._previous}°")

    def _step(self, n: int):
        self.setValue(self.value() + n)
        self.selectAll()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Up:
            self._step(10 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1)
        elif e.key() == Qt.Key.Key_Down:
            self._step(-10 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else -1)
        else:
            super().keyPressEvent(e)

    def wheelEvent(self, e):
        self._step(1 if e.angleDelta().y() > 0 else -1)
        e.accept()


class AutoButton(PanelButton):
    """A: automatic positioning from WSJT-X / JTDX. Solid green while on."""

    def __init__(self, parent=None):
        super().__init__("A", "Automatic positioning: turn to each station you select in WSJT-X or "
                         "JTDX (double-click a decode). Needs WSJT-X listening on in Setup "
                         "(Ctrl+Shift+A)", parent)
        self.setCheckable(True)

    def colors(self):
        if not self.isChecked():
            return super().colors()
        bg = AUTO_COLOR.lighter(115) if self.underMouse() and not self.isDown() else AUTO_COLOR
        dark = QColor(20, 20, 20)
        return bg, QPen(AUTO_COLOR.darker(140), 2), dark, dark


class ControlPanel(QWidget):
    """Bearing + Turn, Call + Turn, Grid + Turn, Stop, A and P in one row. The main window moves it onto
    whichever map is showing, into the corner chosen in View ▸ Controls position."""

    turnBearing = pyqtSignal()
    turnGrid = pyqtSignal()
    turnCall = pyqtSignal()
    stop = pyqtSignal()
    #: the A button was pressed: automatic positioning on?
    autoToggled = pyqtSignal(bool)
    park = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.bearing_box = BearingEdit()
        self.bearing_box.setToolTip("Bearing to turn to, in degrees. Up/Down or the mouse wheel "
                                    "step it (Shift for 10°). Press Enter to turn.")
        self.bearing_box.setFixedWidth(QFontMetrics(_big_font(self.font())).horizontalAdvance("359°") + 4)
        self.bearing_box.returnPressed.connect(self.turnBearing)
        self.bearing_field = FieldBox("Bearing", self.bearing_box)

        self.grid_box = QLineEdit()
        self.grid_box.setPlaceholderText("JN18eu")
        self.grid_box.setToolTip("Maidenhead grid square to point at (6 characters, e.g. JN18eu). "
                                 "Press Enter to turn. Ctrl+G jumps here.")
        self.grid_box.setMaxLength(8)
        self.grid_box.setValidator(grid_validator(self))
        self.grid_box.setFixedWidth(QFontMetrics(_big_font(self.font())).horizontalAdvance("FN42la00") + 4)
        self.grid_box.returnPressed.connect(self.turnGrid)
        self.grid_box.textEdited.connect(lambda _t: self.grid_field.set_error(False))
        self.grid_field = FieldBox("Grid", self.grid_box)

        self.call_box = call_box()
        self.call_box.returnPressed.connect(self.turnCall)
        self.call_box.textEdited.connect(lambda _t: self.call_field.set_error(False))
        self.call_field = FieldBox("Call", self.call_box)

        turn_b = PanelButton("Turn", "Turn the antenna to this bearing")
        turn_b.clicked.connect(self.turnBearing)
        turn_g = PanelButton("Turn", "Turn the antenna toward the centre of this grid square")
        turn_g.clicked.connect(self.turnGrid)
        turn_c = PanelButton("Turn", "Look up this callsign and turn the antenna toward it")
        turn_c.clicked.connect(self.turnCall)
        stop = PanelButton("Stop", "Stop the rotor (Esc)")
        stop.clicked.connect(self.stop)
        self.auto = AutoButton()
        self.auto.clicked.connect(self.autoToggled)
        park = PanelButton("P", "Park: turn the antenna to the parking direction set in "
                           "Main ▸ Setup… (Ctrl+P)")
        park.clicked.connect(self.park)

        h = self.grid_field.height()
        bw = max(turn_b.content_width(), 64)
        for b in (turn_b, turn_g, turn_c):
            b.setFixedSize(bw, h)
        stop.setFixedHeight(h)
        stop.setFixedWidth(bw)
        for b in (self.auto, park):
            b.setFixedSize(h, h)
        #: "top-left", "top-right", "bottom-left" or "bottom-right" of the map
        self.corner = "top-left"

        lay = QGridLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        for col, w in enumerate((self.bearing_field, turn_b, None, self.call_field, turn_c, None,
                                 self.grid_field, turn_g, None, stop, self.auto, park)):
            if w is None:
                lay.setColumnMinimumWidth(col, 6)      # a little air between the groups
            else:
                lay.addWidget(w, 0, col)
        self.adjustSize()
