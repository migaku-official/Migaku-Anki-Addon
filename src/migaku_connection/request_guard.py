"""
Decides which requests the add-on's local server answers.

The server reads and writes the user's collection, so it answers only this computer and Migaku's own clients:
- The Host header must name this computer, which stops websites from reaching the server through a domain they point at 127.0.0.1.
- A browser request must come from the Migaku extension, Migaku's web app or a test deploy of it, or a page served from this computer.
  Anki's own pages, such as a card, are left out. Nothing on them uses this server.
  An unpacked development build of the extension gets its own id, which a developer adds to extra_browser_extension_ids in the add-on config.
- A request with no Origin header is answered. Programs on this computer send none, and browsers leave it out only on plain GET
  requests such as an image tag, whose response a website cannot read.
"""

import re
from typing import Iterable, Optional
from urllib.parse import urlsplit

LISTEN_ADDRESS = "127.0.0.1"

LOCAL_HOSTNAMES = {"localhost", "127.0.0.1", "::1"}

EXTENSION_SCHEME = "chrome-extension"

# The Chrome Web Store ids of the Migaku extension and its Early Access build.
EXTENSION_IDS = {
    "lkhiljgmbeecmljiogckofcalncmfnfo",
    "dmeppfcidcpcocleneopiblmpnbokhep",
}

WEB_APP_ORIGINS = {
    "https://study.migaku.com",
    "https://study.dev.migaku.com",
    "https://migaku-study-develop.netlify.app",
}

# The other deploys of the web app's develop site: previews (deploy-preview-1430--migaku-study-develop.netlify.app),
# branch deploys and each deploy's own address. Netlify puts "--" between the deploy and the site it belongs to.
WEB_APP_DEPLOY_ORIGIN = re.compile(r"https://[a-z0-9-]+--migaku-study-develop\.netlify\.app")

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
    if origin in WEB_APP_ORIGINS or WEB_APP_DEPLOY_ORIGIN.fullmatch(origin):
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
