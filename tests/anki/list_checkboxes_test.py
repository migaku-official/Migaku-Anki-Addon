"""
Checks that an empty checkbox in a list shows all four edges in light and dark mode with Anki's own widget style.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `python tests/anki/list_checkboxes_test.py`.
"""

import importlib
import os
import sys
import types
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
root = Path(__file__).parents[2]

import aqt
from aqt import colors
from aqt.qt import QApplication, QListWidget, QListWidgetItem, QPalette, QStyleFactory, Qt, QWidget
from aqt.theme import WidgetStyle, theme_manager

app = QApplication([])
app.setStyle(QStyleFactory.create("fusion"))

package = types.ModuleType("addon")
package.__path__ = [str(root / "src")]
sys.modules["addon"] = package
util = importlib.import_module("addon.util")

widget_style = WidgetStyle.ANKI
aqt.mw = QWidget()
aqt.mw.pm = types.SimpleNamespace(get_widget_style=lambda: widget_style)


def make_list():
    items = QListWidget()
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, theme_manager.qcolor(colors.CANVAS))
    palette.setColor(QPalette.ColorRole.Base, theme_manager.qcolor(colors.CANVAS))
    items.setPalette(palette)
    # A space gives the row the height of a text and draws nothing beside the checkbox
    item = QListWidgetItem(" ")
    item.setCheckState(Qt.CheckState.Unchecked)
    items.addItem(item)
    util.style_list_checkboxes(items)
    items.show()
    return items


def edges(items):
    """
    How many edges of the empty checkbox a line through its middle crosses, from left to right and from top to bottom.
    """
    image = items.viewport().grab().toImage()
    row = items.visualItemRect(items.item(0))
    background = image.pixelColor(image.width() - 1, image.height() - 1).lightness()

    def is_edge(x, y):
        return abs(image.pixelColor(x, y).lightness() - background) >= 60

    across = [x for x in range(row.left(), 24) if is_edge(x, row.center().y())]
    if not across:
        return 0, 0
    middle = (across[0] + across[-1]) // 2
    return len(across), sum(is_edge(middle, y) for y in range(row.top(), row.bottom() + 1))


for night_mode in (False, True):
    theme_manager.night_mode = night_mode
    assert edges(make_list()) == (2, 2), f"night mode {night_mode}: {edges(make_list())}"

# With Anki's native widget style, the system decides how a checkbox looks.
widget_style = WidgetStyle.NATIVE
assert make_list().styleSheet() == ""

print("list_checkboxes_test passed")
