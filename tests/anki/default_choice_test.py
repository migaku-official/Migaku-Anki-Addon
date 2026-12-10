"""
Checks which deck and note type Migaku's card creator is told to start from, against a real collection.
Needs Anki's Python package: run it with a Python that has `anki` installed, for example
`pip install anki==26.9.4`, then `python tests/anki/default_choice_test.py`.
"""

import importlib
import json
import os
import sys
import tempfile
import types
from pathlib import Path

from anki.collection import Collection

root = Path(__file__).parents[2]
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
sys.modules["addon"] = addon
default_choice = importlib.import_module("addon.default_choice").default_choice

col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
basic = col.models.by_name("Basic")


def note_type(name, fields):
    model = col.models.new(name)
    for field in fields:
        col.models.add_field(model, col.models.new_field(field))
    template = col.models.new_template("Card 1")
    template["qfmt"] = "{{" + fields[0] + "}}"
    template["afmt"] = "{{FrontSide}}"
    col.models.add_template(model, template)
    col.models.add(model)
    return model["id"]


migaku = note_type("Migaku Japanese", ["Sentence", "Target Word", "Notes"])
# A copy of a Migaku note type under the user's own name still has the fields only Migaku's layout uses.
renamed = note_type("My mining cards", ["Sentence", "Target Word", "Is Vocabulary Card", "Is Audio Card"])
mining = col.decks.id("Mining")


def choice(deck_id, note_type_id):
    result = default_choice(col, deck_id, note_type_id)
    json.dumps(result)
    return result["defaultDeckId"], result["defaultNoteTypeId"]


assert choice(mining, migaku) == (mining, migaku)
assert choice(mining, renamed) == (mining, renamed)
# The add-on keeps ids as numbers, but reads them back with int(), so a string id still counts.
assert choice(str(mining), str(migaku)) == (mining, migaku)

# Basic is what Anki last used for most new users, not a sign of where their Migaku cards go.
assert choice(mining, basic["id"]) == (None, None)

# After the user deletes their Migaku deck, the add-on falls back to the Default deck, which most collections keep
# empty and Anki hides, so it is no sign of where Migaku cards go until it holds a card.
DEFAULT_DECK = 1
assert choice(DEFAULT_DECK, migaku) == (None, None)
in_default = col.new_note(basic)
in_default["Front"] = "既定"
col.add_note(in_default, DEFAULT_DECK)
assert choice(DEFAULT_DECK, migaku) == (DEFAULT_DECK, migaku)

note = col.new_note(basic)
note["Front"] = "学ぶ"
col.add_note(note, mining)
filtered_deck = col.sched.get_or_create_filtered_deck(0)
filtered_deck.name = "Filtered"
filtered_deck.config.search_terms[0].search = "deck:Mining"
col.sched.add_or_update_filtered_deck(filtered_deck)
filtered = col.decks.id_for_name("Filtered")
assert filtered and col.decks.is_filtered(filtered)
# Deleted last, since Anki can give a deck or note type made just after a deletion the deleted one's id
gone = col.decks.id("Gone")
gone_type = note_type("Migaku Spanish", ["Sentence", "Target Word"])
col.decks.remove([gone])
col.models.remove(gone_type)
assert col.decks.get(gone, default=False) is None and col.models.get(gone_type) is None
for deck_id, note_type_id in [
    (gone, migaku),
    (filtered, migaku),
    (mining, gone_type),
    (None, None),
    (mining, None),
    (None, migaku),
    ("not an id", migaku),
]:
    assert choice(deck_id, note_type_id) == (None, None), (deck_id, note_type_id)

print("default_choice_test passed")
