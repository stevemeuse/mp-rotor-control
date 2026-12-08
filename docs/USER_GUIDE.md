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
4. Click **OK**. The program connects, and the toolbar shows **● Connected**.

> **Tip:** Prefer the `/dev/serial/by-id/…` names in the device list. They stay the
> same across reboots and re-plugging. `/dev/ttyUSB0` can change.

## Turning the antenna

| Action | How |
|---|---|
| Turn to a place | **Left-click** it on the map |
| Short path / long path | **Right-click** a place and choose |
| Turn to a typed bearing | Type it in the **Bearing** box and press Enter or **Turn** |
| Turn to a grid square | Type it in the **Grid** box (e.g. `JN18eu`) and press Enter or **Turn**. `Ctrl+G` jumps to the box |
| Turn to a preset | Click a preset button (lower-right of the map) or press **Alt+1** … **Alt+8** |
| Stop the rotor | **Stop** button or **Esc** |

* The **orange line** with the shaded wedge is where the rotor is pointing **now**, read
  from the controller about once a second.
* The **dashed blue line** and cross-hair show the **target** you clicked.
* The large readouts at top left show the rotor and target headings in degrees.
* The **Grid** box accepts a 6-character locator (4 and 8 also work) in any capitalisation.
  The antenna turns toward the centre of that square. The status bar shows the square,
  its country and distance, and the bearing. Clicking the map fills the box with the
  clicked square.
* Hover over the map to see the country, grid square, coordinates, bearing and
  distance under the cursor in the status bar.

Bearings are true (geographic) north, calculated along the great circle from your grid
square. For example, from FN42la (Massachusetts) France is at about 55°.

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
* Squares **fade out** over the time you choose, 15 minutes by default, so the map shows
  where the band is open *now*.
* **Hover** a lit square to see who was heard there, with signal report, band, mode and
  how long ago. **Click** it to turn the antenna there, as usual.
* On the world map, a square too small to see at the current zoom is shown as a dot.
* **View ▸ Clear heard grid squares** empties the map.
* The status bar, bottom right, shows how many squares are lit, or *not listening* in red
  if the port could not be opened.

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

## Views

Choose a view from the **View** menu:

| View | Shortcut | What it is |
|---|---|---|
| **World (great-circle)** | `Ctrl+1` | Azimuthal-equidistant map centred on your station. Straight lines from the centre are beam headings. |
| **North America** | `Ctrl+2` | Regional map with US state and Canadian province borders and a Maidenhead grid. |
| **Western Europe** | `Ctrl+3` | Regional map of Europe with a Maidenhead grid. |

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
the whole region again.

**View ▸ Maidenhead grid** and **View ▸ State / province borders** switch those
layers on and off. **View ▸ Distance rings** applies to the world view.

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
