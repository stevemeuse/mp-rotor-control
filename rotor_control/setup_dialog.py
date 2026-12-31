"""Main ▸ Setup… dialog."""

from __future__ import annotations

import time
from pathlib import Path

from PyQt6.QtCore import QRegularExpression, Qt
from PyQt6.QtGui import QPalette, QRegularExpressionValidator
from PyQt6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QCompleter, QDialog,
                             QDialogButtonBox, QFileDialog, QFormLayout, QGridLayout, QGroupBox, QHBoxLayout,
                             QLabel, QLineEdit, QPushButton, QRadioButton, QSizePolicy, QSpinBox, QTabWidget,
                             QVBoxLayout, QWidget)

from . import callsign, credentials, geo, hamlib, wsjtx
from .cty import CTY_URL
from .serialports import list_serial_ports, user_can_access
from .settings import BAUD_RATES, MAX_PRESETS, PASSWORDS, PRESET_LABEL_MAX, Settings
from .theme import THEMES


#: grey hint text under a field; follows View ▸ Theme (the palette's placeholder colour)
HINT = QPalette.ColorRole.PlaceholderText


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
        self.tabs.addTab(self._build_wsjtx_page(), "WSJT-X")
        self.tabs.addTab(self._build_lookup_page(), "Callsign lookup")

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
        self.grid_info.setForegroundRole(HINT)
        sf.addRow("Maidenhead grid square:", self.grid_edit)
        sf.addRow("", self.grid_info)
        self.units = QComboBox()
        self.units.addItem("Kilometres", "km")
        self.units.addItem("Miles", "mi")
        self.units.setCurrentIndex(0 if settings.units == "km" else 1)
        sf.addRow("Distance units:", self.units)
        self.beamwidth = QSpinBox()
        self.beamwidth.setRange(5, 180)
        self.beamwidth.setSuffix("°")
        self.beamwidth.setValue(settings.beamwidth_deg)
        self.beamwidth.setToolTip("Total width of the antenna's main lobe (half-power, −3 dB), "
                                  "drawn as a wedge around the rotor heading.\n"
                                  "Roughly: 3-element Yagi 60-70°, 5-element 45-50°, "
                                  "long Yagi or stacked array 25-35°.")
        sf.addRow("Antenna beamwidth:", self.beamwidth)
        self.moon_step = QSpinBox()
        self.moon_step.setRange(0, 45)
        self.moon_step.setSuffix("°")
        self.moon_step.setSpecialValueText("Auto (¼ of the beamwidth)")
        self.moon_step.setValue(settings.moon_track_step_deg)
        self.moon_step.setToolTip("While Track Moon is on, the antenna turns again each time the moon "
                                  "has drifted this far from where it last pointed.\n"
                                  "Auto uses a quarter of the beamwidth (at least 2°), so the moon "
                                  "never leaves the main lobe and the rotor isn't nudged constantly.")
        sf.addRow("Moon tracking step:", self.moon_step)
        self.park = QSpinBox()
        self.park.setRange(0, 359)
        self.park.setWrapping(True)
        self.park.setSuffix("°")
        self.park.setValue(int(settings.park_heading) % 360)
        self.park.setToolTip("The heading the P (park) button turns the antenna to, e.g. into the "
                             "prevailing wind or out of the way.")
        sf.addRow("Parking direction:", self.park)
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
        self.model_info.setForegroundRole(HINT)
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

        look = QGroupBox("Appearance")
        self.theme = QComboBox()
        for key, label in THEMES:
            self.theme.addItem(label.replace("&", ""), key)
        self.theme.setCurrentIndex(max(self.theme.findData(settings.theme), 0))
        self.theme.setToolTip("Menus, dialogs and title bar (the maps are always dark). "
                              "System follows the desktop's setting.")
        self.check_updates = QCheckBox("Check GitHub for a newer version once a day")
        self.check_updates.setChecked(settings.check_updates)
        look_form = QFormLayout(look)
        look_form.addRow("Theme:", self.theme)
        look_form.addRow(self.check_updates)
        main.addWidget(look)
        main.addStretch(1)

        self.rb_serial.toggled.connect(self._update_enabled)
        (self.rb_serial if settings.connection == "serial" else self.rb_net).setChecked(True)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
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
            use_now.clicked.connect(
                lambda _=False, sb=heading: sb.setValue(int(round(self._current_heading)) % 360))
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

    def _build_lookup_page(self) -> QWidget:
        s = self._s
        page = QWidget()
        lay = QVBoxLayout(page)
        intro = QLabel(
            "Type a callsign in the <b>Call</b> box and press Enter: it is looked up in the sources "
            "below, from the top down, and the antenna turns to its grid square. Use any or all of them; "
            "the first that knows the grid square wins.")
        intro.setWordWrap(True)
        lay.addWidget(intro)

        self.lookup_first = QComboBox()
        for label, key in (("Automatic (the order below)", ""), ("QRZ.com", "qrz"), ("HamQTH.com", "hamqth"),
                           ("Callook.info", "callook"), ("HamDB.org", "hamdb")):
            self.lookup_first.addItem(label, key)
        self.lookup_first.setToolTip("The others are still tried, in the order below, when this one has no "
                                     "grid square. QRZ.com and HamQTH.com need a username first.")
        first = QFormLayout()
        first.addRow("Look up first in:", self.lookup_first)
        lay.addLayout(first)

        self.lookup_accounts: dict[str, tuple[QLineEdit, QLineEdit]] = {}
        for service, title, note in (
                ("qrz", "QRZ.com",
                 "Your QRZ.com username and password (not the Logbook API key). QRZ gives grid squares "
                 "only to accounts with an <b>XML Logbook Data</b> subscription; without one it "
                 "gives the name and country, and the sources below are tried for the grid."),
                ("hamqth", "HamQTH.com",
                 "Free: make an account at hamqth.com. Worldwide, with grid squares for stations "
                 "that entered one.")):
            box = QGroupBox(title)
            f = QFormLayout(box)
            n = QLabel(note)
            n.setWordWrap(True)
            n.setTextFormat(Qt.TextFormat.RichText)
            f.addRow(n)
            user = QLineEdit(getattr(s, f"{service}_user"))
            user.setPlaceholderText("leave empty not to use " + title)
            pw = QLineEdit()
            pw.setEchoMode(QLineEdit.EchoMode.Password)
            pw.setPlaceholderText("saved — type to change" if PASSWORDS.get_password(service, user.text())
                                  else "asked for at the first lookup if left empty")
            f.addRow("Username:", user)
            f.addRow("Password:", pw)
            lay.addWidget(box)
            self.lookup_accounts[service] = (user, pw)
        kr = QLabel(credentials.keyring_description())
        kr.setForegroundRole(HINT)
        kr.setWordWrap(True)
        lay.addWidget(kr)

        self.use_callook = QCheckBox("Callook.info for US callsigns (free, no account; FCC licence address)")
        self.use_callook.setChecked(s.use_callook)
        lay.addWidget(self.use_callook)
        self.use_hamdb = QCheckBox("HamDB.org for US, Canadian, German and some others (free, no account)")
        self.use_hamdb.setChecked(s.use_hamdb)
        lay.addWidget(self.use_hamdb)
        self.lookup_first.setCurrentIndex(max(self.lookup_first.findData(s.lookup_first), 0))
        self.lookup_first.currentIndexChanged.connect(self._first_source_chosen)
        for user, _ in self.lookup_accounts.values():
            user.textChanged.connect(self._update_first_source)
        for box in (self.use_callook, self.use_hamdb):
            box.toggled.connect(self._update_first_source)
        self._update_first_source()

        call3 = QGroupBox("CALL3.TXT (offline callsign and grid list)")
        c3 = QHBoxLayout(call3)
        self.call3_file = QLineEdit(s.call3_file)
        self.call3_file.setPlaceholderText("leave empty not to use a CALL3.TXT")
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse_call3)
        found = callsign.call3_candidates()
        find = QPushButton("Use JTDX / WSJT-X copy")
        find.setEnabled(bool(found))
        find.setToolTip(str(found[0]) if found else "No CALL3.TXT found in the JTDX or WSJT-X folders")
        if found:
            find.clicked.connect(lambda: self.call3_file.setText(str(found[0])))
        c3.addWidget(self.call3_file, 1)
        c3.addWidget(browse)
        c3.addWidget(find)
        lay.addWidget(call3)

        cty = QHBoxLayout()
        self.use_cty = QCheckBox("Otherwise aim at the middle of the callsign's country (cty.dat)")
        self.use_cty.setChecked(s.use_cty)
        self.cty_update = QPushButton("Update now")
        self.cty_update.setToolTip(f"Download the latest cty.dat from {CTY_URL}")
        self.cty_update.clicked.connect(self._update_cty)
        cty.addWidget(self.use_cty, 1)
        cty.addWidget(self.cty_update)
        lay.addLayout(cty)
        self.cty_info = QLabel()
        self.cty_info.setForegroundRole(HINT)
        lay.addWidget(self.cty_info)
        lookup = getattr(self.parent(), "callsigns", None)
        self._cty_file = lookup.cty if lookup else None
        self.cty_update.setEnabled(self._cty_file is not None)
        if self._cty_file is not None:
            self._cty_file.updated.connect(self._show_cty_info)
            self._cty_file.failed.connect(self.cty_info.setText)
        self._show_cty_info()
        lay.addStretch(1)
        return page

    def _first_source_chosen(self):
        """Choosing Callook.info or HamDB.org to go first turns it on."""
        box = {"callook": self.use_callook, "hamdb": self.use_hamdb}.get(self.lookup_first.currentData())
        if box is not None:
            box.setChecked(True)

    def _update_first_source(self):
        """An account without a username can't go first; a source turned off no longer does."""
        for service, (user, _) in self.lookup_accounts.items():
            item = self.lookup_first.model().item(self.lookup_first.findData(service))
            item.setEnabled(bool(user.text().strip()))
        first = self.lookup_first.currentData()
        on = {"callook": self.use_callook.isChecked(), "hamdb": self.use_hamdb.isChecked()}
        on.update((service, bool(user.text().strip())) for service, (user, _) in self.lookup_accounts.items())
        if first and not on[first]:
            self.lookup_first.setCurrentIndex(0)

    def _browse_call3(self):
        start = self.call3_file.text() or str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self, "Choose CALL3.TXT", start,
                                              "CALL3 files (*.txt *.TXT);;All files (*)")
        if path:
            self.call3_file.setText(path)

    def _show_cty_info(self):
        p = self._cty_file.path if self._cty_file else None
        if p is None:
            self.cty_info.setText(
                "No cty.dat yet: it is downloaded from country-files.com when first needed.")
        else:
            when = time.strftime("%Y-%m-%d", time.localtime(p.stat().st_mtime))
            self.cty_info.setText(f"Using {p} ({when})")

    def _update_cty(self):
        self.cty_info.setText("Downloading cty.dat…")
        self._cty_file.refresh(force=True)           # then updated or failed

    def _build_wsjtx_page(self) -> QWidget:
        s = self._s
        page = QWidget()
        lay = QVBoxLayout(page)
        intro = QLabel(
            "Highlight the grid squares of stations you hear in yellow. WSJT-X, JTDX and MSHV "
            "broadcast every decode over UDP; stations calling CQ are shown brighter, and hovering "
            "a square lists who was heard there.<br><br>"
            "In WSJT-X open <b>File ▸ Settings ▸ Reporting</b> and set <b>UDP Server</b> to "
            "<code>127.0.0.1</code> and <b>UDP Server port number</b> to the port below.")
        intro.setWordWrap(True)
        intro.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(intro)

        self.wsjtx_enabled = QCheckBox("Listen for WSJT-X decodes and highlight heard grid squares")
        self.wsjtx_enabled.setChecked(s.wsjtx_enabled)
        lay.addWidget(self.wsjtx_enabled)

        self.wsjtx_box = QWidget()
        f = QFormLayout(self.wsjtx_box)
        f.setContentsMargins(24, 0, 0, 0)
        self.wsjtx_port = QSpinBox()
        self.wsjtx_port.setRange(1024, 65535)
        self.wsjtx_port.setValue(s.wsjtx_port)
        self.wsjtx_port.setFixedWidth(110)
        f.addRow("UDP port:", self.wsjtx_port)
        self.wsjtx_group = QLineEdit(s.wsjtx_group)
        self.wsjtx_group.setPlaceholderText("none — e.g. 239.255.0.1")
        self.wsjtx_group.setValidator(QRegularExpressionValidator(
            QRegularExpression(r"^[0-9.]{0,15}$"), self))
        self.wsjtx_group.setFixedWidth(220)
        f.addRow("Multicast group:", self.wsjtx_group)
        group_help = QLabel(
            "Only one program can receive WSJT-X's normal (unicast) packets. To share them with "
            "GridTracker, JTAlert or a logger, set WSJT-X's UDP Server to a multicast address, tick "
            "the loopback interface under <i>Outgoing interfaces</i>, and enter the same address here.")
        group_help.setWordWrap(True)
        group_help.setForegroundRole(HINT)
        group_help.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        f.addRow(group_help)
        self.heard_fade = QSpinBox()
        self.heard_fade.setRange(1, 240)
        self.heard_fade.setSuffix(" minutes")
        self.heard_fade.setValue(s.heard_fade_min)
        self.heard_fade.setFixedWidth(140)
        f.addRow("Fade out over:", self.heard_fade)
        self.wsjtx_error = QLabel()
        f.addRow("", self.wsjtx_error)
        lay.addWidget(self.wsjtx_box)
        lay.addStretch(1)

        self.wsjtx_enabled.toggled.connect(self.wsjtx_box.setEnabled)
        self.wsjtx_box.setEnabled(s.wsjtx_enabled)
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
        group = self.wsjtx_group.text().strip()
        if group and not wsjtx.is_multicast(group):
            self.wsjtx_error.setText("<span style='color:#d33'>A multicast group is an address from "
                                     "224.0.0.0 to 239.255.255.255 — or leave it empty.</span>")
            self.tabs.setCurrentIndex(2)
            self.wsjtx_group.setFocus()
            return
        s = self._s
        s.theme = self.theme.currentData()
        s.check_updates = self.check_updates.isChecked()
        s.wsjtx_enabled = self.wsjtx_enabled.isChecked()
        s.wsjtx_port = self.wsjtx_port.value()
        s.wsjtx_group = group
        s.heard_fade_min = self.heard_fade.value()
        s.grid = geo.normalize_grid(g)
        s.units = self.units.currentData()
        s.beamwidth_deg = self.beamwidth.value()
        s.moon_track_step_deg = self.moon_step.value()
        s.park_heading = self.park.value()
        s.connection = "serial" if self.rb_serial.isChecked() else "network"
        if self.model.currentData() is not None:
            s.rotor_model = int(self.model.currentData())
        s.serial_device = self._device_path()
        s.baud_rate = int(self.baud.currentData())
        s.net_host = self.host.text().strip() or "localhost"
        s.net_port = self.port.value()
        s.auto_connect = self.auto_connect.isChecked()
        s.preset_slots = [(le.text(), sb.value()) for le, sb in self.preset_rows]
        for service, (user, pw) in self.lookup_accounts.items():
            setattr(s, f"{service}_user", user.text().strip())
            if user.text().strip() and pw.text():
                PASSWORDS.set_password(service, user.text().strip(), pw.text())
        s.lookup_first = self.lookup_first.currentData()
        s.use_callook = self.use_callook.isChecked()
        s.use_hamdb = self.use_hamdb.isChecked()
        s.call3_file = self.call3_file.text().strip()
        s.use_cty = self.use_cty.isChecked()
        self.accept()
