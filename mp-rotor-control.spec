Name:           mp-rotor-control
Version:        1.16.1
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
# keeps callsign-lookup passwords in the system keyring; without it they are asked for each session
Recommends:     python3-keyring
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
* Thu Dec 31 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.16.1-1
- WSJT-X multicast: groups other than 224.0.0.1 are now also heard when WSJT-X sends them on the loopback interface, its usual setting.
- Callsign lookup: US callsigns such as KG4ABC no longer aim at Guantanamo Bay when only the country is known (only KG4 with two letters is there).
- Setup > Callsign lookup: Update now says when the new country list has arrived, or why it couldn't be downloaded.
- The WSJT-X listener and country lookup are now code shared with MP Alert, and a country list downloaded by either program serves both.

* Tue Dec 29 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.16.0-1
- Callsign lookup window (View > Callsign lookup window), in place of the QRZ.com details window: shows what any of the lookup sources returned for the station (name, address, licence, bearing, distance and more), so it now works without a QRZ.com account. When several sources were asked, their details are combined.
- HamDB.org is a new callsign lookup source for US, Canadian, German and some other callsigns: free, no account. Turn it on in Setup > Callsign lookup.
- New "Look up first in" choice in Setup > Callsign lookup: ask QRZ.com, HamQTH, Callook.info or HamDB.org first. The others are still tried when it has no grid square.
- With the callsign lookup window open, QRZ.com (if set up) is still asked for its photo and details when another source answers first; the antenna doesn't wait for it.

* Wed Dec 23 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.15.0-1
- The status bar shows the planetary Kp index (e.g. Kp = 2.67) while View > Aurora is on: gray when quiet (0-2), gold when unsettled (3-4), light red for a minor storm (5) and dark red from 6 up. It's NOAA's live estimate, refreshed every 5 minutes; hover it for the time.

* Tue Dec 22 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.14.2-1
- QRZ.com details window: a nickname is shown once, inside the name, instead of again at the end

* Mon Dec 21 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.14.1-1
- Heard stations: the grid square of the station you are transmitting to in WSJT-X or JTDX (Enable Tx on, DX Call and DX Grid filled in) is shown in red on the maps; hover it to see the call

* Sun Dec 20 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.14.0-1
- New --profile NAME option: runs a second copy with its own settings (another rotor). The window title ends with [NAME]; see the user guide.

* Sun Dec 20 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.13.0-1
- Update check: once a day MP Rotor Control asks GitHub for a newer release and offers to download it (Help > Check for updates…; turn it off in Setup).
- Dark title bar stays dark when Always on top is turned on or off (Linux, X11).

* Fri Dec 18 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.12.1-1
- Windows and macOS: fixed a crash that could happen when the theme changed or a window closed.

* Fri Dec 18 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.12.0-1
- New trial downloads for Windows (zip) and Apple Silicon Macs (.dmg); the README explains how to install them. Network mode works as is; serial mode needs Hamlib's rotctld on the PATH.

* Fri Dec 18 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.11.0-1
- QRZ.com window: a station with no photo, or a photo that fails to load, shows a muted silhouette, with the reason in its tooltip.
- A WSJT-X or JTDX selection is now looked up in the QRZ.com window even with automatic positioning off; the antenna stays put.
- The window title no longer repeats the app name.

* Wed Dec 16 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.10.0-1
- New Theme choice in Setup (Station & Rotor page, Appearance), kept in step with View > Theme.
- Right-click on a map or the compact view now also offers Views, Always on top and Setup.
- The connection to rotctld is now handled by code shared with the other MP programs (no change in behaviour).

* Wed Dec 16 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.9.0-1
- View > Theme (System, Light or Dark) replaces View > Appearance, as in MP Power Meter and MP Rig Display. System now follows the desktop as soon as it switches between light and dark. Your old choice carries over.
- New View > Always on top, remembered between runs: handy with the compact view.
- Main > Exit is now Main > Quit (Ctrl+Q). Connect / Reconnect also has Ctrl+Shift+R, as in the other MP programs; Ctrl+K still works.
- The grey hint text in Setup stays readable in the dark theme.
- mp-rotor-control --help.

* Wed Dec 16 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.8.10-1
- Release 1.8.10, bringing together 1.8.7 to 1.8.10:
- View > Appearance: System (the default, the desktop's own look), Dark or Light. Dark gives dark title bars on X11 (honoured by GNOME, Cinnamon and other Mutter-based desktops) and a menu bar in the maps' colour; Light the light variants. The choice is saved.
- View > Appearance now covers the whole program: in Dark, or in System when the desktop is in dark mode, menus, Setup, the user guide and dialogs are dark too, with dark title bars on every window.

* Wed Dec 16 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.8.9-1
- View > Appearance: System (the default, the desktop's own look), Dark or Light, for the title bars and the menu bar. Replaces the always-dark title and menu bars of 1.8.7 and 1.8.8.

* Wed Dec 16 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.8.8-1
- The menu bar is dark like the maps and the title bar; the drop-down menus keep the desktop's style.

* Wed Dec 16 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.8.7-1
- Dark title bars: on X11 the main and QRZ.com windows ask the window manager for the dark variant of the theme (honoured by GNOME, Cinnamon and other Mutter-based desktops), leaving other windows as they are.

* Wed Dec 16 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.8.6-1
- Release 1.8.6, bringing together 1.8.1 to 1.8.6:
- The QRZ.com details window no longer opens empty: with the option on, it waits for the first callsign lookup (at start-up too), then opens with it.
- Compact view: the Call and Grid values are shown in light blue (the target colour); their labels stay grey.
- Compact view: the heading read-out in the compass moves above the centre only when the needle would actually run through it, and comes back down only once the needle is well clear, so it no longer jumps about with a wobbling reading or during most turns.
- Clicking into the Bearing box (on the maps and in the compact view) now empties it, with the old bearing shown in grey, so a new one can be typed straight in. Left empty, the old bearing comes back.
- The status bar now has the same dark background as the maps instead of black.
- Compact view: while Long Path is on, the compass keeps a faint yellow line on the original short-path direction, as the maps do.

* Wed Dec 16 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.8.5-1
- Compact view: the Call and Grid values are shown in light blue (the target colour); their labels stay grey.

* Wed Dec 16 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.8.4-1
- Compact view: the heading read-out in the compass moves above the centre only when the needle would actually run through it, and comes back down only once the needle is well clear, so it no longer jumps about with a wobbling reading or during most turns.

* Wed Dec 16 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.8.3-1
- Clicking into the Bearing box (on the maps and in the compact view) now empties it, with the old bearing shown in grey, so a new one can be typed straight in. Left empty, the old bearing comes back.

* Wed Dec 16 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.8.2-1
- The status bar now has the same dark background as the maps instead of black.

* Wed Dec 16 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.8.1-1
- Compact view: while Long Path is on, the compass keeps a faint yellow line on the original short-path direction, as the maps do.

* Wed Dec 16 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.8.0-1
- Release 1.8.0, bringing together 1.7.5 to 1.7.9:
- Compact view (View > Compact, Ctrl+6): a small horizontal window with a click-to-turn compass, the Bearing box, all eight preset slots, and the Call, Grid and rotor buttons. The window shrinks to fit and returns to its map size when you switch back.
- Callsign lookup: a Call box on every map and in the compact view turns the antenna to a station's grid square, from QRZ.com (grids need an XML subscription), HamQTH, Callook.info (US), a CALL3.TXT file, or the middle of its country from cty.dat. Passwords are kept in the system keyring (python3-keyring), or asked for once per session.
- View > QRZ.com details window: the operator's photo, name, address, links, bearing and distance, zones, licence and QSL details for each station looked up.
- Automatic positioning looks up each station selected in WSJT-X or JTDX first, then turns once: the lookup's grid if it lies inside WSJT-X's square, otherwise WSJT-X's.
- Fixed preset buttons disappearing after Setup > OK.

* Wed Dec 16 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.7.9-1
- Automatic positioning: each station selected in WSJT-X or JTDX is now looked up first (filling the QRZ.com window), and the antenna turns once, when the answer is in: the lookup's grid if it lies inside WSJT-X's square, otherwise WSJT-X's. Previously the call and the grid that WSJT-X sends a moment apart could turn the antenna twice, and a QRZ password prompt could pop up, perhaps behind WSJT-X, and hold everything up. Lookups started by WSJT-X now never ask for a password.

* Wed Dec 16 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.7.8-1
- View > QRZ.com details window: with QRZ.com set up, each callsign lookup shows everything QRZ returned in a second window in the maps' dark style: the operator's photo, name, address, links to the QRZ page, email and website, bearing and distance, zones, licence, QSL (LoTW, eQSL, paper) and more.

* Wed Dec 16 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.7.7-1
- Callsign lookup: a new Call box on every map and in the compact view turns the antenna to a station's grid square. Sources, set up in Setup > Callsign lookup and tried in order: QRZ.com (grids need an XML subscription), HamQTH (free account), Callook.info (US, no account), a CALL3.TXT file, and as a last resort the middle of the callsign's country from cty.dat. Passwords are kept in the system keyring (python3-keyring), or asked for once per session. Automatic positioning now looks up stations WSJT-X selects without a grid.

* Wed Dec 16 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.7.6-1
- New compact view (View > Compact, Ctrl+6): a small horizontal window with no map. A compass rose shows the rotor heading as a needle from the centre and turns the antenna wherever you click it, with a Bearing box below. All eight preset slots sit in a grid (unused ones dimmed), and the Grid box, Long Path, Stop, Park, Auto and the moon buttons are on the right. The window shrinks to fit and returns to its map size when you switch back.

* Wed Dec 16 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.7.5-1
- Fixed preset buttons disappearing after Setup > OK. Only the Long Path button stayed on screen: the map placed the button panel before the new preset buttons had been shown, so the panel grew past the bottom of the window.

* Sat Dec 12 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.7.4-1
- Fixed the window resizing itself shortly after being made narrower. Long status-bar text (the hover read-out, the WSJT-X band list, the connection details) could make the window's minimum width larger than its size, and Qt then widened the window. Those labels now shorten their text with an ellipsis instead.

* Sat Dec 12 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.7.3-1
- Tropo: View > Tropo shades where VHF/UHF signals are likely to travel further than usual (super-refraction in yellow, ducting in orange to magenta), worked out from NOAA's GFS weather model: the steepest fall in radio refractivity over the lowest 3 km. It downloads the forecast step nearest the present time (about 8 MB, every few hours) while on. The status bar shows the forecast time, and hovering the map shows the conditions under the cursor. The README explains how it works and its limits.
- The status bar is now black, like the maps, with brighter red and green text.

* Fri Dec 11 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.7.2-1
- New A button beside Stop: automatic positioning. While it's on (green), the antenna turns to each station you select in WSJT-X or JTDX (double-click a decode), using the DX Grid they broadcast. Shortcut Ctrl+Shift+A.
- New P button beside Stop parks the antenna at the new Parking direction setting (Setup). Shortcut Ctrl+P.
- The status bar's WSJT-X read-out moved to the far left and now lists the bands being heard, lowest first (e.g. 40m, 20m, 6m), from every copy of WSJT-X or JTDX that is sending. A band drops off after the heard-square fade time. Status messages no longer hide it.
- MP Rotor Control now picks up where you left off: the window size and position, each map's zoom and pan, Long Path, Track Moon (if the moon is still up), the last target and the heard grid squares (if they haven't faded) are restored at start-up. The antenna is never turned at start-up, except to resume Track Moon.
- Aurora: View > Aurora shades NOAA SWPC's OVATION aurora forecast (the chance of aurora about an hour ahead) on every map, refreshed every 10 minutes while on. The status bar shows the forecast time, and hovering the map shows the aurora chance under the cursor.

* Fri Dec 11 2026 Steve Meuse (N1JFU) <stevemeuse@users.noreply.github.com> - 1.7.1-1
- Moon: View > Moon shows where the moon is overhead (with its phase), a line along its azimuth from your station (solid while it's up, dashed while it's below the horizon) and its azimuth and elevation, or the time and bearing of the next moonrise.
- New Point at Moon (Ctrl+M) and Track Moon (Ctrl+Shift+M) buttons above the presets. Track Moon keeps the antenna on the moon, turning again each time it drifts a step away (Setup > Moon tracking step; automatic is a quarter of the beamwidth), and stops when the moon sets or you turn the antenna yourself.
- New View > Sun option shows or hides the sun marker on its own, separately from the grey line.
- Fixed: on the regional maps the shaded beam could vanish or only partly fill for some headings, especially when zoomed in, and beams pointing over the North Pole were drawn wrongly.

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
