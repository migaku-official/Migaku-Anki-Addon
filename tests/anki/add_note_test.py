"""
Runs /anki-add-note on a real server and collection, with the write on a stand-in for Anki's main thread.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `python tests/anki/add_note_test.py`.
"""

import asyncio
import base64
import importlib
import json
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

# Load the handler without the package __init__ files and the config module, which need Anki's main window.
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
connection = types.ModuleType("addon.migaku_connection")
connection.__path__ = [str(root / "src" / "migaku_connection")]
config = types.ModuleType("addon.config")
config.get = lambda key, default=None: default
sys.modules.update({"addon": addon, "addon.migaku_connection": connection, "addon.config": config})
handler = importlib.import_module("addon.migaku_connection.add_note_handler")
add_note = importlib.import_module("addon.add_note")
limited_body = importlib.import_module("addon.migaku_connection.limited_body")
Languages = importlib.import_module("addon.languages").Languages


class MainThread:
    """
    Runs each task on a thread of its own, the way Anki runs run_on_main tasks on the Qt main thread.
    """

    def run_on_main(self, task):
        threading.Thread(target=task, name="main").start()


# Each time Anki would update its Edit menu, the label its Undo item would show.
undo_labels = []
aqt.mw = types.SimpleNamespace(
    col=None, taskman=MainThread(), update_undo_actions=lambda: undo_labels.append(aqt.mw.col.undo_status().undo)
)
notices = []
aqt.gui_hooks.operation_did_execute.append(lambda changes, handler: notices.append(changes))

col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
basic = col.models.by_name("Basic")
words = col.decks.id("Words")
sentences = col.decks.id("Sentences")
filtered = col.decks.new_filtered("Filtered")
media_dir = Path(col.media.dir())

IMAGE = b"\x89PNG image bytes"
AUDIO = b"ID3 audio bytes"


def request(guid="guid-1", deck_id=words, note_type_id=None, fields=None, tags=None, media=None):
    return {
        "deckId": deck_id,
        "noteTypeId": note_type_id or basic["id"],
        "note": {
            "guid": guid,
            "tags": ["Migaku::card::42"] if tags is None else tags,
            "fields": [
                {"name": name, "html": html, "mediaIds": []}
                for name, html in (fields or {"Front": '学ぶ<img src="word_1.png">', "Back": "[sound:word_1.mp3]"}).items()
            ],
        },
        "media": [
            {"fileName": name, "data": base64.b64encode(data).decode()}
            for name, data in (media if media is not None else [("word_1.png", IMAGE), ("word_1.mp3", AUDIO)])
        ],
    }


async def post(entry, chunked=False):
    """
    Sends one note as a request of its own, and returns the status with that note's result, or with the whole answer
    when the request itself was refused.
    """
    code, body = await send(entry if isinstance(entry, bytes) else {"notes": [entry]}, chunked)
    return (code, body["results"][0]) if code == 200 else (code, body)


async def send(body, chunked=False, headers=None):
    client = tornado.httpclient.AsyncHTTPClient()
    payload = body if isinstance(body, bytes) else json.dumps(body).encode()
    if chunked:
        # A body producer is sent in chunks, with no Content-Length.
        async def produce(write):
            for start in range(0, len(payload), 1000):
                await write(payload[start : start + 1000])

        request = tornado.httpclient.HTTPRequest(
            f"http://127.0.0.1:{port}/anki-add-note", method="POST", body_producer=produce
        )
    else:
        request = tornado.httpclient.HTTPRequest(
            f"http://127.0.0.1:{port}/anki-add-note", method="POST", body=payload, headers=headers
        )
    response = await client.fetch(request, raise_error=False)
    try:
        return response.code, json.loads(response.body)
    except ValueError:
        # The request guard refuses with a plain sentence.
        return response.code, response.body.decode()


def note_by_guid(guid):
    return col.get_note(col.db.scalar("SELECT id FROM notes WHERE guid = ?", guid))


def notes_with_guid(guid):
    return col.db.scalar("SELECT count() FROM notes WHERE guid = ?", guid)


def media_names():
    return sorted(os.listdir(media_dir))


async def check_write_failure():
    # A failure only Tornado catches answers write_failed rather than a page.
    within_limit = handler.AddNoteHandler.body_within_limit
    handler.AddNoteHandler.body_within_limit = lambda self: (_ for _ in ()).throw(RuntimeError("unforeseen"))
    try:
        code, body = await post(request(guid="guid-failure"))
    finally:
        handler.AddNoteHandler.body_within_limit = within_limit
    assert code == 500 and body == {"error": "write_failed"}, (code, body)


async def check_deck_read_failure():
    # Reading the decks comes after the note is saved and Anki's screens are told, so a failure there costs neither.
    home_decks = handler.home_decks
    handler.home_decks = lambda *args: (_ for _ in ()).throw(RuntimeError("database locked"))
    notices.clear()
    try:
        code, body = await post(request(guid="guid-decks", tags=[]))
    finally:
        handler.home_decks = home_decks
    assert code == 200 and body == {"error": "write_failed"}, (code, body)
    assert notes_with_guid("guid-decks") == 1 and len(notices) == 1 and notices[0].study_queues, notices
    # Sending the note again finds it.
    code, body = await post(request(guid="guid-decks", tags=[]))
    assert code == 200 and body["created"] is False and body["decks"] == [{"id": words, "name": "Words"}], (code, body)


async def check_guard():
    # The route answers only this computer and Migaku's clients, and writes nothing for anyone else.
    notes_before = col.note_count()
    for headers in ({"Origin": "https://evil.example"}, {"Host": "evil.example"}):
        code, body = await send({"notes": [request(guid="guid-guard")]}, headers=headers)
        assert code == 403 and body.startswith("Refused"), (headers, code, body)
    assert col.note_count() == notes_before and notes_with_guid("guid-guard") == 0


async def check():
    # While no collection is open, nothing is written and the client is told to try again.
    code, body = await post(request())
    assert code == 503 and body == {"error": "collection_closed"}, (code, body)
    aqt.mw.col = col

    # A new note is written as given: its GUID, tags, deck, fields, and media under their own names, byte for byte.
    code, body = await post(request())
    assert code == 200, (code, body)
    assert body["created"] is True and body["filledFields"] == ["Front", "Back"], body
    assert body["decks"] == [{"id": words, "name": "Words"}], body
    note = note_by_guid("guid-1")
    assert note.id == body["noteId"], body
    assert note["Front"] == '学ぶ<img src="word_1.png">' and note["Back"] == "[sound:word_1.mp3]", note.fields
    assert note.tags == ["Migaku::card::42"], note.tags
    assert {card.did for card in note.cards()} == {words}, note.cards()
    assert (media_dir / "word_1.png").read_bytes() == IMAGE
    assert (media_dir / "word_1.mp3").read_bytes() == AUDIO
    assert media_names() == ["word_1.mp3", "word_1.png"], media_names()
    assert len(notices) == 1 and notices[0].study_queues, notices
    assert undo_labels == ["Add Note"], undo_labels

    # Sending the card again changes nothing the user has, and a file already there with the same bytes is reused.
    note["Back"] = ""
    note["Front"] = "edited by the user"
    note.tags = ["mine"]
    col.update_note(note)
    notices.clear()
    code, body = await post(request())
    assert code == 200, (code, body)
    assert body == {
        "noteId": note.id,
        "created": False,
        "changed": True,
        "filledFields": ["Back"],
        "decks": [{"id": words, "name": "Words"}],
    }, body
    note = note_by_guid("guid-1")
    assert note["Front"] == "edited by the user" and note["Back"] == "[sound:word_1.mp3]", note.fields
    assert sorted(note.tags) == ["Migaku::card::42", "mine"], note.tags
    assert len(notices) == 1 and notices[0].note_text and not notices[0].study_queues, notices
    assert undo_labels[-1] == "Update Note", undo_labels

    # A field the user cleared in an Anki editor keeps markup such as <br>, and still counts as empty. A field holding
    # only an image, a recording or any other markup an editor does not leave behind is the user's, and is kept.
    for cleared in ("<div><br></div>", " &nbsp;<br/>", "<span><b> </b></span>&#160;", "&#xA0;<p></p>"):
        for kept in (
            '<img src="mine.png">',
            '<audio src="mine.mp3"></audio>',
            '<video src="mine.mp4"></video>',
            '<object data="mine.pdf"></object>',
            '<embed src="mine.pdf">',
            '<iframe src="https://example.com"></iframe>',
            '<svg viewBox="0 0 1 1"></svg>',
            '<a href="https://example.com/mine"></a>',
            '<span style="color: red">&nbsp;</span>',
            "<!-- mine -->",
            "<hr>",
            "[sound:mine.mp3]",
            "<div>x</div>",
        ):
            note["Front"] = cleared
            note["Back"] = kept
            col.update_note(note)
            code, body = await post(request())
            assert code == 200 and body["filledFields"] == ["Front"], (cleared, kept, code, body)
            note = note_by_guid("guid-1")
            assert note["Front"] == '学ぶ<img src="word_1.png">' and note["Back"] == kept, note.fields
    note["Back"] = "[sound:word_1.mp3]"
    col.update_note(note)

    # Nothing to fill and no tag missing leaves the note alone and sends no change notice.
    notices.clear()
    note = col.get_note(note.id)
    modified = (note.mod, note.usn)
    code, body = await post(request())
    assert code == 200 and body["changed"] is False and body["filledFields"] == [], (code, body)
    note = note_by_guid("guid-1")
    assert (note.mod, note.usn) == modified, ((note.mod, note.usn), modified)
    assert notices == [], notices

    # A card sent again with nothing to fill still gives its note the card's tag, if the user took it off.
    note.tags = []
    col.update_note(note)
    code, body = await post(request())
    assert code == 200 and body["changed"] is True and body["filledFields"] == [], (code, body)
    note = note_by_guid("guid-1")
    assert note.tags == ["Migaku::card::42"], note.tags

    # A note another app added has the card's tag, in any case, but a GUID of its own, and it is still the card's note.
    from_phone = col.new_note(basic)
    from_phone["Front"] = "猫"
    from_phone.tags = ["migaku::card::77"]
    col.add_note(from_phone, words)
    code, body = await post(request(guid="guid-77", tags=["Migaku::card::77"], fields={"Front": "other", "Back": "ねこ"}, media=[]))
    assert code == 200, (code, body)
    assert body == {
        "noteId": from_phone.id,
        "created": False,
        "changed": True,
        "filledFields": ["Back"],
        "decks": [{"id": words, "name": "Words"}],
    }, body
    assert notes_with_guid("guid-77") == 0
    assert col.get_note(from_phone.id).tags == ["migaku::card::77"], col.get_note(from_phone.id).tags
    # The tag is matched whole, so card 7 is not card 77.
    code, body = await post(request(guid="guid-7", tags=["Migaku::card::7"], fields={"Front": "七"}, media=[]))
    assert code == 200 and body["created"] is True, (code, body)

    # A note already in another deck and note type stays there, and only its empty fields are filled.
    cloze = col.models.by_name("Cloze")
    existing = col.new_note(cloze)
    existing["Text"] = "{{c1::学ぶ}}"
    existing.guid = "guid-2"
    col.add_note(existing, sentences)
    code, body = await post(
        request(
            guid="guid-2",
            fields={"Text": "other", "Back Extra": '<img src="word_2.png">', "Front": "not in Cloze"},
            media=[("word_2.png", IMAGE), ("unused_2.png", IMAGE)],
        )
    )
    assert code == 200, (code, body)
    assert body["created"] is False and body["filledFields"] == ["Back Extra"], body
    # The answer names the deck the note is in, not the one the request asked for.
    assert body["decks"] == [{"id": sentences, "name": "Sentences"}], body
    existing = note_by_guid("guid-2")
    assert existing.note_type()["id"] == cloze["id"], existing.note_type()["name"]
    assert {card.did for card in existing.cards()} == {sentences}, existing.cards()
    assert existing["Text"] == "{{c1::学ぶ}}" and existing["Back Extra"] == '<img src="word_2.png">', existing.fields
    # Only the files the written fields use are added, so the media folder gains nothing unused.
    assert (media_dir / "word_2.png").exists() and not (media_dir / "unused_2.png").exists()

    # A file of the user's under the same name in another case is never shown on a Migaku card.
    (media_dir / "Thumb.jpg").write_bytes(b"the user's own picture")
    before = media_names()
    code, body = await post(
        request(guid="guid-5", tags=["Migaku::card::5"], fields={"Front": '<img src="thumb.jpg">'}, media=[("thumb.jpg", IMAGE)])
    )
    assert code == 200 and body == {"error": "media_name_taken", "fileName": "Thumb.jpg"}, (code, body)
    assert notes_with_guid("guid-5") == 0
    assert media_names() == before and (media_dir / "Thumb.jpg").read_bytes() == b"the user's own picture"

    # A field naming a file the request does not carry and the folder does not have is refused.
    code, body = await post(
        request(guid="guid-6", tags=["Migaku::card::6"], fields={"Front": '<img src="gone_6.png">[sound:word_1.mp3]', "Back": '<img src="gone_6.png">'}, media=[])
    )
    assert code == 200 and body == {"error": "media_missing", "files": ["gone_6.png"]}, (code, body)
    assert notes_with_guid("guid-6") == 0

    # A refused new note writes no media: every check runs before the first file.
    notes_before = col.note_count()
    refused = {"guid": "guid-3", "tags": ["Migaku::card::3"], "fields": {"Front": '<img src="refused_3.png">'}, "media": [("refused_3.png", IMAGE)]}
    for payload, error in (
        (request(**refused, deck_id=999), {"error": "deck_missing"}),
        (request(**refused, deck_id=filtered), {"error": "deck_filtered"}),
        (request(**refused, note_type_id=999), {"error": "note_type_missing"}),
        (request(**{**refused, "fields": {**refused["fields"], "Reading": "まなぶ"}}), {"error": "fields_missing", "fields": ["Reading"]}),
        # A note with nothing in any field would show the user an empty card.
        (request(**{**refused, "fields": {"Front": "", "Back": " \n "}}), {"error": "note_empty"}),
        # Markup an editor leaves behind shows nothing either.
        (request(**{**refused, "fields": {"Front": "<div><br></div>", "Back": "&nbsp;"}}), {"error": "note_empty"}),
    ):
        code, body = await post(payload)
        assert code == 200 and body == error, (code, body)
    assert col.note_count() == notes_before
    assert not (media_dir / "refused_3.png").exists()
    # The same request is written once it is valid, so the refusals above were about the note and not the file.
    code, body = await post(request(**refused))
    assert code == 200 and (media_dir / "refused_3.png").read_bytes() == IMAGE, (code, body)

    # When saving the note fails, the files this request wrote are removed, the ones already there are kept, and
    # the client gets a code rather than a page.
    add = col.add_note
    col.add_note = lambda note, deck_id: (_ for _ in ()).throw(RuntimeError("disk full"))
    try:
        code, body = await post(
            request(
                guid="guid-8",
                tags=["Migaku::card::8"],
                fields={"Front": '<img src="new_8.png"><img src="word_1.png">'},
                media=[("new_8.png", IMAGE), ("word_1.png", IMAGE)],
            )
        )
    finally:
        col.add_note = add
    assert code == 200 and body == {"error": "write_failed"}, (code, body)
    assert not (media_dir / "new_8.png").exists() and (media_dir / "word_1.png").read_bytes() == IMAGE
    assert not list(media_dir.glob("*.partial")), media_names()

    # A file whose write fails leaves nothing behind, under its own name or a temporary one.
    replace = os.replace
    os.replace = lambda source, target: (_ for _ in ()).throw(OSError("disk full"))
    try:
        code, body = await post(
            request(guid="guid-10", tags=["Migaku::card::10"], fields={"Front": '<img src="new_10.png">'}, media=[("new_10.png", IMAGE)])
        )
    finally:
        os.replace = replace
    assert code == 200 and body == {"error": "write_failed"}, (code, body)
    assert not [name for name in media_names() if name.startswith("new_10")], media_names()
    assert notes_with_guid("guid-10") == 0

    # A new note leaves out a given value that is empty by the rule, and does not report it as written.
    code, body = await post(request(guid="guid-12", tags=["Migaku::card::12"], fields={"Front": "学ぶ", "Back": "<br>"}, media=[]))
    assert code == 200 and body["created"] is True and body["filledFields"] == ["Front"], (code, body)
    assert note_by_guid("guid-12")["Back"] == "", note_by_guid("guid-12").fields

    # A Migaku note type takes the note core renders for it, field names with spaces included.
    japanese = col.models.new("Migaku Japanese")
    for name in Languages["ja"].fields:
        col.models.add_field(japanese, col.models.new_field(name))
    template = col.models.new_template("Sentence")
    template["qfmt"] = "{{Sentence}}"
    template["afmt"] = "{{Target Word}}"
    col.models.add_template(japanese, template)
    col.models.add_dict(japanese)
    japanese = col.models.by_name("Migaku Japanese")
    code, body = await post(
        request(
            guid="guid-9",
            note_type_id=japanese["id"],
            tags=["Migaku::card::9", "Mining"],
            fields={
                "Sentence": "<b>学ぶ</b>のが好き",
                "Target Word": "学[まな]ぶ",
                "Sentence Audio": "[sound:word_1.mp3]",
                "Is Vocabulary Card": "",
            },
            media=[("word_1.mp3", AUDIO)],
        )
    )
    assert code == 200 and body["filledFields"] == ["Sentence", "Target Word", "Sentence Audio"], (code, body)
    migaku_note = note_by_guid("guid-9")
    assert migaku_note["Target Word"] == "学[まな]ぶ" and migaku_note["Is Vocabulary Card"] == "", migaku_note.fields
    assert sorted(migaku_note.tags) == ["Migaku::card::9", "Mining"], migaku_note.tags

    for payload, error in (
        (b"not json", {"error": "invalid_request", "part": "body"}),
        ({**request(), "deckId": "1"}, {"error": "invalid_request", "part": "notes[0].deckId"}),
        ({**request(), "deckId": True}, {"error": "invalid_request", "part": "notes[0].deckId"}),
        ({**request(), "noteTypeId": 0}, {"error": "invalid_request", "part": "notes[0].noteTypeId"}),
        (request(tags=["two words"]), {"error": "invalid_request", "part": "notes[0].note.tags"}),
        (request(media=[("../escape.png", IMAGE)]), {"error": "invalid_request", "part": "notes[0].media.fileName", "fileName": "../escape.png"}),
        (
            request(media=[("a.png/../../escape.png", IMAGE)]),
            {"error": "invalid_request", "part": "notes[0].media.fileName", "fileName": "a.png/../../escape.png"},
        ),
        (
            request(media=[("pic_12.png", IMAGE), ("Pic_12.png", IMAGE)]),
            {"error": "invalid_request", "part": "notes[0].media.fileName", "fileName": "Pic_12.png"},
        ),
        (
            {**request(), "media": [{"fileName": "word_1.png", "data": "aGVsbG8=!"}]},
            {"error": "invalid_request", "part": "notes[0].media.data", "fileName": "word_1.png"},
        ),
    ):
        code, body = await post(payload)
        assert code == 400 and body == error, (code, body)

    # A card larger than the server's own limit but within the route's is written.
    code, body = await post(
        request(guid="guid-11", tags=["Migaku::card::11"], fields={"Front": '<img src="big_11.png">'}, media=[("big_11.png", b"x" * 8192)])
    )
    assert code == 200 and (media_dir / "big_11.png").stat().st_size == 8192, (code, body)

    # An oversized card is refused from its declared size, before its body is read, even past the server's own limit,
    # where the server would otherwise drop the connection.
    limited_body.MAX_REQUEST_BYTES = 1024
    code, body = await post(request(guid="guid-4", media=[("big_4.png", b"x" * 8192)]))
    assert code == 413 and body == {"error": "too_large", "maxBytes": 1024}, (code, body)
    assert notes_with_guid("guid-4") == 0
    # A body sent in chunks declares no size, and is refused once it has arrived, still past the server's own limit.
    code, body = await post(request(guid="guid-4", media=[("big_4.png", b"x" * 8192)]), chunked=True)
    assert code == 413 and body == {"error": "too_large", "maxBytes": 1024}, (code, body)
    assert notes_with_guid("guid-4") == 0


async def main():
    global port
    application = tornado.web.Application([("/anki-add-note", handler.AddNoteHandler)], connection=None)
    # A server limit below the request's size stands in for the server's default limit and a card larger than it.
    server = application.listen(0, address="127.0.0.1", max_body_size=4096)
    (sock,) = server._sockets.values()
    port = sock.getsockname()[1]
    try:
        await check()
        await check_guard()
        await check_write_failure()
        await check_deck_read_failure()
    finally:
        server.stop()


asyncio.run(main())
col.close()
print("add_note_test passed")
