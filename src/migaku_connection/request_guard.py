"""
Decides which requests the add-on's local server answers.

The server reads and writes the user's collection, so it answers only this computer and Migaku's own clients:
- The Host header must name this computer, which stops websites from reaching the server through a domain they point at 127.0.0.1.
- A browser request must come from the Migaku extension, Migaku's web app, or a page served from this computer.
  An unpacked development build of the extension gets its own id, which a developer adds to extra_browser_extension_ids in the add-on config.
- A request with no Origin header comes from a program on this computer rather than a website, and is answered.
"""

from urllib.parse import urlsplit

LISTEN_ADDRESS = "127.0.0.1"

LOCAL_HOSTNAMES = {"localhost", "127.0.0.1", "::1"}

# The Chrome Web Store ids of the Migaku extension and its Early Access build.
EXTENSION_IDS = {
    "lkhiljgmbeecmljiogckofcalncmfnfo",
    "dmeppfcidcpcocleneopiblmpnbokhep",
}

WEB_APP_ORIGINS = {
    "https://study.migaku.com",
    "https://study.dev.migaku.com",
}


def is_local_host(host):
    """
    Returns whether a Host header value names this computer, with or without a port.
    """
    if not host:
        return False
    try:
        return urlsplit("//" + host).hostname in LOCAL_HOSTNAMES
    except ValueError:
        return False


def is_allowed_origin(origin, extra_browser_extension_ids=()):
    """
    Returns whether a browser Origin header value belongs to a Migaku client or a page served from this computer.
    """
    if origin in WEB_APP_ORIGINS:
        return True
    try:
        parts = urlsplit(origin)
    except ValueError:
        return False
    if parts.scheme == "chrome-extension":
        return parts.netloc in EXTENSION_IDS or parts.netloc in extra_browser_extension_ids
    if parts.scheme == "http":
        return parts.hostname in LOCAL_HOSTNAMES
    return False


def is_allowed_request(host, origin, extra_browser_extension_ids=()):
    """
    Returns whether the server answers a request with these Host and Origin header values.
    Pass None for a header the request did not send.
    """
    if not is_local_host(host):
        return False
    return origin is None or is_allowed_origin(origin, extra_browser_extension_ids)
