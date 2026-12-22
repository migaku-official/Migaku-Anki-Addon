import re

KANA = "\u3040-\u30ff\u31f0-\u31ff\uff66-\uff9f"
# Kana, kanji and their repeat marks
LETTERS = KANA + "\u3005-\u3007\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
# The letters, Japanese punctuation and full-width characters
JAPANESE = LETTERS + "\u3000-\u303f\uff00-\uffef"

TAG = r"</?[a-zA-Z][^<>]*>"
BRACKET = r"\[[^\[\]]*\]"

PIECE_RE = re.compile(
    rf"(?P<tag>{TAG})"
    rf"|(?P<bracket>{BRACKET})"
    # Text Migaku marked as not being words, which keeps its own spaces and brackets.
    r"|\{(?P<plain>[^{}]*)\}"
    r"|(?P<brace>[{}])"
    r"|(?P<space> +)"
    r"|(?P<text>[^<\[{} ]+|[<\[])"
)

ENDS_IN_JAPANESE_RE = re.compile(rf"[{JAPANESE}]\Z")
ENDS_IN_WORD_RE = re.compile(rf"[\w{KANA}%％℃]\Z")
NEXT_WORD_RE = re.compile(rf"(?:{TAG})*(?:[{JAPANESE}]|(?P<word>[^\s<\[\]{{}}]+)(?P<bracket>{BRACKET}))")

# "まち;n2", ",ない;k1", ";h", "とりあつか,とりあつかう;k5,h;V", or without a pitch accent "まち" and ",する".
# A reading alone has to be kana here, because "[動詞]" after a word is the user's own note.
SYNTAX_RE = re.compile(
    rf"!?(?:[{KANA}]+|[{KANA}]*,[{LETTERS}*]+|[{LETTERS}]*(?:[,、][{LETTERS}*]*)?;[a-z0-9,]*(?:;.*)?)"
)
# What pasting can leave inside a word's brackets. An image there is the user's own.
FORMATTING_RE = re.compile(r"</?(?!img\b)[a-zA-Z][^<>]*>|\s|&nbsp;")


def remove_syntax(text):
    """
    Takes Migaku's syntax out of a field: the reading, dictionary form and pitch accents in brackets right after a
    word, the space between two Japanese words, and curly braces.

    All other text stays as it was, such as an English translation, the user's own text in brackets, sounds and images.
    """
    kept = []
    # Spaces only separate words in a field that Migaku wrote syntax into.
    has_syntax = False
    # Whether a word ends here, so that a space may separate it from the next one
    after_word = False
    # The text a bracket here belongs to
    before_bracket = ""
    for piece in PIECE_RE.finditer(text):
        kind = piece.lastgroup
        if kind == "space" and after_word and starts_with_word(text, piece.end()):
            # The word that follows sets both again.
            continue
        if kind == "bracket" and is_syntax(piece[0], before_bracket):
            has_syntax = True
            after_word, before_bracket = True, ""
        elif kind == "plain":
            has_syntax = True
            kept.append(piece["plain"])
            after_word, before_bracket = ends_in_japanese(piece["plain"]), ""
        elif kind == "tag":
            kept.append(piece[0])
            # Formatting that ends after a word does not separate it from its bracket.
            if not piece[0].startswith("</"):
                before_bracket = ""
        elif kind == "brace":
            has_syntax = True
        else:
            kept.append(piece[0])
            after_word, before_bracket = ends_in_japanese(piece[0]), piece[0]
    return "".join(kept) if has_syntax else text


def is_syntax(bracket, text_before):
    if ENDS_IN_WORD_RE.search(text_before) is None:
        return False
    syntax = FORMATTING_RE.sub("", bracket[1:-1])
    # A word without a reading in kana, such as 々, has itself in its brackets.
    is_word_itself = ends_in_japanese(syntax) and text_before.endswith(syntax)
    return is_word_itself or SYNTAX_RE.fullmatch(syntax) is not None


def starts_with_word(text, position):
    word = NEXT_WORD_RE.match(text, position)
    return word is not None and (word["bracket"] is None or is_syntax(word["bracket"], word["word"]))


def ends_in_japanese(text):
    return ENDS_IN_JAPANESE_RE.search(text) is not None
