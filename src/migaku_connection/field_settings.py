"""
This add-on's Field Settings, as `/anki-decks` lists them, so an extension that uses Migaku's own Anki settings can
carry them over once: the line breaks in sentences and the regular expression substitutions, written as the user
entered them, in Python's syntax.
"""

from typing import Any, Callable


def listed(get: Callable[[str, Any], Any]) -> dict:
    """The settings `get(key, default)` reads from this add-on's config."""
    return {
        "fieldSettings": {
            "sentenceLineBreaks": {
                "remove": bool(get("remove_sentence_linebreaks", False)),
                "replacement": get("sentence_linebreak_replacement", "") or "",
            },
            "substitutions": [
                {
                    "fieldNames": list(rule.get("field_names", [])),
                    "pattern": rule.get("regex", ""),
                    "replacement": rule.get("replacement", ""),
                }
                for rule in get("field_regex", []) or []
            ],
        }
    }
