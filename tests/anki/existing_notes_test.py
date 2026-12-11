"""
Runs /anki-card-notes, /anki-find-notes, /anki-fill-note and /anki-open-notes on a real server and collection, with the
collection work on a stand-in for Anki's main thread.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `python tests/anki/existing_notes_test.py`.
"""

import asyncio
import base64
import importlib
import json
import logging
import os
import sys
import tempfile
import threading
import types
from pathlib import Path

root = Path(__file__).parents[2]
sys.path.insert(0, str(root / "src" / "lib" / "shared"))

import aqt
import tornado.httpclient
import tornado.web
from anki.collection import Collection
from aqt.qt import Qt

# Load the handlers without the package __init__ files and the config module, which need Anki's main window.
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
connection = types.ModuleType("addon.migaku_connection")
connection.__path__ = [str(root / "src" / "migaku_connection")]
config = types.ModuleType("addon.config")
config.get = lambda key, default=None: default
sys.modules.update({"addon": addon, "addon.migaku_connection": connection, "addon.config": config})
handlers = importlib.import_module("addon.migaku_connection.existing_notes_handlers")
add_note = importlib.import_module("addon.add_note")
card_notes = importlib.import_module("addon.card_notes")
sync_status = importlib.import_module("addon.migaku_connection.sync_status")
limited_body = importlib.import_module("addon.migaku_connection.limited_body")


class MainThread:
    """
    Runs each task on a thread of its own, the way Anki runs run_on_main tasks on the Qt main thread.
    """

    def run_on_main(self, task):
        threading.Thread(target=task, name="main").start()


undo_labels = []
aqt.mw = types.SimpleNamespace(
    col=None, taskman=MainThread(), update_undo_actions=lambda: undo_labels.append(aqt.mw.col.undo_status().undo)
)
notices = []
aqt.gui_hooks.operation_did_execute.append(lambda changes, handler: notices.append(changes))
# The windows the routes open, since a test has no Qt to show them
opened = []


class Window:
    """
    A minimised window that records being brought to the front.
    """

    def __init__(self):
        self.state = Qt.WindowState.WindowMinimized
        self.raised = False

    def windowState(self):
        return self.state

    def setWindowState(self, state):
        self.state = state

    def raise_(self):
        pass

    def activateWindow(self):
        self.raised = True


def open_dialog(name, mw, **kwargs):
    window = Window()
    opened.append((name, kwargs, window))
    return window


aqt.dialogs = types.SimpleNamespace(open=open_dialog)

col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
media_dir = Path(col.media.dir())

japanese = col.models.new("Migaku Japanese")
for name in ("Sentence", "Target Word", "Sentence Audio", "Notes"):
    col.models.add_field(japanese, col.models.new_field(name))
template = col.models.new_template("Sentence")
template["qfmt"] = "{{Sentence}}"
template["afmt"] = "{{Target Word}}"
col.models.add_template(japanese, template)
template = col.models.new_template("Word")
template["qfmt"] = "{{Target Word}}"
template["afmt"] = "{{Sentence}}"
col.models.add_template(japanese, template)
col.models.add_dict(japanese)
japanese = col.models.by_name("Migaku Japanese")
basic = col.models.by_name("Basic")
mined = col.decks.id("Japanese::Mined")
core = col.decks.id("Japanese::Core")

AUDIO = b"ID3 audio bytes"


def add(note_type, deck, mod, **fields):
    note = col.new_note(note_type)
    for name, html in fields.items():
        note[name.replace("_", " ")] = html
    col.add_note(note, deck)
    # A fixed change time, so the order of the answer does not depend on how fast the test runs.
    col.db.execute("UPDATE notes SET mod = ? WHERE id = ?", mod, note.id)
    return col.get_note(note.id)


# The note found first was changed last but added first, so the order is by change time and not by id.
plain = add(japanese, mined, 1_700_000_400, Sentence="学ぶのが好き", Target_Word="<b>学ぶ</b>")
furigana = add(japanese, core, 1_700_000_300, Sentence="毎日学ぶ", Target_Word=" 学[まな]ぶ", Notes="<div><br></div>")
other_word = add(japanese, mined, 1_700_000_200, Sentence="食べる", Target_Word="食べる")
other_type = add(basic, mined, 1_700_000_500, Front="学ぶ")
# A card studied in a filtered deck still belongs to its home deck, which the note lists once.
filtered = col.decks.new_filtered("Review")
col.db.execute("UPDATE cards SET did = ?, odid = ? WHERE nid = ? AND ord = 1", filtered, mined, plain.id)
# Cards in two decks list both, in the order of the cards.
col.db.execute("UPDATE cards SET did = ? WHERE nid = ? AND ord = 1", mined, furigana.id)

# The searches core sends, as its AnkiExistingNoteRulesTest pins them, so a change to their shape on either side fails.
MARKUP = "(?:\\s|<r[tp]\\b[^>]*>[^<]*</r[tp]>|<[^>]*>|&[a-zA-Z0-9#]+;|\\[[^\\]]*\\])*"
ENTITY = "&[a-zA-Z0-9#]+;"
# 学ぶ in the Target Word field of this note type.
SEARCH = f'mid:{japanese["id"]} "Target Word:re:(?i)^{MARKUP}学{MARKUP}ぶ{MARKUP}$"'


def code(hexadecimal):
    return f"\\x{{{hexadecimal}}}"


def either(hexadecimal):
    return f"(?:{code(hexadecimal)}|{ENTITY})"


# A word made of signs that mean something to Anki's search or to a regular expression, in a field whose name does too.
TRICKY_WORD = MARKUP.join(
    [
        "R", either("26"), "B", either("22"), "x", either("22"), "a", code("2A"), "b", code("5F"), "c", code("3A"), "d",
        code("5C"), "e", code("28"), "f", code("29"), code("2E"), code("2B"), code("3F"), code("7B"), code("7D"),
        code("7C"), code("5E"), code("24"), either("27"),
    ]
)
tricky = col.models.new("Tricky")
for name in ("Word_1*\\x", "Word21*\\x", "Other"):
    col.models.add_field(tricky, col.models.new_field(name))
template = col.models.new_template("Card")
template["qfmt"] = "{{Other}}"
template["afmt"] = "{{Other}}"
col.models.add_template(tricky, template)
col.models.add_dict(tricky)
tricky = col.models.by_name("Tricky")
TRICKY_SEARCH = f'mid:{tricky["id"]} "Word\\_1\\*\\\\x:re:(?i)^{MARKUP}{TRICKY_WORD}{MARKUP}$"'
tricky_match = col.new_note(tricky)
tricky_match["Word_1*\\x"] = "R&amp;B &quot;x&quot; a*b_c:d \\e (f) .+?{}|^$ <i>'</i>"
tricky_match["Other"] = "x"
col.add_note(tricky_match, mined)
# The same word in a field whose name the wildcards in an unescaped name would also match.
tricky_other_field = col.new_note(tricky)
tricky_other_field["Word21*\\x"] = tricky_match["Word_1*\\x"]
tricky_other_field["Other"] = "x"
col.add_note(tricky_other_field, mined)


async def post_chunked(path, body):
    """
    Sends the body in chunks with no Content-Length, so its size is only known once it has arrived.
    """
    payload = json.dumps(body).encode()

    async def produce(write):
        for start in range(0, len(payload), 1000):
            await write(payload[start : start + 1000])

    request = tornado.httpclient.HTTPRequest(f"http://127.0.0.1:{port}{path}", method="POST", body_producer=produce)
    response = await tornado.httpclient.AsyncHTTPClient().fetch(request, raise_error=False)
    return response.code, json.loads(response.body)


async def post(path, body, headers=None):
    """
    The status and the answer, which is JSON unless the request guard refused the request.
    """
    client = tornado.httpclient.AsyncHTTPClient()
    payload = body if isinstance(body, bytes) else json.dumps(body).encode()
    response = await client.fetch(
        f"http://127.0.0.1:{port}{path}", method="POST", body=payload, headers=headers, raise_error=False
    )
    try:
        return response.code, json.loads(response.body)
    except ValueError:
        return response.code, response.body.decode()


def fill(note_id, fields, media=(), **extra):
    return post(
        "/anki-fill-note",
        {
            "noteId": note_id,
            "fields": [{"name": name, "html": html, "mediaIds": []} for name, html in fields.items()],
            "media": [{"fileName": name, "data": base64.b64encode(data).decode()} for name, data in media],
            **extra,
        },
    )


async def check_find():
    # While no collection is open, nothing is read and the client is told to try again.
    code, body = await post("/anki-find-notes", {"search": SEARCH})
    assert code == 503 and body == {"error": "collection_closed"}, (code, body)
    aqt.mw.col = col

    # Every note the search finds, most recently changed first, with its fields as stored and the decks its cards are
    # in. A note of another note type or with another word is not found.
    code, body = await post("/anki-find-notes", {"search": SEARCH})
    assert code == 200, (code, body)
    assert body == {
        "notes": [
            {
                "noteId": plain.id,
                "noteTypeId": japanese["id"],
                "modified": 1_700_000_400_000,
                "decks": [{"id": mined, "name": "Japanese::Mined"}],
                "fields": [
                    {"name": "Sentence", "html": "学ぶのが好き"},
                    {"name": "Target Word", "html": "<b>学ぶ</b>"},
                    {"name": "Sentence Audio", "html": ""},
                    {"name": "Notes", "html": ""},
                ],
            },
            {
                "noteId": furigana.id,
                "noteTypeId": japanese["id"],
                "modified": 1_700_000_300_000,
                "decks": [{"id": core, "name": "Japanese::Core"}, {"id": mined, "name": "Japanese::Mined"}],
                "fields": [
                    {"name": "Sentence", "html": "毎日学ぶ"},
                    {"name": "Target Word", "html": " 学[まな]ぶ"},
                    {"name": "Sentence Audio", "html": ""},
                    {"name": "Notes", "html": "<div><br></div>"},
                ],
            },
        ]
    }, body

    # A search request is small, and a larger body is refused before it is read.
    code, body = await post("/anki-find-notes", {"search": "x" * (64 * 1024)})
    assert code == 413 and body == {"error": "too_large", "maxBytes": 64 * 1024}, (code, body)

    # A body sent in chunks declares no size, and is refused once it has arrived.
    code, body = await post_chunked("/anki-find-notes", {"search": "x" * (64 * 1024)})
    assert code == 413 and body == {"error": "too_large", "maxBytes": 64 * 1024}, (code, body)

    # A card in a deck that is gone lists no deck for it.
    lost = add(japanese, mined, 1_700_000_010, Sentence="s", Target_Word="学ぶ")
    col.db.execute("UPDATE cards SET did = 999999 WHERE nid = ? AND ord = 0", lost.id)
    code, body = await post("/anki-find-notes", {"search": SEARCH})
    found_lost = next(note for note in body["notes"] if note["noteId"] == lost.id)
    assert found_lost["decks"] == [{"id": mined, "name": "Japanese::Mined"}], found_lost
    col.remove_notes([lost.id])

    # The decks come in the order of the note's cards, also when Anki made the second card first.
    col.db.execute("UPDATE cards SET ord = 1 - ord WHERE nid = ?", furigana.id)
    code, body = await post("/anki-find-notes", {"search": SEARCH})
    (found,) = [note for note in body["notes"] if note["noteId"] == furigana.id]
    assert [deck["id"] for deck in found["decks"]] == [mined, core], found
    col.db.execute("UPDATE cards SET ord = 1 - ord WHERE nid = ?", furigana.id)

    # The limit keeps the most recently changed notes.
    code, body = await post("/anki-find-notes", {"search": SEARCH, "limit": 1})
    assert code == 200 and [note["noteId"] for note in body["notes"]] == [plain.id], (code, body)

    # Signs in the word and the field name reach Anki as characters, never as syntax.
    code, body = await post("/anki-find-notes", {"search": TRICKY_SEARCH})
    assert code == 200 and [note["noteId"] for note in body["notes"]] == [tricky_match.id], (code, body)

    # Ruby readings and furigana in brackets sit between the characters of the word the search looks for.
    ruby = add(japanese, core, 1_700_000_050, Sentence="s", Target_Word="<ruby>学<rt>まな</rt></ruby>ぶ")
    code, body = await post("/anki-find-notes", {"search": SEARCH})
    assert code == 200 and ruby.id in [note["noteId"] for note in body["notes"]], (code, body)
    col.remove_notes([ruby.id])

    code, body = await post("/anki-find-notes", {"search": f'mid:{japanese["id"]} "Target Word:re:^nothing$"'})
    assert code == 200 and body == {"notes": []}, (code, body)

    # A search Anki cannot read is answered with Anki's reason, for the log, whether its syntax or its expression is
    # wrong.
    for search in ('"Target Word:re:(unclosed"', "(unclosed", "mid:abc", '"unclosed'):
        code, body = await post("/anki-find-notes", {"search": search})
        assert code == 400 and body["error"] == "invalid_search" and body["message"], (search, code, body)

    for payload, part in (
        (b"not json", "body"),
        (b"[]", "body"),
        (b"[" * 10_000, "body"),
        ({"search": ""}, "search"),
        ({"search": "  "}, "search"),
        ({"search": 5}, "search"),
        ({"search": SEARCH, "limit": 0}, "limit"),
        ({"search": SEARCH, "limit": 101}, "limit"),
        ({"search": SEARCH, "limit": "5"}, "limit"),
        ({"search": SEARCH, "limit": True}, "limit"),
    ):
        code, body = await post("/anki-find-notes", payload)
        assert code == 400 and body == {"error": "invalid_request", "part": part}, (payload, code, body)


def tagged(guid, tags, deck):
    note = col.new_note(basic)
    note["Front"] = guid
    note.guid = guid
    note.tags = tags
    col.add_note(note, deck)
    return note.id


async def card_notes_of(*cards):
    code, body = await post("/anki-card-notes", {"notes": [{"guid": guid, "tags": tags} for guid, tags in cards]})
    assert code == 200, (code, body)
    return [entry and entry["noteId"] for entry in body["notes"]]


async def check_card_notes():
    # Every card gets the note it already has and that note's decks, in the order asked for, or null when it has none.
    # A deck the user renamed answers its new name, a card in a filtered deck its home deck, and a card in a deck that
    # is gone none.
    renamed = col.decks.id("Sent from Migaku")
    by_guid = tagged("guid-a", ["Migaku::card::1"], renamed)
    by_tag = tagged("guid-phone", ["first", "migaku::CARD::2", "last"], mined)
    lost = tagged("guid-lost", ["Migaku::card::3"], mined)
    col.decks.rename(col.decks.get(renamed), "My own name")
    col.db.execute("UPDATE cards SET did = ?, odid = ? WHERE nid = ?", filtered, mined, by_tag)
    col.db.execute("UPDATE cards SET did = 999999 WHERE nid = ?", lost)
    notices.clear()
    changed = col.mod
    code, body = await post(
        "/anki-card-notes",
        {
            "notes": [
                {"guid": "guid-c", "tags": ["Migaku::card::2"]},
                {"guid": "guid-none", "tags": ["Migaku::card::9"]},
                {"guid": "guid-a"},
                {"guid": "guid-lost", "tags": []},
                {"guid": "guid-a", "tags": ["Migaku::card::2"]},
            ]
        },
    )
    in_renamed = {"noteId": by_guid, "decks": [{"id": renamed, "name": "My own name"}]}
    assert code == 200 and body == {
        "notes": [
            {"noteId": by_tag, "decks": [{"id": mined, "name": "Japanese::Mined"}]},
            None,
            in_renamed,
            {"noteId": lost, "decks": []},
            in_renamed,
        ]
    }, (code, body)
    assert notices == [] and col.mod == changed, (notices, col.mod, changed)

    # A tag is matched whole, whether one card is looked up or several, and only the letters a to z match in any case.
    longer = tagged("guid-long", ["Migaku::card::777"], mined)
    tagged("guid-dotless", ["M\u0131gaku::card::55"], mined)
    # Anki itself writes the Kelvin sign as a plain K.
    kelvin = tagged("guid-kelvin", [], mined)
    col.db.execute("UPDATE notes SET tags = ' Migaku::card::56 Miga\u212au::card::57 ' WHERE id = ?", kelvin)
    tagged("guid-under", ["x::Migaku::card::66", "Migaku::card::66::x"], mined)
    tagged("guid-digit", ["Migaku::card::\u0667"], mined)
    for cards, expected in (
        ([("n1", ["Migaku::card::77"])], [None]),
        ([("n1", ["Migaku::card::77"]), ("n2", ["other", "Migaku::card::777"])], [None, longer]),
        ([("n1", ["Migaku::card::55"])], [None]),
        ([("n1", ["Migaku::card::55"]), ("n2", ["Migaku::card::777"])], [None, longer]),
        ([("n1", ["Migaku::card::57"])], [None]),
        ([("n1", ["Migaku::card::57"]), ("n2", ["Migaku::card::777"])], [None, longer]),
        ([("n1", ["Migaku::card::66"])], [None]),
        ([("n1", ["Migaku::card::66"]), ("n2", ["Migaku::card::777"])], [None, longer]),
        ([("n1", ["Migaku::card::\u0667"])], [None]),
        ([("n1", ["Migaku::card::%"]), ("n2", ["Migaku::language::ja"])], [None, None]),
        ([("n1", ["Migaku::card::777"]), ("n2", ["Migaku::card::777"])], [longer, longer]),
        ([("n1", ["Migaku::card::66::x", "Migaku::card::777"])], [longer]),
    ):
        assert await card_notes_of(*cards) == expected, (cards, expected)

    # Of several notes with a card's tag, the oldest is the card's note, one card at a time or many.
    newer = tagged("guid-twin", ["Migaku::card::777"], core)
    assert newer > longer
    assert await card_notes_of(("n1", ["Migaku::card::777"])) == [longer]
    assert await card_notes_of(("n1", ["Migaku::card::777"]), ("n2", ["Migaku::card::2"])) == [longer, by_tag]

    # So is the oldest of several notes with the card's GUID.
    first = tagged("guid-copied", [], mined)
    col.db.execute("UPDATE notes SET guid = 'guid-copied' WHERE id = ?", newer)
    assert newer < first
    assert await card_notes_of(("guid-copied", [])) == [newer]
    col.db.execute("UPDATE notes SET guid = 'guid-twin' WHERE id = ?", newer)

    # The notes are the ones sending the cards would find.
    for guid, tags in (("n1", ["Migaku::card::777"]), ("guid-twin", ["Migaku::card::2"]), ("n1", ["Migaku::card::77"])):
        sent_to = add_note._existing_note(col, guid, tags)
        assert await card_notes_of((guid, tags)) == [sent_to and sent_to.id], (guid, tags)

    full = [{"guid": f"new-{index}", "tags": [f"Migaku::card::{index + 1000}"]} for index in range(card_notes.MAX_CARD_NOTES)]
    code, body = await post("/anki-card-notes", {"notes": full})
    assert code == 200 and body == {"notes": [None] * len(full)}, code
    code, body = await post("/anki-card-notes", {"notes": full + full[:1]})
    assert code == 413 and body == {"error": "too_large", "maxNotes": card_notes.MAX_CARD_NOTES}, (code, body)
    code, body = await post_chunked("/anki-card-notes", {"notes": [{"guid": "x" * (1024 * 1024)}]})
    assert code == 413 and body == {"error": "too_large", "maxBytes": 1024 * 1024}, (code, body)

    for payload, part in (
        (b"not json", "body"),
        ({}, "notes"),
        ({"notes": []}, "notes"),
        ({"notes": {}}, "notes"),
        ({"notes": ["guid-a"]}, "notes[0]"),
        ({"notes": [{"guid": "guid-a"}, {"tags": []}]}, "notes[1].guid"),
        ({"notes": [{"guid": ""}]}, "notes[0].guid"),
        ({"notes": [{"guid": "guid-a", "tags": "Migaku::card::1"}]}, "notes[0].tags"),
        ({"notes": [{"guid": "guid-a", "tags": ["two words"]}]}, "notes[0].tags"),
    ):
        code, body = await post("/anki-card-notes", payload)
        assert code == 400 and body == {"error": "invalid_request", "part": part}, (payload, code, body)


async def check_fill():
    # Only the fields that are empty in the note are written, a field holding only markup counting as empty, and only
    # the files those fields use are saved. The note keeps its tags, deck and type, and the write is one Undo step.
    notices.clear()
    files_before = sorted(os.listdir(media_dir))
    code, body = await fill(
        furigana.id,
        {
            "Sentence": "<b>学ぶ</b>のが好き",
            "Target Word": "学ぶ",
            "Sentence Audio": "[sound:aud_1.m4a]",
            "Notes": "A note from Migaku",
            "Reading": "まなぶ",
        },
        media=[("aud_1.m4a", AUDIO), ("unused_1.webp", b"image")],
    )
    assert code == 200, (code, body)
    assert body == {"noteId": furigana.id, "changed": True, "filledFields": ["Sentence Audio", "Notes"]}, body
    note = col.get_note(furigana.id)
    assert note["Sentence"] == "毎日学ぶ" and note["Target Word"] == " 学[まな]ぶ", note.fields
    assert note["Sentence Audio"] == "[sound:aud_1.m4a]" and note["Notes"] == "A note from Migaku", note.fields
    assert note.tags == [] and [card.did for card in note.cards()] == [core, mined], (note.tags, note.cards())
    assert sorted(os.listdir(media_dir)) == sorted(files_before + ["aud_1.m4a"]), os.listdir(media_dir)
    assert (media_dir / "aud_1.m4a").read_bytes() == AUDIO
    assert len(notices) == 1 and notices[0].note_text, notices
    assert undo_labels[-1] == "Update Note", undo_labels

    # Nothing left to fill leaves the note alone and sends no change notice.
    notices.clear()
    modified = col.get_note(furigana.id).mod
    code, body = await fill(furigana.id, {"Sentence": "other", "Notes": "other"})
    assert code == 200 and body == {"noteId": furigana.id, "changed": False, "filledFields": []}, (code, body)
    assert col.get_note(furigana.id).mod == modified and notices == []

    # A given field that is empty by the same rule is not written, so it fills nothing with markup alone.
    code, body = await fill(plain.id, {"Notes": "<div><br></div>", "Sentence Audio": " "})
    assert code == 200 and body == {"noteId": plain.id, "changed": False, "filledFields": []}, (code, body)

    # Overwriting writes every given field the note has, and a given field with no value clears nothing.
    code, body = await fill(
        plain.id, {"Sentence": "新しい文", "Target Word": "<br>", "Sentence Audio": "", "Notes": "Migaku"}, overwrite=True
    )
    assert code == 200 and body["filledFields"] == ["Sentence", "Notes"], (code, body)
    note = col.get_note(plain.id)
    assert note["Sentence"] == "新しい文" and note["Target Word"] == "<b>学ぶ</b>" and note["Notes"] == "Migaku", note.fields

    # A note deleted since it was found is answered as gone, not as a route an older add-on lacks.
    for note_id in (1, 2**63 - 1):
        code, body = await fill(note_id, {"Notes": "x"})
        assert code == 410 and body == {"error": "note_missing"}, (note_id, code, body)

    # A field the note already has is skipped, and so is its media: while another field is written, a file only the
    # skipped field names is not written.
    code, body = await fill(
        other_word.id, {"Sentence": '<img src="skipped_9.png">', "Notes": "probe"}, media=[("skipped_9.png", b"image")]
    )
    assert code == 200 and body["filledFields"] == ["Notes"], (code, body)
    assert not (media_dir / "skipped_9.png").exists()
    reset = col.get_note(other_word.id)
    reset["Notes"] = ""
    col.update_note(reset)

    # Media is checked as for a new note, before anything is written.
    (media_dir / "Mine.m4a").write_bytes(b"the user's own recording")
    code, body = await fill(other_word.id, {"Sentence Audio": "[sound:mine.m4a]"}, media=[("mine.m4a", AUDIO)])
    assert code == 409 and body == {"error": "media_name_taken", "fileName": "Mine.m4a"}, (code, body)
    code, body = await fill(other_word.id, {"Sentence Audio": "[sound:gone_2.m4a]"})
    assert code == 400 and body == {"error": "media_missing", "files": ["gone_2.m4a"]}, (code, body)
    assert col.get_note(other_word.id)["Sentence Audio"] == ""

    # When saving fails, the files written for the note are removed, and the client gets a code.
    update = col.update_note
    col.update_note = lambda note: (_ for _ in ()).throw(RuntimeError("disk full"))
    try:
        code, body = await fill(other_word.id, {"Sentence Audio": "[sound:new_3.m4a]"}, media=[("new_3.m4a", AUDIO)])
    finally:
        col.update_note = update
    assert code == 500 and body == {"error": "write_failed"}, (code, body)
    assert not (media_dir / "new_3.m4a").exists() and col.get_note(other_word.id)["Sentence Audio"] == ""

    for payload, part in (
        (b"not json", "body"),
        ({"noteId": "1", "fields": [{"name": "Notes", "html": "x"}]}, "noteId"),
        ({"noteId": 0, "fields": [{"name": "Notes", "html": "x"}]}, "noteId"),
        # Anki stores ids as 64-bit numbers.
        ({"noteId": 2**63, "fields": [{"name": "Notes", "html": "x"}]}, "noteId"),
        (b"[" * 10_000, "body"),
        ({"noteId": plain.id, "fields": []}, "fields"),
        ({"noteId": plain.id, "fields": [{"name": "Notes"}]}, "fields"),
        ({"noteId": plain.id, "fields": [{"name": "Notes", "html": "x"}], "overwrite": "yes"}, "overwrite"),
        ({"noteId": plain.id, "fields": [{"name": "Notes", "html": "x"}], "media": [{"fileName": "../x.png", "data": ""}]}, "media.fileName"),
        ({"noteId": plain.id, "fields": [{"name": "Notes", "html": "x"}], "media": [{"fileName": "x.png", "data": "é"}]}, "media.data"),
    ):
        code, body = await post("/anki-fill-note", payload)
        assert code == 400 and body["error"] == "invalid_request" and body["part"] == part, (payload, code, body)

    limited_body.MAX_REQUEST_BYTES = 64
    # A body over the limit is refused from its declared size, before any of it is read.
    chunks_read = []
    data_received = limited_body.LimitedBodyHandler.data_received
    limited_body.LimitedBodyHandler.data_received = lambda self, chunk: chunks_read.append(len(chunk))
    try:
        code, body = await fill(other_word.id, {"Notes": "x" * 100})
    finally:
        limited_body.LimitedBodyHandler.data_received = data_received
    assert code == 413 and body == {"error": "too_large", "maxBytes": 64}, (code, body)
    assert chunks_read == [], chunks_read
    code, body = await post_chunked("/anki-fill-note", {"noteId": other_word.id, "fields": [{"name": "Notes", "html": "x" * 100}]})
    assert code == 413 and body == {"error": "too_large", "maxBytes": 64}, (code, body)
    assert col.get_note(other_word.id)["Notes"] == ""
    limited_body.MAX_REQUEST_BYTES = 50 * 1024 * 1024


class ServerErrors(logging.Handler):
    """
    Collects the errors Tornado logs while it answers a request, such as a handler finishing a request twice.
    """

    def __init__(self):
        super().__init__(logging.ERROR)
        self.records = []

    def emit(self, record):
        self.records.append(record)


async def check_guard():
    # Every route answers only this computer and Migaku's clients, and refuses anything else before reading its body.
    server_errors = ServerErrors()
    logging.getLogger("tornado.application").addHandler(server_errors)
    try:
        for path, payload in (
            ("/anki-card-notes", {"notes": [{"guid": "guid-a"}]}),
            ("/anki-find-notes", {"search": SEARCH}),
            ("/anki-fill-note", {"noteId": other_word.id, "fields": [{"name": "Notes", "html": "from a website"}]}),
        ):
            for headers in ({"Origin": "https://evil.example"}, {"Host": "evil.example"}):
                code, body = await post(path, payload, headers)
                assert code == 403 and body.startswith("Refused"), (path, headers, code, body)
            # A refused request declaring a body over the limit is refused once, not answered again as too large.
            limited_body.MAX_REQUEST_BYTES = 8
            code, body = await post(path, {**payload, "padding": "x" * (64 * 1024)}, {"Origin": "https://evil.example"})
            limited_body.MAX_REQUEST_BYTES = 50 * 1024 * 1024
            assert code == 403, (path, code, body)
        assert col.get_note(other_word.id)["Notes"] == ""
        assert server_errors.records == [], [record.getMessage() for record in server_errors.records]
    finally:
        logging.getLogger("tornado.application").removeHandler(server_errors)


async def check_write_failure():
    # A failure only Tornado catches answers the fill route's own code.
    within_limit = handlers.FillNoteHandler.body_within_limit
    handlers.FillNoteHandler.body_within_limit = lambda self: (_ for _ in ()).throw(RuntimeError("unforeseen"))
    try:
        code, body = await fill(other_word.id, {"Notes": "x"})
    finally:
        handlers.FillNoteHandler.body_within_limit = within_limit
    assert code == 500 and body == {"error": "write_failed"}, (code, body)


async def check_read_failure():
    # A search that fails for any other reason answers a code rather than a page.
    find_notes = col.find_notes
    col.find_notes = lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("database locked"))
    try:
        code, body = await post("/anki-find-notes", {"search": SEARCH})
    finally:
        col.find_notes = find_notes
    assert code == 500 and body == {"error": "read_failed"}, (code, body)

    # So does a lookup of cards that fails.
    find_card_notes = card_notes.find_card_notes
    card_notes.find_card_notes = lambda *args: (_ for _ in ()).throw(RuntimeError("database locked"))
    try:
        code, body = await post("/anki-card-notes", {"notes": [{"guid": "guid-a"}]})
    finally:
        card_notes.find_card_notes = find_card_notes
    assert code == 500 and body == {"error": "read_failed"}, (code, body)

    # A failure outside the search, which only Tornado catches, answers the same code.
    within_limit = handlers.FindNotesHandler.body_within_limit
    handlers.FindNotesHandler.body_within_limit = lambda self: (_ for _ in ()).throw(RuntimeError("unforeseen"))
    try:
        code, body = await post("/anki-find-notes", {"search": SEARCH})
    finally:
        handlers.FindNotesHandler.body_within_limit = within_limit
    assert code == 500 and body == {"error": "read_failed"}, (code, body)


async def open_notes(note_ids):
    """
    The route's answer for `note_ids`, and the windows it opened.
    """
    opened.clear()
    return (*await post("/anki-open-notes", {"noteIds": note_ids}), list(opened))


async def check_open():
    basic = col.models.by_name("Basic")
    kept, other, deleted = (col.new_note(basic) for _ in range(3))
    for note in (kept, other, deleted):
        note["Front"] = "opened"
        col.add_note(note, 1)
    col.remove_notes([deleted.id])

    # One note opens in Anki's Browse window, searched to that note alone.
    code, body, [(name, kwargs, window)] = await open_notes([kept.id])
    assert code == 200 and body == {"missing": []}, (code, body)
    assert (name, kwargs) == ("Browser", {"search": (f"nid:{kept.id}",)}), (name, kwargs)
    # Anki sits behind the browser that asked, so the window comes to the front, no longer minimised.
    assert window.raised and window.state == Qt.WindowState.WindowActive, window.state

    # Several open in one window, whose search finds exactly them.
    code, body, [(_, kwargs, _)] = await open_notes([kept.id, other.id])
    assert code == 200 and body == {"missing": []}, (code, body)
    assert sorted(col.find_notes(*kwargs["search"])) == sorted([kept.id, other.id]), kwargs

    # A note deleted since is left out and named, and the others still open.
    code, body, [(_, kwargs, _)] = await open_notes([kept.id, deleted.id, other.id])
    assert code == 200 and body == {"missing": [deleted.id]}, (code, body)
    assert kwargs == {"search": (f"nid:{kept.id},{other.id}",)}, kwargs

    # When none is left, nothing opens, as filling a deleted note answers.
    code, body, windows = await open_notes([deleted.id, 999])
    assert code == 410 and body == {"error": "note_missing"}, (code, body)
    assert windows == [], windows

    # As many notes as a search answers at most fit, and one more does not.
    code, body, windows = await open_notes([kept.id] * 100)
    assert code == 200 and len(windows) == 1, (code, body)
    for note_ids in ([], [kept.id] * 101, [kept.id, "7"], [0], kept.id, None):
        code, body, windows = await open_notes(note_ids)
        assert code == 400 and body == {"error": "invalid_request", "part": "noteIds"}, (note_ids, code, body)
        assert windows == [], windows

    # A window that fails to open answers a code rather than a page.
    aqt.dialogs.open = lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("another add-on failed"))
    try:
        code, body, _ = await open_notes([kept.id])
    finally:
        aqt.dialogs.open = open_dialog
    assert code == 500 and body == {"error": "open_failed"}, (code, body)


async def check_busy():
    # While Anki syncs, each route answers at once and the client tries again later.
    sync_status.register_hooks()
    aqt.gui_hooks.sync_will_start()
    try:
        for path, payload in (
            ("/anki-card-notes", {"notes": [{"guid": "guid-a"}]}),
            ("/anki-find-notes", {"search": SEARCH}),
            ("/anki-fill-note", {"noteId": plain.id, "fields": [{"name": "Notes", "html": "x"}]}),
            ("/anki-open-notes", {"noteIds": [plain.id]}),
        ):
            code, body = await post(path, payload)
            assert code == 503 and body == {"error": "anki_busy"}, (path, code, body)
    finally:
        aqt.gui_hooks.sync_did_finish()


async def main():
    global port
    application = tornado.web.Application(
        [
            ("/anki-card-notes", handlers.CardNotesHandler),
            ("/anki-find-notes", handlers.FindNotesHandler),
            ("/anki-fill-note", handlers.FillNoteHandler),
            ("/anki-open-notes", handlers.OpenNotesHandler),
        ],
        connection=None,
    )
    server = application.listen(0, address="127.0.0.1")
    (sock,) = server._sockets.values()
    port = sock.getsockname()[1]
    try:
        await check_find()
        await check_card_notes()
        await check_fill()
        await check_guard()
        await check_read_failure()
        await check_write_failure()
        await check_open()
        await check_busy()
    finally:
        server.stop()


asyncio.run(main())
col.close()
print("existing_notes_test passed")
