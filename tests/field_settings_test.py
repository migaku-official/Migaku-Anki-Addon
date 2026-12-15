import importlib.util
from pathlib import Path

root = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("field_settings", root / "src" / "migaku_connection" / "field_settings.py")
field_settings = importlib.util.module_from_spec(spec)
spec.loader.exec_module(field_settings)


def listed(config):
    return field_settings.listed(lambda key, default=None: config.get(key, default))


# Nothing set lists the add-on's defaults
assert listed({}) == {
    "fieldSettings": {"sentenceLineBreaks": {"remove": False, "replacement": ""}, "substitutions": []}
}

# The settings as the user entered them, rules in their order, in Python's syntax
config = {
    "remove_sentence_linebreaks": True,
    "sentence_linebreak_replacement": " / ",
    "field_regex": [
        {"field_names": ["Sentence", "Notes"], "regex": r"(?P<w>\w+)", "replacement": r"\g<w>"},
        {"field_names": ["Word"], "regex": "a", "replacement": "b"},
    ],
}
assert listed(config) == {
    "fieldSettings": {
        "sentenceLineBreaks": {"remove": True, "replacement": " / "},
        "substitutions": [
            {"fieldNames": ["Sentence", "Notes"], "pattern": r"(?P<w>\w+)", "replacement": r"\g<w>"},
            {"fieldNames": ["Word"], "pattern": "a", "replacement": "b"},
        ],
    }
}

# A replacement the user cleared reads as empty
assert listed({"sentence_linebreak_replacement": None})["fieldSettings"]["sentenceLineBreaks"]["replacement"] == ""

print("field_settings_test passed")
