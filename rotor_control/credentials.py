# Vendored from mp-common 0.3.1 (sha256 ad2a51e2e557acda): edit it there, then run `make sync-common`.
"""Passwords kept in the system keyring, for the services an MP program logs in to.

The `keyring` package (python3-keyring, a *Recommends*) reaches the Secret Service
(GNOME Keyring, KWallet) on Linux, the Keychain on macOS and the Credential Manager on
Windows. Without a usable keyring nothing is written to disk: a password typed in lives
in memory until the program exits, and the app asks for it again next time.

Each app makes one ``Credentials`` with its name; entries go in the keyring under
``<app>/<service>`` (``mp-rotor-control/qrz``, ``mp-chat/on4kst``), one per user:

    PASSWORDS = Credentials("mp-noun-noun")
    PASSWORDS.set_password("qrz", "N1JFU", "secret")
    PASSWORDS.get_password("qrz", "N1JFU")          # -> "secret"

Tests set ``credentials.keyring = None`` so they never touch the real keyring.
"""

from __future__ import annotations

try:
    import keyring
    import keyring.errors
except Exception:              # not installed, or broken
    keyring = None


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
    """One sentence for a Setup dialog: where passwords go."""
    if keyring is None:
        return "No keyring support (install python3-keyring): passwords are asked for once per session."
    if not keyring_available():
        return "No system keyring found: passwords are asked for once per session."
    return "Passwords are kept in the system keyring."


class Credentials:
    """Passwords for one app: the keyring when there is one, plus a copy in memory for this
    run (so the keyring is asked once, and a password still works without a keyring)."""

    def __init__(self, app: str):
        if not app:
            raise ValueError("Credentials needs the app's name, e.g. 'mp-rig-display'")
        self.app = app
        self._session: dict[tuple[str, str], str] = {}     # (service, user) -> password

    def keyring_service(self, service: str) -> str:
        return f"{self.app}/{service}"

    def get_password(self, service: str, user: str) -> str | None:
        if not user:
            return None
        key = (service, user)
        if key in self._session:
            return self._session[key]
        if keyring_available():
            try:
                pw = keyring.get_password(self.keyring_service(service), user)
            except Exception:
                pw = None
            if pw:
                self._session[key] = pw
                return pw
        return None

    def set_password(self, service: str, user: str, password: str) -> bool:
        """Remember a password: in the keyring if there is one (returns True), else for this
        run only. An empty password removes the keyring entry."""
        if not user:
            return False
        self._session[(service, user)] = password
        if not keyring_available():
            return False
        try:
            if password:
                keyring.set_password(self.keyring_service(service), user, password)
            else:
                try:
                    keyring.delete_password(self.keyring_service(service), user)
                except keyring.errors.PasswordDeleteError:
                    pass                    # there was none
            return True
        except Exception:
            return False

    def forget_session(self, service: str, user: str) -> None:
        """Drop the in-memory copy, e.g. after the service said the password was wrong, so
        the next get_password asks the keyring (or the user) again."""
        self._session.pop((service, user), None)
