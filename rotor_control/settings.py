"""Persistent user settings (stored by QSettings in ~/.config/mp-rotor-control/)."""

from __future__ import annotations

import json
from dataclasses import dataclass, fields

from PyQt6.QtCore import QSettings

BAUD_RATES = [1200, 2400, 4800, 9600, 19200, 38400, 57600, 115200]
MAX_PRESETS = 8
LEGACY_NAME = "rotor-control"     # the program's name before it became MP Rotor Control
PRESET_LABEL_MAX = 12


@dataclass
class Settings:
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
    appearance: str = "system"        # title bars and menu bar: "system" | "dark" | "light"
    controls_position: str = "top-left"   # Bearing/Grid/Stop row: top-left|top-right|bottom-left|bottom-right
    auto_connect: bool = True
    auto_follow: bool = False         # the A button: turn to the station selected in WSJT-X / JTDX
    park_heading: int = 0             # the P button turns here
    # --- session state, saved on exit and restored at start-up
    window_geometry: str = ""         # base64 QMainWindow.saveGeometry()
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
    # --- callsign lookup (passwords are in the system keyring, see credentials.py)
    qrz_user: str = ""                # QRZ.com XML data: "" = not used
    hamqth_user: str = ""             # HamQTH.com: "" = not used
    use_callook: bool = True          # Callook.info for US callsigns (no account)
    call3_file: str = ""              # a CALL3.TXT to search; "" = not used
    use_cty: bool = True              # last resort: the middle of the callsign's country
    show_qrz_window: bool = False     # View ▸ QRZ.com details window (needs qrz_user)
    qrz_window_geometry: str = ""     # base64 saveGeometry() of that window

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

    @staticmethod
    def migrate_legacy() -> bool:
        """Copy settings saved under the old 'rotor-control' name, once, if there are no new ones."""
        new = QSettings()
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
        q = QSettings()
        s = cls()
        for f in fields(cls):
            if q.contains(f.name):
                raw = q.value(f.name)
                default = getattr(s, f.name)
                try:
                    if isinstance(default, bool):
                        val = raw if isinstance(raw, bool) else str(raw).lower() in ("1", "true", "yes")
                    else:
                        val = type(default)(raw)
                except (TypeError, ValueError):
                    val = default
                setattr(s, f.name, val)
        return s

    def save(self):
        q = QSettings()
        for f in fields(self):
            q.setValue(f.name, getattr(self, f.name))
        q.sync()
