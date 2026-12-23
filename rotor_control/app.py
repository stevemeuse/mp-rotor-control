"""Main window and application entry point."""

from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

from PyQt6.QtCore import QByteArray, QSize, Qt, QTimer, QUrl
from PyQt6.QtGui import (QAction, QActionGroup, QDesktopServices, QIcon, QKeySequence, QPainter, QPalette,
                         QShortcut)
from PyQt6.QtWidgets import (QApplication, QInputDialog, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
                             QStackedWidget, QStatusBar)

from . import __author__, __url__, __version__, aurora, callsign, credentials, geo, hamlib, maps, tropo, wsjtx
from .helpmenu import show_about, show_user_guide
from .mapview import WorldView
from .compactview import CompactView
from .qrzwindow import QrzWindow
from .controlpanel import BearingEdit, ControlPanel
from .regions import REGIONS
from .regionview import RegionView
from .settings import PASSWORDS, Settings
from .settings_base import with_profile
from .style import BAD_COLOR, BG_COLOR, GOOD_COLOR, TEXT_COLOR
from .theme import THEMES, ThemeManager
from .updates import Updates
from .setup_dialog import SetupDialog

ROOT = Path(__file__).resolve().parent.parent
#: where the Bearing / Grid / Stop row can sit on the map (View ▸ Controls position)
#: View ▸ Compact: the settings key (the maps use their own keys)
COMPACT = "compact"

APP_NAME = "MP Rotor Control"
# Status-bar text colours: the bright ones, as the status bar is dark like the maps.
OK_COLOR = GOOD_COLOR.name()
ERR_COLOR = BAD_COLOR.name()


def kp_style(level: int) -> str:
    """Style sheet for the status bar's Kp read-out: gray when quiet (0-2), gold when
    unsettled (3-4), light red for a minor storm (5). From 6 it's a dark red block with
    light text: dark red text can't be read on the bar's dark background."""
    if level >= 6:
        return f"background: #a4161a; color: {TEXT_COLOR.name()}; border-radius: 3px;"
    return f"color: {'#ff8080' if level == 5 else '#ffc83d' if level >= 3 else '#9aa5ae'};"

CONTROL_POSITIONS = [("top-left", "&Top left"), ("top-right", "Top &right"),
                     ("bottom-left", "&Bottom left"), ("bottom-right", "Bottom ri&ght")]
DOCS = ROOT / "docs" / "USER_GUIDE.md"


class StatusLabel(QLabel):
    """A status-bar label that never makes the window wider. A plain QLabel won't go
    narrower than its text, so a long hover read-out or band list would raise the
    window's minimum width, and Qt then widens the window by itself -- just after the
    user has dragged it narrower. This one asks for its full width when there's room and
    otherwise shortens its text with "…"."""

    MIN_WIDTH = 24

    def minimumSizeHint(self) -> QSize:
        return QSize(min(self.MIN_WIDTH, super().minimumSizeHint().width()),
                     super().minimumSizeHint().height())

    def paintEvent(self, e):
        text = self.text()
        if not text:
            return
        cr = self.contentsRect()
        fm = self.fontMetrics()
        if fm.horizontalAdvance(text) <= cr.width():
            super().paintEvent(e)
            return
        elided = fm.elidedText(text.rstrip(), Qt.TextElideMode.ElideRight, cr.width())
        p = QPainter(self)
        self.style().drawItemText(p, cr, int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                                  self.palette(), self.isEnabled(), elided, QPalette.ColorRole.WindowText)


class StatusBar(QStatusBar):
    """A status bar whose messages don't hide the widgets on its left. QStatusBar hides its
    normal widgets while showing a message; here messages go in a label of their own, to
    the right of the WSJT-X read-out, so that stays put at the far left."""

    def __init__(self, parent=None):
        super().__init__(parent)
        # The maps' background colour, so the bar runs on from the map without a seam;
        # labels that set no colour of their own get light text.
        self.setStyleSheet(f"QStatusBar {{ background: {BG_COLOR.name()}; color: {TEXT_COLOR.name()}; }}"
                           "QStatusBar::item { border: none; }"
                           f"QStatusBar QLabel {{ color: {TEXT_COLOR.name()}; }}")
        self._msg = StatusLabel()          # long messages are cut, never widen the window
        self._clear = QTimer(self, singleShot=True, timeout=self.clearMessage)

    def add_message_area(self):
        """Call after the left-hand widgets are added: messages go to their right."""
        self.addWidget(self._msg, 1)

    def showMessage(self, text: str, timeout: int = 0):
        self._msg.setText(text)
        self._msg.setToolTip(text)
        if timeout > 0:
            self._clear.start(timeout)
        else:
            self._clear.stop()

    def clearMessage(self):
        self._clear.stop()
        self._msg.clear()
        self._msg.setToolTip("")

    def currentMessage(self) -> str:
        return self._msg.text()


class MainWindow(QMainWindow):
    def __init__(self, theme: ThemeManager | None = None):
        super().__init__()
        self.setWindowTitle(with_profile(APP_NAME))
        self.resize(980, 900)
        self.settings = Settings.load()
        self.theme = theme
        self.updates = Updates(self, lambda: self.settings, APP_NAME, __version__, __url__)
        self.countries = maps.CountryIndex()

        self.world = WorldView()
        self.regions = [RegionView(r) for r in REGIONS]
        self.views = [self.world, *self.regions]
        self.view_keys = ["world"] + [r.key for r in REGIONS]
        self.stack = QStackedWidget()
        for v in self.views:
            v.pointClicked.connect(self._on_map_clicked)
            v.pathChosen.connect(self._on_path_chosen)
            v.longPathToggled.connect(self.set_long_path)
            v.hoverChanged.connect(self._on_hover)
            v.presetChosen.connect(self.turn_to_preset)
            v.moonPointRequested.connect(self.point_at_moon)
            v.moonTrackToggled.connect(self.set_moon_tracking)
            self.stack.addWidget(v)
        self.setCentralWidget(self.stack)
        # Compact view: not in the stack, whose minimum size is the maps' (420x420); it
        # replaces the stack as the central widget, so the window can shrink round it
        self.compact = CompactView()
        self._map_geometry: QByteArray | None = None    # the window on a map, while compact
        self._wire_compact()
        # the last place asked for (short-path bearing, lat, lon, label); long-path mode flips it
        self._request: tuple[float, float | None, float | None, str] | None = None
        self.long_path = False
        QShortcut(QKeySequence("Ctrl+L"), self, activated=lambda: self.set_long_path(not self.long_path))
        # Track Moon: the bearing the antenna was last sent to for the moon, None when not tracking
        self._moon_aim: float | None = None
        QShortcut(QKeySequence("Ctrl+M"), self, activated=self.point_at_moon)
        QShortcut(QKeySequence("Ctrl+Shift+M"), self,
                  activated=lambda: self.set_moon_tracking(not self.moon_tracking))

        self.rotor = hamlib.RotorClient(self)
        self.rotor.connectedChanged.connect(self._on_connected_changed)
        self.rotor.positionChanged.connect(self._on_position)
        self.rotor.statusMessage.connect(lambda m: self.statusBar().showMessage(m, 6000))
        self.rotor.errorOccurred.connect(self._on_rotor_error)

        self.heard = wsjtx.HeardStations(self.settings.heard_fade_min)
        self.wsjtx = wsjtx.WsjtxListener(self.heard, self)
        self.wsjtx.spotted.connect(lambda _s: self._heard_repaint.start())
        self.wsjtx.stateChanged.connect(self._update_wsjtx_label)
        self.wsjtx.dxSelected.connect(self._on_dx_selected)
        self.wsjtx.txChanged.connect(lambda call, grid: [v.set_tx_target(call, grid) for v in self.views])
        self.wsjtx.bandsChanged.connect(self._update_wsjtx_label)
        # decodes arrive in bursts at the end of each period: repaint once per burst
        self._heard_repaint = QTimer(self, singleShot=True, interval=250, timeout=self._refresh_heard)
        self._heard_fade = QTimer(self, interval=20_000, timeout=self._refresh_heard)

        self.callsigns = callsign.CallsignLookup(self._password_for, self)
        self.callsigns.finished.connect(self._on_call_found)
        self.callsigns.loginFailed.connect(self._on_lookup_login_failed)
        self.callsigns.qrzRecord.connect(self._on_qrz_record)
        self.qrz_window = QrzWindow(self)
        self.qrz_window.closed.connect(lambda: self.act_qrz_window.setChecked(False))
        self._qrz_last: tuple[dict | None, str, str] | None = None   # (record, error, call)
        self._qrz_seen = False          # the current lookup got an answer from QRZ.com
        self._qrz_geometry_restored = False
        self._call_rid = 0              # the lookup whose answer we're waiting for
        #: the WSJT-X / JTDX selection being followed (A on): call, grid, client, lookup id,
        #: and the lookup's answer once it's in (None until then)
        self._dx: dict | None = None
        self._call_via = ""             # who asked for it, e.g. "via WSJT-X"
        self._call_turn = True          # the lookup turns the antenna (not a lookup-only one)
        self._dx_looked_up = ""         # the WSJT-X selection last looked up with A off
        self._apply_lookup_sources()

        self._build_menus()
        self._build_controls()
        self._build_statusbar()

        self._apply_station()
        self._load_initial_map()
        for v in self.views:
            v.set_units(self.settings.units)
        self.world.set_show_rings(self.settings.show_rings)
        self._apply_beamwidth()
        # the grey line creeps west a quarter of a degree a minute: repaint once a minute
        self._greyline_tick = QTimer(
            self, interval=60_000, timeout=lambda: self.map.update() if self.settings.show_greyline else None)
        self._greyline_tick.start()
        self._apply_greyline(self.settings.show_greyline)
        for v in self.views:
            v.set_show_sun(self.settings.show_sun)
        # the moon moves about a quarter of a degree a minute (faster high in the sky):
        # recompute it, repaint and, while tracking, re-aim every 15 s
        self._moon_timer = QTimer(self, interval=15_000, timeout=self._moon_tick)
        self._apply_moon(self.settings.show_moon)
        self.aurora = aurora.AuroraFeed(self)
        self.aurora.updated.connect(self._on_aurora)
        self.aurora.failed.connect(lambda _e: self._update_aurora_label())
        self.kp = aurora.KpFeed(self)
        self.kp.updated.connect(lambda _k: self._update_kp_label())
        self.kp.failed.connect(lambda _e: self._update_kp_label())
        self._apply_aurora(self.settings.show_aurora)
        self.tropo = tropo.TropoFeed(self)
        self.tropo.updated.connect(self._on_tropo)
        self.tropo.failed.connect(lambda _e: self._update_tropo_label())
        self._apply_tropo(self.settings.show_tropo)
        for r in self.regions:
            r.set_show_grid(self.settings.show_grid)
            r.set_show_states(self.settings.show_states)
        self.show_view(self.settings.view)
        self._preset_shortcuts: list[QShortcut] = []
        self._apply_presets()
        self._apply_wsjtx()

        self._restore_session()
        self.set_theme(self.settings.theme)
        # the QRZ.com window, if on, waits for the first callsign lookup to open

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
        # Ctrl+Shift+R is Reconnect in every MP program; Ctrl+K is kept from before 1.9.0
        self.act_connect.setShortcuts([QKeySequence("Ctrl+Shift+R"), QKeySequence("Ctrl+K")])
        self.act_disconnect = main.addAction("&Disconnect", self.disconnect_rotor)
        self.act_disconnect.setEnabled(False)
        self.act_stop = main.addAction("S&top rotor", self.stop_rotor)
        self.act_stop.setShortcut(QKeySequence(Qt.Key.Key_Escape))
        main.addSeparator()
        a = main.addAction("&Quit", self.close)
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
        a = QAction("&Compact (compass and buttons, no map)", self, checkable=True)
        a.setShortcut(QKeySequence(f"Ctrl+{len(self.views) + 1}"))
        a.triggered.connect(lambda: self.show_view(COMPACT))
        self.view_group.addAction(a)
        view.addAction(a)
        self.view_actions[COMPACT] = a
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
        self._toggle_action(view, "Gr&ey line (day / night)", "show_greyline", self._apply_greyline)
        self._toggle_action(view, "&Aurora (NOAA forecast)", "show_aurora", self._apply_aurora)
        self._toggle_action(view, "&Tropo (VHF/UHF ducting forecast)", "show_tropo", self._apply_tropo)
        self._toggle_action(view, "S&un", "show_sun", lambda on: [v.set_show_sun(on) for v in self.views])
        self._toggle_action(view, "Moo&n (azimuth, Point at Moon, Track Moon)", "show_moon", self._apply_moon)
        self.act_qrz_window = self._toggle_action(view, "&QRZ.com details window (callsign lookups)",
                                                  "show_qrz_window", self._apply_qrz_window)
        self._update_qrz_action()
        pos_menu = view.addMenu("Controls &position")
        self.position_group = QActionGroup(self)
        for key, text in CONTROL_POSITIONS:
            a = QAction(text, self, checkable=True)
            a.setChecked(key == self.settings.controls_position)
            a.triggered.connect(lambda _=False, k=key: self._apply_controls_position(k))
            self.position_group.addAction(a)
            pos_menu.addAction(a)
        self.act_clear_heard = view.addAction("&Clear heard grid squares", self.clear_heard)
        view.addSeparator()
        # off in the compact view, which has no map to zoom
        self.zoom_actions = [
            view.addAction("Zoom &in", lambda: self.map.zoom(0.8)),
            view.addAction("Zoom &out", lambda: self.map.zoom(1.25)),
            view.addAction("&Reset view", lambda: self.map.reset_zoom())]
        keys = QKeySequence.StandardKey
        zoom_keys = (keys.ZoomIn, keys.ZoomOut, QKeySequence("Ctrl+0"))
        for a, key in zip(self.zoom_actions, zoom_keys):
            a.setShortcut(key)
        view.addSeparator()
        self.act_top = QAction("Always on &top", self, checkable=True)
        self.act_top.setChecked(self.settings.always_on_top)      # applied in main(), before show
        self.act_top.toggled.connect(self.set_on_top)
        view.addAction(self.act_top)
        # The same window items on every view's right-click menu (after a map's own Turn items).
        for v in self.views:
            v.window_menu = self._add_window_items
        self.compact.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.compact.customContextMenuRequested.connect(self._compact_context_menu)
        view.addSeparator()
        theme_menu = view.addMenu("T&heme")
        theme_group = QActionGroup(self)
        self.theme_actions: dict[str, QAction] = {}
        for key, label in THEMES:
            a = QAction(label, self, checkable=True)
            a.triggered.connect(lambda _=False, k=key: self.set_theme(k))
            theme_group.addAction(a)
            theme_menu.addAction(a)
            self.theme_actions[key] = a

        help_ = mb.addMenu("&Help")
        help_.addAction("&User guide", self.show_help).setShortcut(QKeySequence.StandardKey.HelpContents)
        help_.addAction("&Hamlib documentation (web)",
                        lambda: QDesktopServices.openUrl(QUrl("https://hamlib.github.io/")))
        help_.addSeparator()
        help_.addAction("Check for &updates…", self.updates.check_now)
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
        """The map view on screen, or the one last shown while the compact view is up."""
        return self.stack.currentWidget()

    @property
    def displays(self) -> list:
        """Everything that shows the rotor, target, presets and moon: the maps and the compact view."""
        return [*self.views, self.compact]

    @property
    def compact_shown(self) -> bool:
        return self.centralWidget() is self.compact

    def show_view(self, key: str):
        if key == COMPACT:
            self._enter_compact()
        else:
            key = key if key in self.view_keys else "world"
            self._show_map_view(key)
        self.view_actions[key].setChecked(True)
        if self.settings.view != key:
            self.settings.view = key
            self.settings.save()

    def _enter_compact(self):
        if self.compact_shown:
            return
        self._map_geometry = self.saveGeometry()
        if self.isMaximized() or self.isFullScreen():
            self.showNormal()
        self.takeCentralWidget()
        self.setCentralWidget(self.compact)
        for a in self.zoom_actions:
            a.setEnabled(False)
        self.compact.setFocus()
        # shrink to fit once the new layout has been worked out
        QTimer.singleShot(0, lambda: self.resize(self.sizeHint()) if self.compact_shown else None)

    def _leave_compact(self):
        if not self.compact_shown:
            return
        self.takeCentralWidget()
        self.setCentralWidget(self.stack)
        for a in self.zoom_actions:
            a.setEnabled(True)
        if self._map_geometry is not None and not self._map_geometry.isEmpty():
            self.restoreGeometry(self._map_geometry)
        else:
            self.resize(980, 900)

    def _show_map_view(self, key: str):
        self._leave_compact()
        i = self.view_keys.index(key)
        for v in self.views:
            v.control_panel = None
        view = self.views[i]
        self.controls.setParent(view)
        view.control_panel = self.controls
        view.overlays_changed()
        self.controls.show()
        self.stack.setCurrentIndex(i)
        self.views[i].setFocus()

    def _wire_compact(self):
        c = self.compact
        c.bearingClicked.connect(self._on_compass_clicked)
        c.hoverBearing.connect(
            lambda b: self.hover_label.setText("" if math.isnan(b) else f"bearing {b:.0f}°"))
        c.turnBearing.connect(lambda: self.turn_to(self.bearing_box.value()))
        c.turnGrid.connect(self.turn_to_grid)
        c.turnCall.connect(self.turn_to_call)
        c.presetChosen.connect(self.turn_to_preset)
        c.longPathToggled.connect(self.set_long_path)
        c.stop.connect(self.stop_rotor)
        c.park.connect(self.park)
        c.autoClicked.connect(self._on_compact_auto)
        c.moonPointRequested.connect(self.point_at_moon)
        c.moonTrackToggled.connect(self.set_moon_tracking)

    def _sync_compact_boxes(self):
        """The compact view's Bearing and Grid boxes and A button mirror the map panel's, which
        the rest of the window reads and writes."""
        for a, b in ((self.bearing_box, self.compact.bearing_box), (self.grid_box, self.compact.grid_box),
                     (self.call_box, self.compact.call_box)):
            b.setText(a.text())
            # an empty Bearing box (just clicked into) still means its old bearing: don't
            # copy the emptiness to the other box, which the window may read meanwhile
            skip_empty = isinstance(a, BearingEdit)
            a.textChanged.connect(lambda t, other=b, k=skip_empty:
                                  other.setText(t) if other.text() != t and (t or not k) else None)
            b.textChanged.connect(lambda t, other=a, k=skip_empty:
                                  other.setText(t) if other.text() != t and (t or not k) else None)
        self.compact.auto.setChecked(self.controls.auto.isChecked())
        self.controls.auto.toggled.connect(self.compact.auto.setChecked)

    def _on_compact_auto(self, on: bool):
        self.set_auto_follow(on)
        # refused (WSJT-X not listening): the map panel's A stayed off, so no toggle came back
        self.compact.auto.setChecked(self.controls.auto.isChecked())

    def _on_compass_clicked(self, bearing: float):
        """A click on the compact view's compass: turn to exactly that heading (Long Path off)."""
        if self.long_path:
            self._show_long_path(False)
        self.bearing_box.setValue(bearing)
        self.turn_to(bearing)

    def _build_controls(self):
        """Bearing / Grid / Stop, drawn on the map; show_view() moves it to the visible map."""
        self.controls = ControlPanel()
        if self.settings.controls_position not in dict(CONTROL_POSITIONS):
            self.settings.controls_position = "top-left"
        self.controls.corner = self.settings.controls_position
        self.bearing_box = self.controls.bearing_box
        self.grid_box = self.controls.grid_box
        self.call_box = self.controls.call_box
        self.controls.turnCall.connect(self.turn_to_call)
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self._focus_call_box)
        self.controls.turnBearing.connect(lambda: self.turn_to(self.bearing_box.value()))
        self.controls.turnGrid.connect(self.turn_to_grid)
        self.controls.stop.connect(self.stop_rotor)
        self.controls.autoToggled.connect(self.set_auto_follow)
        self.controls.park.connect(self.park)
        QShortcut(QKeySequence("Ctrl+Shift+A"), self,
                  activated=lambda: self.set_auto_follow(not self.controls.auto.isChecked()))
        QShortcut(QKeySequence("Ctrl+P"), self, activated=self.park)
        QShortcut(QKeySequence("Ctrl+G"), self, activated=self._focus_grid_box)
        self._sync_compact_boxes()

    def _focus_call_box(self):
        box = self.compact.call_box if self.compact_shown else self.call_box
        box.setFocus()
        box.selectAll()

    def _focus_grid_box(self):
        box = self.compact.grid_box if self.compact_shown else self.grid_box
        box.setFocus()
        box.selectAll()

    def _build_statusbar(self):
        sb = StatusBar()
        self.setStatusBar(sb)
        self.wsjtx_label = StatusLabel()            # far left: squares heard and bands
        sb.addWidget(self.wsjtx_label)
        self.aurora_label = QLabel()                # which aurora forecast is on the map
        sb.addWidget(self.aurora_label)
        self.kp_label = QLabel()                    # the Kp index, while the aurora is shown
        sb.addWidget(self.kp_label)
        self.tropo_label = QLabel()                 # which tropo forecast is on the map
        sb.addWidget(self.tropo_label)
        sb.add_message_area()
        self.hover_label = StatusLabel()
        sb.addPermanentWidget(self.hover_label)
        self.conn_label = StatusLabel()
        sb.addPermanentWidget(self.conn_label)
        self._on_connected_changed(False)

    # ---------------------------------------------------------- behaviour
    def _apply_station(self):
        if geo.is_valid_grid(self.settings.grid):
            lat, lon = geo.grid_to_latlon(self.settings.grid)
            for v in self.views:
                v.set_location(lat, lon)
            self.setWindowTitle(with_profile(f"{APP_NAME} — {self.settings.grid}"))
            if hasattr(self, "_moon_timer"):
                self._moon_tick()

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
        self.set_theme(self.settings.theme)
        self._apply_station()
        self._apply_presets()
        self._apply_wsjtx()
        self._apply_lookup_sources()
        self._update_qrz_action()
        if self._qrz_window_on() and not self.qrz_window.isVisible():
            self._apply_qrz_window(True, announce=False)
        for v in self.views:
            v.set_units(self.settings.units)
        self._apply_beamwidth()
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
                what: str = "", moon: bool = False):
        """Turn toward a short-path bearing (and the place it leads to, if any); in long-path
        mode the antenna goes to the reciprocal bearing instead. Any turn not made for the
        moon (moon=True) ends Track Moon."""
        if not moon and self.moon_tracking:
            self._end_moon_tracking()
        bearing, desc = self._show_target(bearing, lat, lon, what)
        if not self.rotor.is_connected:
            self.statusBar().showMessage(f"Not connected — would turn to {desc}", 8000)
            return
        self.rotor.set_azimuth(bearing)
        self.statusBar().showMessage(f"Turning to {desc}", 8000)

    def _show_target(self, bearing: float, lat: float | None, lon: float | None,
                     what: str) -> tuple[float, str]:
        """Record and draw a target (long path applied) without turning anything. Returns
        the heading the antenna should go to and a description for the status bar."""
        bearing %= 360.0
        self._request = (bearing, lat, lon, what)
        short_path = None
        if self.long_path:
            short_path = (bearing, None if lat is None else (lat, lon))
            bearing = (bearing + 180.0) % 360.0
            if lat is not None and geo.is_valid_grid(self.settings.grid):
                lat0, lon0 = geo.grid_to_latlon(self.settings.grid)
                _, sp = geo.bearing_distance(lat0, lon0, lat, lon)
                lp = 2 * math.pi * geo.EARTH_RADIUS_KM - sp
                d = lp / geo.KM_PER_MILE if self.settings.units == "mi" else lp
                what = f"{what}, long path {d:,.0f} {self.settings.units}"
            else:
                what = f"{what}, long path" if what else "long path"
            lat = lon = None   # the line now heads away from the place: no cross-hair on it
        for v in self.displays:
            v.set_target(lat, lon, bearing, short_path)
        return bearing, (f"{what} — {bearing:.0f}°" if what else f"{bearing:.0f}°")

    def stop_rotor(self):
        """Stop button / Esc: stop the rotor, and Track Moon with it."""
        if self.moon_tracking:
            self._end_moon_tracking()
        self.rotor.stop_rotor()

    # ---------------------------------------------------------------- moon
    @property
    def moon_tracking(self) -> bool:
        return self._moon_aim is not None

    def _station(self) -> tuple[float, float] | None:
        return geo.grid_to_latlon(self.settings.grid) if geo.is_valid_grid(self.settings.grid) else None

    def _moon_now(self) -> geo.MoonInfo | None:
        st = self._station()
        return None if st is None else geo.moon_info(*st, time.time())

    def _apply_moon(self, on: bool):
        if not on and self.moon_tracking:
            self._end_moon_tracking("Moon hidden: Track Moon stopped")
        for v in self.displays:
            v.set_show_moon(on)
        if on:
            self._moon_timer.start()
            self._moon_tick()
        else:
            self._moon_timer.stop()
            for v in self.displays:
                v.set_moon(None)

    def moon_step(self) -> float:
        """How far the moon may drift before Track Moon turns the antenna again."""
        if self.settings.moon_track_step_deg > 0:
            return float(self.settings.moon_track_step_deg)
        return max(2.0, min(180, max(5, int(self.settings.beamwidth_deg))) / 4.0)

    def _moon_tick(self):
        info = self._moon_now() if self.settings.show_moon else None
        for v in self.displays:
            v.set_moon(info)
        if not self.moon_tracking:
            return
        if info is None:
            self._end_moon_tracking()
        elif info.el < 0.0:
            self._end_moon_tracking("The moon has set: Track Moon stopped")
        elif abs((info.az - self._moon_aim + 180.0) % 360.0 - 180.0) >= self.moon_step():
            self._aim_at_moon(info)

    def _aim_at_moon(self, info: geo.MoonInfo):
        self._moon_aim = info.az
        self.bearing_box.setValue(round(info.az) % 360)
        tracking = ", tracking" if self.moon_tracking else ""
        self.turn_to(info.az, what=f"the moon (elevation {info.el:.0f}°{tracking})", moon=True)

    def _moon_rise_text(self, info: geo.MoonInfo) -> str:
        if info.rise is None:
            return "The moon is below the horizon"
        t, az = info.rise
        return (f"The moon is below the horizon; it rises at {time.strftime('%H:%M', time.localtime(t))} "
                f"({time.strftime('%H:%MZ', time.gmtime(t))}) at {az:.0f}°")

    def point_at_moon(self):
        """Point at Moon / Ctrl+M: turn to the moon's azimuth once (long path off)."""
        if not self.settings.show_moon:
            self.statusBar().showMessage("Turn on View ▸ Moon first", 8000)
            return
        info = self._moon_now()
        if info is None:
            self.statusBar().showMessage("Set your own grid square in Main ▸ Setup… first", 8000)
            return
        if self.long_path:
            self._show_long_path(False)
        if self.moon_tracking:
            self._aim_at_moon(info)
            return
        self.bearing_box.setValue(round(info.az) % 360)
        below = " — below the horizon" if info.el < 0.0 else ""
        self.turn_to(info.az, what=f"the moon (elevation {info.el:.0f}°{below})", moon=True)

    def set_moon_tracking(self, on: bool):
        """Track Moon / Ctrl+Shift+M: keep the antenna on the moon until it sets."""
        if not on:
            if self.moon_tracking:
                self._end_moon_tracking("Track Moon stopped")
            return
        info = self._moon_now() if self.settings.show_moon else None
        if info is None or info.el < 0.0:
            for v in self.displays:
                v.set_moon_tracking(False)
            self.statusBar().showMessage(
                "Turn on View ▸ Moon first" if not self.settings.show_moon
                else "Set your own grid square in Main ▸ Setup… first" if info is None
                else self._moon_rise_text(info) + ": nothing to track yet", 10000)
            return
        if self.long_path:
            self._show_long_path(False)
        self._moon_aim = info.az
        for v in self.displays:
            v.set_moon_tracking(True)
        self._aim_at_moon(info)

    def _end_moon_tracking(self, message: str = ""):
        self._moon_aim = None
        for v in self.displays:
            v.set_moon_tracking(False)
        if message:
            self.statusBar().showMessage(message, 10000)

    # ------------------------------------------------------------- aurora
    def _apply_aurora(self, on: bool):
        if on:
            self.aurora.start()
            self.kp.start()
            m = self.aurora.latest
        else:
            self.aurora.stop()
            self.kp.stop()
            m = None
        for v in self.views:
            v.set_aurora(m)
        self._update_aurora_label()
        self._update_kp_label()

    def _on_aurora(self, m):
        if self.settings.show_aurora:
            for v in self.views:
                v.set_aurora(m)
        self._update_aurora_label()

    def _update_aurora_label(self):
        lab = self.aurora_label
        if not self.settings.show_aurora:
            lab.setText("")
            return
        m, err = self.aurora.latest, self.aurora.error
        if m is None:
            lab.setText("  Aurora: no data yet  " if err else "  Aurora: downloading…  ")
            lab.setStyleSheet(f"color: {ERR_COLOR};" if err else "")
            lab.setToolTip(f"Couldn't download the NOAA aurora forecast: {err}\nRetrying every 2 minutes."
                           if err else "Downloading the NOAA SWPC aurora forecast")
            return
        lab.setText(f"  Aurora: {m.forecast_hhmm() or '?'}  ")
        lab.setStyleSheet(f"color: {ERR_COLOR};" if err else "")
        tip = (f"NOAA SWPC OVATION aurora forecast for {m.forecast.replace('T', ' ')} "
               f"(from observations at {m.observed.replace('T', ' ')}).\n"
               f"Shaded by the chance of aurora: green low, through yellow, to red.\n"
               f"Refreshed every 10 minutes.")
        if err:
            tip += f"\nThe last refresh failed ({err}); showing the previous forecast."
        lab.setToolTip(tip)

    def _update_kp_label(self):
        lab = self.kp_label
        k, err = self.kp.latest, self.kp.error
        if not self.settings.show_aurora:
            lab.setText("")
            lab.setStyleSheet("")
            return
        if k is None or k.age_s() > aurora.KP_MAX_AGE_S:
            # no number rather than an old one. Not red when it fails: here red means a storm
            lab.setText("  Kp = ?  ")
            lab.setStyleSheet(kp_style(0))
            if err:
                tip = f"Couldn't download the Kp index: {err}\nRetrying every 2 minutes."
            elif k is None or self.kp.downloading:
                tip = "Downloading the Kp index from NOAA SWPC"
            else:
                tip = f"NOAA SWPC's newest Kp estimate is from {k.time:%Y-%m-%d %H:%M}Z: too old to show"
            lab.setToolTip(tip)
            return
        lab.setText(f"  Kp = {k.value:.2f}  ")
        lab.setStyleSheet(kp_style(k.level()))
        tip = (f"Planetary Kp index, NOAA SWPC's estimate at {k.time:%Y-%m-%d %H:%M}Z: how disturbed the "
               f"Earth's magnetic field is, from 0 to 9.\n"
               f"Gray: quiet (0-2). Gold: unsettled to active (3-4). Light red: minor storm (5). "
               f"Dark red: moderate storm or stronger (6-9).\n"
               f"Refreshed every 5 minutes.")
        if err:
            tip += f"\nThe last refresh failed ({err}); showing the previous estimate."
        lab.setToolTip(tip)

    # -------------------------------------------------------------- tropo
    def _apply_tropo(self, on: bool):
        if on:
            self.tropo.start()
            m = self.tropo.latest
        else:
            self.tropo.stop()
            m = None
        for v in self.views:
            v.set_tropo(m)
        self._update_tropo_label()

    def _on_tropo(self, m):
        if self.settings.show_tropo:
            for v in self.views:
                v.set_tropo(m)
        self._update_tropo_label()

    def _update_tropo_label(self):
        lab = self.tropo_label
        if not self.settings.show_tropo:
            lab.setText("")
            return
        m, err = self.tropo.latest, self.tropo.error
        if m is None:
            lab.setText("  Tropo: no data yet  " if err else "  Tropo: downloading…  ")
            lab.setStyleSheet(f"color: {ERR_COLOR};" if err else "")
            lab.setToolTip(f"Couldn't get the NOAA GFS forecast: {err}\nRetrying every 10 minutes."
                           if err else "Downloading NOAA GFS model data (about 8 MB)")
            return
        lab.setText(f"  Tropo: {m.valid_hhmm()}  ")
        lab.setStyleSheet(f"color: {ERR_COLOR};" if err else "")
        tip = (f"Tropo forecast for {m.valid:%Y-%m-%d %H:%M}Z, worked out from NOAA's GFS model "
               f"({m.run_text()}).\n"
               f"Shaded where the air bends VHF/UHF signals more than usual: yellow enhanced "
               f"(super-refraction), orange to magenta ducting.\n"
               f"The model can't see thin ducts, such as those right on the sea surface: "
               f"a guide, not a promise.\nUpdated as new forecast steps come out.")
        if err:
            tip += f"\nThe last update failed ({err}); showing the previous forecast."
        lab.setToolTip(tip)

    def _apply_beamwidth(self):
        bw = min(180, max(5, int(self.settings.beamwidth_deg)))
        for v in self.displays:
            v.set_beamwidth(bw)

    def _apply_controls_position(self, corner: str):
        self.controls.corner = corner
        self.map.overlays_changed()
        if self.settings.controls_position != corner:
            self.settings.controls_position = corner
            self.settings.save()

    def set_theme(self, key: str):
        """View ▸ Theme: light, dark or follow the desktop, for the menus, dialogs and title
        bars (the maps are always dark). The shared ThemeManager does the work, and follows the
        desktop as it changes."""
        if key not in self.theme_actions:
            key = "system"
        self.theme_actions[key].setChecked(True)
        if self.theme is not None and self.theme.mode != key:
            self.theme.set_mode(key)
        if self.settings.theme != key:
            self.settings.theme = key
            self.settings.save()

    def _add_window_items(self, menu: QMenu):
        views = menu.addMenu("Views")
        for a in self.view_actions.values():
            views.addAction(a)
        menu.addAction(self.act_top)
        menu.addAction("Setup…", self.open_setup)

    def _compact_context_menu(self, pos):
        menu = QMenu(self)
        self._add_window_items(menu)
        menu.exec(self.compact.mapToGlobal(pos))

    def set_on_top(self, on: bool):
        """View ▸ Always on top: handy for the compact view in a corner of the screen."""
        geo = self.saveGeometry()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, on)
        self.restoreGeometry(geo)
        self.show()
        if self.settings.always_on_top != on:
            self.settings.always_on_top = on
            self.settings.save()

    def _apply_greyline(self, on: bool):
        for v in self.views:
            v.set_show_greyline(on)

    def _apply_presets(self):
        presets = self.settings.presets
        for v in self.displays:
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
        # A needs the listener: on at start-up if it was left on, off if listening stops
        self.controls.auto.setChecked(s.auto_follow and self.wsjtx.listening)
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
            self.wsjtx_label.setStyleSheet(f"color: {ERR_COLOR};")
            self.wsjtx_label.setToolTip(self.wsjtx.state)
            return
        n = len(self.heard.squares())
        mins = self.settings.heard_fade_min
        bands = self.wsjtx.active_bands(mins * 60.0)
        text = f"WSJT-X: {n} square{'s' if n != 1 else ''}"
        if bands:
            text += "  ·  " + ", ".join(bands)
        self.wsjtx_label.setText(f"  {text}  ")
        self.wsjtx_label.setStyleSheet("")
        self.wsjtx_label.setToolTip(
            self.wsjtx.state.replace("WSJT-X: l", "L") + "\n"
            + (f"Bands heard from in the last {mins} minutes (every copy of WSJT-X / JTDX)"
               if bands else f"Nothing heard from WSJT-X / JTDX in the last {mins} minutes"))

    def turn_to_preset(self, label: str, heading: float):
        self.bearing_box.setValue(round(heading) % 360)
        self.turn_to(heading, what=f"preset “{label}”")

    def _set_grid_error(self, on: bool):
        """Mark the Grid box (on the maps and in the compact view) as holding a bad square."""
        self.controls.grid_field.set_error(on)
        self.compact.grid_field.set_error(on)

    def turn_to_grid(self):
        text = self.grid_box.text().strip()
        if not geo.is_valid_grid(text):
            self._set_grid_error(True)
            self.statusBar().showMessage(
                f"'{text}' is not a complete Maidenhead grid square — enter 6 characters, e.g. JN18eu", 8000)
            return
        self._aim_at_grid(text)

    def _aim_at_grid(self, grid: str, who: str = ""):
        """Turn toward the centre of a grid square (shown in the Grid box); `who` names the
        station there, e.g. "K1ABC via WSJT-X"."""
        if not geo.is_valid_grid(self.settings.grid):
            self.statusBar().showMessage("Set your own grid square in Main ▸ Setup… first", 8000)
            return
        grid = geo.normalize_grid(grid)
        self.grid_box.setText(grid)
        self._set_grid_error(False)
        lat, lon = geo.grid_to_latlon(grid)
        self._aim_at_point(lat, lon, grid, who)

    def _aim_at_point(self, lat: float, lon: float, place: str, who: str = ""):
        """Turn toward a point; the status bar says "who, place (country, distance)"."""
        if not geo.is_valid_grid(self.settings.grid):
            self.statusBar().showMessage("Set your own grid square in Main ▸ Setup… first", 8000)
            return
        lat0, lon0 = geo.grid_to_latlon(self.settings.grid)
        bearing, dist = geo.bearing_distance(lat0, lon0, lat, lon)
        d = dist / geo.KM_PER_MILE if self.settings.units == "mi" else dist
        country = self.countries.lookup(lat, lon)
        what = f"{place} ({country + ', ' if country else ''}{d:,.0f} {self.settings.units})"
        if who:
            what = f"{who}, {what}"
        self.bearing_box.setValue(round(bearing) % 360)
        self.turn_to(bearing, lat, lon, what)

    # ------------------------------------------------------ callsign lookup
    def _apply_lookup_sources(self):
        s = self.settings
        self.callsigns.sources = callsign.Sources(
            qrz_user=s.qrz_user.strip(), hamqth_user=s.hamqth_user.strip(), use_callook=s.use_callook,
            call3_file=s.call3_file.strip(), use_cty=s.use_cty)
        # the username or password may have changed: log in afresh next time
        self.callsigns.forget_session("qrz")
        self.callsigns.forget_session("hamqth")
        if s.use_cty:
            self.callsigns.refresh_cty()            # quietly, only if missing or a month old

    def _set_call_error(self, on: bool):
        self.controls.call_field.set_error(on)
        self.compact.call_field.set_error(on)

    def _lookup_configured(self) -> bool:
        src = self.callsigns.sources
        return bool(src.qrz_user or src.hamqth_user or src.use_callook or src.call3_file or src.use_cty)

    def turn_to_call(self, call: str | None = None, via: str = "", interactive: bool = True,
                     turn: bool = True) -> bool:
        """The Call box (Enter or Turn), or a WSJT-X selection: look the callsign up, then
        turn to its grid square (unless `turn` is off: a WSJT-X selection with A off only
        fills the QRZ.com window). `via` says who asked, e.g. "(selected in JTDX)". Returns
        whether a lookup started."""
        call = callsign.normalize_call(self.call_box.text() if call is None else call)
        if not callsign.is_plausible_call(call):
            self._set_call_error(True)
            self.statusBar().showMessage(f"'{call}' doesn't look like a callsign", 8000)
            return False
        if not self._lookup_configured():
            self.statusBar().showMessage("No callsign lookup is set up: see Main ▸ Setup… ▸ Callsign lookup",
                                         10000)
            return False
        self._set_call_error(False)
        self.call_box.setText(call)
        self._call_via = via
        self._call_turn = turn
        if turn:
            self._dx_looked_up = ""
        self._qrz_seen = False
        if self._qrz_window_on():
            self.qrz_window.show_lookup(call)
            self._reveal_qrz_window()               # first lookup: the window opens now
        self.statusBar().showMessage(f"Looking up {call}…", 15000)
        self._call_rid = self.callsigns.lookup(call, interactive)
        return True

    def _on_call_found(self, rid: int, info, notes: str):
        if rid != self._call_rid:
            return                                   # an older lookup, since replaced
        if self._qrz_window_on() and not self._qrz_seen:
            # QRZ.com never answered (network error, or not asked, e.g. for /MM)
            why = "; ".join(n for n in notes.split("; ") if n.startswith("QRZ")) or notes
            self._qrz_last = (None, why.removeprefix("QRZ.com: ") or "no answer", self.call_box.text())
            self.qrz_window.show_record(*self._qrz_last)
        if self._dx is not None and self._dx["rid"] == rid:
            self._dx["info"] = info
            self._dx["notes"] = notes
            self._aim_dx()
            return
        call = self.call_box.text()
        if not self._call_turn:
            found = info.describe() if info is not None else f"{call}: not found"
            self.statusBar().showMessage(f"{found} {self._call_via}; automatic positioning is off, "
                                         "so the antenna stays put", 10000)
            return
        if info is None:
            self._set_call_error(True)
            self.statusBar().showMessage(f"{call}: no grid square or country found"
                                         + (f" ({notes})" if notes else ""), 15000)
            return
        via = f" {self._call_via}" if self._call_via else ""
        if info.approximate:
            # only the country is known: aim at its middle, and say so; the Grid box would
            # only mislead, so it is emptied
            self.grid_box.clear()
            name = f", {info.name}" if info.name else ""
            self._aim_at_point(info.lat, info.lon, f"middle of {info.country}",
                               f"{info.call}{name} (country only, via {info.source}){via}")
        else:
            self._aim_at_grid(info.grid, info.describe() + via)

    # ------------------------------------------------- QRZ.com details window
    def _qrz_window_on(self) -> bool:
        return self.settings.show_qrz_window and bool(self.settings.qrz_user.strip())

    def _update_qrz_action(self):
        """The View option needs a QRZ.com username; without one it is greyed out (and off)."""
        has = bool(self.settings.qrz_user.strip())
        self.act_qrz_window.setEnabled(has)
        self.act_qrz_window.setToolTip(
            "" if has else "Set up QRZ.com in Main ▸ Setup… ▸ Callsign lookup first")
        if not has:
            self.qrz_window.hide()

    def _apply_qrz_window(self, on: bool, announce: bool = True):
        """The View option. Turned on, the window opens only once there is something to show:
        the last lookup's result, else at the next lookup (`announce` says so in the status bar)."""
        if not (on and self.settings.qrz_user.strip()):
            self.qrz_window.hide()
            return
        if self._qrz_last is None:
            if announce:
                self.statusBar().showMessage("The QRZ.com window opens with your next callsign lookup", 8000)
            return
        self._show_qrz(*self._qrz_last)
        self._reveal_qrz_window()

    def _reveal_qrz_window(self):
        """Show the window (where it was last time, the first time round), without taking focus."""
        if not self._qrz_geometry_restored:
            self._qrz_geometry_restored = True
            if self.settings.qrz_window_geometry:
                saved = self.settings.qrz_window_geometry.encode("ascii")
                self.qrz_window.restoreGeometry(QByteArray.fromBase64(saved))
        if not self.qrz_window.isVisible():
            self.qrz_window.show()

    def _show_qrz(self, rec, error: str, call: str):
        self.qrz_window.show_record(rec, error, call, self._station(), self.settings.units)

    def _on_qrz_record(self, rid: int, rec, error: str):
        if rid != self._call_rid:
            return
        self._qrz_seen = True
        if error.startswith("skipped"):
            error += (": enter it once by looking up a call in the Call box"
                      + ("" if credentials.keyring_available()
                         else ", and install python3-keyring to keep it between sessions"))
        self._qrz_last = (rec, error, self.call_box.text())
        if self._qrz_window_on():
            self._show_qrz(*self._qrz_last)

    def _password_for(self, service: str, user: str, interactive: bool = True) -> str | None:
        """The password for a lookup service: from the keyring or this session, else ask
        (only for lookups the user started: never in the middle of a WSJT-X selection)."""
        pw = PASSWORDS.get_password(service, user)
        if pw or not interactive:
            return pw
        name = {"qrz": "QRZ.com", "hamqth": "HamQTH"}.get(service, service)
        text, ok = QInputDialog.getText(self, f"{name} password", f"{name} password for {user}:",
                                        QLineEdit.EchoMode.Password)
        if not ok or not text:
            return None
        PASSWORDS.set_password(service, user, text)
        return text

    def _on_lookup_login_failed(self, service: str):
        user = self.settings.qrz_user if service == "qrz" else self.settings.hamqth_user
        PASSWORDS.forget_session(service, user.strip())   # ask again next time

    # ------------------------------------------- A: automatic positioning
    def set_auto_follow(self, on: bool):
        """The A button / Ctrl+Shift+A: follow the station selected in WSJT-X or JTDX."""
        if on and not self.wsjtx.listening:
            self.controls.auto.setChecked(False)
            self.statusBar().showMessage(
                "Automatic positioning needs WSJT-X listening: turn it on in Main ▸ Setup… ▸ WSJT-X", 10000)
            return
        self.controls.auto.setChecked(on)
        if self.settings.auto_follow != on:
            self.settings.auto_follow = on
            self.settings.save()
        if not on:
            self.statusBar().showMessage("Automatic positioning off", 6000)
            return
        cur = self.wsjtx.current_dx
        if cur is not None:
            self._on_dx_selected(*cur)          # aim at whatever is selected right now
        else:
            self.statusBar().showMessage("Automatic positioning on: double-click a station in "
                                         "WSJT-X or JTDX to turn to it", 10000)

    def _on_dx_selected(self, client: str, call: str, grid: str):
        """WSJT-X / JTDX changed its DX Call or DX Grid (a decode was double-clicked).

        The callsign is looked up first (filling the QRZ.com window), and the antenna turns
        when the answer is in. WSJT-X often sends the call on its own and the grid a moment
        later: a grid arriving for the call being looked up is only noted."""
        if not call:
            return
        call = callsign.normalize_call(call)
        if not self.controls.auto.isChecked():
            self._lookup_dx_only(client, call)
            return
        grid = geo.normalize_grid(grid) if geo.is_valid_grid(grid) else ""
        dx = self._dx
        if dx is not None and dx["call"] == call and dx["rid"] == self._call_rid:
            if grid and grid != dx["grid"]:
                dx["grid"], dx["client"] = grid, client
                if dx["info"] is not None or dx["done"]:
                    self._aim_dx()               # the answer was already in: decide again
            return
        if not (self._lookup_configured() and callsign.is_plausible_call(call)):
            self._dx = None
            if grid:
                self._aim_at_grid(grid, f"{call} via {client}")
            else:
                self.statusBar().showMessage(f"{client}: {call} selected, but there's no grid square for it "
                                             f"and no callsign lookup set up; the antenna stays put", 10000)
            return
        self._dx = {"call": call, "grid": grid, "client": client, "rid": 0, "info": None, "notes": "",
                    "done": False, "aimed": None}
        if self.turn_to_call(call, via=f"(selected in {client})", interactive=False):
            self._dx["rid"] = self._call_rid
        else:
            self._dx = None

    def _lookup_dx_only(self, client: str, call: str):
        """A WSJT-X / JTDX selection with A off: the antenna stays put, but the callsign is
        still looked up for the QRZ.com window, if that is on. A grid arriving later for
        the same call changes nothing here."""
        if not (self._qrz_window_on() and callsign.is_plausible_call(call)):
            return
        if call == self._dx_looked_up:
            return
        self._dx = None
        if self.turn_to_call(call, via=f"(selected in {client})", interactive=False, turn=False):
            self._dx_looked_up = call

    def _aim_dx(self):
        """Turn to the station selected in WSJT-X, now that the lookup has answered. The
        lookup's grid is used when it lies inside the square WSJT-X reports (it is usually
        more precise); when they disagree the station is probably away from home, so
        WSJT-X's square wins. Without a grid from either, the country's middle will do."""
        dx = self._dx
        dx["done"] = True
        info, w, call, client = dx["info"], dx["grid"], dx["call"], dx["client"]
        via = f"(selected in {client})"
        precise = info is not None and not info.approximate and info.grid
        if precise and (not w or info.grid[:4].upper() == w[:4].upper()):
            target = ("grid", info.grid, f"{info.describe()} {via}")
        elif w:
            if precise:
                who = (f"{call} via {client} (WSJT-X has {w}; {info.source} has {info.grid}, "
                       "so likely portable)")
            else:
                who = f"{call} via {client}"
            target = ("grid", w, who)
        elif info is not None and info.approximate:
            target = ("country", info, via)
        else:
            self._set_call_error(True)
            self.statusBar().showMessage(f"{call}: no grid square from {client} or the callsign lookup"
                                         + (f" ({dx['notes']})" if dx["notes"] else "")
                                         + "; the antenna stays put", 15000)
            return
        key = target[1] if target[0] == "grid" else ("country", info.country)
        if key == dx["aimed"]:
            return                                  # a late grid that changes nothing
        dx["aimed"] = key
        if target[0] == "grid":
            self._aim_at_grid(target[1], target[2])
        else:
            self.grid_box.clear()
            name = f", {info.name}" if info.name else ""
            self._aim_at_point(info.lat, info.lon, f"middle of {info.country}",
                               f"{info.call}{name} (country only, via {info.source}) {via}")

    def park(self):
        """The P button / Ctrl+P: turn to the parking direction (always the heading itself,
        so Long Path goes off)."""
        if self.long_path:
            self._show_long_path(False)
        heading = int(self.settings.park_heading) % 360
        self.bearing_box.setValue(heading)
        self.turn_to(heading, what="park")

    def _on_map_clicked(self, lat, lon, bearing, dist):
        self.bearing_box.setValue(round(bearing) % 360)
        grid = geo.latlon_to_grid(lat, lon, 6)
        self.grid_box.setText(grid)
        self._set_grid_error(False)
        self.turn_to(bearing, lat, lon, grid)

    def _on_path_chosen(self, lat, lon, bearing, dist, long_path: bool):
        """Right-click short/long path: an explicit choice, so it also sets the Long Path button."""
        self._show_long_path(long_path)
        self._on_map_clicked(lat, lon, bearing, dist)

    def _show_long_path(self, on: bool):
        self.long_path = on
        for v in self.displays:
            v.set_long_path(on)

    def set_long_path(self, on: bool):
        """Long Path button / Ctrl+L: reverse the antenna, 180° from the heading the rotor is on now.
        While it is on, later turns also go to the long path."""
        self._show_long_path(on)
        az = self.world.rotor_az
        if self.rotor.is_connected and az is not None:
            reverse = (az + 180.0) % 360.0
            # turn_to() takes the short-path bearing and adds 180° itself in long-path mode
            request = az if on else reverse
            self.bearing_box.setValue(round(request) % 360)
            self.turn_to(request, what=f"the reverse of {az:.0f}°")
        elif self._request is not None:   # no live heading: fall back to the last target
            self.turn_to(*self._request)
        else:
            self.turn_to(self.bearing_box.value())

    def _on_hover(self, lat, lon, bearing, dist):
        if math.isnan(lat):
            self.hover_label.setText("")
            return
        d = dist / geo.KM_PER_MILE if self.settings.units == "mi" else dist
        country = self.countries.lookup(lat, lon)
        au = (aurora.percent_at(self.aurora.latest, lat, lon) if self.settings.show_aurora else 0.0)
        tr = (tropo.gradient_at(self.tropo.latest, lat, lon) if self.settings.show_tropo else tropo.NORMAL)
        self.hover_label.setText(
            f"{country + '  ·  ' if country else ''}{geo.latlon_to_grid(lat, lon)}  ·  "
            f"{abs(lat):.1f}°{'N' if lat >= 0 else 'S'} {abs(lon):.1f}°{'E' if lon >= 0 else 'W'}  ·  "
            f"bearing {bearing:.0f}°  ·  {d:,.0f} {self.settings.units}"
            + (f"  ·  aurora {au:.0f}%" if au >= aurora.MIN_PERCENT else "")
            + (f"  ·  tropo {tropo.describe(tr)} ({tr:.0f} N/km)" if tropo.describe(tr) else ""))

    def _on_connected_changed(self, ok: bool):
        self.act_connect.setText("Re&connect" if ok else "&Connect")
        if ok:
            self.conn_label.setText(f"  ● Connected: {self.rotor.description}")
            self.conn_label.setStyleSheet(f"color: {OK_COLOR};")
        else:
            self.conn_label.setText("  ○ Not connected")
            self.conn_label.setStyleSheet(f"color: {ERR_COLOR};")
        for v in getattr(self, "displays", []):
            v.set_rotor(v.rotor_az, ok)
        if ok and getattr(self, "_moon_aim", None) is not None:
            info = self._moon_now()               # Track Moon was waiting for the rotor
            if info is not None and info.el >= 0.0:
                self._aim_at_moon(info)

    def _on_position(self, az, _el):
        for v in self.displays:
            v.set_rotor(az, True)

    def _on_rotor_error(self, msg: str):
        self.statusBar().showMessage(msg, 10000)
        if "exited" in msg:
            self.act_disconnect.setEnabled(False)
            QMessageBox.warning(self, "Rotor controller", msg)

    def show_help(self):
        show_user_guide(self, DOCS, "MP Rotor Control — User Guide")

    def show_about(self):
        show_about(self, "MP Rotor Control", __version__,
                   "Antenna rotor control on great-circle and Maidenhead grid maps.",
                   __author__, __url__, extra=[f"Hamlib: {hamlib.hamlib_version()}"],
                   credits=["Map data: Natural Earth (public domain), NASA Blue Marble (public domain).",
                            "Aurora forecast: NOAA Space Weather Prediction Center OVATION model "
                            "(public domain).",
                            "Tropo forecast: worked out from the NOAA GFS weather model (public domain)."])

    # ------------------------------------------------------ session state
    @staticmethod
    def _heard_file() -> Path:
        return Settings.data_file("heard.json")                 # heard-NAME.json under --profile

    def _save_session(self):
        """Window, zoom, Long Path, Track Moon, the last target and the heard squares."""
        s = self.settings
        s.window_geometry = bytes(self.saveGeometry().toBase64()).decode("ascii")
        if self._qrz_geometry_restored:
            s.qrz_window_geometry = bytes(self.qrz_window.saveGeometry().toBase64()).decode("ascii")
        map_geo = self._map_geometry if self.compact_shown else self.saveGeometry()
        s.map_window_geometry = bytes(map_geo.toBase64()).decode("ascii") if map_geo is not None else ""
        s.view_state_json = json.dumps({k: v.view_state() for k, v in zip(self.view_keys, self.views)})
        s.long_path = self.long_path
        s.moon_tracking = self.moon_tracking
        target = {"bearing_box": self.bearing_box.value(), "grid_box": self.grid_box.text(),
                  "call_box": self.call_box.text()}
        if self._request is not None:
            target["request"] = list(self._request)
        s.last_target_json = json.dumps(target)
        s.save()
        try:
            f = self._heard_file()
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(self.heard.to_list()), encoding="utf-8")
        except OSError:
            pass

    def _restore_session(self):
        s = self.settings
        if s.window_geometry:
            self.restoreGeometry(QByteArray.fromBase64(s.window_geometry.encode("ascii")))
        if s.map_window_geometry and self.compact_shown:
            # the map-sized window to go back to when a map view is chosen
            self._map_geometry = QByteArray.fromBase64(s.map_window_geometry.encode("ascii"))
        try:
            states = json.loads(s.view_state_json or "{}")
        except ValueError:
            states = {}
        for k, v in zip(self.view_keys, self.views):
            if isinstance(states, dict) and isinstance(states.get(k), dict):
                v.restore_view_state(states[k])
        self._show_long_path(s.long_path)
        # the last target: drawn and filled in again, but the antenna is not turned
        try:
            target = json.loads(s.last_target_json or "{}")
            self.bearing_box.setValue(int(target.get("bearing_box", 0)))
            self.grid_box.setText(str(target.get("grid_box", "")))
            self.call_box.setText(str(target.get("call_box", "")))
            req = target.get("request")
            if req and len(req) == 4:
                bearing = float(req[0])
                lat = None if req[1] is None else float(req[1])
                lon = None if req[2] is None else float(req[2])
                self._request = (bearing, lat, lon, str(req[3]))
                self._show_target(*self._request)
        except (ValueError, TypeError, AttributeError):
            pass
        try:
            self.heard.from_list(json.loads(self._heard_file().read_text(encoding="utf-8")))
            self._refresh_heard()
        except (OSError, ValueError):
            pass
        if s.moon_tracking:
            info = self._moon_now() if s.show_moon else None
            if info is not None and info.el >= 0.0:
                self._moon_aim = info.az
                for v in self.displays:
                    v.set_moon_tracking(True)
                if self.rotor.is_connected:
                    self._aim_at_moon(info)
                else:
                    self.statusBar().showMessage(
                        "Track Moon resumed: the antenna follows the moon once the rotor connects", 10000)
            else:
                s.moon_tracking = False
                if info is not None:
                    self.statusBar().showMessage(self._moon_rise_text(info) + ": Track Moon is off", 10000)

    def closeEvent(self, e):
        self._save_session()
        self.aurora.stop()
        self.tropo.stop()
        self.wsjtx.stop()
        self.rotor.stop()
        super().closeEvent(e)


def set_identity(app: QApplication) -> None:
    """Names for QSettings, the desktop file and the window icon. No display name: Qt
    adds it to the end of every window title that doesn't already end with it, which
    doubled "{APP_NAME} — <context>" (see MP-STYLE, Naming)."""
    app.setOrganizationName("mp-rotor-control")
    app.setApplicationName("mp-rotor-control")
    app.setDesktopFileName("mp-rotor-control")


def main() -> int:
    app = QApplication(sys.argv)
    set_identity(app)
    icon = QIcon.fromTheme("mp-rotor-control")
    if icon.isNull():                    # running from the source tree, not installed
        icon = QIcon(str(ROOT / "data" / "mp-rotor-control.svg"))
    app.setWindowIcon(icon)
    Settings.migrate_legacy()
    theme = ThemeManager(app)
    theme.set_mode(Settings.load().theme)
    w = MainWindow(theme)
    if w.settings.always_on_top:
        w.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
    w.show()
    w.updates.start()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
