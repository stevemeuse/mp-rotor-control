"""Passwords for the callsign lookup services (QRZ.com, HamQTH).

They are kept in the system keyring through the `keyring` package: the Secret Service
(GNOME Keyring, KWallet) on Linux, the Keychain on macOS and the Credential Manager on
Windows. Without a usable keyring nothing is written to disk: a password typed in lives
in memory until the program exits, and the app asks for it again next time."""

from __future__ import annotations

SERVICE_PREFIX = "mp-rotor-control"

_session: dict[tuple[str, str], str] = {}      # (service, user) -> password, this run only

try:
    import keyring
    import keyring.errors
except Exception:              # not installed, or broken
    keyring = None


def _service(name: str) -> str:
    return f"{SERVICE_PREFIX}/{name}"


def keyring_available() -> bool:
    """A real keyring to store passwords in (not keyring's 'fail' or plaintext backends)."""
    if keyring is None:
        return False
    try:
        kr = keyring.get_keyring()
    except Exception:
        return False
    name = type(kr).__module__ + "." + type(kr).__name__
    return not any(bad in name.lower() for bad in ("fail", "null", "plaintext"))


def keyring_description() -> str:
    if keyring is None:
        return "No keyring support (install python3-keyring): passwords are asked for once per session."
    if not keyring_available():
        return "No system keyring found: passwords are asked for once per session."
    return "Passwords are kept in the system keyring."


def get_password(service: str, user: str) -> str | None:
    if not user:
        return None
    key = (service, user)
    if key in _session:
        return _session[key]
    if keyring_available():
        try:
            pw = keyring.get_password(_service(service), user)
        except Exception:
            pw = None
        if pw:
            _session[key] = pw
            return pw
    return None


def set_password(service: str, user: str, password: str) -> bool:
    """Remember a password: in the keyring if there is one (returns True), else for this run."""
    if not user:
        return False
    _session[(service, user)] = password
    if keyring_available():
        try:
            if password:
                keyring.set_password(_service(service), user, password)
            else:
                try:
                    keyring.delete_password(_service(service), user)
                except keyring.errors.PasswordDeleteError:
                    pass                    # there was none
            return True
        except Exception:
            return False
    return False


def forget_session(service: str, user: str):
    """Drop the in-memory copy, e.g. after the service said the password was wrong."""
    _session.pop((service, user), None)
