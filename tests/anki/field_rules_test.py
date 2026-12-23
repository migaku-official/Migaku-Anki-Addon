"""
Runs the user's Field Settings rules on cards from both routes, /create and /anki-add-note, in a real collection.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `python tests/anki/field_rules_test.py`.
"""

import importlib
import json
import logging
import os
import sys
import tempfile
import types
from pathlib import Path

root = Path(__file__).parents[2]
sys.path.insert(0, str(root / "src" / "lib" / "shared"))

import aqt
from anki.collection import Collection

# Load the modules without the package __init__ files and the config module, which need Anki's main window.
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
connection = types.ModuleType("addon.migaku_connection")
connection.__path__ = [str(root / "src" / "migaku_connection")]
settings = {}
config = types.ModuleType("addon.config")
config.get = lambda key, default=None: settings.get(key, default)
inplace_editor = types.ModuleType("addon.inplace_editor")
inplace_editor.reviewer_reshow = None
editor = types.ModuleType("addon.editor")
editor.__path__ = []
current_editor = types.ModuleType("addon.editor.current_editor")
current_editor.get_current_note_info = None
current_editor.get_add_cards_info = current_editor.map_to_add_cards = current_editor.add_cards_add_to_history = None
sys.modules.update(
    {
        "addon": addon,
        "addon.migaku_connection": connection,
        "addon.config": config,
        "addon.inplace_editor": inplace_editor,
        "addon.editor": editor,
        "addon.editor.current_editor": current_editor,
    }
)
add_note = importlib.import_module("addon.add_note")
field_rules = importlib.import_module("addon.field_rules")
card_creator = importlib.import_module("addon.migaku_connection.card_creator")

logged = []


class Recorder(logging.Handler):
    def emit(self, record):
        logged.append(record.getMessage())


logging.getLogger("migaku").addHandler(Recorder())
logging.getLogger("migaku").propagate = False

col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
note_type = col.models.new("Mined")
for field in ("Word", "Sentence", "Translated Sentence", "Sentence Audio", "Example Sentences", "Picture"):
    col.models.add_field(note_type, col.models.new_field(field))
template = col.models.new_template("Card 1")
template["qfmt"], template["afmt"] = "{{Word}}{{Sentence}}", "{{Picture}}"
col.models.add_template(note_type, template)
note_type["id"] = col.models.add_dict(note_type).id
deck = col.decks.id("Mined")
aqt.mw = types.SimpleNamespace(
    col=col, reset=lambda: None, taskman=types.SimpleNamespace(run_on_main=lambda task: task())
)

# A card never studied in Migaku, as a deck send describes it.
NEW_CARD = {
    "type": 0,
    "queue": 0,
    "due": None,
    "interval": 0,
    "ease": 2500,
    "reviews": 0,
    "lapses": 0,
    "memoryState": None,
    "lastReview": None,
}

guids = iter(range(1, 1000))


def rule(fields, regex, replacement=""):
    return {"field_names": fields, "regex": regex, "replacement": replacement}


def use(line_breaks=None, *rules):
    """
    Saves these settings as the page does: `line_breaks` is the replacement, or None with the box unticked.
    """
    settings.clear()
    settings["remove_sentence_linebreaks"] = line_breaks is not None
    settings["sentence_linebreak_replacement"] = line_breaks or ""
    settings["field_regex"] = list(rules)
    logged.clear()


def send(fields, guid=None, media=None, **entry):
    """
    Adds one card as /anki-add-note does, from the request's JSON on.
    """
    guid = guid or f"guid-{next(guids)}"
    body = {
        "notes": [
            {
                "deckId": deck,
                "noteTypeId": note_type["id"],
                "note": {
                    "guid": guid,
                    "tags": [f"Migaku::card::{guid}"],
                    "fields": [{"name": name, "html": html, "mediaIds": []} for name, html in fields.items()],
                },
                "media": [{"fileName": name, "data": "SUQz"} for name in media or []],
                **entry,
            }
        ]
    }
    (note,) = add_note.parse_request(json.dumps(body).encode())
    answer, _ = add_note.add_note(col, **note)
    return answer, written(answer["noteId"])


def create(fields):
    """
    Adds one card as /create does.
    """
    replies = []
    handler = card_creator.CardCreator.__new__(card_creator.CardCreator)
    handler.request = types.SimpleNamespace(files={})
    handler.finish = replies.append
    handler.create_card(
        json.dumps(
            {
                "noteTypeId": note_type["id"],
                "deckId": deck,
                "fields": [{"name": name, "content": html} for name, html in fields.items()],
            }
        )
    )
    return written(json.loads(replies[0])["id"])


def written(note_id):
    return {name: html for name, html in col.get_note(note_id).items() if html}


CARD = {"Word": "学ぶ", "Sentence": "一<br>二<br />三<BR>四", "Translated Sentence": "one<br/>two", "Picture": "a<br>b"}
CASES = [
    ("no rules", (), CARD),
    ("line breaks joined", ("",), {**CARD, "Sentence": "一二三<BR>四", "Translated Sentence": "onetwo"}),
    ("line breaks replaced", (" / ",), {**CARD, "Sentence": "一 / 二 / 三<BR>四", "Translated Sentence": "one / two"}),
    ("a substitution", (None, rule(["Word", "Picture"], "[ab学]", "x")), {**CARD, "Word": "xぶ", "Picture": "x<xr>x"}),
    ("a group in a replacement", (None, rule(["Word"], "(学)(ぶ)", r"\2\1")), {**CARD, "Word": "ぶ学"}),
    (
        "rules in the user's order, after the line breaks",
        ("-", rule(["Sentence"], "-", "+"), rule(["Sentence"], r"\+", "*")),
        {**CARD, "Sentence": "一*二*三<BR>四", "Translated Sentence": "one-two"},
    ),
]
for name, rules, expected in CASES:
    use(*rules)
    assert send(CARD)[1] == expected, (name, send(CARD)[1])
    assert create(CARD) == expected, (name, create(CARD))
    assert not logged, (name, logged)

# Sentences of several lines as the browser extension sends them: typed ones with `<br>`, pasted ones in paragraphs.
TYPED = "<strong>病院[びょういん;h]</strong>で 友達[ともだち;h] に 会[あ;k1]いました{。}<br>元気[げんき;a] でし[;a]た{。}"
PASTED = (
    "<p><strong>図書館[としょかん;n2]</strong>で 本[ほん;a] を 読[よ;k1]みます{。}</p>"
    "<p>毎日[まいにち;a] 行[ゆ;h]きます{。}</p>"
)
TYPED_JOINED = TYPED.replace("<br>", " / ")
PASTED_JOINED = (
    "<p><strong>図書館[としょかん;n2]</strong>で 本[ほん;a] を 読[よ;k1]みます{。} / 毎日[まいにち;a] 行[ゆ;h]きます{。}</p>"
)
for html, joined in [
    (TYPED, TYPED_JOINED),
    (PASTED, PASTED_JOINED),
    (PASTED.replace("</p><p>", "</p>\n<p>"), PASTED_JOINED),
    # An empty line counts the same in both forms
    ("一<br><br>二", "一 /  / 二"),
    ("<p>一</p><p></p><p>二</p>", "<p>一 /  / 二</p>"),
    # One paragraph around the whole text is no line break
    ("<p>一</p>", "<p>一</p>"),
]:
    lines = {"Word": html, "Sentence": html}
    for route in (lambda: send(lines)[1], lambda: create(lines)):
        use(" / ")
        assert route() == {"Word": html, "Sentence": joined}, (html, route())
        use(None)
        assert route() == lines, (html, route())

# An example, as the extension sends it, stays apart from its translation, and so do two recordings.
APART = {
    "Example Sentences": "<p><strong>図書館にいるの？</strong></p><p>Are you in the library?</p>",
    "Sentence Audio": "[sound:aud_1.m4a]<br>[sound:aud_2.m4a]",
}
use(" / ")
assert send(APART, media=["aud_1.m4a", "aud_2.m4a"])[1] == APART and create(APART) == APART

# A rule that cannot run costs neither the card nor the rules after it.
for broken in [
    rule(["Word"], "("),
    rule(["Word"], "学", r"\1"),
    rule(["Word"], "学", r"\g<missing>"),
    # Rules the page never saves, but a user can write in Anki's window for an add-on's config.
    {"field_names": ["Word"], "regex": "学"},
    {"field_names": ["Word"], "replacement": "x"},
    {"field_names": None, "regex": "学", "replacement": "x"},
    None,
]:
    use(None, broken, rule(["Word"], "ぶ", "び"))
    for route in (lambda: send({"Word": "学ぶ"})[1], lambda: create({"Word": "学ぶ"})):
        logged.clear()
        assert route() == {"Word": "学び"}, broken
        assert len(logged) == 1, (broken, logged)
settings["field_regex"] = None
assert send(CARD)[1] == CARD and create(CARD) == CARD
use("\\", rule(["Sentence"], "一", "1"))
for sentence in (send(CARD)[1]["Sentence"], create(CARD)["Sentence"]):
    assert sentence == "1<br>二<br />三<BR>四", sentence

# On /anki-add-note, which refuses a note naming a file nobody has, a rule that breaks a file name is left out for that
# field only.
MEDIA = {
    "Word": "3月",
    "Sentence Audio": "[sound:aud_31b0.m4a]<br>[sound:aud_7.m4a]",
    "Picture": '<img src="img_8f2c.webp">',
}
FILES = ["aud_31b0.m4a", "aud_7.m4a", "img_8f2c.webp"]
use(None, rule(["Word", "Sentence Audio", "Picture"], r"\d"))
assert send(MEDIA, media=FILES)[1] == {**MEDIA, "Word": "月"}
assert len(logged) == 2, logged
assert set(FILES) <= set(os.listdir(col.media.dir()))
# A rule may still take a file out, point to one the media folder has, and change what stands around one.
use("", rule(["Picture"], "<img[^>]*>", "none"))
audio = {"Sentence Audio": "[sound:new_1.m4a]<br>[sound:new_2.m4a]", "Picture": MEDIA["Picture"]}
assert send(audio, media=["new_1.m4a", "new_2.m4a", "img_8f2c.webp"])[1] == {
    "Sentence Audio": "[sound:new_1.m4a]<br>[sound:new_2.m4a]",
    "Picture": "none",
}
use(None, rule(["Word"], "$", '<img src="img_8f2c.webp">'))
assert send({"Word": "月"})[1] == {"Word": '月<img src="img_8f2c.webp">'}
assert not logged, logged

# A rule that changes nothing in a field is never blamed for the file the field names.
use(None, rule(["Picture"], "z"))
assert field_rules.apply_field_rules("a", "Picture", accepts=lambda changed: False) == "a"
assert not logged, logged

# Rules that empty some fields leave those out, and rules that empty all of them are not used for that card.
use(None, rule(["Word"], ".*"))
answer, fields = send({"Word": "学ぶ", "Sentence": "好き"}, guid="guid-emptied")
assert fields == {"Sentence": "好き"} and answer["filledFields"] == ["Sentence"], (answer, fields)
answer, fields = send({"Word": "学ぶ"}, guid="guid-all-emptied")
assert fields == {"Word": "学ぶ"} and answer["filledFields"] == ["Word"], (answer, fields)
assert len(logged) == 1, logged
# Neither card changes when it is sent again.
for guid, sent in [("guid-emptied", {"Word": "学ぶ", "Sentence": "好き"}), ("guid-all-emptied", {"Word": "学ぶ"})]:
    before = written(col.db.scalar("SELECT id FROM notes WHERE guid = ?", guid))
    answer, fields = send(sent, guid=guid)
    assert fields == before and not answer["created"] and not answer["changed"], (guid, answer, fields)
# A field with nothing in it stays empty, whatever a rule would put there.
use(" / ", rule(["Word"], "^", "x"))
assert send({"Word": "", "Sentence": "<br>", "Picture": "a"})[1] == {"Picture": "a"}

# A card sent again gets no rule twice, and a field that arrives later gets the rules once.
use(None, rule(["Word", "Sentence"], "a", "aa"))
answer, fields = send({"Word": "a"}, guid="guid-again")
assert answer["created"] and fields == {"Word": "aa"}, (answer, fields)
answer, fields = send({"Word": "a"}, guid="guid-again")
assert not answer["created"] and not answer["changed"] and fields == {"Word": "aa"}, (answer, fields)
answer, fields = send({"Word": "a", "Sentence": "a"}, guid="guid-again")
assert answer["filledFields"] == ["Sentence"] and fields == {"Word": "aa", "Sentence": "aa"}, (answer, fields)

# A card of a deck sent from Migaku is written as given, when it was never studied and when it already has a note too.
use("", rule(["Word"], "."))
assert send(CARD, guid="guid-deck", schedule=NEW_CARD)[1] == CARD
answer, fields = send({**CARD, "Sentence Audio": "x<br>y"}, guid="guid-deck", schedule=NEW_CARD)
assert answer["filledFields"] == ["Sentence Audio"] and fields == {**CARD, "Sentence Audio": "x<br>y"}, (answer, fields)
assert not logged, logged

col.close()
print("field_rules_test passed")
