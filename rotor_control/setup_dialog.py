"""Main ▸ Setup… dialog."""

from __future__ import annotations

from PyQt6.QtCore import QRegularExpression, Qt
from PyQt6.QtGui import QRegularExpressionValidator
from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QCompleter, QDialog,
                             QDialogButtonBox, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout,
                             QLabel, QLineEdit, QPushButton, QRadioButton, QSpinBox, QTabWidget,
                             QVBoxLayout, QWidget)

from . import geo, hamlib
from .serialports import list_serial_ports, user_can_access
from .settings import BAUD_RATES, MAX_PRESETS, PRESET_LABEL_MAX, Settings


class SetupDialog(QDialog):
    def __init__(self, settings: Settings, parent=None, current_heading: float | None = None):
        super().__init__(parent)
        self.setWindowTitle("Setup")
        self.setMinimumWidth(680)
        self._s = settings
        self._current_heading = current_heading

        root = QVBoxLayout(self)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs)
        main_page = QWidget()
        main = QVBoxLayout(main_page)
        self.tabs.addTab(main_page, "Station && Rotor")
        self.tabs.addTab(self._build_presets_page(), "Presets")

        # ---------------------------------------------------------- station
        station = QGroupBox("Station")
        sf = QFormLayout(station)
        self.grid_edit = QLineEdit(settings.grid)
        self.grid_edit.setPlaceholderText("e.g. FN42la")
        self.grid_edit.setMaxLength(8)
        self.grid_edit.setValidator(QRegularExpressionValidator(
            QRegularExpression(r"^[A-Ra-r]{0,2}([0-9]{0,2}([A-Xa-x]{0,2}([0-9]{0,2})?)?)?$"), self))
        self.grid_edit.textChanged.connect(self._update_grid_info)
        self.grid_info = QLabel()
        self.grid_info.setStyleSheet("color: palette(mid);")
        sf.addRow("Maidenhead grid square:", self.grid_edit)
        sf.addRow("", self.grid_info)
        self.units = QComboBox()
        self.units.addItem("Kilometres", "km")
        self.units.addItem("Miles", "mi")
        self.units.setCurrentIndex(0 if settings.units == "km" else 1)
        sf.addRow("Distance units:", self.units)
        main.addWidget(station)

        # ------------------------------------------------------- connection
        conn = QGroupBox("Rotor controller connection")
        cl = QVBoxLayout(conn)
        self.rb_serial = QRadioButton("Local serial device (this program runs Hamlib rotctld for you)")
        self.rb_net = QRadioButton("Hamlib network (connect to a running rotctld)")
        grp = QButtonGroup(self)
        grp.addButton(self.rb_serial)
        grp.addButton(self.rb_net)
        cl.addWidget(self.rb_serial)

        self.serial_box = QWidget()
        f = QFormLayout(self.serial_box)
        f.setContentsMargins(24, 0, 0, 0)

        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        models = hamlib.list_rotor_models()
        for m in sorted(models, key=lambda m: (m.manufacturer.lower(), m.model.lower())):
            if m.number == 2:  # "NET rotctl" is what network mode is for
                continue
            self.model.addItem(m.label, m.number)
        comp = QCompleter(self.model.model(), self.model)
        comp.setFilterMode(Qt.MatchFlag.MatchContains)
        comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        comp.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.model.setCompleter(comp)
        i = self.model.findData(settings.rotor_model)
        self.model.setCurrentIndex(i if i >= 0 else 0)
        self.model.currentIndexChanged.connect(self._update_model_info)
        f.addRow("Rotor model:", self.model)
        if not models:
            f.addRow("", QLabel("<b>Hamlib not found.</b> Install the Hamlib utilities "
                                "(rotctl/rotctld) to list controllers."))

        dev_row = QHBoxLayout()
        self.device = QComboBox()
        self.device.setEditable(True)
        self.device.setMinimumContentsLength(34)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self._fill_devices)
        dev_row.addWidget(self.device, 1)
        dev_row.addWidget(refresh)
        f.addRow("Serial device:", dev_row)

        self.baud = QComboBox()
        for b in BAUD_RATES:
            self.baud.addItem(str(b), b)
        i = self.baud.findData(settings.baud_rate)
        self.baud.setCurrentIndex(i if i >= 0 else BAUD_RATES.index(9600))
        f.addRow("Baud rate:", self.baud)
        self.model_info = QLabel()
        self.model_info.setWordWrap(True)
        self.model_info.setStyleSheet("color: palette(mid);")
        f.addRow("", self.model_info)
        self.perm_info = QLabel()
        self.perm_info.setWordWrap(True)
        f.addRow("", self.perm_info)
        self.device.currentTextChanged.connect(self._update_perm_info)
        cl.addWidget(self.serial_box)

        cl.addWidget(self.rb_net)
        self.net_box = QWidget()
        nf = QFormLayout(self.net_box)
        nf.setContentsMargins(24, 0, 0, 0)
        self.host = QLineEdit(settings.net_host)
        self.port = QSpinBox()
        self.port.setRange(1, 65535)
        self.port.setValue(settings.net_port)
        nf.addRow("Host:", self.host)
        nf.addRow("Port:", self.port)
        cl.addWidget(self.net_box)

        self.auto_connect = QCheckBox("Connect automatically when the program starts")
        self.auto_connect.setChecked(settings.auto_connect)
        cl.addWidget(self.auto_connect)
        main.addWidget(conn)
        main.addStretch(1)

        self.rb_serial.toggled.connect(self._update_enabled)
        (self.rb_serial if settings.connection == "serial" else self.rb_net).setChecked(True)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        self.ok_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        root.addWidget(buttons)

        self._fill_devices()
        self._update_enabled()
        self._update_model_info()
        self._update_grid_info()

    # ------------------------------------------------------------------
    def _build_presets_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        intro = QLabel(f"Up to {MAX_PRESETS} preset headings. Each appears as a button in the lower-right "
                       "corner of the map. Leave a label empty to hide that button. "
                       "Alt+1 … Alt+8 also trigger the presets.")
        intro.setWordWrap(True)
        lay.addWidget(intro)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        for col, text in enumerate(("", "Label", "Heading", "")):
            h = QLabel(f"<b>{text}</b>")
            grid.addWidget(h, 0, col)
        existing = self._s.preset_slots
        self.preset_rows: list[tuple[QLineEdit, QSpinBox]] = []
        for i in range(MAX_PRESETS):
            label = QLineEdit()
            label.setMaxLength(PRESET_LABEL_MAX)
            label.setPlaceholderText(("e.g. Europe", "e.g. Japan", "e.g. VK/ZL", "e.g. Caribbean")[i % 4])
            heading = QSpinBox()
            heading.setRange(0, 359)
            heading.setWrapping(True)
            heading.setSuffix("°")
            heading.setMinimumWidth(80)
            label.setText(existing[i][0])
            heading.setValue(int(round(existing[i][1])) % 360)
            use_now = QPushButton("Use current heading")
            use_now.setToolTip("Fill in the rotor's current heading")
            use_now.setEnabled(self._current_heading is not None)
            use_now.clicked.connect(lambda _=False, sb=heading: sb.setValue(int(round(self._current_heading)) % 360))
            clear = QPushButton("Clear")
            clear.clicked.connect(lambda _=False, le=label, sb=heading: (le.clear(), sb.setValue(0)))
            grid.addWidget(QLabel(f"Alt+{i + 1}"), i + 1, 0)
            grid.addWidget(label, i + 1, 1)
            grid.addWidget(heading, i + 1, 2)
            btns = QHBoxLayout()
            btns.addWidget(use_now)
            btns.addWidget(clear)
            grid.addLayout(btns, i + 1, 3)
            self.preset_rows.append((label, heading))
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)
        lay.addStretch(1)
        return page

    def _fill_devices(self):
        current = self.device.currentText() or self._s.serial_device
        self.device.clear()
        for port in list_serial_ports():
            self.device.addItem(port.label, port.device)
        if current:
            i = self.device.findData(current)
            if i < 0:
                self.device.insertItem(0, current, current)
                i = 0
            self.device.setCurrentIndex(i)
        self.device.lineEdit().setCursorPosition(0)
        self._update_perm_info()

    def _device_path(self) -> str:
        i = self.device.currentIndex()
        text = self.device.currentText().strip()
        if i >= 0 and self.device.itemText(i) == text:
            return self.device.itemData(i)
        return text.split()[0] if text else ""

    def _update_perm_info(self, *_):
        dev = self._device_path()
        if dev and not user_can_access(dev):
            self.perm_info.setText("<span style='color:#d33'>You do not have read/write access to "
                                   f"{dev}. Add yourself to the <b>dialout</b> group "
                                   "(<code>sudo usermod -aG dialout $USER</code>) and log in again.</span>")
        else:
            self.perm_info.setText("")

    def _update_model_info(self, *_):
        num = self.model.currentData()
        if num is None:
            self.model_info.setText("")
            return
        caps = hamlib.model_caps(int(num))
        parts = [f"Azimuth range {caps.min_az:g}° … {caps.max_az:g}°"]
        if caps.min_baud:
            if caps.min_baud == caps.max_baud:
                parts.append(f"serial speed fixed at {caps.min_baud} baud")
                i = self.baud.findData(caps.min_baud)
                if i >= 0:
                    self.baud.setCurrentIndex(i)
            else:
                parts.append(f"serial speed {caps.min_baud}–{caps.max_baud} baud")
        text = "Hamlib model #%d: %s." % (num, ", ".join(parts))
        if int(num) == hamlib.DUMMY_MODEL:
            text = ("Simulated rotor for trying the program — no hardware or serial device needed. "
                    "Choose your controller's model here when you are ready.")
        self.model_info.setText(text)

    def _update_grid_info(self, *_):
        g = self.grid_edit.text().strip()
        if geo.is_valid_grid(g) and len(g) >= 6:
            lat, lon = geo.grid_to_latlon(g)
            self.grid_info.setText(f"Centre of square: {abs(lat):.3f}°{'N' if lat >= 0 else 'S'}, "
                                   f"{abs(lon):.3f}°{'E' if lon >= 0 else 'W'}")
        elif geo.is_valid_grid(g):
            self.grid_info.setText("A 6-character locator (e.g. FN42la) gives a more accurate bearing.")
        else:
            self.grid_info.setText("Enter your 6-character Maidenhead locator.")

    def _update_enabled(self, *_):
        serial = self.rb_serial.isChecked()
        self.serial_box.setEnabled(serial)
        self.net_box.setEnabled(not serial)

    def _accept(self):
        g = self.grid_edit.text().strip()
        if not geo.is_valid_grid(g):
            self.grid_info.setText("<span style='color:#d33'>Please enter a valid Maidenhead "
                                   "locator such as FN42la.</span>")
            self.tabs.setCurrentIndex(0)
            self.grid_edit.setFocus()
            return
        s = self._s
        s.grid = geo.normalize_grid(g)
        s.units = self.units.currentData()
        s.connection = "serial" if self.rb_serial.isChecked() else "network"
        if self.model.currentData() is not None:
            s.rotor_model = int(self.model.currentData())
        s.serial_device = self._device_path()
        s.baud_rate = int(self.baud.currentData())
        s.net_host = self.host.text().strip() or "localhost"
        s.net_port = self.port.value()
        s.auto_connect = self.auto_connect.isChecked()
        s.preset_slots = [(le.text(), sb.value()) for le, sb in self.preset_rows]
        self.accept()
