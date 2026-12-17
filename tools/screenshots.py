#!/usr/bin/env python3
"""Make the README screenshots (images/) in the Dark theme, offscreen: nothing opens on
the desktop. The rotor is Hamlib's dummy behind a private rotctld on a free port, so a
real rotctld is left alone. The heard squares are made up; the aurora oval is NOAA's
current forecast, downloaded while the script runs.

    python3 tools/screenshots.py [OUTDIR]       # default: images/  (also: make screenshots)

Takes about a minute: the dummy rotor turns at its own pace. The grey line is turned off
for the regional and zoomed maps, which it would darken at night.
"""

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="mp-shots-")   # not the real settings
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))

from PyQt6.QtCore import QEventLoop, QPointF, QRect, QTimer  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from rotor_control import geo  # noqa: E402
from rotor_control.app import APP_NAME, MainWindow  # noqa: E402
from rotor_control.settings import Settings  # noqa: E402
from rotor_control.setup_dialog import SetupDialog  # noqa: E402
from rotor_control.theme import ThemeManager  # noqa: E402
from rotor_control.wsjtx import Spot  # noqa: E402

SIZE = (980, 880)
STATION = "FN42la"
PRESETS = [["EU", 55], ["SA", 180], ["VK", 245]]
HEARD = [("K9AN", "EN52"), ("W4KW", "EM73"), ("N4PY", "FM06"), ("K3ZO", "FM18"), ("W8JY", "EN81"),
         ("KD0BQ", "EN34"), ("N5RZ", "EM10"), ("K4SV", "FM08"), ("W2AW", "FN20"), ("AA4VV", "EM84"),
         ("K0RF", "DM79"), ("W7RN", "DM09"), ("VE3NE", "FN03"), ("N8DE", "EN80"), ("WB9Z", "EN51"),
         ("K5ZD", "FN42"), ("KP4AA", "FK68"), ("EA8AH", "IL18"), ("CT1BOH", "IM58"), ("G4BUO", "IO91"),
         ("VE6SV", "DO33"), ("XE1XOE", "EK09"), ("N4ZZ", "EM90"), ("W5WMU", "EM20")]


def run(seconds: float) -> None:
    loop = QEventLoop()
    QTimer.singleShot(int(seconds * 1000), loop.quit)
    loop.exec()


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Shooter:
    def __init__(self, w: MainWindow, out: Path):
        self.w, self.out = w, out

    def toggle(self, prefix: str, on: bool) -> None:
        """Set a checkable View menu item, as a click would."""
        for menu in self.w.menuBar().actions():
            for a in menu.menu().actions():
                if a.isCheckable() and a.text().replace("&", "").startswith(prefix):
                    if a.isChecked() != on:
                        a.trigger()
                    return
        raise SystemExit(f"no menu item {prefix!r}")

    def aim(self, grid: str, wait: float) -> None:
        """Turn to a grid square and wait for the dummy rotor to get there."""
        w = self.w
        w.grid_box.setText(grid)
        w.turn_to_grid()
        for _ in range(int(wait / 0.5)):
            run(0.5)
            off = ((w.world.rotor_az or 0) - (w.world.target_bearing or 0) + 180) % 360 - 180
            if abs(off) < 1.5:
                break
        run(1.2)

    def shot(self, name: str, widget=None) -> None:
        widget = widget or self.w
        run(0.6)
        widget.grab().save(str(self.out / name))
        print(f"{self.out / name}  {widget.width()}x{widget.height()}")


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "images"
    out.mkdir(parents=True, exist_ok=True)
    port = free_port()
    rotctld = subprocess.Popen(["rotctld", "-m", "1", "-T", "127.0.0.1", "-t", str(port)],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(0.8)
        app = QApplication(sys.argv)
        app.setApplicationDisplayName(APP_NAME)
        s = Settings(grid=STATION, units="mi", connection="network", net_host="localhost", net_port=port,
                     theme="dark", view="world", auto_connect=True, wsjtx_enabled=True,
                     wsjtx_port=free_port(), heard_fade_min=30, presets_json=json.dumps(PRESETS))
        s.save()
        theme = ThemeManager(app)
        theme.set_mode("dark")
        w = MainWindow(theme)
        w.show()
        w.resize(*SIZE)
        shots(Shooter(w, out))
        w.rotor.stop()
        w.close()
        run(0.5)
    finally:
        rotctld.terminate()
        rotctld.wait(3)
    return 0


def shots(sh: Shooter) -> None:
    w = sh.w
    run(2)
    # 1. world view with the grey line: the long way round to the south
    sh.aim("OC53fb", 60)
    sh.shot("1.great-circle-with-grayline.png")

    # 2-3. North America, without and with the Maidenhead grid, zoomed in on the north-east
    sh.aim("FM07gp", 30)
    w.show_view("north_america")
    run(0.5)
    na = w.map
    lat0, lon0 = geo.grid_to_latlon(STATION)
    sh.toggle("Grey line", False)
    sh.toggle("Maidenhead grid", False)
    na.restore_view_state({"fitted": False, "ppd": 67.0, "clat": 39.6, "clon": -75.6})
    sh.shot("2.regional-view-no-grids.png")
    sh.toggle("Maidenhead grid", True)
    sh.shot("3.regional-with-grids.png")

    # 4. zoomed right in: the sub-squares round the station
    na.restore_view_state({"fitted": False, "ppd": 560.0, "clat": 41.95, "clon": -71.55})
    sh.shot("4.zoom-mode.png")

    # 5. the preset buttons, cropped from the regional view with the station beside them
    sh.toggle("Maidenhead grid", False)
    ppd = 30.0
    want = QPointF(w.width() - 432 + 285, w.height() - 22 - 441 + 205)   # the station's place in the crop
    state = {"fitted": False, "ppd": ppd, "clat": lat0, "clon": lon0}
    for _ in range(3):
        na.restore_view_state(state)
        run(0.3)
        at = na.to_screen(lat0, lon0)
        state["clon"] -= (want.x() - at.x()) / (ppd * na.kx)
        state["clat"] += (want.y() - at.y()) / ppd
    na.restore_view_state(state)
    run(0.8)
    img = w.grab()
    img.copy(QRect(img.width() - 432, img.height() - 441 - 22, 432, 441)).save(str(sh.out / "5.Presets.png"))
    print(f"{sh.out / '5.Presets.png'}  432x441")
    sh.toggle("Maidenhead grid", True)

    # 6. Setup, Presets page
    dlg = SetupDialog(w.settings, w, current_heading=w.world.rotor_az)
    dlg.tabs.setCurrentIndex(1)
    dlg.show()
    sh.shot("6.Preset-setup.png", dlg)
    dlg.reject()

    # 7. squares heard on WSJT-X in the last half hour, on the world view zoomed in
    now = time.time()
    for i, (call, grid) in enumerate(HEARD):
        w.heard.add(Spot(call, grid, -12 + i % 9, "FT8", "20m", i % 4 == 0, now - 40 * i))
    w.show_view("world")
    run(0.5)
    for v in w.views:
        v.set_heard(w.heard)
    w._refresh_heard()
    w.world.restore_view_state({"range": 1.05})
    sh.shot("7.wsjt-highlights.png")

    # 8. NOAA's aurora forecast and the grey line, whole world
    w.world.reset_zoom()
    sh.toggle("Grey line", True)
    sh.toggle("Aurora", True)
    for _ in range(60):
        run(0.5)
        if w.aurora.latest is not None:
            break
    else:
        print("The aurora forecast didn't download: 8.aurora-and-grayline.png has no oval")
    run(1.5)
    sh.shot("8.aurora-and-grayline.png")
    sh.toggle("Aurora", False)


if __name__ == "__main__":
    sys.exit(main())
