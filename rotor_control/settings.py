"""Persistent user settings (stored by QSettings in ~/.config/mp-rotor-control/)."""

from __future__ import annotations

import json
from dataclasses import dataclass

from PyQt6.QtCore import QSettings

from .credentials import Credentials
from .settings_base import SettingsBase, profile

BAUD_RATES = [1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200]
MAX_PRESETS = 8
THEMES = ("system", "light", "dark")
LEGACY_NAME = "rotor-control"     # the program's name before it became MP Rotor Control
PRESET_LABEL_MAX = 12


@dataclass
class Settings(SettingsBase):
    APP = "mp-rotor-control"

    connection: str = "serial"        # "serial" | "network"
    rotor_model: int = 1              # Hamlib Dummy (simulated rotor, no hardware)
    serial_device: str = ""
    baud_rate: int = 9600
    net_host: str = "localhost"
    net_port: int = 4533
    grid: str = ""
    units: str = "km"                 # "km" | "mi"
    map_file: str = ""
    view: str = "world"               # "world", a regions.Region key or "compact"
    show_rings: bool = True
    show_grid: bool = True
    show_states: bool = True
    show_greyline: bool = True        # day/night shading and grey line on every map
    show_sun: bool = True             # sun marker where it is overhead
    show_aurora: bool = False         # NOAA SWPC aurora forecast overlay (downloaded while on)
    show_tropo: bool = False          # tropo forecast from NOAA GFS (downloaded while on)
    show_moon: bool = False           # moon marker, azimuth line, read-out and moon buttons
    moon_track_step_deg: int = 0      # Track Moon re-aims after this much drift; 0 = beamwidth / 4
    beamwidth_deg: int = 30           # antenna beamwidth (total, degrees) drawn around the heading
    theme: str = "system"             # menus, dialogs, title bars: "system" | "light" | "dark"
    check_updates: bool = True        # look for a newer release on GitHub once a day
    always_on_top: bool = False
    controls_position: str = "top-left"   # Bearing/Grid/Stop row: top-left|top-right|bottom-left|bottom-right
    auto_connect: bool = True
    auto_follow: bool = False         # the A button: turn to the station selected in WSJT-X / JTDX
    park_heading: int = 0             # the P button turns here
    # --- session state, saved on exit and restored at start-up
    window_geometry: str = ""         # base64 QMainWindow.saveGeometry()
    skipped_version: str = ""         # a release the user chose to skip ("" = none)
    last_update_check: int = 0        # when the last automatic update check ran (Unix time)
    map_window_geometry: str = ""     # the same, for the map views while the compact view is up
    long_path: bool = False
    moon_tracking: bool = False       # resumed only if the moon is still up
    last_target_json: str = ""        # the last turn: bearing/place/label and the two boxes
    view_state_json: str = ""         # {view key: zoom / pan}
    presets_json: str = "[]"          # [[label, heading], ...] -- use .presets
    wsjtx_enabled: bool = False       # listen for WSJT-X/JTDX/MSHV UDP broadcasts
    wsjtx_port: int = 2237
    wsjtx_group: str = ""             # multicast group to join, "" for plain unicast
    heard_fade_min: int = 15          # heard grid squares fade out over this many minutes
    # --- callsign lookup (passwords are in the system keyring: PASSWORDS, below)
    lookup_first: str = ""            # "qrz", "hamqth", "callook" or "hamdb"; "" = the usual order
    qrz_user: str = ""                # QRZ.com XML data: "" = not used
    hamqth_user: str = ""             # HamQTH.com: "" = not used
    use_callook: bool = True          # Callook.info for US callsigns (no account)
    use_hamdb: bool = False           # HamDB.org: US, Canada, Germany... (no account)
    call3_file: str = ""              # a CALL3.TXT to search; "" = not used
    use_cty: bool = True              # last resort: the middle of the callsign's country
    show_lookup_window: bool = False  # View ▸ Callsign lookup window
    lookup_window_geometry: str = ""  # base64 saveGeometry() of that window

    @property
    def preset_slots(self) -> list[tuple[str, float]]:
        """All MAX_PRESETS slots as (label, heading); an empty label means the slot is unused.
        Slot N is always the Alt+N button, so clearing one slot doesn't renumber the others."""
        try:
            raw = json.loads(self.presets_json)
        except ValueError:
            raw = []
        slots = []
        for item in (raw if isinstance(raw, list) else [])[:MAX_PRESETS]:
            try:
                slots.append((str(item[0]).strip()[:PRESET_LABEL_MAX], float(item[1]) % 360.0))
            except (TypeError, ValueError, IndexError):
                slots.append(("", 0.0))
        return slots + [("", 0.0)] * (MAX_PRESETS - len(slots))

    @preset_slots.setter
    def preset_slots(self, items):
        clean = [[str(lbl).strip()[:PRESET_LABEL_MAX], round(float(h) % 360.0, 1)] for lbl, h in items]
        self.presets_json = json.dumps(clean[:MAX_PRESETS])

    @property
    def presets(self) -> list[tuple[int, str, float]]:
        """The configured presets as (slot number 1-8, label, heading)."""
        return [(i + 1, lbl, h) for i, (lbl, h) in enumerate(self.preset_slots) if lbl]

    @classmethod
    def migrate_legacy(cls) -> bool:
        """Copy settings saved under the old 'rotor-control' name, once, if there are no new ones.
        Never into a --profile: a new profile starts from the defaults."""
        if profile():
            return False
        new = cls.qsettings()
        if new.allKeys():
            return False
        old = QSettings(LEGACY_NAME, LEGACY_NAME)
        keys = old.allKeys()
        for k in keys:
            new.setValue(k, old.value(k))
        new.sync()
        return bool(keys)

    @classmethod
    def load(cls) -> "Settings":
        s = super().load()
        q = cls.qsettings()
        # Before 1.9.0 the theme was saved as "appearance"; the old key is left for older versions.
        if not q.contains("theme") and q.contains("appearance"):
            old = str(q.value("appearance"))
            s.theme = old if old in THEMES else "system"
        # Up to 1.15.0 the callsign lookup window showed only QRZ.com, and was named after it.
        if not q.contains("show_lookup_window") and q.contains("show_qrz_window"):
            s.show_lookup_window = str(q.value("show_qrz_window")).lower() in ("1", "true", "yes")
            s.lookup_window_geometry = str(q.value("qrz_window_geometry") or "")
        return s


# Lookup passwords (QRZ.com, HamQTH) in the system keyring, under "mp-rotor-control/<service>".
PASSWORDS = Credentials(Settings.APP)
