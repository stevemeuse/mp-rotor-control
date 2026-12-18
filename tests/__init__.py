"""Every test module imports this package first: offscreen Qt, and a throwaway config
folder so no test can read or overwrite the user's real ~/.config/mp-rotor-control, and no
keyring: passwords live in memory only."""

import atexit
import os
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# Offscreen on macOS, switching back to the native "macos" widget style segfaults (it
# draws through Cocoa, which offscreen doesn't set up), so tests there use Fusion.
if sys.platform == "darwin":
    os.environ.setdefault("QT_STYLE_OVERRIDE", "Fusion")
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="mp-rotor-control-test-")
atexit.register(shutil.rmtree, os.environ["XDG_CONFIG_HOME"], True)

from rotor_control import credentials  # noqa: E402

credentials.keyring = None
