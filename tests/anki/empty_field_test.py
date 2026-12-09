"""
Pins which fields count as empty when Migaku fills a note the user already has, or refuses an empty new one: only fields
made entirely of what an editor leaves in a cleared field.
Run it with any Python 3.9 or newer: `python tests/anki/empty_field_test.py`.

migaku-core's AnkiExistingNoteRulesTest holds the same two lists, in the same order, because core applies the same rule
when it shows the user which fields a card would fill. A change here changes both.
"""

import importlib
import sys
import time
import types
from pathlib import Path

root = Path(__file__).parents[2]
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
sys.modules["addon"] = addon
is_empty_field = importlib.import_module("addon.empty_field").is_empty_field

EMPTY = [
    "",
    " \n\t",
    "\f\r",
    "　",
    " ",
    "<br>",
    "<br/>",
    "<br />",
    "<BR>",
    "<Br>",
    "</div>",
    "<div></div>",
    "<div><br></div>",
    "<DIV> </DIV>",
    "<p> </p>",
    "<span></span>",
    "<b> </b>",
    "<i></i>",
    "<strong></strong>",
    "<em></em>",
    "<font></font>",
    "<sub></sub>",
    "<sup></sup>",
    "&nbsp;",
    "&#160;",
    "&#0160;",
    "&#xA0;",
    "&#x00a0;",
    "&#X00A0;",
    " &nbsp;<br/>\n",
    # Exactly as long as a field the rule still reads.
    "<br>" * 1024,
]

CONTENT = [
    "x",
    '<img src="mine.png">',
    '<audio src="mine.mp3"></audio>',
    '<video src="mine.mp4"></video>',
    '<object data="mine.pdf"></object>',
    '<embed src="mine.pdf">',
    '<iframe src="https://example.com"></iframe>',
    '<svg viewBox="0 0 1 1"></svg>',
    '<a href="https://example.com/mine"></a>',
    "<!-- mine -->",
    "<!DOCTYPE html>",
    "<hr>",
    "<bdi></bdi>",
    "[sound:mine.mp3]",
    "<div>x</div>",
    "&amp;",
    "&NBSP;",
    "&Nbsp;",
    "&nbsp",
    "&#160",
    "&ensp;",
    "&ensp",
    "&#32;",
    "&#133;",
    "&#x200B;",
    "​",
    "&#xFFFF;",
    " ",
    "\x0b",
    "\x85",
    "\x1c",
    "<u>&nbsp;&nbsp;</u>",
    "<s>&nbsp;</s>",
    "<u></u>",
    "<s></s>",
    "<ſ>",
    "<ı>",
    "<İ>",
    "<?x>",
    "<![CDATA[x]]>",
    "<![a]>",
    "x <![ y",
    "</x>",
    "<br",
    "<br　>",
    "<b\x0b>",
    '<span style="color: red">&nbsp;</span>',
    '<i class="fa fa-star"></i>',
    '<div data-mine="1"></div>',
    '<b title=""></b>',
    "&nb<br>sp;",
    "&#<i></i>160;",
    # Longer than a cleared field gets, even though every token in it is one an editor leaves.
    "<br>" * 1025,
    "<br>" * 1024 + " ",
]

wrong = [html for html in EMPTY if not is_empty_field(html)] + [html for html in CONTENT if is_empty_field(html)]
assert not wrong, [html[:40] for html in wrong]

# Fields under the cap that end in content answer at once, on Anki's main thread, where a backtracking match could not.
for html in (" " * 4095 + "x", "<br>" * 1023 + "x", "&nbsp;" * 682 + "x"):
    started = time.perf_counter()
    assert not is_empty_field(html), html[:20]
    assert time.perf_counter() - started < 0.05, (html[:20], time.perf_counter() - started)

print("empty_field_test passed")
