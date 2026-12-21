"""``python3 -m rotor_control`` runs the GUI."""

import argparse

from . import __version__
from .settings_base import check_profile, set_profile

ap = argparse.ArgumentParser(
    prog="mp-rotor-control",
    description="Antenna rotor control through Hamlib, on great-circle and Maidenhead grid maps. "
                "The rotor, your grid square and everything else are set in Main > Setup.",
    epilog="See mp-rotor-control(1) and Help > User guide for more.")
ap.add_argument("--profile", type=check_profile, metavar="NAME",
                help="use the settings of profile NAME, to run a second copy for another rotor")
ap.add_argument("--version", action="version", version=f"mp-rotor-control {__version__}")
opts, _qt_args = ap.parse_known_args()   # anything else (Qt's own -style, -platform ...) goes to Qt
set_profile(opts.profile)                # before anything loads the settings

from .app import main  # noqa: E402

raise SystemExit(main())
