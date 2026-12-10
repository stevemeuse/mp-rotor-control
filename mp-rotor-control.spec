Name:           mp-rotor-control
Version:        1.7.0
Release:        1%{?dist}
Summary:        Antenna rotor control on a great-circle world map
License:        GPL-3.0-or-later AND LicenseRef-Public-Domain
URL:            https://github.com/stevemeuse/mp-rotor-control
Source0:        %{url}/archive/v%{version}/%{name}-%{version}.tar.gz
BuildArch:      noarch
Packager:       Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com>

BuildRequires:  make
BuildRequires:  python3
Requires:       python3
Requires:       hamlib
%if 0%{?suse_version}
Requires:       python3-PyQt6
Requires:       python3-numpy
Requires:       python3-pyserial
%else
Requires:       python3-pyqt6
Requires:       python3-numpy
Requires:       python3-pyserial
%endif

%description
MP Rotor Control shows an azimuthal-equidistant world map centred on the
station's Maidenhead grid square, draws the live heading of the antenna
rotor and turns the rotor to whatever point is clicked on the map. Any
rotor controller supported by Hamlib can be used, either on a local serial
port (the program runs rotctld itself) or through a networked rotctld.

%prep
%autosetup

%build
# Nothing to build: pure Python.

%install
make install DESTDIR=%{buildroot} PREFIX=%{_prefix} PYTHON=%{__python3}
%if %{defined py_byte_compile}
%py_byte_compile %{__python3} %{buildroot}%{_datadir}/%{name}
%endif

%files
%license LICENSE
%doc README.md
%{_bindir}/%{name}
%{_datadir}/%{name}/
%{_datadir}/applications/%{name}.desktop
%{_datadir}/icons/hicolor/scalable/apps/%{name}.svg
%{_datadir}/metainfo/%{name}.metainfo.xml
%{_mandir}/man1/%{name}.1*

%changelog
* Thu Dec 10 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.7.0-1
- New Long Path button above the preset buttons: reverses the antenna 180° from its current heading, and keeps later turns on the long path until pressed again. It turns yellow while on. Shortcut Ctrl+L.
- Grey line: the night side of the Earth is shaded on every map, fading through twilight, with the sunrise/sunset line drawn and a marker where the sun is overhead. Turn it on or off with View > Grey line.
- The Bearing, Grid and Stop controls moved from the toolbar onto the map, in a row in the same style as the preset buttons. View > Controls position puts the row in any corner. The connection status moved to the status bar.
- New Antenna beamwidth setting (Setup): the shaded beam around the rotor heading is drawn that wide, and the regional maps now show the beam too, with great-circle edges.
- New regional views: Asia / Pacific (Ctrl+4), centred near Japan and reaching South-East Asia, and Australia / New Zealand (Ctrl+5). The beam on regional maps now carries on cleanly across the 180° meridian.
- Regional maps wrap east-west: pan across the 180° meridian, or right round the world, without hitting an edge.
- Fixed: after changing settings, the preset buttons on the other maps were spread apart.

* Tue Dec 08 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.6.0-1
- Highlight the grid squares of stations heard by WSJT-X, JTDX or MSHV (UDP broadcasts). Stations calling CQ are brighter, squares fade out over a configurable time, and hovering a square lists the stations heard there.
- New Setup > WSJT-X tab: turn listening on or off, choose the UDP port and an optional multicast group for sharing WSJT-X with other programs, and set the fade time.
- New View > Clear heard grid squares.

* Tue Dec 08 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.5.0-1
- Renamed to MP Rotor Control (package mp-rotor-control). It replaces the old rotor-control package, and existing settings and maps are carried over automatically.
- Report problems through GitHub issues; the About box, documentation and packages now link to the project page.
- Release packages are now built and tested automatically on Ubuntu and Fedora.
- Fix the manual page title.

* Tue Dec 08 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.4.1-1
- New installations default to the Hamlib Dummy (simulated) rotor, which needs no serial device.

* Tue Dec 08 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.4.0-1
- Add up to 8 user-defined preset heading buttons (Setup > Presets, Alt+1..8).
- Setup dialog split into Station & Rotor and Presets tabs.

* Tue Dec 08 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.3.0-1
- Add on-map zoom in / zoom out / reset buttons to every view.

* Tue Dec 08 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.2.1-1
- Set maintainer and author details; show the author in Help > About.

* Tue Dec 08 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.2.0-1
- Add a Maidenhead grid square entry box to the toolbar.

* Tue Dec 08 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.1.0-1
- Add North America and Western Europe views with a Maidenhead grid overlay.
- Draw lakes on vector maps; state/province borders on regional views.

* Tue Dec 08 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.0.0-1
- Initial release.
