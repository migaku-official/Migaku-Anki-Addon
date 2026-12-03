"""
Pins the keys the add-on's existing routes can put in a response body.

Released Migaku cores decode these bodies strictly and fail on a key they do not know, which an older extension
reports as an add-on that is too old. So each module that builds those bodies may only use the keys it used in
release 0.6.6. The check reads every string key in a dict literal of the module, which covers the bodies and
also any other dict in it; a change to the set fails here and needs a decision, not a quick update.
New routes, which only newer cores call, live in other modules and are free to add keys.
"""

import ast
from pathlib import Path

connection = Path(__file__).parents[1] / "src" / "migaku_connection"

KEYS_AT_0_6_6 = {
    # /srs-check, /srs-import-info, /srs-sample-card, /srs-import
    "srs_import.py": {
        "backHtml", "cardCount", "cardId", "cardInfo", "cardTypes", "cards", "count", "deckName", "decks",
        "fields", "frontHtml", "id", "isMigaku", "name", "ok", "version",
    },
    # The cards /srs-import and /srs-sample-card return, and the requests the add-on makes.
    "srs_util.py": {
        "42", "Authorization", "ankiPreviousInterval", "ankiType", "ankiTypeId", "deckId", "dstIdx", "due",
        "fields", "first", "interval", "second", "srcIdx", "typeId",
    },
    # /receive
    "card_receiver.py": {"created", "error", "id", "success"},
    # /create
    "card_creator.py": {"data", "id", "msg"},
}


def dict_keys(path):
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Dict):
            found |= {key.value for key in node.keys if isinstance(key, ast.Constant) and isinstance(key.value, str)}
    return found


for module, expected in KEYS_AT_0_6_6.items():
    actual = dict_keys(connection / module)
    assert actual == expected, f"{module}: added {sorted(actual - expected)}, removed {sorted(expected - actual)}"

print("response_keys_test passed")
