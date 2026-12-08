"""
Reads the Fill Deck messages the browser extension sends over the WebSocket.
"""

from .extension_refusal import ExtensionRefusal


def max_notes(data):
    """
    How many notes one run may fill, from a Migaku-Fill-Deck message, or None when the user may not fill decks.
    """
    value = data.get("maxNotes") if isinstance(data, dict) else None
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return None


def delivered_results(message):
    """
    The list of results in a Migaku-Deliver-Fill-Notes message, or an ExtensionRefusal when it holds an error code or
    no list.
    """
    if message.get("error"):
        return ExtensionRefusal(message["error"])
    payload = message.get("data")
    results = payload.get("results") if isinstance(payload, dict) else None
    if isinstance(results, list):
        return results
    return ExtensionRefusal("invalid_answer")
