# MP Rotor Control — User Guide

MP Rotor Control points your antenna by clicking on a world map. The map is drawn in the
**azimuthal-equidistant** projection, centred on your station, the classic "great-circle
map" used by amateur radio operators. In this projection:

* Every straight line out from the centre is a great circle, so **the angle of a point
  from the top of the map is its beam heading**.
* Distance from the centre is true distance. The outer rim is the far side of the
  Earth (your antipode).

## Getting started

1. Open **Main ▸ Setup…**.
2. Enter your **Maidenhead grid square**, for example `FN42la`. Six characters are
   recommended; the program uses the centre of the square. The map re-centres on it.
   Optionally set your **antenna beamwidth**, which is drawn as a wedge around the
   rotor heading.
3. Choose how the program reaches your rotor controller:
   * **Local serial device.** Pick your rotor model from the Hamlib list (type to
     search, e.g. "RT-21"), the serial device and the baud rate. The program runs
     Hamlib's `rotctld` for you in the background. The line under the baud rate shows
     what Hamlib knows about the model, such as its azimuth range and serial speed.
     A new installation starts on **Hamlib Dummy**, a simulated rotor that needs no
     hardware or serial device, so you can try the program before connecting anything.
   * **Hamlib network.** Enter the host and port of a running `rotctld`. The default
     is `localhost:4533`. Use this when another program or another computer already
     owns the controller.
4. Click **OK**. The program connects, and the right end of the status bar shows
   **● Connected**.

> **Tip:** Prefer the `/dev/serial/by-id/…` names in the device list. They stay the
> same across reboots and re-plugging. `/dev/ttyUSB0` can change.

### Two rotors at once

Run a second copy with its own settings by giving it a profile name:

    mp-rotor-control --profile vhf

The profile keeps its own rotor connection, grid square, presets, heard squares, window
places and the rest, and the window title ends with **[vhf]** so you can tell the windows
apart. Maps and saved passwords are shared. A new profile starts from the defaults, so
Setup opens for its rotor (a second rotctld needs a port of its own, such as 4543). Use
the same `--profile` every time, for example in a copy of the desktop launcher.

## Turning the antenna

| Action | How |
|---|---|
| Turn to a place | **Left-click** it on the map |
| Short path / long path | **Right-click** a place and choose |
| Reverse the antenna (long path) | **Long Path** button above the presets, or **Ctrl+L** (yellow while on) |
| Point at the moon | **Point at Moon** button, or **Ctrl+M** (with **View ▸ Moon** on) |
| Track the moon | **Track Moon** button, or **Ctrl+Shift+M** (silver while on) |
| Turn to a typed bearing | Click the **Bearing** box (it empties, showing the old bearing in grey), type the new one and press Enter or **Turn**. Leave it empty and the old bearing comes back. Up/Down or the mouse wheel step it, Shift for 10° |
| Turn to a grid square | Type it in the **Grid** box (e.g. `JN18eu`) and press Enter or **Turn**. `Ctrl+G` jumps to the box |
| Turn to a callsign | Type it in the **Call** box (e.g. `W1AW`) and press Enter or **Turn**. `Ctrl+F` jumps to the box. See [Callsign lookup](#callsign-lookup) |
| Turn to a preset | Click a preset button (lower-right of the map) or press **Alt+1** … **Alt+8** |
| Stop the rotor | **Stop** button or **Esc** |
| Follow the station selected in WSJT-X / JTDX | **A** button beside Stop, or **Ctrl+Shift+A** (green while on) |
| Park the antenna | **P** button beside Stop, or **Ctrl+P** |

* The **orange line** with the shaded wedge is where the rotor is pointing **now**, read
  from the controller about once a second. The wedge is your antenna's beamwidth, set in
  **Main ▸ Setup… ▸ Antenna beamwidth** (total width, 5° to 180°, default 30°). Use the
  half-power (−3 dB) beamwidth from your antenna's specifications: roughly 60–70° for a
  3-element Yagi, 45–50° for 5 elements, and 25–35° for a long Yagi or a stacked array.
  On the regional maps the beam's edges follow great circles, just like the heading.
* The **dashed blue line** and cross-hair show the **target** you clicked.
* The large readouts at top left show the rotor and target headings in degrees.
* The **Bearing**, **Call**, **Grid** and **Stop** controls sit in a row on the map, in the same
  style as the presets. Choose its corner in **View ▸ Controls position**: top left (the
  default), top right, bottom left or bottom right. Anything already in that corner moves
  aside, and on the world map the globe resizes so the row never covers it. A grid square
  that isn't complete gets a red outline.
* The **Grid** box accepts a 6-character locator (4 and 8 also work) in any capitalisation.
  The antenna turns toward the centre of that square. The status bar shows the square,
  its country and distance, and the bearing. Clicking the map fills the box with the
  clicked square.
* **P** (park) turns the antenna to the **parking direction** set in **Main ▸ Setup… ▸
  Parking direction** (default 0°). It always goes to that heading itself, so it switches
  Long Path off.
* **Long Path**, in the lower-right corner of the map above the presets, reverses the
  antenna: it turns 180° from the heading the rotor is on right now, so 10° becomes
  190°. While it is on, the button is **yellow**, and every new turn (map click,
  Bearing box, Grid box, preset) also goes to the long path. The Bearing box keeps the
  short-path bearing you asked for; the target readout and the status bar show the
  long-path heading and distance. A faded yellow line stays on the original short-path
  direction, so you can see at a glance that you're on the long path. Press
  **Long Path** again to reverse back. Choosing
  short or long path from the right-click menu sets the button to match.
* Hover over the map to see the country, grid square, coordinates, bearing and
  distance under the cursor in the status bar.

Bearings are true (geographic) north, calculated along the great circle from your grid
square. For example, from FN42la (Massachusetts) France is at about 55°.

## Callsign lookup

Type a callsign in the **Call** box and press Enter (or **Turn**). MP Rotor Control looks
it up, fills the **Grid** box with the station's grid square, and turns the antenna there.
The status bar names the station, its town, which source answered, and the distance.
Portable calls work: `DL/W1AW` and `W1AW/P` look up W1AW. `/MM` and `/AM` stations have no
fixed location, so the antenna stays put.

Set the sources up in **Main ▸ Setup… ▸ Callsign lookup**. They are tried in this order,
and the first that knows the grid square wins:

| Source | Needs | Notes |
|---|---|---|
| **QRZ.com** | QRZ username and password | Grid squares only with an **XML Logbook Data** subscription. Without one, QRZ gives the name and country, and the sources below are tried for the grid. The Logbook API key is a different thing and doesn't work here. |
| **HamQTH.com** | A free hamqth.com account | Worldwide. The grid square is there when the operator entered one, or worked out from their coordinates. |
| **Callook.info** | Nothing | US callsigns only (FCC data). The grid comes from the licence address, which may not be where the station is. |
| **HamDB.org** | Nothing; tick it in Setup | US, Canadian, German and some other callsigns. Off to start with. The grid comes from the licence address, as with Callook.info. |
| **CALL3.TXT** | The file | An offline `CALL,GRID` list. JTDX and older WSJT versions use one; **Use JTDX / WSJT-X copy** finds yours. |
| **Country (cty.dat)** | Nothing | Last resort: the DXCC country from the prefix. The antenna points at the **middle of the country**, the status bar says *country only*, and the Grid box is left empty. Close enough for DX on a wide beam, but not for a big country close by. |

**Look up first in** moves one source to the front, e.g. HamDB.org ahead of QRZ.com. The
others are still tried, in the order above, when it has no grid square. Choosing
Callook.info or HamDB.org turns it on; QRZ.com and HamQTH need a username first.

**Without a QRZ subscription**, a free HamQTH account plus Callook.info, HamDB.org,
CALL3.TXT and the country fallback cover most stations.

**Passwords** are kept in the system keyring: GNOME Keyring or KWallet on Linux, the
Keychain on macOS, the Credential Manager on Windows. They are never written to the
settings file. Without a keyring (or without the `python3-keyring` package), leave the
password empty in Setup. The program asks for it at the first lookup and remembers it
until you quit. If a service turns the password down, the status bar says so, and the
next lookup asks again.

**cty.dat** is the country list kept by AD1C at country-files.com. MP Rotor Control uses
the newest copy it can find: its own download, another MP program's, or the one installed
with WSJT-X (`hamradio-files`). If that copy is more than a month old, it downloads a new one in the
background. **Update now** in Setup fetches it at once.

With **A** (automatic positioning) on, a station selected in WSJT-X or JTDX without a grid
square is looked up the same way.

### Callsign lookup window

**View ▸ Callsign lookup window** opens a second window in the same dark style. After each
callsign lookup it shows everything the sources returned, whichever of them you use:

* the callsign, name and address, and the operator's **photo** (QRZ.com and HamQTH)
* links to the station's page on each service that knew it, its email address and its website
* the grid square, **bearing** (and long path) and **distance** from you, and the
  coordinates, with where they came from if the source says (set by the operator, from the
  address, …)
* licence class, status and dates, county, DXCC entity, CQ and ITU zones, IOTA, previous
  call and aliases, club trustee, QSL manager, **LoTW / eQSL / paper QSL**, time zone, and
  more. Only the fields a source has are shown; QRZ.com with a subscription has the most.

A line under the links says which sources it came from. When more than one was asked, the
first to know something wins and the later ones fill the gaps. With QRZ.com set up, it is
asked for its details even when another source gave the grid square; the antenna doesn't
wait for that.

The window opens with the first callsign lookup after you turn the option on (or after
the program starts), never empty. It is one window, updated by each lookup, and it doesn't
take the keyboard focus from the main window. Close it, or untick the option, to turn it
off. Its size and position are remembered. Without a QRZ.com XML subscription, QRZ gives
only the name and country, and the window says so.

## Preset headings

Up to eight preset buttons can sit in the lower-right corner of every map, e.g.
"Europe 45°" or "Japan 330°". To set them up, open **Main ▸ Setup… ▸ Presets**:

* Each row is one button. Enter a **label** (up to 12 characters) and a **heading**.
  Leave the label empty to hide that row's button.
* **Use current heading** fills in where the rotor is pointing now, so you can turn the
  antenna somewhere you like and save it.
* **Clear** empties a row.
* Row *N* is always **Alt+N**, so clearing one row doesn't renumber the others.

The preset you last used is outlined in cyan, matching the TARGET read-out.

## Heard stations (WSJT-X)

MP Rotor Control can listen to WSJT-X (or JTDX or MSHV) and light up, in yellow, the grid
square of every station you decode. It works on all three maps.

* **Bright yellow with a bold outline:** a station calling **CQ** (or QRZ), so you can work it.
* **Lighter yellow:** a station heard in someone else's QSO.
* **Red:** the station you are **transmitting to**: WSJT-X or JTDX has **Enable Tx** on,
  and its **DX Call** and **DX Grid** boxes are filled in. The square turns red as soon as
  you call and goes back to normal when Tx is turned off. If the station never sent a grid
  and DX Grid is empty, no square is marked. With several copies of WSJT-X or JTDX running,
  the most recent call wins. Hover the square to see the call.
* Squares **fade out** over the time you choose, 15 minutes by default, so the map shows
  where the band is open *now*.
* **Hover** a lit square to see who was heard there, with signal report, band, mode and
  how long ago. **Click** it to turn the antenna there, as usual.
* On the world map, a square too small to see at the current zoom is shown as a dot.
* **View ▸ Clear heard grid squares** empties the map.
* The status bar, at the far left, shows how many squares are lit and the **bands** being
  heard, lowest first, e.g. `WSJT-X: 23 squares · 40m, 20m, 6m`. Every copy of WSJT-X or
  JTDX that sends to MP Rotor Control counts, so running several at once lists them all. A
  band drops off once nothing has come from it for the fade time. If the port could not be
  opened it says *not listening* in red. Messages such as "Turning to…" appear to its right.

Only messages that include a grid square can be mapped, mainly CQ calls and the first
reply of a QSO. Signal reports, RR73 and 73 don't carry one. WSPR spots always do.
Low-confidence decodes are ignored.

**Setting it up**

1. In WSJT-X open **File ▸ Settings ▸ Reporting**. Set **UDP Server** to `127.0.0.1` and
   **UDP Server port number** to `2237` (the default).
2. In MP Rotor Control open **Main ▸ Setup… ▸ WSJT-X**, tick **Listen for WSJT-X decodes**
   and check the port matches.

**Sharing WSJT-X with other programs (multicast)**

When WSJT-X sends to `127.0.0.1`, only one program can receive its packets. If you also run
GridTracker, JTAlert or a logger that listens to WSJT-X, switch to multicast so that they
all get a copy:

1. In WSJT-X set **UDP Server** to a multicast group such as `239.255.0.1`, and under
   **Outgoing interfaces** tick the loopback interface (`lo`).
2. Enter the same group in **Setup ▸ WSJT-X ▸ Multicast group**, and the same port, in
   MP Rotor Control and in each other program.

MP Rotor Control only listens. It never sends anything to WSJT-X.

### Automatic positioning (the A button)

With **A** on (it turns green), the antenna follows the station you select in WSJT-X or
JTDX. When you double-click a decode, WSJT-X fills its **DX Call** and **DX Grid** boxes
and broadcasts them, and MP Rotor Control turns to the centre of that grid square. The
Grid box, the target line and the status bar show the station, its country and distance,
as if you had clicked the map. Typing a call and grid into WSJT-X, or pressing its
**Lookup** button, works the same way.

* A needs **Listen for WSJT-X decodes** turned on in **Setup ▸ WSJT-X** (the same setup as
  above). Without it the button won't stay on, and the status bar says why.
* Turning A on aims straight away at the station already selected, if there is one. A stays
  on, or off, the next time you start the program.
* The antenna only turns when the selection **changes**.
* With a callsign lookup set up (see [Callsign lookup](#callsign-lookup)), each selected
  station is **looked up first**, which also fills the callsign lookup window. The antenna turns
  once the answer is in:
  * a lookup grid inside the square WSJT-X reports is used, since it is usually more
    precise than FT8's 4 characters;
  * if they disagree, WSJT-X's square wins, since the station is probably away from home.
    The status bar shows both.
  * With no grid from the lookup, WSJT-X's is used. With no grid from either, the antenna
    points at the middle of the station's country.
  WSJT-X often sends the call first and the grid a moment later; the antenna still turns
  only once.
* With A **off** and the callsign lookup window on, a station selected in WSJT-X or JTDX is still
  looked up, so the callsign lookup window shows it, but the antenna stays put.
* Lookups started by WSJT-X never ask for a password. A service whose password isn't saved
  is skipped, and the status bar and callsign lookup window say so. Look up any call in the
  **Call** box once to enter it for the session, or install `python3-keyring` to keep it.
* Grids from FT8 and FT4 are 4 characters (about 150 × 110 km), which is plenty for DX
  but can be several degrees out for nearby stations.
* **Long Path** applies: with it on, the antenna goes to the long path to the station.
* Your own turns still work while A is on; the next station you select turns it again.
  Turning to a selected station ends **Track Moon**.

## Views

**View ▸ Theme** (or **Theme** under Appearance on Setup's first page) sets the look of
everything around the maps: menus, Setup, the user guide, message boxes and the title bars. The maps are dark whatever you choose. The other
MP programs (MP Power Meter, MP Rig Display) have the same menu and behave the same way.

* **System** (the default): follows your desktop's light or dark setting (its dark-style
  preference, or a theme with "Dark" in its name, such as Mint-Y-Dark), and changes over
  as soon as the desktop does.
* **Light**: your desktop's usual look, or a plain light one if the desktop is dark.
* **Dark**: menus, Setup and every other window dark, with dark title bars.

The title bar is drawn by the window manager, so in dark the program *asks* it for the
dark variant of your desktop theme. GNOME, Cinnamon and other desktops based on Mutter
honour this on X11; other window managers, and Wayland sessions, keep their usual title
bar. In light the title bar is your theme's normal one. Other programs' windows are never
affected.

Settings saved by versions before 1.9.0 under View ▸ Appearance carry over.

**View ▸ Always on top** keeps the window above other windows, handy with the compact
view in a corner of the screen. It is remembered between runs.

**Right-click** anywhere on a map or the compact view for **Views**, **Always on top** and
**Setup…**. On a map these come after the menu's **Turn to short path** and **Turn to
long path** for the place you clicked.

Choose a view from the **View** menu:

| View | Shortcut | What it is |
|---|---|---|
| **World (great-circle)** | `Ctrl+1` | Azimuthal-equidistant map centred on your station. Straight lines from the centre are beam headings. |
| **North America** | `Ctrl+2` | Regional map with US state and Canadian province borders and a Maidenhead grid. |
| **Western Europe** | `Ctrl+3` | Regional map of Europe with a Maidenhead grid. |
| **Asia / Pacific** | `Ctrl+4` | Regional map with Japan near the middle, from Myanmar and Indonesia to Kamchatka, with a Maidenhead grid. |
| **Australia / New Zealand** | `Ctrl+5` | Regional map of Australia (with state borders) and New Zealand, with a Maidenhead grid. |
| **Compact** | `Ctrl+6` | No map: a small window with a compass, the presets and the rotor buttons. See [Compact view](#compact-view). |

The regional views use a flat (equidistant cylindrical) projection. In it, Maidenhead
**fields** (e.g. `FN`, 20°×10°), **squares** (`FN42`, 2°×1°) and **subsquares** (`FN42la`,
5′×2.5′) are all simple rectangles. The grid adds detail as you zoom in:

* Whole region: field lines and large field labels, with square lines.
* Zoomed in: every square labelled (`42`, then `FN42`).
* Zoomed in further: subsquare lines, then subsquare labels (`la`).

Your own grid square is shaded red. When subsquares are visible, your subsquare is
outlined.

On a flat map a beam heading is not a straight line. The regional views draw the rotor
heading (orange, with arrowheads showing the beam direction) and the target (dashed blue)
as true **great-circle paths** from your station. Clicking works exactly as on the world
map: the bearing sent to the rotor is always the great-circle bearing from your grid
square. Your station doesn't need to be inside the region. For example, from North
America, open Western Europe and click a square to point the antenna at it.

**Zoom controls:** every view has **+** / **−** buttons in the top-right corner (hold a
button to keep zooming), with a **reset** button below them that returns to the whole world
or region. A button greys out when you reach its limit.

**Moving around in a regional view:** drag to pan, use the mouse wheel to zoom (it zooms
around the cursor), use the arrow keys to pan, and press `Home` (or `Ctrl+0`) to show
the whole region again. The regional maps wrap east–west: keep dragging and you carry on
round the world, straight across the 180° meridian, with no edge. North–south they stop
at the poles.

**View ▸ Maidenhead grid** and **View ▸ State / province borders** switch those
layers on and off. **View ▸ Distance rings** applies to the world view.

### Compact view

**View ▸ Compact** (`Ctrl+6`) swaps the map for a small horizontal window, handy to keep
open beside WSJT-X or a logger (see also **View ▸ Always on top**). The window shrinks to fit. When you go back to a map view
it returns to the size and position it had there.

* **Compass (left):** the orange needle from the centre is the rotor heading, with the
  beamwidth shaded around it and the heading in figures. The dashed line is the target
  (yellow on the long path). While **Long Path** is on, a faint yellow line stays on the
  original short-path direction, as on the maps. With **View ▸ Moon** on, a dot on the rim shows the moon's
  azimuth, dimmed while it is below the horizon. **Click anywhere on the compass** to turn
  the antenna to that heading. A click is always the heading itself, so it turns
  **Long Path** off, like Park does.
* **Bearing** box below the compass: type a heading and press `Enter`. It's the same
  box as on the maps, so it always shows the same value.
* **Presets (middle):** all eight slots, 1–4 in the first column and 5–8 in the second.
  Unused slots are dimmed and show their `Alt+N` shortcut. Fill them in under
  **Main ▸ Setup… ▸ Presets**. The preset you last turned to is outlined in blue.
* **Buttons (right):** **Call** and **Grid** boxes with their **Turn** buttons, **Long Path**, **Stop**, **Park**,
  **Auto** (automatic positioning, the map views' **A**) and, with **View ▸ Moon** on,
  **Point at Moon** and **Track Moon**.

Every keyboard shortcut works as on the maps. The zoom commands are off, as there is no map.

### Grey line

**View ▸ Grey line (day / night)** shades the night side of the Earth on every map. The
shading fades in through twilight, from sunset until the sun is 12° below the horizon,
so the soft edge between day and night is the **grey line**. A thin solid light-grey
line marks its day-side edge: the sunrise/sunset line, where the sun is on the horizon.
Long-distance openings often run along it, especially on the low bands. A small sun
marks the point where the sun is directly overhead (**View ▸ Sun** shows or hides it on
its own, with or without the grey line). The shading follows the clock and moves about a quarter of a
degree west every minute. It's worked out from your computer's clock, so keep the clock
right (most Linux systems sync it automatically). Turn it off from the same menu item.

### Aurora

**View ▸ Aurora (NOAA forecast)** shades where aurora is likely, on every map, from the
OVATION model run by NOAA's Space Weather Prediction Center. It shows the chance of
seeing aurora about half an hour to an hour ahead, for every degree of latitude and
longitude: faint green for a few percent, through yellow, to red at 90% and over.

* The status bar, at the left, shows which forecast is on the map (e.g. `Aurora: 22:47Z`,
  in UTC). Hover it for the observation and forecast times.
* Next to it is the planetary **Kp index** (e.g. `Kp = 2.67`): how disturbed the Earth's
  magnetic field is, from 0 to 9. It's NOAA's running estimate, refreshed every 5 minutes.
  Gray is quiet (0–2), gold unsettled to active (3–4), light red a minor storm (5) and dark
  red a moderate storm or stronger (6 and up). The colour goes by the nearest whole number,
  so 2.67 is gold. It shows `Kp = ?` when there's no estimate from the last hour.
* Hovering over the map adds the aurora chance under the cursor to the status bar.
* The forecast is downloaded when you turn it on and every 10 minutes after, about 1 MB
  each time, from `services.swpc.noaa.gov`. Nothing is downloaded while it's off. If a
  download fails, the label turns red and the last forecast stays on the map; it retries
  every 2 minutes.

Aurora matters on the air: it absorbs HF signals on polar paths (so a path that skirts the
oval may do better than the short path straight through it), and on 6 m and 2 m it allows
aurora scatter, worked by beaming north toward the oval.

### Tropo (VHF/UHF ducting forecast)

**View ▸ Tropo** shades where the lower atmosphere is likely to carry VHF and UHF signals
further than usual: tropospheric enhancement and ducting. MP Rotor Control works this out
itself from NOAA's GFS weather model, for the whole world at half-degree spacing:

* **Nothing drawn:** a normal atmosphere.
* **Soft yellow:** super-refraction, an enhancement or "lift". Signals bend back towards
  the ground more than usual, so paths run longer than normal.
* **Orange, then magenta:** ducting. Signals can be trapped and carried 1000 km or more.
  The stronger the duct, the more magenta.

How it's worked out: radio signals bend toward air with a higher radio refractivity,
which depends on pressure, temperature and humidity. Normally it falls about 40 units per
kilometre of height. Warm, dry air sitting on cool, moist air makes it fall much faster,
and from 157 units per km a duct forms. From the model's temperature, humidity and
height at 2 m and at pressure levels up to about 3 km, MP Rotor Control finds the
steepest fall at each point and shades by that.

* The status bar, at the left, shows which forecast is on the map (e.g. `Tropo: 18:00Z`,
  in UTC). Hover it for the model run it came from.
* Hovering over the map adds the conditions under the cursor to the status bar, e.g.
  `tropo ducting (−180 N/km)`.
* GFS runs every six hours and forecasts in three-hour steps. MP Rotor Control shows the
  step nearest the present time and downloads a new one, about 8 MB, from
  `nomads.ncep.noaa.gov` when the next step or a newer run is due: every few hours.
  Nothing is downloaded while it's off. If a download fails, the label turns red and the
  last forecast stays on the map; it retries every 10 minutes.

It's a guide, not a promise. The model's levels are a few hundred metres apart, so thin
ducts are smoothed away or missed. In particular, the shallow ducts that form right on
the sea surface don't show, and the sharp inversions of a calm, clear night over land
are often understated. Look for broad areas of orange along your bearing, such as along a coast or over the
sea. Fronts and high pressure that sit still for days are classic tropo weather.

### Moon (EME)

**View ▸ Moon** adds the moon to every map:

* A small **moon**, drawn with its current phase, marks the point where the moon is
  directly overhead.
* A **silver line** runs from your station along the moon's azimuth. It's solid while
  the moon is above your horizon, and faint and dashed while it's below.
* The readout at top left gains a **MOON** row: the azimuth, and the elevation while
  the moon is up. While it's down, it shows when it next rises (local time and UTC)
  and on what bearing.
* Two buttons appear above the presets, under **Long Path**:
  * **Point at Moon** (**Ctrl+M**) turns the antenna to the moon's azimuth once.
  * **Track Moon** (**Ctrl+Shift+M**) keeps it there. The button turns silver, the
    readout says TRACKING, and the antenna turns again each time the moon has drifted
    one **step** from where it last pointed. Set the step in **Main ▸ Setup… ▸ Moon
    tracking step**; **Auto** uses a quarter of your antenna beamwidth (at least 2°), so
    the moon stays well inside the beam without the rotor being nudged constantly.
    Tracking stops by itself when the moon sets. Any turn you make yourself (map click,
    Bearing or Grid box, preset, Long Path) or **Stop** also ends it. Track Moon
    won't start while the moon is below the horizon; the status bar says when it rises.

Both buttons switch Long Path off: the moon is always on the short path.

The moon's position is worked out from your computer's clock and grid square, to about
0.3°, allowing for your being on the Earth's surface rather than at its centre (that
moves the moon by up to a degree). Elevation is shown for information only: an
azimuth-only rotor can't tilt the antenna, so with a fixed antenna, the moon is best
worked while it is low on the horizon.

## Base maps

**View ▸ Base map** chooses the underlying map for every view:

* **Countries (detailed / simple)**: Natural Earth country outlines (lakes included)
* **Coastlines / land only**
* **NASA Blue Marble (satellite)**: looks best on the world view. It becomes soft when
  zoomed far into a region.

You can add your own maps. Use **View ▸ Open map folder…** (normally
`~/.local/share/mp-rotor-control/maps/`) and put any of these files in it:

* a `.geojson` file containing polygons or lines, or
* a `.jpg` / `.png` world image in **equirectangular** (plate carrée) layout: 2:1 aspect,
  −180° to +180° longitude, left to right.

To give a map a friendly name in the menu, put a text file next to it with `.title`
added to its name (e.g. `mymap.png.title`).

**Zoom:** the **+ / −** buttons at the top right of the map, the mouse wheel, `Ctrl` `+` /
`Ctrl` `−`, or **View ▸ Reset view** (`Ctrl+0`).

## Picking up where you left off

When you close MP Rotor Control it remembers, as well as everything in Setup and the
View menu:

* the window's size and position (the compact view's and the map views' separately)
* which view was showing, the compact view included
* the zoom and pan of each map
* **Long Path**, and **A** (automatic positioning)
* the last target: the Bearing, Call and Grid boxes, the target line and the TARGET read-out.
  They are drawn again at start-up, but the antenna is **not** turned.
* the heard grid squares, as long as they haven't faded out in the meantime
* **Track Moon**: it carries on (once the rotor connects) if the moon is still up;
  otherwise it's off and the status bar says when the moon next rises.

Press **Home** on a map to reset its zoom.

## Updates

Once a day, a few seconds after it starts, MP Rotor Control asks GitHub whether there's a
newer release. If there is, a window shows what's new, with three buttons:

* **Download** opens the right file in your web browser: the `.deb` or `.rpm` if you
  installed a package, the Windows zip, or the Mac `.dmg`. Install it as you did the first
  time; MP Rotor Control installs nothing itself. Run from the source tree, it opens the
  release page instead.
* **Skip this version**: no more reminders until the next release.
* **Later**: ask again tomorrow.

**Help ▸ Check for updates…** asks straight away, and also says when you're up to date or
GitHub couldn't be reached. To stop the daily check, clear **Check GitHub for a newer
version once a day** under Appearance on Setup's first page. Nothing about you or your
station is sent: only a request for the latest release.

## Troubleshooting

**WSJT-X squares never light up / "WSJT-X: not listening" in red**
: Another program already owns the UDP port. Close it, choose another port in both
  programs, or set up multicast as described under *Heard stations*. If the indicator says
  "0 squares", check WSJT-X's **UDP Server** address and port, and that the decodes you
  see contain grid squares (e.g. `CQ K1ABC FN42`).

**"rotctld exited … Unable to open /dev/ttyUSB0"**
: The device name is wrong or the device is unplugged. Click **Refresh** in Setup.

**"Permission denied"**
: Add yourself to the `dialout` group, then log out and back in:
  `sudo usermod -aG dialout $USER`

**"Device or resource busy" / no response**
: Another program, often another `rotctld`, already has the port open. Either stop
  it, or switch this program to **Hamlib network** mode and connect to that
  `rotctld`.

**Rotor turns to the wrong place**
: Check that the grid square is correct and that the rotor controller is calibrated
  (its north matches true north).

**Hamlib not found**
: Install the Hamlib utilities:
  Debian/Ubuntu/Mint: `sudo apt install libhamlib-utils`,
  Fedora: `sudo dnf install hamlib`,
  Arch: `sudo pacman -S hamlib`.

**Something else wrong?**
: Open an issue at <https://github.com/stevemeuse/mp-rotor-control/issues>. Include your Linux
  distribution, your rotor model, and the message shown in the status bar.

## Files

* Settings: `~/.config/mp-rotor-control/mp-rotor-control.conf`
* Extra maps: `~/.local/share/mp-rotor-control/maps/`

## Hamlib notes

Supported controllers are whatever your installed Hamlib supports. The list in Setup
comes from `rotctl --list`. See https://hamlib.github.io/ for Hamlib documentation. The
program sends `P <az> 0` (set position), `p` (get position) and `S` (stop) using the
rotctld network protocol, so it works with any rotctld, local or remote.
