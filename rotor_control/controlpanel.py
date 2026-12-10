"""The Bearing / Grid / Stop controls, drawn on the map in the same style as the preset
buttons: dark translucent rounded boxes, a small grey label and a big bold value."""

from __future__ import annotations

from PyQt6.QtCore import QRegularExpression, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen, QRegularExpressionValidator
from PyQt6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QLineEdit, QWidget

from .basemap import DIM_TEXT, TARGET_COLOR, TEXT_COLOR, PanelButton

ERROR_COLOR = QColor("#ff5d5d")

_EDIT_STYLE = ("QLineEdit { background: transparent; border: none; padding: 0; color: %s;"
               " selection-background-color: #2f6d8a; }" % TEXT_COLOR.name())


def _big_font(base: QFont) -> QFont:
    f = QFont(base)
    f.setPointSizeF(f.pointSizeF() * 1.45)
    f.setBold(True)
    return f


class FieldBox(QWidget):
    """A preset-style box holding a grey label and an editable bold value."""

    def __init__(self, label: str, editor: QLineEdit, parent=None):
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
        editor.setStyleSheet(_EDIT_STYLE)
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
    wheel step it, wrapping round."""

    def __init__(self, parent=None):
        super().__init__("0°", parent)
        self.setValidator(QRegularExpressionValidator(
            QRegularExpression(r"^(3[0-5][0-9]|[12]?[0-9]{1,2})?°?$"), self))
        self.setMaxLength(4)
        self.editingFinished.connect(lambda: self.setValue(self.value()))

    def value(self) -> int:
        try:
            return int(self.text().rstrip("°")) % 360
        except ValueError:
            return 0

    def setValue(self, v: float):
        self.setText(f"{int(round(v)) % 360}°")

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


class ControlPanel(QWidget):
    """Bearing + Turn, Grid + Turn and Stop in one row. The main window moves it onto
    whichever map is showing, into the corner chosen in View ▸ Controls position."""

    turnBearing = pyqtSignal()
    turnGrid = pyqtSignal()
    stop = pyqtSignal()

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
        self.grid_box.setValidator(QRegularExpressionValidator(
            QRegularExpression(r"^[A-Ra-r]{0,2}([0-9]{0,2}([A-Xa-x]{0,2}([0-9]{0,2})?)?)?$"), self))
        self.grid_box.setFixedWidth(QFontMetrics(_big_font(self.font())).horizontalAdvance("FN42la00") + 4)
        self.grid_box.returnPressed.connect(self.turnGrid)
        self.grid_box.textEdited.connect(lambda _t: self.grid_field.set_error(False))
        self.grid_field = FieldBox("Grid", self.grid_box)

        turn_b = PanelButton("Turn", "Turn the antenna to this bearing")
        turn_b.clicked.connect(self.turnBearing)
        turn_g = PanelButton("Turn", "Turn the antenna toward the centre of this grid square")
        turn_g.clicked.connect(self.turnGrid)
        stop = PanelButton("Stop", "Stop the rotor (Esc)")
        stop.clicked.connect(self.stop)

        h = self.grid_field.height()
        bw = max(turn_b.content_width(), 64)
        for b in (turn_b, turn_g):
            b.setFixedSize(bw, h)
        stop.setFixedHeight(h)
        stop.setFixedWidth(bw)
        #: "top-left", "top-right", "bottom-left" or "bottom-right" of the map
        self.corner = "top-left"

        lay = QGridLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        for col, w in enumerate((self.bearing_field, turn_b, None, self.grid_field, turn_g, None, stop)):
            if w is None:
                lay.setColumnMinimumWidth(col, 6)      # a little air between the groups
            else:
                lay.addWidget(w, 0, col)
        self.adjustSize()
