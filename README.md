# MP Rotor Control

[![Build packages](https://github.com/stevemeuse/mp-rotor-control/actions/workflows/build.yml/badge.svg)](https://github.com/stevemeuse/mp-rotor-control/actions/workflows/build.yml)

Introducing MP Rotor Control, a rotor control program intended to run on Linux (but is portable to other systems).

*Part of the MP series: [MP Rotor Control](https://github.com/stevemeuse/mp-rotor-control), [MP Power Meter](https://github.com/stevemeuse/mp-power-meter),
[MP Rig Display](https://github.com/stevemeuse/mp-rig-display). Shared code and style: [mp-common](https://github.com/stevemeuse/mp-common).*

I wasn't impressed with anything I found available for Linux so started down the path of building my own. All of the development work was through Claude code, so buyer beware. 

The application is built off of Python and QT6, so in theory is portable to MacOS and Windows, buut that has not been tested yet. 

## Screen Shots

Great Circle Map with Grayline enabled
![Great Circle Map with Grayline enabled](images/1.great-circle-with-grayline.png)

Regional Map
![Regional Map with no grids](images/2.regional-view-no-grids.png)

Regional Map with gridsquares
![Regional Map with gridsquares](images/3.regional-with-grids.png)

It supports zoom mode, so you can get in close:

![Zoom mode](images/4.zoom-mode.png)

It also has user configurable preset buttons:

![Presets](images/5.Presets.png)
![Preset setup](images/6.Preset-setup.png)

It can also highlight the map based on WSJT/JTDX UDP broadcast packets:

![WSJT-X/JTDX activity highlighting](images/7.wsjt-highlights.png)


## Features

- **Great-circle world map** centred on your grid square: every straight line from the
  centre is a true bearing, with distance rings in km or miles
- **Regional maps** (North America, Western Europe, Asia / Pacific, Australia / New
  Zealand) with a Maidenhead grid and state/province borders. They scroll east–west
  without end.
- **Click to turn:** left-click a place to point at it, or right-click for short or long path
- **Long Path** button: reverses the antenna 180°, with the original short path still shown
- **Bearing, grid-square and callsign entry**, plus up to 8 **preset headings** (Alt+1 … Alt+8)
- **Callsign lookup:** QRZ.com (XML subscription), HamQTH, Callook.info (US), HamDB.org,
  CALL3.TXT, or at least the country from cty.dat, with passwords kept in the system keyring
- **Callsign lookup window:** photo, name, address, licence, zones, QSL info and whatever else
  the lookup sources return for the station
- **Live rotor heading** with the antenna's beamwidth drawn around it
- **Grey line:** day/night shading with the sunrise/sunset line and the sun's position
- **Aurora:** NOAA's live aurora forecast shaded on the map, with the Kp index
- **Tropo:** VHF/UHF enhancement and ducting forecast, worked out from NOAA's GFS weather model
- **Moon (EME):** azimuth, elevation and moonrise time; **Point at Moon** and
  **Track Moon**, which follows the moon until it sets
- **WSJT-X / JTDX / MSHV integration:** highlights the grid squares you're hearing, with
  CQ callers brightest
- **Automatic positioning (A):** turns to the station you double-click in WSJT-X or JTDX
- **Park (P)** button with a parking direction you choose
- **Any Hamlib rotor:** over a local serial port (the program runs rotctld for you) or
  over the network to a running rotctld
- **Hover info:** country, grid square, bearing and distance under the cursor
- **Swappable base maps:** vector country maps or satellite imagery, or add your own
- **Compact view:** a small window with a click-to-turn compass, all eight presets and
  the rotor buttons, for when you don't need the map
- On-map controls you can place in any corner, zoom and pan, and keyboard shortcuts
  throughout
- Native **.deb** and **.rpm** packages, Qt 6 on X11 and Wayland

## Aurora layer

**View ▸ Aurora** shades the map where aurora is likely in the next hour or so. It's
useful on both HF and VHF:

- **HF:** the aurora absorbs and scatters HF signals on paths that cross it. When the
  oval is bright, polar paths fade or go dead, and a path that skirts the oval can beat
  the short path straight through it.
- **6 m and 2 m:** a strong aurora reflects VHF signals. To work *aurora scatter*
  ("Au"), you beam roughly north toward the oval, not toward the other station. Signals
  have a distinctive buzzy, raspy tone.

![Aurora and grey line layers enabled](images/8.aurora-and-grayline.png)

### How it works

The data comes from NOAA's Space Weather Prediction Center (SWPC). Their **OVATION**
model uses the solar wind measured by spacecraft about 1.5 million km upstream of Earth
(at the L1 point) to forecast the auroral oval. The solar wind takes roughly 30 to 90
minutes to travel from there to Earth, which gives the forecast its lead time. SWPC
publishes the result as one file
(`services.swpc.noaa.gov/json/ovation_aurora_latest.json`, about 1 MB). For every whole
degree of latitude and longitude, it gives the chance, in percent, of aurora being seen
overhead.

MP Rotor Control downloads it when you turn the layer on and every 10 minutes after. It
interpolates smoothly between the one-degree points and shades the map:

| Chance of aurora | Shading |
|---|---|
| under 3% | nothing |
| a few percent | faint green, fading in |
| about 50% | yellow |
| 90% or more | red |

The status bar shows the forecast's time (e.g. `Aurora: 22:47Z`, in UTC; hover it for the
observation time too). Hovering the map adds the chance at the cursor (e.g.
`aurora 18%`). If a download fails, the label turns red and the last forecast stays on
the map; it retries every 2 minutes. Nothing is downloaded while the layer is off.

Beside it is the planetary **Kp index** (e.g. `Kp = 2.67`), NOAA's running estimate from
`services.swpc.noaa.gov/json/planetary_k_index_1m.json`, refreshed every 5 minutes:

| Kp (nearest whole number) | Colour |
|---|---|
| 0–2, quiet | gray |
| 3–4, unsettled to active | gold |
| 5, minor storm | light red |
| 6 and up, moderate storm or stronger | dark red |

### Caveats

- **It forecasts visible aurora, not radio conditions.** The chance of a visible display
  is a good guide to where HF absorption and VHF aurora scatter happen, but not an exact
  one. The radio aurora often reaches a little further toward the equator than the visible oval and can be
  worked when little is seen.
- **Short lead time.** The forecast reaches only as far ahead as the solar wind already
  measured at L1, about an hour. It can't warn of a storm whose solar wind hasn't arrived
  there yet; for that, see SWPC's geomagnetic storm watches and Kp forecasts.
- **It's a model of the oval.** Real aurora is patchier and changes by the minute. The
  one-degree grid (roughly 110 km north–south) smooths out fine structure.
- **Quiet times look faint.** When activity is low, the oval is narrow, the chances are
  small and the shading is faint or near the poles only. That's expected: it gets
  brighter, wider and moves toward the equator as activity rises.
- **Daylight is ignored.** OVATION gives the chance of aurora as if it were dark, so the
  oval is shaded on the sunlit side too. That's useful on the air: the aurora affects
  signals there even though no one could see it.

## Tropo forecast layer

**View ▸ Tropo** shades the map where the lower atmosphere is likely to carry VHF and UHF
signals further than usual. It's meant for 6 m, 2 m, 70 cm and up, where "tropo"
openings come from the weather rather than the ionosphere.

### How it works

Radio waves bend toward air with a higher *radio refractivity* (N). N depends on
pressure, temperature and especially humidity, and it normally falls by about 40 N units
per kilometre of height. That gentle fall is why VHF already reaches a little past the
optical horizon. When warm, dry air sits on top of cool, moist air (a *temperature
inversion*), N falls much faster, and signals bend back toward the ground:

| Fall in N per km | Name | Shading | On the air |
|---|---|---|---|
| less than 79 | Normal | none | Normal range |
| 79 to 157 | Super-refraction | soft yellow | An enhancement or "lift": longer paths than usual |
| 157 or more | Ducting | orange, deepening to magenta | Signals can be trapped and carried 1000 km or more |

MP Rotor Control works this out itself, with no third-party tropo service in between:

1. **Download the weather forecast.** NOAA's GFS weather model runs every six hours and
   forecasts in three-hour steps. MP Rotor Control downloads the step nearest the present
   time from NOAA's NOMADS server (`nomads.ncep.noaa.gov`): temperature, humidity, pressure
   and height at 2 m above the ground and at nine pressure levels from 1000 to 700 hPa, the
   lowest 3 km or so. That's about 8 MB for the whole world at half-degree spacing.
2. **Compute refractivity** at every level of every grid point with the standard ITU-R
   P.453 formula: N = 77.6 / T × (P + 4810 e / T), where T is the temperature in kelvin,
   P is the pressure and e is the water-vapour pressure (both in hPa).
3. **Find the steepest fall in N** between neighbouring levels above the ground at each
   point, and shade by it. Levels the model places underground (over high terrain) or
   within 100 m of the ground are skipped.

It checks every half hour and downloads only when a new forecast step or a newer model
run is due: every few hours. If the newest run isn't published yet, it uses the one
before. Nothing is downloaded while the layer is off. The status bar shows the forecast's
valid time (e.g. `Tropo: 18:00Z`), and hovering the map shows the value under the cursor
(e.g. `tropo ducting (−180 N/km)`).

NOAA sends the data as GRIB2. MP Rotor Control reads it with its own small decoder
(`rotor_control/grib.py`), so it needs no extra libraries. The decoder was checked
against ECMWF's ecCodes library.

### Caveats

- **It's a forecast from a model, not an observation.** It shows where conditions favour
  tropo, not that a given path is open. A model forecast can also put a front or an
  inversion in the wrong place, or have its timing off by a few hours.
- **Coarse vertical detail.** The model's levels are a few hundred metres apart, so thin
  layers are smoothed out. The real gradient in a sharp inversion is usually steeper than
  shown, and a duct may appear only as "enhanced".
- **Evaporation ducts aren't shown.** The shallow ducts that form within a few tens of
  metres of the sea surface are common, and important on the microwave bands, but they
  are far below what the model can resolve.
- **Night-time inversions over land are understated.** On calm, clear nights the ground
  cools and forms a strong inversion close to the surface. These are often thinner than
  the lowest model layer.
- **Half-degree grid.** Each grid cell is about 55 km across. Small features, such as a
  sea breeze along a coast or a valley inversion, won't show.
- **It doesn't account for terrain along the path** or for your antenna height. Those
  still decide whether you can get into a duct.

Read the map for the broad picture: a large area of orange or magenta lying along your
bearing, especially over the sea or along a coast, or under a slow-moving high-pressure
system, is the classic set-up for a tropo opening.

## Todo

- Add network positioning from logbook/wsjt, etc
- Add and test elevation control for EME

## Install

Download the package for your system from the
[latest release](https://github.com/stevemeuse/mp-rotor-control/releases/latest):

* **Debian, Ubuntu, Mint, Raspberry Pi OS:** `sudo apt install ./mp-rotor-control_*_all.deb`
* **Fedora and other RPM distributions:** `sudo dnf install ./mp-rotor-control-*.noarch.rpm`

## Dependencies

| Distro | Command |
|---|---|
| Debian 13+ / Ubuntu 24.04+ / Mint 22+ | `sudo apt install python3-pyqt6 python3-numpy python3-serial libhamlib-utils` |
| Fedora | `sudo dnf install python3-pyqt6 python3-numpy python3-pyserial hamlib` |
| openSUSE | `sudo zypper install python3-PyQt6 python3-numpy python3-pyserial hamlib` |
| Arch | `sudo pacman -S python-pyqt6 python-numpy python-pyserial hamlib` |

Optional: `python3-keyring` (`python-keyring` on Arch) keeps the QRZ.com and HamQTH passwords in
the system keyring. Without it, the program asks for them once per session.

## Windows and macOS (trial)

**Windows (trial):** the [Releases](https://github.com/stevemeuse/mp-rotor-control/releases) page has
`mp-rotor-control-<version>-windows.zip` once the Windows
build has passed. Unzip it anywhere and run
`mp-rotor-control.exe`. It isn't signed, so at the SmartScreen warning choose *More info*, then
*Run anyway*.

**macOS, Apple Silicon (trial):** the same page has `mp-rotor-control-<version>-macos-arm64.dmg`
once the Mac build has passed, for M-series Macs (not Intel). MP Rotor Control isn't signed or
notarized by Apple, so macOS blocks the first start, and since macOS 15 Control-click ▸
Open no longer gets past that:

1. Open the `.dmg` and drag **MP Rotor Control** into **Applications**.
2. Open MP Rotor Control. macOS says it couldn't verify the app is free of malware: click
   **Done** (not *Move to Trash*).
3. Open **System Settings ▸ Privacy & Security**, scroll down to **Security**, and click
   **Open Anyway** beside the line about MP Rotor Control. The button is only there for about an
   hour after the blocked start; if it's missing, try opening MP Rotor Control again first.
4. Confirm with your password or Touch ID, then click **Open**.

After that it opens normally, until the next version: each update needs steps 2–4 again.
Network mode works with a `rotctld` anywhere on the network. Serial mode starts Hamlib's
`rotctld` itself, so it needs Hamlib installed with `rotctld` on the PATH (Hamlib for
Windows, or `brew install hamlib` on a Mac). The QRZ.com and HamQTH passwords go in the
Windows Credential Manager or the macOS Keychain.

## Run from the source tree

```sh
./mp-rotor-control
make test
```

`mp-rotor-control --profile NAME` runs a second copy with its own settings, for another
rotor (see the user guide, *Two rotors at once*).

## Build packages

| Target | Needs | Output |
|---|---|---|
| `make deb` | `debhelper dh-python` | `dist/mp-rotor-control_X.Y.Z_all.deb` |
| `make rpm` | `rpm-build` (Fedora); on Debian/Mint use `make rpm RPMBUILD_FLAGS=--nodeps` | `dist/mp-rotor-control-X.Y.Z-1.noarch.rpm` |
| `make dist` | tar | `dist/mp-rotor-control-X.Y.Z.tar.gz` (contains the .spec; `rpmbuild -tb` works on it) |
| `sudo make install PREFIX=/usr` | — | install without a package manager (`make uninstall` reverses it) |

Both packages use the same `make install`. The app is installed as a private module in
`/usr/share/mp-rotor-control/`, plus `/usr/bin/mp-rotor-control`, a .desktop entry, an icon, AppStream
metainfo and a man page.

**GitHub builds the packages.** Every push to `main` builds and tests the .deb (Ubuntu) and
.rpm (Fedora); download them from the run's *Artifacts* on the Actions tab. Pushing a tag
`vX.Y.Z` that matches the version below publishes a GitHub Release with both packages:
`git tag v1.5.0 && git push origin v1.5.0`.

**To release a new version**, bump it in `rotor_control/__init__.py`, `mp-rotor-control.spec`
(`Version:` + `%changelog`), `debian/changelog` (`dch -v X.Y.Z`) and
`data/mp-rotor-control.metainfo.xml` and the `.TH` line of `data/mp-rotor-control.1`.

Author: Steve Meuse, N1JFU

Bugs and feature requests: please open an issue at <https://github.com/stevemeuse/mp-rotor-control/issues>.

License: GPL-3.0-or-later (required by PyQt6). Map data: public domain (see `maps/SOURCES.md`).

## Layout

| Path | Purpose |
|---|---|
| `rotor_control/app.py` | Main window, menus (Main / View / Help) |
| `rotor_control/basemap.py` | Shared view behaviour: click/drag/zoom, heading read-out |
| `rotor_control/mapview.py` | World view: azimuthal-equidistant map |
| `rotor_control/regionview.py` | Regional views with Maidenhead grid and great-circle paths |
| `rotor_control/compactview.py` | Compact view: compass rose, preset grid and buttons, no map |
| `rotor_control/callsign.py` | Callsign lookup: QRZ.com, HamQTH, Callook.info, HamDB.org, CALL3.TXT, cty.dat |
| `rotor_control/credentials.py` | Lookup passwords in the system keyring (or for the session); vendored from mp-common |
| `rotor_control/lookupwindow.py` | Callsign lookup window (photo and every field) |
| `rotor_control/theme.py` | View ▸ Theme: System / Light / Dark, title bars *(from mp-common)* |
| `rotor_control/style.py` | The MP series palette and panel widgets *(from mp-common)* |
| `rotor_control/settings_base.py` | Settings load / save *(from mp-common)* |
| `rotor_control/regions.py` | Region list (add one here to get a new View menu entry) |
| `rotor_control/geo.py` | Maidenhead, great-circle bearing/distance, projection maths |
| `rotor_control/hamlib.py` | Rotor model list, managed `rotctld`, async TCP client |
| `rotor_control/setup_dialog.py` | Setup screen |
| `rotor_control/serialports.py` | Serial device enumeration *(from mp-common)* |
| `rotor_control/maps.py` | Map file discovery and loading (GeoJSON + equirectangular images) |
| `rotor_control/wsjtx.py` | WSJT-X UDP listener and decoder, heard-square tracking *(from mp-common)* |
| `rotor_control/cty.py` | Callsign to country, from cty.dat *(from mp-common)* |
| `rotor_control/aurora.py` | NOAA SWPC aurora forecast download and shading |
| `rotor_control/tropo.py` | Tropo forecast: GFS download, refractivity, shading |
| `rotor_control/grib.py` | Minimal GRIB2 decoder for the GFS data |
| `maps/` | Bundled maps (Natural Earth, NASA Blue Marble; public domain) |
| `docs/USER_GUIDE.md` | User guide (shown under Help ▸ User guide) |
| `docs/MP-STYLE.md` | The MP series style guide *(from mp-common)* |
| `debian/`, `mp-rotor-control.spec`, `Makefile` | Packaging |
| `data/` | Launcher template, .desktop, icon, metainfo, man page |
