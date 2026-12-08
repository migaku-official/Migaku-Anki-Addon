"""
Picks and fills the notes of a Fill Deck run on a real collection, with the extension's answers written by hand.
Needs Anki's Python package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `python tests/anki/fill_deck_test.py`.
"""

import base64
import importlib
import os
import sys
import tempfile
import types
from pathlib import Path

root = Path(__file__).parents[2]
sys.path.insert(0, str(root / "src" / "lib" / "shared"))

from anki.collection import Collection

# Load the module without the package __init__ files, which need Anki's main window.
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
fill_deck = types.ModuleType("addon.fill_deck")
fill_deck.__path__ = [str(root / "src" / "fill_deck")]
connection = types.ModuleType("addon.migaku_connection")
connection.__path__ = [str(root / "src" / "migaku_connection")]
sys.modules.update({"addon": addon, "addon.fill_deck": fill_deck, "addon.migaku_connection": connection})
notes = importlib.import_module("addon.fill_deck.notes")
languages = importlib.import_module("addon.languages")
BRACKETS = languages.Language._remove_syntax_brackets
JAPANESE = languages.Languages["ja"].remove_syntax
WORD = notes.Source("Word", "es", BRACKETS)
Targets = notes.Targets


def new_collection():
    col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
    note_type = col.models.new("Vocab")
    for name in ("Word", "Audio", "Meaning", "Notes"):
        col.models.add_field(note_type, col.models.new_field(name))
    template = col.models.new_template("Card 1")
    template["qfmt"] = "{{Word}}"
    template["afmt"] = "{{Meaning}}"
    col.models.add_template(note_type, template)
    col.models.add(note_type)
    return col, col.models.by_name("Vocab")


def add(col, note_type, deck_id, **fields):
    note = col.new_note(note_type)
    for name, value in fields.items():
        note[name] = value
    col.add_note(note, deck_id)
    return note.id


ALL = Targets(audio="Audio", definitions="Meaning", ai_notes="Notes")


def write(col, results, targets, note_ids=None):
    """
    Writes results for the items request_items gives for `note_ids`, as a run does with each batch.
    """
    if note_ids is None:
        note_ids = [int(result["noteId"]) for result in results]
    asked = notes.request_items(col, note_ids, WORD, targets)
    return store_and_write(col, results, targets, asked)


def store_and_write(col, results, targets, asked):
    """
    What a run does with an answer: store its audio, then write it.
    """
    notes.store_audio(results, lambda name, data: stored.append((name, data)) or col.media.write_data(name, data))
    return notes.write_results(col, results, targets, asked, WORD, UNDO)


UNDO = "Fill Deck with Migaku"
# The audio files handed to the shared audio path, as (name, bytes).
stored = []


def test_plain_text_takes_the_language_syntax_out():
    assert notes.plain_text("<b>食[た]べる</b>&amp;[sound:x.mp3]<br>more", BRACKETS) == "食べる& more"
    # Migaku's Japanese syntax puts spaces between words, which the sentence itself does not have.
    assert notes.plain_text("私[わたし]は 日本語[にほんご]を 勉強[べんきょう]しています", JAPANESE) == "私は日本語を勉強しています"
    assert notes.plain_text("<b>食[た]べる[;h]</b> 物[もの]<br>", JAPANESE) == "食べる物"


def test_a_japanese_note_is_asked_about_without_its_syntax():
    col, vocab = new_collection()
    deck = col.decks.id("Deck")
    note_id = add(col, vocab, deck, Word="私[わたし]は 学生[がくせい]です")
    source = notes.Source("Word", "ja", JAPANESE)
    assert notes.request_items(col, [note_id], source, ALL)[0]["text"] == "私は学生です"


def test_plan_takes_notes_with_an_empty_target_in_order_up_to_the_cap():
    col, vocab = new_collection()
    deck = col.decks.id("Japanese")
    child = col.decks.id("Japanese::Verbs")
    other = col.decks.id("Other")
    full = add(col, vocab, deck, Word="a", Audio="[sound:a.mp3]", Meaning="m", Notes="n")
    first = add(col, vocab, deck, Word="b", Audio="[sound:b.mp3]", Meaning="", Notes="n")
    no_source = add(col, vocab, deck, Word="<br>", Audio="", Meaning="", Notes="")
    second = add(col, vocab, child, Word="c")
    third = add(col, vocab, deck, Word="d")
    add(col, vocab, other, Word="e")

    plan = notes.plan(col, deck, vocab["id"], WORD, ALL, 2)
    assert plan.note_ids == [first, second], plan
    assert plan.total == 3
    assert full not in plan.note_ids and no_source not in plan.note_ids

    # A note type with only the source filled is planned for every kind the user picked, and only those.
    only_audio = notes.plan(col, deck, vocab["id"], WORD, Targets(audio="Audio"), 50)
    assert only_audio.note_ids == [second, third]
    items = notes.request_items(col, [first, second], WORD, ALL)
    assert items == [
        {"noteId": str(first), "text": "b", "kinds": ["definitions"]},
        {"noteId": str(second), "text": "c", "kinds": ["audio", "definitions", "aiNotes"]},
    ]


def test_write_fills_only_empty_fields_and_writes_audio():
    col, vocab = new_collection()
    deck = col.decks.id("Deck")
    note_id = add(col, vocab, deck, Word="猫", Meaning="")
    asked = notes.request_items(col, [note_id], WORD, ALL)
    assert asked[0]["kinds"] == ["audio", "definitions", "aiNotes"]
    # The user writes in a field after the request went out, while the run waits for the extension.
    edited = col.get_note(note_id)
    edited["Notes"] = "mine"
    col.update_note(edited)

    audio = base64.b64encode(b"ID3 fake mp3").decode()
    written = store_and_write(
        col,
        [{"noteId": str(note_id), "audio": {"fileName": "migaku-neko-1.mp3", "data": audio}, "definitions": "cat",
          "aiNotes": "AI text"}],
        ALL,
        asked,
    )
    note = col.get_note(note_id)
    assert note["Audio"] == "[sound:migaku-neko-1.mp3]"
    assert written.unused_audio == []
    assert note["Meaning"] == "cat"
    assert note["Notes"] == "mine"
    assert written.filled == 1 and written.nothing_found == 0
    with open(os.path.join(col.media.dir(), "migaku-neko-1.mp3"), "rb") as file:
        assert file.read() == b"ID3 fake mp3"


def test_write_ignores_bad_answers():
    col, vocab = new_collection()
    stored.clear()
    deck = col.decks.id("Deck")
    bad_answers = [
        {"audio": {"fileName": "migaku-../escape.mp3", "data": "AAAA"}},
        {"audio": {"fileName": "migaku-ok.mp3", "data": "not base64!"}},
        {"audio": {"fileName": "migaku-ok.mp3", "data": "é"}},
        # Lenient base64 would read this as three zero bytes.
        {"audio": {"fileName": "migaku-ok.mp3", "data": "AAAA!"}},
        {"audio": {"fileName": "migaku-empty.mp3", "data": ""}},
        {"audio": {"fileName": "no-prefix.mp3", "data": "AAAA"}},
        {"audio": {"fileName": "migaku-a.mp3.sh", "data": "AAAA"}},
        {"audio": "not a file"},
        {"definitions": 5},
    ]
    note_ids = [add(col, vocab, deck, Word=f"x{index}") for index in range(len(bad_answers))]
    results = ["not a result", {"noteId": "not a number"}, {"noteId": "123456"}]
    results += [{"noteId": str(note_id), **answer} for note_id, answer in zip(note_ids, bad_answers)]
    written = write(col, results, Targets(audio="Audio", definitions="Meaning"), note_ids)
    for note_id in note_ids:
        note = col.get_note(note_id)
        assert note["Audio"] == "" and note["Meaning"] == "", note_id
    assert written.filled == 0
    assert not os.path.exists(os.path.join(col.media.dir(), "..", "escape.mp3"))
    assert stored == []


def test_nothing_found_is_not_asked_again():
    col, vocab = new_collection()
    deck = col.decks.id("Deck")
    unknown = add(col, vocab, deck, Word="zzz")
    known = add(col, vocab, deck, Word="dog")
    targets = Targets(definitions="Meaning", ai_notes="Notes")

    written = write(
        col,
        [
            {"noteId": str(unknown), "definitions": None, "aiNotes": "AI"},
            {"noteId": str(known), "definitions": "", "aiNotes": None},
        ],
        targets,
    )
    assert written.filled == 1 and written.nothing_found == 1

    # The kinds Migaku found nothing for are not asked again; the note with nothing left drops out.
    assert notes.request_items(col, [unknown, known], WORD, targets) == []
    assert notes.plan(col, deck, vocab["id"], WORD, targets, 50).note_ids == []
    # Another kind for the same notes is still planned.
    assert notes.plan(col, deck, vocab["id"], WORD, Targets(audio="Audio"), 50).note_ids == [unknown, known]


def test_a_kind_the_answer_leaves_out_is_not_remembered():
    col, vocab = new_collection()
    deck = col.decks.id("Deck")
    note_id = add(col, vocab, deck, Word="x")
    write(col, [{"noteId": str(note_id), "definitions": "d"}], ALL)
    assert notes.request_items(col, [note_id], WORD, ALL)[0]["kinds"] == ["audio", "aiNotes"]


def test_a_field_an_editor_left_markup_in_counts_as_empty():
    col, vocab = new_collection()
    deck = col.decks.id("Deck")
    cleared = add(col, vocab, deck, Word="x", Meaning="<br>", Notes="<div><br></div>")
    styled = add(col, vocab, deck, Word="y", Meaning='<span style="color: red"></span>', Notes="<u></u>")
    targets = Targets(definitions="Meaning", ai_notes="Notes")
    assert notes.plan(col, deck, vocab["id"], WORD, targets, 50).note_ids == [cleared]
    write(col, [{"noteId": str(cleared), "definitions": "d", "aiNotes": "a"}], targets)
    assert col.get_note(cleared)["Meaning"] == "d"
    assert col.get_note(cleared)["Notes"] == "a"
    assert col.get_note(styled)["Meaning"] == '<span style="color: red"></span>'
    assert col.get_note(styled)["Notes"] == "<u></u>"


def test_audio_that_cannot_be_stored_is_left_out_and_the_rest_is_written():
    col, vocab = new_collection()
    deck = col.decks.id("Deck")
    failed = add(col, vocab, deck, Word="failed")
    refused = add(col, vocab, deck, Word="refused")
    audio = {"fileName": "migaku-a.mp3", "data": base64.b64encode(b"ID3").decode()}
    results = [
        {"noteId": str(failed), "audio": dict(audio), "definitions": "d1"},
        {"noteId": str(refused), "audio": dict(audio), "definitions": "d2"},
    ]

    def store(name, data):
        if len(stored_calls) == 0:
            stored_calls.append(name)
            raise RuntimeError("Audio conversion failed.")
        stored_calls.append(name)
        return None

    stored_calls = []
    asked = notes.request_items(col, [failed, refused], WORD, ALL)
    notes.store_audio(results, store)
    assert all("audio" not in result for result in results)
    written = notes.write_results(col, results, ALL, asked, WORD, UNDO)
    assert written.filled == 2
    for note_id, definition in ((failed, "d1"), (refused, "d2")):
        note = col.get_note(note_id)
        assert note["Meaning"] == definition and note["Audio"] == ""
    # Left out, not remembered: the next run asks for the audio again, with the AI notes these answers lacked.
    assert [item["kinds"] for item in notes.request_items(col, [failed, refused], WORD, ALL)] == [
        ["audio", "aiNotes"]
    ] * 2


def test_a_note_whose_word_changed_while_its_batch_was_out_is_skipped():
    col, vocab = new_collection()
    deck = col.decks.id("Deck")
    note_id = add(col, vocab, deck, Word="old")
    asked = notes.request_items(col, [note_id], WORD, ALL)
    note = col.get_note(note_id)
    note["Word"] = "new"
    col.update_note(note)
    written = store_and_write(col, [{"noteId": str(note_id), "definitions": "of old", "aiNotes": None}], ALL, asked)
    assert written.filled == 0 and written.nothing_found == 0
    assert col.get_note(note_id)["Meaning"] == ""
    assert notes.request_items(col, [note_id], WORD, ALL)[0]["kinds"] == ["audio", "definitions", "aiNotes"]


def test_an_answer_of_only_markup_is_not_written():
    col, vocab = new_collection()
    deck = col.decks.id("Deck")
    note_id = add(col, vocab, deck, Word="x")
    written = write(col, [{"noteId": str(note_id), "definitions": "<br>", "aiNotes": "<div></div>"}], ALL)
    assert written.filled == 0 and written.nothing_found == 1
    assert col.get_note(note_id)["Meaning"] == ""


def test_audio_no_field_took_is_reported_unused():
    col, vocab = new_collection()
    deck = col.decks.id("Deck")
    note_id = add(col, vocab, deck, Word="x")
    asked = notes.request_items(col, [note_id], WORD, ALL)
    note = col.get_note(note_id)
    note["Audio"] = "[sound:mine.mp3]"
    col.update_note(note)
    audio = {"fileName": "migaku-late.mp3", "data": base64.b64encode(b"ID3").decode()}
    written = store_and_write(col, [{"noteId": str(note_id), "audio": audio, "definitions": "d"}], ALL, asked)
    assert written.unused_audio == ["migaku-late.mp3"]
    assert col.get_note(note_id)["Audio"] == "[sound:mine.mp3]"


def test_nothing_found_in_one_language_is_asked_again_in_another():
    col, vocab = new_collection()
    deck = col.decks.id("Deck")
    note_id = add(col, vocab, deck, Word="사과")
    korean = notes.Source("Word", "ko", BRACKETS)
    japanese = notes.Source("Word", "ja", JAPANESE)
    targets = Targets(definitions="Meaning")
    asked = notes.request_items(col, [note_id], korean, targets)
    notes.write_results(col, [{"noteId": str(note_id), "definitions": None}], targets, asked, korean, UNDO)
    assert notes.request_items(col, [note_id], korean, targets) == []
    assert notes.request_items(col, [note_id], japanese, targets)[0]["kinds"] == ["definitions"]


def test_a_note_deleted_while_its_batch_was_out_leaves_the_rest_written():
    col, vocab = new_collection()
    deck = col.decks.id("Deck")
    deleted = add(col, vocab, deck, Word="gone")
    kept = add(col, vocab, deck, Word="kept")
    targets = Targets(definitions="Meaning")
    asked = notes.request_items(col, [deleted, kept], WORD, targets)
    col.remove_notes([deleted])
    written = notes.write_results(
        col,
        [{"noteId": str(deleted), "definitions": "d1"}, {"noteId": str(kept), "definitions": "d2"}],
        targets,
        asked,
        WORD,
        UNDO,
    )
    assert written.filled == 1
    assert col.get_note(kept)["Meaning"] == "d2"


def test_the_nothing_found_memory_is_written_only_when_it_changes():
    col, vocab = new_collection()
    deck = col.decks.id("Deck")
    note_id = add(col, vocab, deck, Word="x")
    write(col, [{"noteId": str(note_id), "definitions": "d"}], Targets(definitions="Meaning"))
    assert col.get_config(notes.NOTHING_FOUND_KEY, None) is None


def test_audio_that_cannot_be_read_is_remembered_as_nothing_found():
    col, vocab = new_collection()
    deck = col.decks.id("Deck")
    note_id = add(col, vocab, deck, Word="x")
    targets = Targets(audio="Audio")
    written = write(col, [{"noteId": str(note_id), "audio": {"fileName": "migaku-x.mp3", "data": "not base64!"}}], targets)
    assert written.nothing_found == 1
    assert notes.request_items(col, [note_id], WORD, targets) == []


def test_each_write_is_its_own_undo_step_and_takes_nothing_else_back():
    col, vocab = new_collection()
    deck = col.decks.id("Deck")
    first = add(col, vocab, deck, Word="x")
    second = add(col, vocab, deck, Word="y")
    write(col, [{"noteId": str(first), "definitions": "d1"}], ALL)
    # A card the user adds between two batches.
    theirs = add(col, vocab, deck, Word="theirs")
    write(col, [{"noteId": str(second), "definitions": "d2"}], ALL)

    assert col.undo_status().undo == UNDO
    col.undo()
    assert col.get_note(second)["Meaning"] == ""
    assert col.get_note(first)["Meaning"] == "d1"
    assert col.get_note(theirs)["Word"] == "theirs"


def test_a_write_with_nothing_to_write_adds_no_undo_step():
    col, vocab = new_collection()
    deck = col.decks.id("Deck")
    note_id = add(col, vocab, deck, Word="x")
    before = col.undo_status().undo
    written = write(col, [{"noteId": str(note_id), "definitions": None}], ALL)
    assert written.changes is None
    assert col.undo_status().undo == before


def test_nothing_found_forgets_deleted_notes():
    col, vocab = new_collection()
    deck = col.decks.id("Deck")
    kept = add(col, vocab, deck, Word="kept")
    deleted = add(col, vocab, deck, Word="deleted")
    write(col, [{"noteId": str(deleted), "definitions": None}], ALL)
    assert str(deleted) in col.get_config(notes.NOTHING_FOUND_KEY)["definitions"]
    col.remove_notes([deleted])
    write(col, [{"noteId": str(kept), "definitions": None}], ALL)
    assert col.get_config(notes.NOTHING_FOUND_KEY)["definitions"] == {str(kept): ["es", "kept"]}


def test_write_takes_only_the_notes_and_kinds_that_were_asked_for():
    col, vocab = new_collection()
    deck = col.decks.id("Deck")
    # Its AI notes field is empty, so only the asked-for kinds rule keeps the unasked AI notes out of it.
    asked = add(col, vocab, deck, Word="asked")
    other = add(col, vocab, col.decks.id("Other deck"), Word="other")
    items = notes.request_items(col, [asked], WORD, Targets(definitions="Meaning"))
    written = store_and_write(
        col,
        [
            {"noteId": str(asked), "definitions": "d", "aiNotes": "not asked"},
            {"noteId": str(asked), "definitions": "answered twice"},
            {"noteId": str(other), "definitions": "not in the batch"},
        ],
        ALL,
        items,
    )
    assert written.filled == 1
    assert col.get_note(asked)["Meaning"] == "d"
    assert col.get_note(asked)["Notes"] == ""
    assert col.get_note(other)["Meaning"] == ""


def test_nothing_found_is_asked_again_once_the_text_changes():
    col, vocab = new_collection()
    deck = col.decks.id("Deck")
    note_id = add(col, vocab, deck, Word="tpyo")
    targets = Targets(definitions="Meaning")
    write(col, [{"noteId": str(note_id), "definitions": None}], targets)
    assert notes.plan(col, deck, vocab["id"], WORD, targets, 50).note_ids == []
    note = col.get_note(note_id)
    note["Word"] = "typo"
    col.update_note(note)
    assert notes.plan(col, deck, vocab["id"], WORD, targets, 50).note_ids == [note_id]


def test_extension_messages():
    messages = importlib.import_module("addon.migaku_connection.fill_deck_messages")
    assert messages.max_notes({"maxNotes": 50}) == 50
    for data in (None, {}, {"maxNotes": 0}, {"maxNotes": -1}, {"maxNotes": True}, {"maxNotes": False}, {"maxNotes": "50"}):
        assert messages.max_notes(data) is None, data
    assert messages.delivered_results({"data": {"results": [{"noteId": "1"}]}}) == [{"noteId": "1"}]
    assert messages.delivered_results({"error": "not_allowed"}).code == "not_allowed"
    for message in ({}, {"data": None}, {"data": {"results": None}}, {"data": {"results": {}}}):
        assert messages.delivered_results(message).code == "invalid_answer", message


for name, test in list(globals().items()):
    if name.startswith("test_"):
        test()
print("fill_deck_test passed")
