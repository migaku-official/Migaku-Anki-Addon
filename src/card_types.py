from base64 import b64decode
from collections import Counter
from dataclasses import dataclass, field
import re
from typing import Optional
import requests

from .languages import Languages
from .languages.ja import is_syntax as is_japanese_syntax
from .migaku_connection.handle_files import handle_audio_file, move_file_to_media_dir

@dataclass
class AudioAsset:
    id: str
    title: str
    input: str
    r2Url: Optional[str] = None
    uploadId: Optional[str] = None


@dataclass
class ImageAsset:
    id: str
    title: str
    src: str
    alt: str
    r2Url: Optional[str] = None
    uploadId: Optional[str] = None


@dataclass
class CardFields:
    targetWord: str = ""
    targetWordNoSyntax: str = ""
    sentence: str = ""
    sentenceNoSyntax: str = ""
    translation: str = ""
    definitions: str = ""
    sentenceAudio: str = ""
    wordAudio: str = ""
    images: str = ""
    firstImage: str = ""
    restImages: str = ""
    exampleSentences: str = ""
    notes: str = ""
    reading: str = ""


def process_image_asset(image: ImageAsset):
    name = f"{image.id}.webp"

    if image.src.startswith("data:image/webp;base64,"):
        data = image.src.split(",", 1)[1]
        move_file_to_media_dir(b64decode(data), name)
    elif image.src.startswith("http"):
        data = requests.get(image.src, allow_redirects=True)
        move_file_to_media_dir(data.content, name)

    return f'<img src="{name}">'


def process_audio_asset(audio: AudioAsset):
    name = f"{audio.id}.m4a"

    if audio.input.startswith("data:audio/mp4;base64,"):
        data = audio.input.split(",", 1)[1]
        name = handle_audio_file(b64decode(data), name, "m4a")
    elif audio.input.startswith("http"):
        data = requests.get(audio.input, allow_redirects=True)
        name = handle_audio_file(data.content, name, "m4a")

    return f"[sound:{name}]"

REMOVE_RE_BRACKETS = re.compile(r"(?:\(([^)]*)\))?(\[(?!sound:).*?\])(?![^{]*})")
REMOVE_RE_K = re.compile(r"(\[(?!sound:).*?\])(?![^{]*})")
CJK_RE = re.compile(r"[\u2e80-\u9fff\uac00-\ud7ff]")
KOREAN_RE = re.compile(r"[\u1100-\u11FF\u3130-\u318F\uA960-\uA97F\uAC00-\uD7AF\uD7B0-\uD7FF]")
BRACKET_PIECE_RE = re.compile(r"(?P<closing_tag></[a-zA-Z]+>)|\[(?!sound:)(?P<bracket>[^\[\]]*)\]|[^\[\]<]+|[\[\]<]")
# A reading with a tone number, such as "cha2;v" or "*zung1 ji3;v"
CHINESE_SYNTAX_RE = re.compile(r"[!*]?[a-zü]+[1-9][^&]*;(?![ 0-9])", re.IGNORECASE)
EXTRACT_RE_READINGS = re.compile(r"\[(?!sound:)(.*?)\]")
STRIP_RE_PITCH = re.compile(r";[a-zA-Z0-9,]+\s*$")

def extract_readings_cjk(text: str) -> str:
    parts = EXTRACT_RE_READINGS.findall(text)
    cleaned = [STRIP_RE_PITCH.sub("", p) for p in parts]
    return "".join(p for p in cleaned if p)

def extract_readings_euro(text: str) -> str:
    parts = []
    for bracket in EXTRACT_RE_READINGS.findall(text):
        fields = bracket.split("|")[0].split(",")  # take first pipe-separated alternative
        if len(fields) < 3:
            continue
        ipa = fields[2].split(";")[0].strip()
        if len(ipa) > 1:  # skip single-letter gender markers (m/f/n/x)
            parts.append(ipa)
    return " ".join(parts)

def syntax_remover(target_word: str, sentence: str):
    """
    Returns the function that takes Migaku's syntax out of a card's fields. A card does not name its language, so the
    language is that of the syntax on it: the word's, or the sentence's when the word has none.

    Other text on the card says nothing about it, as any sentence can quote another language. Only a card without
    syntax goes by the characters of its word.
    """
    for text in (target_word, sentence):
        removers = Counter(filter(None, (remover_for_bracket(*bracket) for bracket in find_brackets(text))))
        if removers:
            return removers.most_common(1)[0][0]
    if KOREAN_RE.search(target_word):
        return remove_syntax_k
    if CJK_RE.search(target_word):
        return Languages.Japanese.remove_syntax
    return remove_syntax_euro

def find_brackets(text: str):
    """
    Yields the text right before each bracket and the bracket's content. Formatting that ends in between is left out.
    """
    text_before = ""
    for piece in BRACKET_PIECE_RE.finditer(text):
        if piece["bracket"] is not None:
            yield text_before, piece["bracket"]
            text_before = ""
        elif piece["closing_tag"] is None:
            text_before = "" if piece[0] in "[]" else piece[0]

def remover_for_bracket(text_before: str, content: str):
    """
    Returns the function that removes syntax of this bracket's language, or None if the bracket is not Migaku's.
    """
    if CHINESE_SYNTAX_RE.match(content):
        # Mandarin and Cantonese write their syntax the same way.
        return Languages.ChineseSimplified.remove_syntax
    if is_japanese_syntax(f"[{content}]", text_before):
        return Languages.Japanese.remove_syntax
    # "가[가다:v::$:]", also behind a word in Chinese characters
    if "$:" in content:
        return remove_syntax_k
    # "runs[run,VERB,ɹʌnz]" or, in Vietnamese and Italian, "(xin chào)[xin chào,excl]"
    if "," in content and re.search(r"\S\Z", text_before) and not CJK_RE.match(text_before[-1]):
        return remove_syntax_euro
    return None

def remove_syntax_k(text: str):
    return REMOVE_RE_K.sub("", text)

def remove_syntax_euro(text: str):
    return REMOVE_RE_BRACKETS.sub(r"\1", text)

def card_fields_from_dict(data: dict[str, any]):
    br = "\n<br>\n"

    sentenceAudios = br.join(
        [
            process_audio_asset(AudioAsset(**audio))
            for audio in data.get("sentenceAudio", [])
        ]
    )
    wordAudios = br.join(
        [
            process_audio_asset(AudioAsset(**audio))
            for audio in data.get("wordAudio", [])
        ]
    )

    images = [process_image_asset(ImageAsset(**img)) for img in data.get("images", [])]

    firstImage = images[0] if images else ""
    restImages = br.join(images[1:])
    imagess = br.join(images)

    targetWord = data.get("targetWord", "")
    sentence = data.get("sentence", "")

    remove_syntax = syntax_remover(targetWord, sentence)
    targetWordNoSyntax = remove_syntax(targetWord)
    sentenceNoSyntax = remove_syntax(sentence)

    is_cjk_or_korean = CJK_RE.search(targetWord) or KOREAN_RE.search(targetWord)
    readings = extract_readings_cjk(targetWord) if is_cjk_or_korean else extract_readings_euro(targetWord)

    return CardFields(
        targetWord=targetWord,
        targetWordNoSyntax=targetWordNoSyntax,
        sentence=sentence,
        sentenceNoSyntax=sentenceNoSyntax,
        translation=data.get("translation", ""),
        definitions=data.get("definitions", ""),
        sentenceAudio=sentenceAudios,
        wordAudio=wordAudios,
        images=imagess,
        firstImage=firstImage,
        restImages=restImages,
        exampleSentences=data.get("exampleSentences", ""),
        notes=data.get("notes", ""),
        reading=readings,
    )
