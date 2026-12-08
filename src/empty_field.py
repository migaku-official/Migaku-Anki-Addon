"""
Decides whether a field a user has in Anki is empty, so Migaku only ever fills a field that holds nothing.

A field is empty only when it consists entirely of what an editor leaves in a field the user cleared, and everything else
counts as content:

- ASCII whitespace (tab, line feed, form feed, carriage return, space), U+00A0 and U+3000;
- the references `&nbsp;`, `&#160;` and `&#xA0;`, with leading zeros and hex digits in either case;
- an open, close or self-closing tag without attributes, named br, div, p, span, b, i, strong, em, font, sub or sup in
  any ASCII case. u and s are left out, since they draw a line under or through the spaces they hold.

The rule is one anchored match over those tokens, with no HTML parsing and no other character references, so it takes
time in proportion to the field. migaku-core's AnkiExistingNoteRules applies the same rule, and both repositories test it
against the same fixture lists. A field longer than `MAX_EMPTY_FIELD_LENGTH` characters counts as content without being
read.
"""

import re

MAX_EMPTY_FIELD_LENGTH = 4096

EMPTY_FIELD = re.compile(
    r"(?:[\t\n\f\r  　]|&nbsp;|&#0*160;|&#[xX]0*[aA]0;"
    r"|</?(?:[bB][rR]|[dD][iI][vV]|[pP]|[sS][pP][aA][nN]|[bB]|[iI]|[sS][tT][rR][oO][nN][gG]|[eE][mM]"
    r"|[fF][oO][nN][tT]|[sS][uU][bB]|[sS][uU][pP])[\t\n\f\r ]*/?>)*"
)


def is_empty_field(html: str) -> bool:
    """
    Whether the field `html` is empty by the rule in this module's docstring.
    """
    return len(html) <= MAX_EMPTY_FIELD_LENGTH and EMPTY_FIELD.fullmatch(html) is not None
