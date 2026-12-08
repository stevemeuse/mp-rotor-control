"""Main window and application entry point."""

from __future__ import annotations

import math
import sys
from pathlib import Path

from PyQt6.QtCore import QCoreApplication, QRegularExpression, Qt, QUrl
from PyQt6.QtGui import (QAction, QActionGroup, QDesktopServices, QIcon, QKeySequence,
                         QRegularExpressionValidator, QShortcut)
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import (QApplication, QDialog, QDoubleSpinBox, QLabel, QLineEdit, QMainWindow,
                             QMessageBox, QPushButton, QStackedWidget, QStatusBar, QTextBrowser,
                             QToolBar, QVBoxLayout)

from . import __author__, __url__, __version__, geo, hamlib, maps, wsjtx
from .mapview import WorldView
from .regions import REGIONS
from .regionview import RegionView
from .settings import Settings
from .setup_dialog import SetupDialog

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs" / "USER_GUIDE.md"
ICON = ROOT / "data" / "mp-rotor-control.svg"


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("MP Rotor Control")
        self.resize(980, 900)
        self.settings = Settings.load()
        self.countries = maps.CountryIndex()

        self.world = WorldView()
        self.regions = [RegionView(r) for r in REGIONS]
        self.views = [self.world, *self.regions]
        self.view_keys = ["world"] + [r.key for r in REGIONS]
        self.stack = QStackedWidget()
        for v in self.views:
            v.pointClicked.connect(self._on_map_clicked)
            v.hoverChanged.connect(self._on_hover)
            v.presetChosen.connect(self.turn_to_preset)
            self.stack.addWidget(v)
        self.setCentralWidget(self.stack)

        self.rotor = hamlib.RotorClient(self)
        self.rotor.connectedChanged.connect(self._on_connected_changed)
        self.rotor.positionChanged.connect(self._on_position)
        self.rotor.statusMessage.connect(lambda m: self.statusBar().showMessage(m, 6000))
        self.rotor.errorOccurred.connect(self._on_rotor_error)

        self.heard = wsjtx.HeardStations(self.settings.heard_fade_min)
        self.wsjtx = wsjtx.WsjtxListener(self.heard, self)
        self.wsjtx.spotted.connect(lambda _s: self._heard_repaint.start())
        self.wsjtx.stateChanged.connect(self._update_wsjtx_label)
        # decodes arrive in bursts at the end of each period: repaint once per burst
        self._heard_repaint = QTimer(self, singleShot=True, interval=250, timeout=self._refresh_heard)
        self._heard_fade = QTimer(self, interval=20_000, timeout=self._refresh_heard)

        self._build_menus()
        self._build_toolbar()
        self._build_statusbar()

        self._apply_station()
        self._load_initial_map()
        for v in self.views:
            v.set_units(self.settings.units)
        self.world.set_show_rings(self.settings.show_rings)
        for r in self.regions:
            r.set_show_grid(self.settings.show_grid)
            r.set_show_states(self.settings.show_states)
        self.show_view(self.settings.view)
        self._preset_shortcuts: list[QShortcut] = []
        self._apply_presets()
        self._apply_wsjtx()

        if not self.settings.grid:
            QTimer.singleShot(300, self.open_setup)
        elif self.settings.auto_connect:
            self.connect_rotor()

    # ------------------------------------------------------------- UI build
    def _build_menus(self):
        mb = self.menuBar()

        main = mb.addMenu("&Main")
        a = main.addAction("&Setup…", self.open_setup)
        a.setShortcut(QKeySequence("Ctrl+,"))
        main.addSeparator()
        self.act_connect = main.addAction("&Connect", self.connect_rotor)
        self.act_connect.setShortcut(QKeySequence("Ctrl+K"))
        self.act_disconnect = main.addAction("&Disconnect", self.disconnect_rotor)
        self.act_disconnect.setEnabled(False)
        self.act_stop = main.addAction("S&top rotor", self.rotor.stop_rotor)
        self.act_stop.setShortcut(QKeySequence(Qt.Key.Key_Escape))
        main.addSeparator()
        a = main.addAction("E&xit", self.close)
        a.setShortcut(QKeySequence.StandardKey.Quit)
        if a.shortcut().isEmpty():
            a.setShortcut(QKeySequence("Ctrl+Q"))

        view = mb.addMenu("&View")
        self.view_group = QActionGroup(self)
        self.view_actions = {}
        for i, (key, v) in enumerate(zip(self.view_keys, self.views)):
            a = QAction(v.title, self, checkable=True)
            a.setShortcut(QKeySequence(f"Ctrl+{i + 1}"))
            a.triggered.connect(lambda _=False, k=key: self.show_view(k))
            self.view_group.addAction(a)
            view.addAction(a)
            self.view_actions[key] = a
        view.addSeparator()
        self.maps_menu = view.addMenu("Base &map")
        self.maps_menu.aboutToShow.connect(self._populate_maps_menu)
        view.addAction("Open map &folder…", self._open_map_folder)
        view.addSeparator()
        self._toggle_action(view, "Maidenhead &grid (regional views)", "show_grid",
                            lambda on: [r.set_show_grid(on) for r in self.regions])
        self._toggle_action(view, "&State / province borders (regional views)", "show_states",
                            lambda on: [r.set_show_states(on) for r in self.regions])
        self._toggle_action(view, "Distance &rings (world view)", "show_rings", self.world.set_show_rings)
        self.act_clear_heard = view.addAction("&Clear heard grid squares", self.clear_heard)
        view.addSeparator()
        view.addAction("Zoom &in", lambda: self.map.zoom(0.8)).setShortcut(QKeySequence.StandardKey.ZoomIn)
        view.addAction("Zoom &out", lambda: self.map.zoom(1.25)).setShortcut(QKeySequence.StandardKey.ZoomOut)
        view.addAction("&Reset view", lambda: self.map.reset_zoom()).setShortcut(QKeySequence("Ctrl+0"))

        help_ = mb.addMenu("&Help")
        help_.addAction("&User guide", self.show_help).setShortcut(QKeySequence.StandardKey.HelpContents)
        help_.addAction("&Hamlib documentation (web)",
                        lambda: QDesktopServices.openUrl(QUrl("https://hamlib.github.io/")))
        help_.addSeparator()
        help_.addAction("&About MP Rotor Control", self.show_about)

    def _toggle_action(self, menu, text, setting, apply):
        a = menu.addAction(text)
        a.setCheckable(True)
        a.setChecked(getattr(self.settings, setting))

        def toggled(on):
            setattr(self.settings, setting, on)
            self.settings.save()
            apply(on)
        a.toggled.connect(toggled)
        return a

    @property
    def map(self):
        """The map view currently on screen."""
        return self.stack.currentWidget()

    def show_view(self, key: str):
        if key not in self.view_keys:
            key = "world"
        i = self.view_keys.index(key)
        self.stack.setCurrentIndex(i)
        self.view_actions[key].setChecked(True)
        self.views[i].setFocus()
        if self.settings.view != key:
            self.settings.view = key
            self.settings.save()

    def _build_toolbar(self):
        tb = QToolBar("Rotor")
        tb.setMovable(False)
        tb.setObjectName("rotor-toolbar")
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)
        tb.addWidget(QLabel(" Bearing: "))
        self.bearing_box = QDoubleSpinBox()
        self.bearing_box.setRange(0, 359.9)
        self.bearing_box.setDecimals(0)
        self.bearing_box.setWrapping(True)
        self.bearing_box.setSuffix("°")
        self.bearing_box.setKeyboardTracking(False)
        tb.addWidget(self.bearing_box)
        go = QPushButton("Turn")
        go.clicked.connect(lambda: self.turn_to(self.bearing_box.value()))
        self.bearing_box.lineEdit().returnPressed.connect(lambda: self.turn_to(self.bearing_box.value()))
        tb.addWidget(go)
        tb.addSeparator()

        tb.addWidget(QLabel(" Grid: "))
        self.grid_box = QLineEdit()
        self.grid_box.setPlaceholderText("e.g. JN18eu")
        self.grid_box.setToolTip("Maidenhead grid square to point at (6 characters, e.g. JN18eu). "
                                 "Press Enter to turn. Ctrl+G jumps here.")
        self.grid_box.setMaxLength(8)
        self.grid_box.setValidator(QRegularExpressionValidator(
            QRegularExpression(r"^[A-Ra-r]{0,2}([0-9]{0,2}([A-Xa-x]{0,2}([0-9]{0,2})?)?)?$"), self))
        self.grid_box.setFixedWidth(self.grid_box.fontMetrics().horizontalAdvance("MMMMMMMM") + 16)
        self.grid_box.returnPressed.connect(self.turn_to_grid)
        self.grid_box.textEdited.connect(lambda _t: self.grid_box.setStyleSheet(""))
        tb.addWidget(self.grid_box)
        grid_go = QPushButton("Turn")
        grid_go.setToolTip("Turn the antenna toward the centre of this grid square")
        grid_go.clicked.connect(self.turn_to_grid)
        tb.addWidget(grid_go)
        QShortcut(QKeySequence("Ctrl+G"), self, activated=lambda: (self.grid_box.setFocus(),
                                                                   self.grid_box.selectAll()))
        tb.addSeparator()

        stop = QPushButton("Stop")
        stop.setToolTip("Stop the rotor (Esc)")
        stop.clicked.connect(self.rotor.stop_rotor)
        tb.addWidget(stop)
        tb.addSeparator()
        self.conn_label = QLabel()
        tb.addWidget(self.conn_label)
        self._on_connected_changed(False)

    def _build_statusbar(self):
        sb = QStatusBar()
        self.setStatusBar(sb)
        self.hover_label = QLabel()
        sb.addPermanentWidget(self.hover_label)
        self.wsjtx_label = QLabel()
        sb.addPermanentWidget(self.wsjtx_label)

    # ---------------------------------------------------------- behaviour
    def _apply_station(self):
        if geo.is_valid_grid(self.settings.grid):
            lat, lon = geo.grid_to_latlon(self.settings.grid)
            for v in self.views:
                v.set_location(lat, lon)
            self.setWindowTitle(f"MP Rotor Control — {self.settings.grid}")

    def _load_initial_map(self):
        available = maps.discover_maps()
        path = self.settings.map_file
        if path and not Path(path).exists():
            # e.g. a map chosen under an older install path: look for the same file name
            same = [m for m in available if m.path.name == Path(path).name]
            path = str(same[0].path) if same else ""
        if not path or not Path(path).exists():
            pref = [m for m in available if m.path.name == "countries_detailed.geojson"]
            path = str((pref or available)[0].path) if available else ""
        if path:
            self.load_map(path)

    def load_map(self, path: str):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            data = maps.load_map(path)
            data.texture()  # build the world texture now, under the wait cursor
        except Exception as e:  # noqa: BLE001 - report any bad map file to the user
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Map", f"Could not load map:\n{path}\n\n{e}")
            return
        QApplication.restoreOverrideCursor()
        for v in self.views:
            v.set_map(data)
        self.settings.map_file = path
        self.settings.save()

    def _populate_maps_menu(self):
        self.maps_menu.clear()
        group = QActionGroup(self.maps_menu)
        found = maps.discover_maps()
        for m in found:
            a = QAction(m.title, self.maps_menu, checkable=True)
            a.setToolTip(str(m.path))
            a.setChecked(str(m.path) == self.settings.map_file)
            a.triggered.connect(lambda _=False, p=str(m.path): self.load_map(p))
            group.addAction(a)
            self.maps_menu.addAction(a)
        if not found:
            self.maps_menu.addAction("(no map files found)").setEnabled(False)

    def _open_map_folder(self):
        d = maps.user_map_dir()
        d.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))
        self.statusBar().showMessage(f"Drop .geojson or equirectangular .jpg/.png maps into {d}", 10000)

    def open_setup(self):
        old = (self.settings.connection, self.settings.rotor_model, self.settings.serial_device,
               self.settings.baud_rate, self.settings.net_host, self.settings.net_port)
        dlg = SetupDialog(self.settings, self, current_heading=self.world.rotor_az)
        if not dlg.exec():
            return
        self.settings.save()
        self._apply_station()
        self._apply_presets()
        self._apply_wsjtx()
        for v in self.views:
            v.set_units(self.settings.units)
        new = (self.settings.connection, self.settings.rotor_model, self.settings.serial_device,
               self.settings.baud_rate, self.settings.net_host, self.settings.net_port)
        if new != old or not self.rotor.is_connected:
            self.connect_rotor()

    def connect_rotor(self):
        s = self.settings
        if s.connection == "serial":
            if not s.serial_device and s.rotor_model != hamlib.DUMMY_MODEL:
                self.statusBar().showMessage("No serial device selected — open Main ▸ Setup…", 8000)
                return
            self.rotor.start_serial(s.rotor_model, s.serial_device, s.baud_rate)
        else:
            self.rotor.start_network(s.net_host, s.net_port)
        self.act_disconnect.setEnabled(True)
        self.conn_label.setText(f"  Connecting to {self.rotor.description} …")

    def disconnect_rotor(self):
        self.rotor.stop()
        self.act_disconnect.setEnabled(False)
        self.conn_label.setText("  Not connected")

    def turn_to(self, bearing: float, lat: float | None = None, lon: float | None = None,
                what: str = ""):
        bearing %= 360.0
        for v in self.views:
            v.set_target(lat, lon, bearing)
        desc = f"{what} — {bearing:.0f}°" if what else f"{bearing:.0f}°"
        if not self.rotor.is_connected:
            self.statusBar().showMessage(f"Not connected — would turn to {desc}", 8000)
            return
        self.rotor.set_azimuth(bearing)
        self.statusBar().showMessage(f"Turning to {desc}", 8000)

    def _apply_presets(self):
        presets = self.settings.presets
        for v in self.views:
            v.set_presets(presets)
        for sc in self._preset_shortcuts:
            sc.setEnabled(False)
            sc.deleteLater()
        self._preset_shortcuts = []
        for slot, label, heading in presets:
            sc = QShortcut(QKeySequence(f"Alt+{slot}"), self)
            sc.activated.connect(lambda lb=label, h=heading: self.turn_to_preset(lb, h))
            self._preset_shortcuts.append(sc)

    # ------------------------------------------------- WSJT-X heard squares
    def _apply_wsjtx(self):
        s = self.settings
        self.heard.fade_minutes = s.heard_fade_min
        if s.wsjtx_enabled:
            if (not self.wsjtx.listening or self.wsjtx.port != s.wsjtx_port
                    or self.wsjtx.group != s.wsjtx_group.strip()):
                if not self.wsjtx.start(s.wsjtx_port, s.wsjtx_group):
                    self.statusBar().showMessage(self.wsjtx.state, 15000)
            self._heard_fade.start()
            heard = self.heard
        else:
            self.wsjtx.stop()
            self._heard_fade.stop()
            heard = None
        self.act_clear_heard.setEnabled(s.wsjtx_enabled)
        for v in self.views:
            v.set_heard(heard)
        self._update_wsjtx_label()

    def _refresh_heard(self):
        self.heard.expire()
        self._update_wsjtx_label()
        self.map.update()

    def clear_heard(self):
        self.heard.clear()
        self._refresh_heard()

    def _update_wsjtx_label(self, *_):
        if not self.settings.wsjtx_enabled:
            self.wsjtx_label.setText("")
            return
        if not self.wsjtx.listening:
            self.wsjtx_label.setText("  WSJT-X: not listening  ")
            self.wsjtx_label.setStyleSheet("color: #c0392b;")
            self.wsjtx_label.setToolTip(self.wsjtx.state)
            return
        n = len(self.heard.squares())
        self.wsjtx_label.setText(f"  WSJT-X: {n} square{'s' if n != 1 else ''}  ")
        self.wsjtx_label.setStyleSheet("")
        self.wsjtx_label.setToolTip(self.wsjtx.state.replace("WSJT-X: l", "L"))

    def turn_to_preset(self, label: str, heading: float):
        self.bearing_box.setValue(round(heading) % 360)
        self.turn_to(heading, what=f"preset “{label}”")

    def turn_to_grid(self):
        text = self.grid_box.text().strip()
        if not geo.is_valid_grid(text):
            self.grid_box.setStyleSheet("QLineEdit { border: 2px solid #d33; }")
            self.statusBar().showMessage(
                f"'{text}' is not a complete Maidenhead grid square — enter 6 characters, e.g. JN18eu", 8000)
            return
        if not geo.is_valid_grid(self.settings.grid):
            self.statusBar().showMessage("Set your own grid square in Main ▸ Setup… first", 8000)
            return
        grid = geo.normalize_grid(text)
        self.grid_box.setText(grid)
        self.grid_box.setStyleSheet("")
        lat, lon = geo.grid_to_latlon(grid)
        lat0, lon0 = geo.grid_to_latlon(self.settings.grid)
        bearing, dist = geo.bearing_distance(lat0, lon0, lat, lon)
        d = dist / geo.KM_PER_MILE if self.settings.units == "mi" else dist
        country = self.countries.lookup(lat, lon)
        what = f"{grid} ({country + ', ' if country else ''}{d:,.0f} {self.settings.units})"
        self.bearing_box.setValue(round(bearing) % 360)
        self.turn_to(bearing, lat, lon, what)

    def _on_map_clicked(self, lat, lon, bearing, dist):
        self.bearing_box.setValue(round(bearing) % 360)
        if math.isnan(lat):
            self.turn_to(bearing, what="long path")   # no specific point
        else:
            grid = geo.latlon_to_grid(lat, lon, 6)
            self.grid_box.setText(grid)
            self.grid_box.setStyleSheet("")
            self.turn_to(bearing, lat, lon, grid)

    def _on_hover(self, lat, lon, bearing, dist):
        if math.isnan(lat):
            self.hover_label.setText("")
            return
        d = dist / geo.KM_PER_MILE if self.settings.units == "mi" else dist
        country = self.countries.lookup(lat, lon)
        self.hover_label.setText(
            f"{country + '  ·  ' if country else ''}{geo.latlon_to_grid(lat, lon)}  ·  "
            f"{abs(lat):.1f}°{'N' if lat >= 0 else 'S'} {abs(lon):.1f}°{'E' if lon >= 0 else 'W'}  ·  "
            f"bearing {bearing:.0f}°  ·  {d:,.0f} {self.settings.units}")

    def _on_connected_changed(self, ok: bool):
        self.act_connect.setText("Re&connect" if ok else "&Connect")
        if ok:
            self.conn_label.setText(f"  ● Connected: {self.rotor.description}")
            self.conn_label.setStyleSheet("color: #2a9d4b;")
        else:
            self.conn_label.setText("  ○ Not connected")
            self.conn_label.setStyleSheet("color: #c0392b;")
        for v in getattr(self, "views", []):
            v.set_rotor(v.rotor_az, ok)

    def _on_position(self, az, _el):
        for v in self.views:
            v.set_rotor(az, True)

    def _on_rotor_error(self, msg: str):
        self.statusBar().showMessage(msg, 10000)
        if "exited" in msg:
            self.act_disconnect.setEnabled(False)
            QMessageBox.warning(self, "Rotor controller", msg)

    def show_help(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("MP Rotor Control — User Guide")
        dlg.resize(760, 700)
        lay = QVBoxLayout(dlg)
        tb = QTextBrowser()
        tb.setOpenExternalLinks(True)
        try:
            tb.setMarkdown(DOCS.read_text(encoding="utf-8"))
        except OSError:
            tb.setPlainText(f"User guide not found at {DOCS}")
        lay.addWidget(tb)
        dlg.show()

    def show_about(self):
        QMessageBox.about(
            self, "About MP Rotor Control",
            f"<h3>MP Rotor Control {__version__}</h3>"
            "<p><i>MP stands for Meat Proxy.</i></p>"
            "<p>Antenna rotor control on great-circle and Maidenhead grid maps.</p>"
            f"<p>By {__author__}</p>"
            f'<p><a href="{__url__}">{__url__}</a><br>'
            f'Report problems: <a href="{__url__}/issues">GitHub issues</a></p>'
            f"<p>Hamlib: {hamlib.hamlib_version()}</p>"
            "<p>License: GNU GPL v3 or later.<br>"
            "Map data: Natural Earth (public domain), NASA Blue Marble (public domain).</p>")

    def closeEvent(self, e):
        self.wsjtx.stop()
        self.rotor.stop()
        super().closeEvent(e)


def main():
    QCoreApplication.setOrganizationName("mp-rotor-control")
    QCoreApplication.setApplicationName("mp-rotor-control")
    QApplication.setDesktopFileName("mp-rotor-control")
    app = QApplication(sys.argv)
    Settings.migrate_legacy()
    app.setApplicationDisplayName("MP Rotor Control")
    if ICON.exists():
        app.setWindowIcon(QIcon(str(ICON)))
    w = MainWindow()
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
