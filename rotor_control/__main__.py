import sys

from . import __version__

if "--version" in sys.argv[1:]:
    print(f"mp-rotor-control {__version__}")
    raise SystemExit(0)

from .app import main  # noqa: E402

raise SystemExit(main())
