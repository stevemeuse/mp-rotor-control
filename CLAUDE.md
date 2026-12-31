# MP Rotor Control

Hamlib antenna-rotor control on great-circle and Maidenhead grid maps. Part of the MP
series: **follow `docs/MP-STYLE.md`** for look, menus, shortcuts, settings, tests,
packaging and release. This file only adds what is specific to this repo.

## Commands

- Run from source: `./mp-rotor-control` (or `python3 -m rotor_control`)
- Tests: `make test` (offscreen Qt, unittest)
- Packages: `make deb`, `make rpm` (output in `dist/`). Windows zip and Apple Silicon
  `.dmg`: CI only (PyInstaller, `packaging/bundle/`, unsigned trials). A release needs the
  `.deb` and `.rpm`; the zip and `.dmg` are optional, each attached only if its tests and
  bundle checks pass (`.github/workflows/bundles.yml`; GitHub's Apple Silicon runners are
  sometimes all busy, and an unclaimed job is cancelled). `backfill.yml` builds a missing
  one for the latest release each night, for 14 days; `.github/release-notes.sh` writes
  the notes for both
- README images: `make screenshots` (`tools/screenshots.py`: Dark theme, offscreen, fake or
  dummy hardware; re-run after a visible UI change)

## Layout

- `app.py`: MainWindow, menus, session save/restore, `main()`
- `hamlib.py`: `RotorClient`, a `HamlibClient` (from `hamlib_client.py`). In serial mode it
  starts a private `rotctld` on 127.0.0.1; in network mode it connects to an existing one.
  A new move replaces an unsent one; Stop jumps the queue.
- `basemap.py`, `mapview.py`, `regionview.py`, `compactview.py`, `controlpanel.py`:
  the map views, the compact compass view and the control row
- `geo.py`, `regions.py`, `maps.py`: great-circle maths, region definitions, map files
- `aurora.py`, `tropo.py`, `grib.py`: NOAA overlays (downloaded with QNetworkAccessManager)
- `wsjtx.py`: WSJT-X / JTDX / MSHV UDP listener; `cty.py`: callsign to country (both vendored)
- `callsign.py`, `lookupwindow.py`: callsign lookup; passwords in the keyring through
  `settings.PASSWORDS` (a `Credentials` from the vendored `credentials.py`)
- `maps/`: shipped base maps and overlays; `docs/USER_GUIDE.md`: Help ▸ User guide

## Specific to this app

- `theme.py`, `style.py`, `settings_base.py`, `serialports.py`, `hamlib_client.py`,
  `helpmenu.py`, `credentials.py`, `wsjtx.py`, `cty.py`, `ruff.toml`, `docs/MP-STYLE.md` and
  `tests/test_vendored.py` are vendored from `../mp-common`: never edit them here. Change mp-common, then `make sync-common`
  (`make check-common` shows whether a sync is due).
- The map colour names in `basemap.py` (`ROTOR_COLOR`, `TARGET_COLOR`, ...) are aliases for
  the shared palette in `style.py`; map-only colours (sun, moon, grey line, heard squares)
  live in `basemap.py`.
- The theme setting was called `appearance` before 1.9.0; `Settings.load()` carries it over.
- Settings were stored under `rotor-control` before the rename; `Settings.migrate_legacy()`
  copies them once. Keep it.
- `rotctld` / `libhamlib-utils` is a hard dependency (serial mode needs it).
- A map's right-click menu has its own Turn items first, then the window items from
  `MainWindow._add_window_items` (the compact view has only those).
- Views are on Ctrl+1…n (the style guide's "main display modes"); Compact is the last one.
- App-specific keys: Ctrl+L long path, Ctrl+M point at moon, Ctrl+Shift+M track moon,
  Ctrl+P park, Ctrl+G grid box, Ctrl+F callsign box, Ctrl+Shift+A auto-follow, Alt+1…8 presets.

## Known gaps (older than the style guide)

None at present. When you find one, list it here.
