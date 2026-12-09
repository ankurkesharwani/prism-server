"""Small helpers and exception types used across the package."""

import base64
import re
import socket
from xml.sax.saxutils import escape as _xml_escape


class NoSuchObject(Exception):
    """A player asked for a DLNA object ID that doesn't exist (UPnP error 701)."""


class ApiError(Exception):
    """A bad request to the web UI's JSON API (answered with HTTP 400 and this message)."""


def xml_text(value):
    """Escape a value for use as XML element text (& < >)."""
    return _xml_escape(str(value))


def xml_attr(value):
    """Escape a value for use inside a double-quoted XML attribute."""
    return _xml_escape(str(value), {'"': "&quot;"})


def normalize_tag(raw_tag):
    """The canonical form of a tag: lower case, single spaces, at most 64 characters."""
    return re.sub(r"\s+", " ", str(raw_tag)).strip().lower()[:64]


def b64e(text):
    """URL-safe base64 without padding: "Travel/Japan" -> "VHJhdmVsL0phcGFu"."""
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def b64d(encoded):
    """Undo b64e (adds the padding back first)."""
    return base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode()


def guess_ip():
    """This computer's LAN IP address (the one used to reach other machines).

    "Connecting" a UDP socket sends nothing; it only makes the OS pick the
    network interface it would use, whose address we then read back.
    """
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("10.255.255.255", 1))
        return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        probe.close()
