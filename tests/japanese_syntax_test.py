import importlib.util
import time
from pathlib import Path

path = Path(__file__).resolve().parents[1] / "src" / "languages" / "ja" / "__init__.py"
spec = importlib.util.spec_from_file_location("ja", path)
ja = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ja)

cases = [
    # What Migaku writes
    ("日本語[にほんご;h] を 勉強[べんきょう;h] し[,する;h]たくない です[;a] よ", "日本語を勉強したくないですよ"),
    ("さようなら[;n4,o]{。} じゃ[;h] あ", "さようなら。じゃあ"),
    ("を DVD[でぃーぶいでぃー;h] 100[ひゃく;o] 人[にん;a]", "をDVD100人"),
    ("50%[ごじゅっぱーせんと;n8] です[;]", "50%です"),
    ("今日[きょう;h]、 銃弾[じゅうだん;h]", "今日、銃弾"),
    ("街[まち;n2]{Is it far to town? [note]}<br>{100 %}", "街Is it far to town? [note]<br>100 %"),
    # Formatting, around a word and inside its brackets
    ("街[まち;n2] <b>駅[えき;a]</b> を", "街<b>駅</b>を"),
    ('街[<span style="color: red">まち;n2</span>] を', "街を"),
    ("街[<b>;n2</b>] を", "街を"),
    ("街[まち;n2&nbsp;] を", "街を"),
    ('街[まち;n2<img src="a.png">] を', '街[まち;n2<img src="a.png">] を'),
    # Every form of a word's brackets
    ("漢字[かんじ] を", "漢字を"),
    ("ｶﾅ[ｶﾅ] を", "ｶﾅを"),
    ("な[,ない;k1] い", "ない"),
    ("30分[さんじゅっぷん,分*ふん] を", "30分を"),
    ("今日[!きょう;a] を", "今日を"),
    ("取り扱[とりあつか,とりあつかう;k5,h;V]います", "取り扱います"),
    ("司[;h;人名] を", "司を"),
    ("食[た、たべる;k2]べる", "食べる"),
    # A word without a reading in kana gets itself as its reading
    ("花[はな;o] 々[々] が 咲[さ,さく;h]く", "花々が咲く"),
    ("部屋[へや;o] 々々[々々] は", "部屋々々は"),
    ("<b>〆[〆]</b> は", "<b>〆</b>は"),
    ("20℃[にじゅうど;h] 50%[ごじゅっぱーせんと;h] 50％[ごじゅっぱーせんと;h] Ａ[えー;h] ゝ[;h]", "20℃50%50％Ａゝ"),
    # The mark of が as a character of its own
    ("か\u3099[が;h] 街[ﾏﾁ]", "か\u3099街"),
    # The user's own text
    (
        "街[まち;n2]まで 遠[とお;h]い です[;] か？<br>Is it far to town?[sound:hypertts 1.mp3]",
        "街まで遠いですか？<br>Is it far to town?[sound:hypertts 1.mp3]",
    ),
    ("街まで遠いですか？<br>Is it far [note] to town?", "街まで遠いですか？<br>Is it far [note] to town?"),
    ("学[まな;h]ぶ to learn", "学ぶ to learn"),
    ('街[まち;n2] <img src="a b.png">', '街 <img src="a b.png">'),
    ('<span style="color: red; font-size: 24px">街[まち;n2]</span>', '<span style="color: red; font-size: 24px">街</span>'),
    ("a [ b { c", "a [ b  c"),
    ("走[はし]る[動詞]", "走る[動詞]"),
    ("街[まち;n2] [例文] This is a pen", "街 [例文] This is a pen"),
    ("街[まち;n2]<br>See [NHK ニュース] today", "街<br>See [NHK ニュース] today"),
    ("街[まち;n2]<br>[ニュース] today", "街<br>[ニュース] today"),
    ('街[まち;n2]<br>図[<img src="a.png">]', '街<br>図[<img src="a.png">]'),
    ("街[まち;n2]<br>[ ] a[] b[, if any] c[;)]", "街<br>[ ] a[] b[, if any] c[;)]"),
    ("街[まち;n2]<br>[sound:街 駅.mp3]", "街<br>[sound:街 駅.mp3]"),
    ("街[まち;n2]{。 a} b", "街。 a b"),
    ("街[まち;n2] a 駅[えき;a]", "街 a 駅"),
    ("1 < 2 街[まち;n2] を[;h]<br>x", "1 < 2 街を<br>x"),
    ("1 < 2 <b>街</b>[まち;n2]", "1 < 2 <b>街</b>"),
    ("街[まち;n2] を<br>[ニュース]", "街を<br>[ニュース]"),
    ("街[まち;n2] を [ニュース]", "街を [ニュース]"),
    ("街[まち;n2]{NHK}[ニュース]", "街NHK[ニュース]"),
    ("街[まち;n2]です。[ニュース]", "街です。[ニュース]"),
    ("街[まち;n2] a town.[ニュース]", "街 a town.[ニュース]"),
    ("街[まち;n2]\n[ニュース]<br>&nbsp;[ニュース]", "街\n[ニュース]<br>&nbsp;[ニュース]"),
    ("街[まち;n2] 々[例文]", "街々[例文]"),
    ("街[まち;n2]{ to} 駅[えき;a]", "街 to 駅"),
    ("学[まな;h]ぶ to[note]", "学ぶ to[note]"),
    ("no syntax at all", "no syntax at all"),
    ("日本 語", "日本 語"),
    ("今日 は いい 天気[sound:a.mp3]", "今日 は いい 天気[sound:a.mp3]"),
    ("{Hello.}", "Hello."),
]
for text, expected in cases:
    actual = ja.remove_syntax(text)
    assert actual == expected, f"{text!r}\nexpected {expected!r}\nactual   {actual!r}"

# A bracket that never closes, before a long text
start = time.perf_counter()
long_text = "<div>街 [注：" + "日本語の文章です。<br>" * 3000
assert ja.remove_syntax(long_text) == long_text
assert time.perf_counter() - start < 1

print("Japanese syntax tests passed")
