# MP Rotor Control

[![Build packages](https://github.com/stevemeuse/mp-rotor-control/actions/workflows/build.yml/badge.svg)](https://github.com/stevemeuse/mp-rotor-control/actions/workflows/build.yml)

Introducing MP Rotor Control, a rotor control program intended to run on Linux (but is portable to other systems).

I wasn't impressed with anything I found available for Linux so started down the path of building my own. All of the development work was through Claude code, so buyer beware. 

The application is built off of Python and QT6, so in theory is portable to MacOS and Windows, buut that has not been tested yet. 

## Screen Shots

Great Circle Map mode:
<img width="980" height="933" alt="Screenshot 2026-12-08 at 3 03 34 PM" src="https://github.com/user-attachments/assets/da513927-c21d-4316-a09d-5fed67cbd115" />

Maidenhead Grid Mode:
<img width="979" height="931" alt="Screenshot 2026-12-08 at 3 04 23 PM" src="https://github.com/user-attachments/assets/8d6a6d22-b481-4542-814d-41236bb9507a" />

It supports zoom mode, so you can get in close:

<img width="977" height="929" alt="Screenshot 2026-12-08 at 3 22 18 PM" src="https://github.com/user-attachments/assets/17c5e904-804b-442b-83ca-e6303f3148b6" />

It also has preset buttons:

<img width="124" height="90" alt="Screenshot 2026-12-08 at 3 22 54 PM" src="https://github.com/user-attachments/assets/68c2b966-b3cb-47e9-9f40-286188752c73" />

It can also highlight the map based on WSJT/JTDX UDP broadcast packets:

<img width="1192" height="1012" alt="Screenshot from 2026-12-08 19-33-21" src="https://github.com/user-attachments/assets/5d9aafac-98ac-495e-ab2f-f605126c1a7c" />

## Overview

A Linux desktop program for antenna rotors. It shows a great-circle (azimuthal-equidistant)
world map centred on your Maidenhead grid square, plus regional North America, Western
Europe, Asia / Pacific and Australia / New Zealand maps with a Maidenhead grid overlay,
and draws the rotor's current heading on them. Click anywhere on a map to turn the
antenna there, and press **Long Path** to reverse the antenna 180° onto the long path.
Controllers are driven through [Hamlib](https://hamlib.github.io/), so every rotor
Hamlib supports works.
It can shade the night side of the Earth to show the grey line, show the moon's azimuth
and keep the antenna tracking the moon for EME, and
it can also listen to WSJT-X, JTDX or MSHV and highlight the grid squares of the
stations you're hearing, with CQ callers shown brightest.

Built with Python 3 + Qt 6 (PyQt6), using only distro packages (no virtualenv). It runs on
GNOME, KDE, Cinnamon, XFCE, MATE and others, under both X11 and Wayland.

## Features

- **Great-circle world map** centred on your grid square: every straight line from the
  centre is a true bearing, with distance rings in km or miles
- **Regional maps** (North America, Western Europe, Asia / Pacific, Australia / New
  Zealand) with a Maidenhead grid and state/province borders. They scroll east–west
  without end.
- **Click to turn:** left-click a place to point at it, or right-click for short or long path
- **Long Path** button: reverses the antenna 180°, with the original short path still shown
- **Bearing and grid-square entry**, plus up to 8 **preset headings** (Alt+1 … Alt+8)
- **Live rotor heading** with the antenna's beamwidth drawn around it
- **Grey line:** day/night shading with the sunrise/sunset line and the sun's position
- **Moon (EME):** azimuth, elevation and moonrise time; **Point at Moon** and
  **Track Moon**, which follows the moon until it sets
- **WSJT-X / JTDX / MSHV integration:** highlights the grid squares you're hearing, with
  CQ callers brightest
- **Any Hamlib rotor:** over a local serial port (the program runs rotctld for you) or
  over the network to a running rotctld
- **Hover info:** country, grid square, bearing and distance under the cursor
- **Swappable base maps:** vector country maps or satellite imagery, or add your own
- On-map controls you can place in any corner, zoom and pan, and keyboard shortcuts
  throughout
- Native **.deb** and **.rpm** packages, Qt 6 on X11 and Wayland

## Todo


## Dependencies

| Distro | Command |
|---|---|
| Debian 13+ / Ubuntu 24.04+ / Mint 22+ | `sudo apt install python3-pyqt6 python3-numpy python3-serial libhamlib-utils` |
| Fedora | `sudo dnf install python3-pyqt6 python3-numpy python3-pyserial hamlib` |
| openSUSE | `sudo zypper install python3-PyQt6 python3-numpy python3-pyserial hamlib` |
| Arch | `sudo pacman -S python-pyqt6 python-numpy python-pyserial hamlib` |

## Run from the source tree

```sh
./mp-rotor-control
make test
```

## Build packages

| Target | Needs | Output |
|---|---|---|
| `make deb` | `debhelper dh-python` | `../mp-rotor-control_X.Y.Z_all.deb` |
| `make rpm` | `rpm-build` (Fedora); on Debian/Mint use `make rpm RPMBUILD_FLAGS=--nodeps` | `~/rpmbuild/RPMS/noarch/mp-rotor-control-X.Y.Z-1.noarch.rpm` |
| `make dist` | tar | `../mp-rotor-control-X.Y.Z.tar.gz` (contains the .spec; `rpmbuild -tb` works on it) |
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
| `rotor_control/regions.py` | Region list (add one here to get a new View menu entry) |
| `rotor_control/geo.py` | Maidenhead, great-circle bearing/distance, projection maths |
| `rotor_control/hamlib.py` | Rotor model list, managed `rotctld`, async TCP client |
| `rotor_control/setup_dialog.py` | Setup screen |
| `rotor_control/serialports.py` | Serial device enumeration |
| `rotor_control/maps.py` | Map file discovery and loading (GeoJSON + equirectangular images) |
| `rotor_control/wsjtx.py` | WSJT-X UDP listener and decoder, heard-square tracking |
| `maps/` | Bundled maps (Natural Earth, NASA Blue Marble; public domain) |
| `docs/USER_GUIDE.md` | User guide (shown under Help ▸ User guide) |
| `debian/`, `mp-rotor-control.spec`, `Makefile` | Packaging |
| `data/` | Launcher template, .desktop, icon, metainfo, man page |
