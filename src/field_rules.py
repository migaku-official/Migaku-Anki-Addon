"""
The rules of the add-on's Field Settings page: line breaks replaced in sentence fields, and text substitutions in the
fields the user names. `/anki-add-note` and `/create` apply them to a new card. `/receive` does not.
"""

import logging
import re

from . import config

logger = logging.getLogger("migaku.field_rules")

# The card creator sends typed lines with `<br>` between them, and pasted ones each in its own `<p>`
LINE_BREAK = r"<br\s*/?>|</p>\s*<p>"
# Fields named after sentences whose line breaks keep separate examples or recordings apart
KEEPS_LINE_BREAKS = ("example", "audio")


def apply_field_rules(text, field_name, accepts=lambda changed: True):
    """
    The text of the field `field_name` with the user's rules applied: line breaks first, then each substitution naming
    the field, in the user's order.

    A rule that cannot be read or run, such as one with a broken pattern, is left out and logged, and so is one whose
    result `accepts(changed)` refuses, so a rule never costs the user the card.
    """
    for rule in _rules(field_name):
        try:
            if field_name not in rule["field_names"]:
                continue
            changed = re.sub(rule["regex"], rule["replacement"], text)
        except Exception as error:
            logger.warning("Left out the rule %r for the field %r: %r", rule, field_name, error)
            continue
        if changed == text:
            continue
        if accepts(changed):
            text = changed
        else:
            logger.warning("Left out the rule %r for the field %r: it breaks a media file", rule, field_name)
    return text


def _rules(field_name):
    """
    The user's rules in the form the page saves substitutions, with the line break rule first when it is on and the
    field is a sentence field.
    """
    rules = list(config.get("field_regex") or [])
    if config.get("remove_sentence_linebreaks", False) and _is_sentence(field_name):
        replacement = config.get("sentence_linebreak_replacement", "")
        rules.insert(0, {"field_names": [field_name], "regex": LINE_BREAK, "replacement": replacement})
    return rules


def _is_sentence(field_name):
    name = field_name.lower()
    return "sentence" in name and not any(word in name for word in KEEPS_LINE_BREAKS)
