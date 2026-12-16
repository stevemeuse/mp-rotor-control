"""``python3 -m rotor_control`` runs the GUI."""

import argparse

from . import __version__

ap = argparse.ArgumentParser(
    prog="mp-rotor-control",
    description="Antenna rotor control through Hamlib, on great-circle and Maidenhead grid maps. "
                "The rotor, your grid square and everything else are set in Main > Setup.",
    epilog="See mp-rotor-control(1) and Help > User guide for more.")
ap.add_argument("--version", action="version", version=f"mp-rotor-control {__version__}")
ap.parse_known_args()                # anything else (Qt's own -style, -platform ...) goes to Qt

from .app import main  # noqa: E402

raise SystemExit(main())
