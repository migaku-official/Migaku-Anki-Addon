"""
The tag that makes a note one of Migaku's own, `Migaku::card::<cardId>`, which every note made from a Migaku card has.

Anki stores a note's tags between spaces and compares them without case, so whoever looks for the tag in stored tags adds
both. The letters are matched in any case from a to z only, since other letters that fold to them, such as the Kelvin sign
for a k, are not equal to them in SQLite's LIKE.
"""

CARD_TAG_PREFIX = "Migaku::card::"
CARD_TAG_PATTERN = rf"{CARD_TAG_PREFIX}[0-9]+"
