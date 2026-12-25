"""
Decides which requests the add-on's local server answers.

The server reads and writes the user's collection, so it answers only this computer and Migaku's own clients:
- The Host header must name this computer, which stops websites from reaching the server through a domain they point at 127.0.0.1.
- A browser request must come from the Migaku extension, Migaku's web app, or a page served from this computer.
  Anki's own pages, such as a card, are left out. Nothing on them uses this server.
  An unpacked development build of the extension gets its own id, which a developer adds to extra_browser_extension_ids in the add-on config.
- A request with no Origin header is answered. Programs on this computer send none, and browsers leave it out only on plain GET
  requests such as an image tag, whose response a website cannot read.
"""

import logging
import re
from typing import Iterable, Optional
from urllib.parse import urlsplit

logger = logging.getLogger("migaku.connection")

LISTEN_ADDRESS = "127.0.0.1"

LOCAL_HOSTNAMES = {"localhost", "127.0.0.1", "::1"}

EXTENSION_SCHEME = "chrome-extension"

# The Chrome Web Store ids of the Migaku extension and its Early Access build.
EXTENSION_IDS = {
    "lkhiljgmbeecmljiogckofcalncmfnfo",
    "dmeppfcidcpcocleneopiblmpnbokhep",
}

EXTENSION_ID_RE = re.compile(r"[a-p]{32}")

WEB_APP_ORIGINS = {
    "https://study.migaku.com",
    "https://study.dev.migaku.com",
}

CONFIG_KEY = "extra_browser_extension_ids"


def refusal(host, origin, extra_extension_ids: Iterable[str] = (), anki_port: Optional[int] = None) -> Optional[str]:
    """
    Returns why the server refuses a request with these Host and Origin header values, or None when it answers it.
    Pass None for a header the request did not send. `anki_port` is the port Anki serves its own pages from.
    """
    if not is_local_host(host):
        return "Refused: the Host header does not name this computer."
    if origin is not None and is_anki_page(origin, anki_port):
        return f"Refused: {origin} is Anki's own page."
    if origin is None or is_allowed_origin(origin, extra_extension_ids):
        return None
    if origin.startswith(EXTENSION_SCHEME + "://"):
        return (
            f"Refused: {origin} is not a Migaku extension. "
            f"To use a development build, add its id to {CONFIG_KEY} in the add-on config and restart Anki."
        )
    return f"Refused: {origin} is not a Migaku app."


def is_local_host(host) -> bool:
    """
    Returns whether a Host header value names this computer, with or without a port.
    """
    if not host:
        return False
    try:
        return urlsplit("//" + host).hostname in LOCAL_HOSTNAMES
    except ValueError:
        return False


def is_anki_page(origin, anki_port: Optional[int]) -> bool:
    """
    Returns whether a browser Origin header value belongs to a page Anki shows in its own windows, such as a card.
    """
    try:
        parts = urlsplit(origin)
        return parts.port is not None and parts.port == anki_port and parts.hostname in LOCAL_HOSTNAMES
    except ValueError:
        return False


def is_allowed_origin(origin, extra_extension_ids: Iterable[str] = ()) -> bool:
    """
    Returns whether a browser Origin header value belongs to a Migaku client or a page served from this computer.
    """
    if origin in WEB_APP_ORIGINS:
        return True
    try:
        parts = urlsplit(origin)
    except ValueError:
        return False
    if parts.scheme == EXTENSION_SCHEME:
        return parts.netloc in EXTENSION_IDS or parts.netloc in extra_extension_ids
    if parts.scheme == "http":
        return parts.hostname in LOCAL_HOSTNAMES
    return False


def extension_ids_from_config(value) -> frozenset:
    """
    Reads the extension ids a developer listed in the add-on config, as bare lower-case ids.
    An entry may also be written as a full chrome-extension:// origin. Anything else is ignored with a warning.
    """
    if not isinstance(value, list):
        logger.warning(f"Ignoring {CONFIG_KEY}: it must be a list of extension ids.")
        return frozenset()

    prefix = EXTENSION_SCHEME + "://"
    ids = set()
    for entry in value:
        extension_id = entry.strip().lower() if isinstance(entry, str) else ""
        if extension_id.startswith(prefix):
            extension_id = extension_id[len(prefix) :].rstrip("/")
        if EXTENSION_ID_RE.fullmatch(extension_id):
            ids.add(extension_id)
        else:
            logger.warning(f"Ignoring {entry!r} in {CONFIG_KEY}: it is not an extension id.")
    return frozenset(ids)
