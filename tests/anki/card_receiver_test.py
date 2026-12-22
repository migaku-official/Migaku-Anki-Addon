"""
Sends cards to /receive on a real server and collection, with the Add window's note type, deck and field mapping
stood in for.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `python tests/anki/card_receiver_test.py`.
"""

import asyncio
import importlib
import json
import os
import sys
import tempfile
import types
from pathlib import Path

root = Path(__file__).parents[2]
sys.path.insert(0, str(root / "src" / "lib" / "shared"))

import aqt
import tornado.httpclient
import tornado.web
from anki.collection import Collection

# Load the handler without the package __init__ files, the config module and the editor, which need Anki's main
# window. The Add window maps the card's word and sentence to the note type's two fields.
mapping = {"Front": "targetWord", "Back": "sentence"}
col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
basic = col.models.by_name("Basic")
words = col.decks.id("Words")
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
connection = types.ModuleType("addon.migaku_connection")
connection.__path__ = [str(root / "src" / "migaku_connection")]
config = types.ModuleType("addon.config")
config.get = lambda key, default=None: default
editor = types.ModuleType("addon.editor")
editor.__path__ = []
current_editor = types.ModuleType("addon.editor.current_editor")
current_editor.get_add_cards_info = lambda: {
    "notetype": basic,
    "fields": mapping,
    "tags": [],
    "deck_id": words,
}
current_editor.map_to_add_cards = lambda card: False
current_editor.add_cards_add_to_history = lambda note: None
sys.modules.update(
    {
        "addon": addon,
        "addon.migaku_connection": connection,
        "addon.config": config,
        "addon.editor": editor,
        "addon.editor.current_editor": current_editor,
    }
)
card_receiver = importlib.import_module("addon.migaku_connection.card_receiver")


class MainThread:
    def run_on_main(self, task):
        task()


tooltips = []
aqt.mw = types.SimpleNamespace(col=col, taskman=MainThread(), reset=lambda: None)
aqt.utils.tooltip = tooltips.append


async def post(card):
    client = tornado.httpclient.AsyncHTTPClient()
    response = await client.fetch(
        f"http://127.0.0.1:{port}/receive", method="POST", body=json.dumps(card), raise_error=False
    )
    return response.code, json.loads(response.body)


async def check():
    # A cleared card creator sends a card with nothing in it, which would be a note showing nothing.
    code, body = await post({"targetWord": "", "sentence": " ", "translation": "", "images": []})
    assert code == 400 and body == {"success": False, "error": "The card is empty."}, (code, body)
    assert col.note_count() == 0
    assert tooltips == ["Could not create Migaku Card: The card is empty."], tooltips

    # Markup that shows nothing, such as a line break, leaves the card as empty.
    code, body = await post({"targetWord": "<br>", "sentence": "<div> </div>"})
    assert code == 400 and body == {"success": False, "error": "The card is empty."}, (code, body)
    assert col.note_count() == 0

    # Filling either mapped field is enough.
    code, body = await post({"targetWord": "", "sentence": "日本語を学ぶ"})
    assert code == 200 and body["success"] and body["created"], (code, body)
    assert col.note_count() == 1
    assert col.get_note(col.find_notes("")[0])["Back"] == "日本語を学ぶ"

    # A field for text without syntax keeps everything that is not syntax, in every language.
    mapping.update(Front="targetWordNoSyntax", Back="sentenceNoSyntax")
    for name, word, sentence, plain_word, plain_sentence in [
        (
            "Japanese", "遠[とお,とおい;h]い", "街[まち;n2]まで 遠[とお,とおい;h]い{。 Is it far? [note]}",
            "遠い", "街まで遠い。 Is it far? [note]",
        ),
        (
            "Mandarin", "国安[guo2 an1;nz]", '你[ni3;r]会[hui4;v|kuai4;v]吗[ma5;y]？<img src="a.png"> how are you アリエン?',
            "国安", '你会吗？<img src="a.png"> how are you アリエン?',
        ),
        (
            "Cantonese", "鍾意[zung1 ji3;v]", "佢[*keoi5;un]好[hou2;a]鍾意[zung1 ji3;v] tea [sound:a b.mp3]",
            "鍾意", "佢好鍾意 tea [sound:a b.mp3]",
        ),
        ("Mandarin, only the word has readings", "查[Zha1;动词]", "查 it", "查", "查 it"),
        ("Mandarin, only the sentence has readings", "中国", "中国[!zhong1 guo2;地名] map", "中国", "中国 map"),
        ("Japanese with a note", "街[まち;n2]", "街[まち;n2] を 見[み,みる;k1]る [memo;x]", "街", "街を見る [memo;x]"),
        ("Japanese without a word", "", "この 店[みせ;o] は 広[ひろ,ひろい;k2]い です[;a]{。}", "", "この店は広いです。"),
        ("Mandarin without a word", "", "这[zhe4;r]是[shi4;v] tea {hot}", "", "这是 tea {hot}"),
        ("Korean without a word", "", "나는 한국어[$:nnp] 책", "", "나는 한국어 책"),
        ("French that quotes Japanese", "mot", "le mot 店 [note] {là}", "mot", "le mot 店  {là}"),
        (
            "English without a word that quotes Japanese", "", "He[he,PRON,hi] runs[run,VERB,ɹʌnz] (走る) 「ok」",
            "", "He runs (走る) 「ok」",
        ),
        (
            "English that quotes Japanese syntax", "run[run,VERB,ɹʌn]",
            "He[he,PRON,hi] runs[run,VERB,ɹʌnz] 走[はし,はしる;k2]る", "run", "He runs 走る",
        ),
        ("Japanese with a Latin word", "{NHK}", "{NHK}を 見[み,みる;k1]る{。}", "NHK", "NHKを見る。"),
        ("Japanese without a word or readings", "", "です[;a]{。}", "", "です。"),
        ("Japanese without a word, Latin with a reading", "", "DVD[でぃーぶいでぃー;h]{!}", "", "DVD!"),
        ("Japanese word without readings", "店", "店{!}", "店", "店!"),
        ("Japanese with a line break as its word", "<br>", "この 店[みせ;o] は", "<br>", "この店は"),
        ("Mandarin with ü", "绿[lü4;a]", "绿[lü4;a] tea", "绿", "绿 tea"),
        (
            "Japanese with notes and a sound", "街[まち;n2]", "街[まち;n2] を 見[み,みる;k1]る [ep3; 12:04] [x1&amp;y][sound:a1;b.mp3]",
            "街", "街を見る [ep3; 12:04] [x1&amp;y][sound:a1;b.mp3]",
        ),
        ("Korean", "한국어[$:nnp]", "나는 한국어[$:nnp] 책", "한국어", "나는 한국어 책"),
    ]:
        code, body = await post({"targetWord": word, "sentence": sentence})
        assert code == 200, (name, code, body)
        note = col.get_note(body["id"])
        assert (note["Front"], note["Back"]) == (plain_word, plain_sentence), (name, note["Front"], note["Back"])


async def main():
    global port
    application = tornado.web.Application([("/receive", card_receiver.CardReceiver)], connection=None)
    server = application.listen(0, address="127.0.0.1")
    (sock,) = server._sockets.values()
    port = sock.getsockname()[1]
    try:
        await check()
    finally:
        server.stop()


asyncio.run(main())
col.close()
print("card_receiver_test passed")
