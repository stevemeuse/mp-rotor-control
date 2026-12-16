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

- `serialports.py`, `docs/MP-STYLE.md` and `tests/test_vendored.py` are vendored from
  `../mp-common`: never edit them here. Change mp-common, then `make sync-common`
  (`make check-common` shows whether a sync is due). `theme.py`, `style.py` and
  `settings_base.py` come in with the theme/colour migration (Known gaps 1 and 2).
- Settings were stored under `rotor-control` before the rename; `Settings.migrate_legacy()`
  copies them once. Keep it.
- `rotctld` / `libhamlib-utils` is a hard dependency (serial mode needs it).
- Views are on Ctrl+1…n (the style guide's "main display modes"); Compact is the last one.
- App-specific keys: Ctrl+L long path, Ctrl+M point at moon, Ctrl+Shift+M track moon,
  Ctrl+P park, Ctrl+G grid box, Ctrl+F callsign box, Ctrl+Shift+A auto-follow, Alt+1…8 presets.

## Known gaps (older than the style guide)

When working in these areas, move them to the style guide's pattern; don't copy them.

1. **Theme:** uses its own `appearance.py` + `x11.py`, not the shared `theme.py`. The
   setting is `appearance` (should be `theme`, with a migration), the menu is
   "Appearance" ordered System/Dark/Light (should be "Theme", System/Light/Dark), and it
   doesn't follow a desktop light/dark change while running.
2. **Colours:** defined in `basemap.py` and `controlpanel.py`, and `app.py` has literal
   `"color: #ff5d5d;"` / `"#3ddc84"` stylesheets. There should be a `style.py` with the
   shared palette, and app code should use the constants.
3. **Menus:** "E&xit" should be "&Quit"; Connect/Disconnect (Ctrl+K) should become
   Reconnect (Ctrl+Shift+R), with Disconnect kept as a separate item if wanted.
4. **No Always on top** (View menu, `always_on_top` setting). The compact view needs it most.
5. **Tests** don't set a throwaway `XDG_CONFIG_HOME` in `tests/__init__.py`.
6. **No `--help`** and no `make run` target.
7. **Line length:** about 30 lines over 110 characters; wrap them when editing nearby.
