# MP Rotor Control

Hamlib antenna-rotor control on great-circle and Maidenhead grid maps. Part of the MP
series: **follow `docs/MP-STYLE.md`** for look, menus, shortcuts, settings, tests,
packaging and release. This file only adds what is specific to this repo.

## Commands

- Run from source: `./mp-rotor-control` (or `python3 -m rotor_control`)
- Tests: `make test` (offscreen Qt, unittest)
- Packages: `make deb`, `make rpm` (output in `dist/`)

## Layout

- `app.py`: MainWindow, menus, session save/restore, `main()`
- `hamlib.py`: `RotorClient` (QTcpSocket, extended protocol). In serial mode it starts a
  private `rotctld` on 127.0.0.1; in network mode it connects to an existing one.
- `basemap.py`, `mapview.py`, `regionview.py`, `compactview.py`, `controlpanel.py`:
  the map views, the compact compass view and the control row
- `geo.py`, `regions.py`, `maps.py`: great-circle maths, region definitions, map files
- `aurora.py`, `tropo.py`, `grib.py`: NOAA overlays (downloaded with QNetworkAccessManager)
- `wsjtx.py`: WSJT-X / JTDX / MSHV UDP listener
- `callsign.py`, `qrzwindow.py`, `credentials.py`: callsign lookup; passwords in the keyring
- `maps/`: shipped base maps and overlays; `docs/USER_GUIDE.md`: Help ▸ User guide

## Specific to this app

- `theme.py`, `style.py`, `settings_base.py`, `serialports.py`, `docs/MP-STYLE.md` and
  `tests/test_vendored.py` are vendored from `../mp-common`: never edit them here. Change
  mp-common, then `make sync-common` (`make check-common` shows whether a sync is due).
- The map colour names in `basemap.py` (`ROTOR_COLOR`, `TARGET_COLOR`, ...) are aliases for
  the shared palette in `style.py`; map-only colours (sun, moon, grey line, heard squares)
  live in `basemap.py`.
- The theme setting was called `appearance` before 1.9.0; `Settings.load()` carries it over.
- Settings were stored under `rotor-control` before the rename; `Settings.migrate_legacy()`
  copies them once. Keep it.
- `rotctld` / `libhamlib-utils` is a hard dependency (serial mode needs it).
- Views are on Ctrl+1…n (the style guide's "main display modes"); Compact is the last one.
- App-specific keys: Ctrl+L long path, Ctrl+M point at moon, Ctrl+Shift+M track moon,
  Ctrl+P park, Ctrl+G grid box, Ctrl+F callsign box, Ctrl+Shift+A auto-follow, Alt+1…8 presets.

## Known gaps (older than the style guide)

When working in these areas, move them to the style guide's pattern; don't copy them.

1. **Setup has no Theme choice** (the style guide puts one in an Appearance group, in step
   with the View menu, as in the other two apps).
2. **No right-click menu on the canvas** with layouts / Always on top / Setup (the maps use
   right-click for their own menus, so this needs thought before copying the other apps).
3. **Line length:** about 28 lines over 110 characters (outside the vendored files); wrap them when editing nearby.
