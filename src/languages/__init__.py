from collections import OrderedDict
from typing import List
import re
import importlib

from ..util import addon_path, addon_web_uri


class FieldOption:
    def __init__(self, value: str, label: str):
        self.value = value
        self.label = label


class FieldSetting:
    def __init__(self, name: str, label: str, options: List[FieldOption]):
        self.name = name
        self.label = label
        self.options = options


class Language:
    # A word with Migaku's syntax, such as "runs[run,VERB,ɹʌnz]", "他[ta1;r]" or "(xin chào)[xin chào,excl]".
    # Formatting that ends after a word does not separate it from its bracket. Anki's own codes, such as a sound or the
    # end of a formula, are not syntax.
    SYNTAX_RE = re.compile(
        r"(?:\((?P<in_parentheses>[^()\[\]]+)\)|(?P<word_end>[\w\u0300-\u036f'’](?:</(?!(?:div|p|li)>)[a-z]+>)*))"
        r"\[(?!sound:|/)[^\[\]]*\]"
    )
    CARD_FONT_RE = re.compile(r"url\('/([^']+\.woff2)'\)")

    def __init__(
        self,
        code: str,
        note_type_id: int,
        name_en: str,
        name_native: str,
        fields: List[str],
        field_settings: List[FieldSetting],
    ):
        self.code = code
        # Every Migaku app creates this language's note type with this id, so notes from the add-on, from an .apkg
        # export and from AnkiWeb share one note type instead of Anki splitting them into "Migaku Japanese+".
        # Two devices whose note types share an id but differ in their fields or templates cannot sync, so changing
        # a language's fields or templates needs a new id.
        self.note_type_id = note_type_id
        self.name_en = name_en
        self.name_native = name_native
        self.fields = fields
        self.field_settings = field_settings

        try:
            self.util = importlib.import_module(f".{self.code}", __name__)
        except ImportError:
            self.util = None

        if hasattr(self.util, "remove_syntax"):
            self.remove_syntax_func = self.util.remove_syntax
        else:
            self.remove_syntax_func = self._remove_syntax_after_words

    def __repr__(self):
        return f"<Language {self.code}>"

    def file_path(self, *path_parts):
        return addon_path("languages", self.code, *path_parts)

    def card_fonts(self) -> List[str]:
        """
        The paths of the font files this language's cards use, which are the ones its fonts.css names.
        Languages with the same font share its files.
        """
        with open(self.file_path("card", "fonts.css"), "r", encoding="utf-8") as file:
            names = set(self.CARD_FONT_RE.findall(file.read()))
        return [addon_path("card-fonts", name) for name in sorted(names)]

    def web_uri(self, *path_parts):
        return addon_web_uri("languages", self.code, *path_parts)

    def add_syntax(self, text, on_done):
        raise NotImplementedError

    def remove_syntax(self, text):
        return self.remove_syntax_func(text)

    @classmethod
    def _remove_syntax_after_words(cls, text):
        """
        Takes Migaku's syntax out of a field: the bracket right after a word, and the parentheses around the word.
        Any other bracket is the user's own, such as "[verb]" at the start of a definition.
        """
        return cls.SYNTAX_RE.sub(lambda word: word["in_parentheses"] or word["word_end"], text)


class LanguagesMeta(type):
    def __new__(mcls, name, bases, attrs):
        mcls.entries = OrderedDict()

        for name, lang in attrs.items():
            if isinstance(lang, Language):
                mcls.entries[lang.code] = lang

        return super().__new__(mcls, name, bases, attrs)

    def __iter__(mcls):
        return (mcls.entries[code] for code in mcls.entries.keys())

    def __getitem__(mcls, key):
        return mcls.entries[key]

    def __len__(mcls):
        return len(mcls.entries)


class Languages(metaclass=LanguagesMeta):
    Cantonese = Language(
        name_en="Cantonese",
        name_native="粵語",
        code="yue",
        note_type_id=1765000000001,
        fields=[
            "Sentence",
            "Translation",
            "Target Word",
            "Definitions",
            "Screenshot",
            "Sentence Audio",
            "Word Audio",
            "Images",
            "Example Sentences",
            "Notes",
            "Reading",
            "Alternate Sentence",
            "Is Vocabulary Card",
            "Is Audio Card",
        ],
        field_settings=[
            FieldSetting(
                "reading",
                "Reading",
                [
                    FieldOption("no", "Disabled"),
                    FieldOption("yes", "Enabled"),
                    FieldOption("hover", "On Hover"),
                    FieldOption("hidden", "Hidden"),
                ],
            ),
            FieldSetting(
                "tone-coloring",
                "Tone Coloring",
                [
                    FieldOption("no", "Disabled"),
                    FieldOption("yes", "Enabled"),
                    FieldOption("hover", "On Hover"),
                ],
            ),
        ],
    )

    ChineseSimplified = Language(
        name_en="Chinese Simplified",
        name_native="汉语",
        code="zh_CN",
        note_type_id=1765000000002,
        fields=[
            "Sentence",
            "Translation",
            "Target Word",
            "Definitions",
            "Screenshot",
            "Sentence Audio",
            "Word Audio",
            "Images",
            "Example Sentences",
            "Notes",
            "Reading",
            "Alternate Sentence",
            "Is Vocabulary Card",
            "Is Audio Card",
        ],
        field_settings=[
            FieldSetting(
                "reading",
                "Reading",
                [
                    FieldOption("no", "Disabled"),
                    FieldOption("yes", "Enabled"),
                    FieldOption("hover", "On Hover"),
                    FieldOption("hidden", "Hidden"),
                ],
            ),
            FieldSetting(
                "reading-type",
                "Reading Type",
                [
                    FieldOption("pinyin", "Pinyin"),
                    FieldOption("bopomofo", "Bopomofo"),
                ],
            ),
            FieldSetting(
                "tone-coloring",
                "Tone Coloring",
                [
                    FieldOption("no", "Disabled"),
                    FieldOption("yes", "Enabled"),
                    FieldOption("hover", "On Hover"),
                ],
            ),
        ],
    )

    ChineseTraditional = Language(
        name_en="Chinese Traditional",
        name_native="漢語",
        code="zh_TW",
        note_type_id=1765000000003,
        fields=[
            "Sentence",
            "Translation",
            "Target Word",
            "Definitions",
            "Screenshot",
            "Sentence Audio",
            "Word Audio",
            "Images",
            "Example Sentences",
            "Notes",
            "Reading",
            "Alternate Sentence",
            "Is Vocabulary Card",
            "Is Audio Card",
        ],
        field_settings=[
            FieldSetting(
                "popup",
                "Popup",
                [
                    FieldOption("no", "Disabled"),
                    FieldOption("yes", "Enabled"),
                ],
            ),
            FieldSetting(
                "reading",
                "Reading",
                [
                    FieldOption("no", "Disabled"),
                    FieldOption("yes", "Enabled"),
                    FieldOption("hover", "On Hover"),
                    FieldOption("hidden", "Hidden"),
                ],
            ),
            FieldSetting(
                "reading-type",
                "Reading Type",
                [
                    FieldOption("bopomofo", "Bopomofo"),
                    FieldOption("pinyin", "Pinyin"),
                ],
            ),
            FieldSetting(
                "tone-coloring",
                "Tone Coloring",
                [
                    FieldOption("no", "Disabled"),
                    FieldOption("yes", "Enabled"),
                    FieldOption("hover", "On Hover"),
                ],
            ),
        ],
    )

    English = Language(
        name_en="English",
        name_native="English",
        code="en",
        note_type_id=1765000000004,
        fields=[
            "Sentence",
            "Translation",
            "Target Word",
            "Definitions",
            "Screenshot",
            "Sentence Audio",
            "Word Audio",
            "Images",
            "Example Sentences",
            "Notes",
            "Reading",
            "Is Vocabulary Card",
            "Is Audio Card",
        ],
        field_settings=[
            FieldSetting(
                "popup",
                "Popup",
                [
                    FieldOption("no", "Disabled"),
                    FieldOption("yes", "Enabled"),
                ],
            )
        ],
    )

    Vietnamese = Language(
        name_en="Vietnamese",
        name_native="Tiếng Việt",
        code="vi",
        note_type_id=1765000000005,
        fields=[
            "Sentence",
            "Translation",
            "Target Word",
            "Definitions",
            "Screenshot",
            "Sentence Audio",
            "Word Audio",
            "Images",
            "Example Sentences",
            "Notes",
            "Reading",
            "Is Vocabulary Card",
            "Is Audio Card",
        ],
        field_settings=[
            FieldSetting(
                "popup",
                "Popup",
                [
                    FieldOption("no", "Disabled"),
                    FieldOption("yes", "Enabled"),
                ],
            )
        ],
    )

    Italian = Language(
        name_en="Italian",
        name_native="Italiano",
        code="it",
        note_type_id=1765000000006,
        fields=[
            "Sentence",
            "Translation",
            "Target Word",
            "Definitions",
            "Screenshot",
            "Sentence Audio",
            "Word Audio",
            "Images",
            "Example Sentences",
            "Notes",
            "Reading",
            "Is Vocabulary Card",
            "Is Audio Card",
        ],
        field_settings=[
            FieldSetting(
                "popup",
                "Popup",
                [
                    FieldOption("no", "Disabled"),
                    FieldOption("yes", "Enabled"),
                ],
            )
        ],
    )

    French = Language(
        name_en="French",
        name_native="Français",
        code="fr",
        note_type_id=1765000000007,
        fields=[
            "Sentence",
            "Translation",
            "Target Word",
            "Definitions",
            "Screenshot",
            "Sentence Audio",
            "Word Audio",
            "Images",
            "Example Sentences",
            "Notes",
            "Reading",
            "Is Vocabulary Card",
            "Is Audio Card",
        ],
        field_settings=[
            FieldSetting(
                "popup",
                "Popup",
                [
                    FieldOption("no", "Disabled"),
                    FieldOption("yes", "Enabled"),
                ],
            ),
            FieldSetting(
                "gender-coloring",
                "Gender Coloring",
                [
                    FieldOption("no", "Disabled"),
                    FieldOption("yes", "Enabled"),
                    FieldOption("hover", "On Hover"),
                ],
            ),
        ],
    )

    German = Language(
        name_en="German",
        name_native="Deutsch",
        code="de",
        note_type_id=1765000000008,
        fields=[
            "Sentence",
            "Translation",
            "Target Word",
            "Definitions",
            "Screenshot",
            "Sentence Audio",
            "Word Audio",
            "Images",
            "Example Sentences",
            "Notes",
            "Reading",
            "Is Vocabulary Card",
            "Is Audio Card",
        ],
        field_settings=[
            FieldSetting(
                "popup",
                "Popup",
                [
                    FieldOption("no", "Disabled"),
                    FieldOption("yes", "Enabled"),
                ],
            ),
            FieldSetting(
                "gender-coloring",
                "Gender Coloring",
                [
                    FieldOption("no", "Disabled"),
                    FieldOption("yes", "Enabled"),
                    FieldOption("hover", "On Hover"),
                ],
            ),
        ],
    )

    Japanese = Language(
        name_en="Japanese",
        name_native="日本語",
        code="ja",
        note_type_id=1765000000009,
        fields=[
            "Sentence",
            "Translation",
            "Target Word",
            "Definitions",
            "Screenshot",
            "Sentence Audio",
            "Word Audio",
            "Images",
            "Example Sentences",
            "Notes",
            "Reading",
            "Is Vocabulary Card",
            "Is Audio Card",
        ],
        field_settings=[
            FieldSetting(
                "popup",
                "Popup",
                [
                    FieldOption("no", "Disabled"),
                    FieldOption("yes", "Enabled"),
                ],
            ),
            FieldSetting(
                "furigana",
                "Furigana",
                [
                    FieldOption("no", "Disabled"),
                    FieldOption("yes", "Enabled"),
                    FieldOption("hover", "On Hover"),
                    FieldOption("hidden", "Hidden"),
                ],
            ),
            FieldSetting(
                "pitch-coloring",
                "Pitch Coloring",
                [
                    FieldOption("no", "Disabled"),
                    FieldOption("yes", "Enabled"),
                    FieldOption("hover", "On Hover"),
                ],
            ),
            FieldSetting(
                "pitch-shapes",
                "Pitch Shapes",
                [
                    FieldOption("no", "Disabled"),
                    FieldOption("yes", "Enabled"),
                    FieldOption("hover", "On Hover"),
                ],
            ),
        ],
    )

    Korean = Language(
        name_en="Korean",
        name_native="한국어",
        code="ko",
        note_type_id=1765000000010,
        fields=[
            "Sentence",
            "Translation",
            "Target Word",
            "Definitions",
            "Screenshot",
            "Sentence Audio",
            "Word Audio",
            "Images",
            "Example Sentences",
            "Notes",
            "Reading",
            "Is Vocabulary Card",
            "Is Audio Card",
        ],
        field_settings=[
            FieldSetting(
                "popup",
                "Popup",
                [
                    FieldOption("no", "Disabled"),
                    FieldOption("yes", "Enabled"),
                ],
            )
        ],
    )

    Portuguese = Language(
        name_en="Portuguese",
        name_native="Português",
        code="pt",
        note_type_id=1765000000011,
        fields=[
            "Sentence",
            "Translation",
            "Target Word",
            "Definitions",
            "Screenshot",
            "Sentence Audio",
            "Word Audio",
            "Images",
            "Example Sentences",
            "Notes",
            "Reading",
            "Is Vocabulary Card",
            "Is Audio Card",
        ],
        field_settings=[
            FieldSetting(
                "popup",
                "Popup",
                [
                    FieldOption("no", "Disabled"),
                    FieldOption("yes", "Enabled"),
                ],
            ),
            FieldSetting(
                "gender-coloring",
                "Gender Coloring",
                [
                    FieldOption("no", "Disabled"),
                    FieldOption("yes", "Enabled"),
                    FieldOption("hover", "On Hover"),
                ],
            ),
        ],
    )

    Spanish = Language(
        name_en="Spanish",
        name_native="Español",
        code="es",
        note_type_id=1765000000012,
        fields=[
            "Sentence",
            "Translation",
            "Target Word",
            "Definitions",
            "Screenshot",
            "Sentence Audio",
            "Word Audio",
            "Images",
            "Example Sentences",
            "Notes",
            "Reading",
            "Is Vocabulary Card",
            "Is Audio Card",
        ],
        field_settings=[
            FieldSetting(
                "popup",
                "Popup",
                [
                    FieldOption("no", "Disabled"),
                    FieldOption("yes", "Enabled"),
                ],
            ),
            FieldSetting(
                "gender-coloring",
                "Gender Coloring",
                [
                    FieldOption("no", "Disabled"),
                    FieldOption("yes", "Enabled"),
                    FieldOption("hover", "On Hover"),
                ],
            ),
        ],
    )

    @classmethod
    def by_idx(cls, idx):
        return list(cls)[idx]
