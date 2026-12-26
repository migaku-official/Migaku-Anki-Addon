"""
Fills a card's fields without syntax for every mix of card language, state of the target word, and other text quoted in
the sentence.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `python tests/anki/card_syntax_language_test.py`.
"""

import importlib
import itertools
import sys
import time
import types
from pathlib import Path

root = Path(__file__).parents[2]
sys.path.insert(0, str(root / "src" / "lib" / "shared"))

import aqt  # noqa: F401

addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
connection = types.ModuleType("addon.migaku_connection")
connection.__path__ = [str(root / "src" / "migaku_connection")]
config = types.ModuleType("addon.config")
config.get = lambda key, default=None: default
sys.modules.update({"addon": addon, "addon.migaku_connection": connection, "addon.config": config})
card_fields_from_dict = importlib.import_module("addon.card_types").card_fields_from_dict
Languages = importlib.import_module("addon.languages").Languages

# What Migaku writes in each language: a word with syntax and without, and the same for a sentence
LANGUAGES = {
    "Japanese": ("遠[とお,とおい;h]い", "遠い", "街[まち;n2]まで 遠[とお,とおい;h]い です[;a]{。}", "街まで遠いです。"),
    "Japanese, Latin word": ("DVD[でぃーぶいでぃー;h]", "DVD", "DVD[でぃーぶいでぃー;h] を 見[み,みる;k1]る", "DVDを見る"),
    "Japanese, no readings": ("です[;a]", "です", "です[;a] よ", "ですよ"),
    "Mandarin": ("国安[guo2 an1;nz]", "国安", "你[ni3;r]会[hui4;v|kuai4;v]吗[ma5;y]？", "你会吗？"),
    "Mandarin, ü": ("绿[lü4;a]", "绿", "绿[lü4;a]色[se4;n]", "绿色"),
    "Cantonese": ("鍾意[zung1 ji3;v]", "鍾意", "佢[*keoi5;un]好[hou2;a]鍾意[zung1 ji3;v]", "佢好鍾意"),
    "Korean": ("먹다[먹다:v:먹따:$:]", "먹다", "나는[$:np,jx] 책을[$:nng,jko] 먹다[먹다:v:먹따:$:]", "나는 책을 먹다"),
    "Korean, Chinese characters": ("大學[$:hj]", "大學", "大學[$:hj] 갑시다[가다:v::$:]", "大學 갑시다"),
    "English": ("runs[run,VERB,ɹʌnz]", "runs", "He[he,PRON,hi] runs[run,VERB,ɹʌnz].", "He runs."),
    "German": ("Hund[Hund,NOUN,m]", "Hund", "Der[der,DET,] Hund[Hund,NOUN,m] läuft[laufen,VERB,].", "Der Hund läuft."),
    "Vietnamese": ("(xin chào)[xin chào,excl]", "xin chào", "(tôi)[tôi,pron] (chạy)[chạy,v].", "tôi chạy."),
    "Italian": ("(cane)[cane,noun,m]", "cane", "(il)[il,det,m] (cane)[cane,noun,m].", "il cane."),
}
# Text that stays as it is in every language
OTHER_TEXT = [
    "",
    "Is it far? ",
    '<img src="a b.png">',
    "[sound:a b.mp3]",
    "<br>(走る) 「ok」",
    "<br>アリエン, 店",
    "<br>你会吗？",
    "<br>한국어 책",
    "<br>le mot, tôi",
]
# The user's own notes. Right after a word, only the Japanese rule can tell them from syntax and keeps them.
NOTES = ["", "<br>店[note]", "<br>x [ep3;12:04]", "<br>한국어 [note]", "<br>店 [a, b]"]

count = 0
for (language, fields), other, note, first in itertools.product(LANGUAGES.items(), OTHER_TEXT, NOTES, (True, False)):
    word, plain_word, syntax, plain = fields
    kept_note = note if language.startswith("Japanese") else note.replace("店[note]", "店")
    if first:
        sentence, expected = f"{other}{note}<br>{syntax}", f"{other}{kept_note}<br>{plain}"
    else:
        sentence, expected = f"{syntax}<br>{other}{note}", f"{plain}<br>{other}{kept_note}"
    # The word with syntax, without, missing, only markup, and a word from another alphabet as in 店 called "OK"
    targets = [(word, plain_word), (plain_word, plain_word), ("", ""), ("<br>", "<br>"), ("OK", "OK")]
    for target, plain_target in targets:
        card = card_fields_from_dict({"targetWord": target, "sentence": sentence})
        found = (card.targetWordNoSyntax, card.sentenceNoSyntax)
        assert found == (plain_target, expected), (language, target, sentence, found, expected)
        count += 1

for word, sentence, plain_word, plain in [
    # The word's syntax decides before the sentence's, and the most frequent syntax decides in a sentence.
    ("run[run,VERB,ɹʌn]", "run 走[はし,はしる;k2]る 店[みせ;o]", "run", "run 走る 店"),
    ("", "走[はし,はしる;k2]る 店, he[he,PRON,hi] runs[run,VERB,ɹʌnz]", "", "走る 店, he runs"),
    # Formatting between a word and its brackets
    ("", "<b>食</b>[た,たべる;k1]べる 店[みせ;o]", "", "<b>食</b>べる店"),
    # One reading is enough to tell Chinese
    ("绿", "绿[lü4;a] 店", "绿", "绿 店"),
    ("佢", "佢[*keoi5;un] 店", "佢", "佢 店"),
    ("大學[$:hj]", "", "大學", ""),
    ("大學", "大學[$:hj] 大學", "大學", "大學 大學"),
    # Notes and sounds do not decide.
    ("店", "店{!} [memo;x]", "店", "店! [memo;x]"),
    ("店", "店{!} [x1&amp;y]", "店", "店! [x1&amp;y]"),
    ("店", "店{!} [ep3; x]", "店", "店! [ep3; x]"),
    ("店", "店{!}[sound:a1;b.mp3]", "店", "店![sound:a1;b.mp3]"),
    ("店", "店{!} [as in ni3;x]", "店", "店! [as in ni3;x]"),
    ("", "ok[sound:a,b.mp3] ok[sound:c,d.mp3] です[;a]{。}", "", "ok[sound:a,b.mp3] ok[sound:c,d.mp3] です。"),
    ("", "[sound:a.mp3][a,b] [sound:c.mp3][a,b] です[;a]{。}", "", "[sound:a.mp3][a,b] [sound:c.mp3][a,b] です。"),
    ("", "ok[note][a,b] ok[note][a,b] です[;a]{。}", "", "ok[note][a,b] ok[note][a,b] です。"),
    ("", "x[note] y[note] です[;a]{。}", "", "x[note] y[note] です。"),
    ("", "店[a,b]{!} 犬[a,b]{!} です[;a]{。}", "", "店[a,b]! 犬[a,b]! です。"),
    # A card without any syntax goes by its word.
    ("店", "店{!}", "店", "店!"),
    ("한국어", "나는 책 {a}", "한국어", "나는 책 {a}"),
    ("mot", "le mot 店[note] {là}", "mot", "le mot 店 {là}"),
]:
    card = card_fields_from_dict({"targetWord": word, "sentence": sentence})
    found = (card.targetWordNoSyntax, card.sentenceNoSyntax)
    assert found == (plain_word, plain), (word, sentence, found)

# A language's own rule, which the editor, the Browse window and the import to Migaku use
for text, expected in [
    # What Migaku writes
    ("(xin chào)[xin chào,intj|chào,verb] (được)[được,verb]!", "xin chào được!"),
    ("(Ho)[avere,verb,m] (salutato)[salutare,verb,m] (d')[di,adp]acqua", "Ho salutato d'acqua"),
    ("l'[le,art,m]eau cafe\u0301[café,noun,m]", "l'eau cafe\u0301"),
    ("He[he,PRON,hi] runs[run,VERB,ɹʌnz].", "He runs."),
    ("你[ni3;r]好[;a]吗[ma5;y]？", "你好吗？"),
    ("나는[$:np,jx] 먹다[먹다:v:먹따:$:]", "나는 먹다"),
    # Formatting around the word
    ("<b>runs</b>[run,VERB,ɹʌnz] (<i>xin chào</i>)[xin chào,intj]", "<b>runs</b> <i>xin chào</i>"),
    # The user's own brackets and parentheses
    ("[rʌn] to move fast [verb]", "[rʌn] to move fast [verb]"),
    ("to run&nbsp;[verb]<br>[note] (see below) [1]", "to run&nbsp;[verb]<br>[note] (see below) [1]"),
    ("<div>to run</div>[verb]", "<div>to run</div>[verb]"),
    # Anki's codes for formulas
    ("[$]x[/$] [latex]x^2[/latex]", "[$]x[/$] [latex]x^2[/latex]"),
    # Sounds, also right after a word
    ("run[sound:x.mp3] (run)[sound:x.mp3] runs[run,VERB,ɹʌnz][sound:x.mp3]", "run[sound:x.mp3] (run)[sound:x.mp3] runs[sound:x.mp3]"),
]:
    for lang in Languages:
        if lang.code != "ja":
            assert lang.remove_syntax(text) == expected, (lang.code, text, lang.remove_syntax(text))

# Long text without a bracket, as pasting from a web page can leave it
for text in ("(" * 20000, "(one " * 5000, "日本語 " * 5000, '<span style="color: red">日本</span></span></b> ' * 600, "</b>" * 3000):
    start = time.perf_counter()
    card_fields_from_dict({"targetWord": "", "sentence": text})
    assert time.perf_counter() - start < 1, text[:50]
print(f"card_syntax_language_test passed, {count} cards")
