import importlib.util
from pathlib import Path

root = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("browsers", root / "src" / "migaku_connection" / "browsers.py")
browsers = importlib.util.module_from_spec(spec)
spec.loader.exec_module(browsers)


class Anki:
    """
    The browsers of one run of Anki, with what an earlier run saved. Each is named by its connection, a string here.
    """

    def __init__(self, saved=None):
        self.browsers = browsers.Browsers(saved)

    @property
    def saved(self):
        return self.browsers.saved

    def open(self, connector, name=None):
        self.browsers.add(connector, name)
        return self

    def in_use(self):
        browser = self.browsers.in_use()
        return browser and browser.connector

    def shown(self):
        return [(browser.name, browser.number) for browser in self.browsers.connected()]


CHROME = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
for user_agent, name in ((CHROME, None), (CHROME + " Edg/159.0.0.0", "Edge"), (CHROME + " OPR/142.0.0.0", "Opera"), ("", None)):
    assert browsers.name_from_user_agent(user_agent) == name, user_agent

for data, name in (
    ({"name": "Brave"}, "Brave"), ({"name": " Brave "}, "Brave"), ({"name": "  "}, None), ({"name": 5}, None), ({}, None), (None, None),
):
    assert browsers.name_from_message(data) == name, data

# Without a choice, the one that connected last is used, and when it closes, the most recent of the others.
anki = Anki()
assert anki.in_use() is None
anki.open("a", "Chrome").open("b", "Brave").open("c", "Edge")
assert anki.in_use() == "c"
anki.browsers.remove("c")
assert anki.in_use() == "b"
anki.browsers.remove("a")
assert anki.in_use() == "b"
anki.browsers.remove("b")
assert anki.in_use() is None
assert anki.saved is None

# A chosen browser stays in use when another connects. While it is closed another one is used, until it is back.
anki = Anki().open("a", "Chrome").open("b", "Brave")
anki.browsers.choose("a")
assert anki.saved == "Chrome"
anki.open("c", "Edge")
assert anki.in_use() == "a"
anki.browsers.remove("a")
assert anki.in_use() == "c"
assert anki.saved == "Chrome"
anki.open("a again", "Chrome")
assert anki.in_use() == "a again"

# After a restart of Anki the browsers connect in any order.
for order in ((("a", "Chrome"), ("b", "Brave")), (("b", "Brave"), ("a", "Chrome"))):
    anki = Anki(saved="Chrome")
    for connector, name in order:
        anki.open(connector, name)
    assert anki.in_use() == "a", order

# Two with the same name: a second one does not take over, the user can choose it, and each keeps its number.
anki = Anki().open("a", "Chrome")
anki.browsers.choose("a")
anki.open("b", "Chrome")
assert anki.shown() == [("Chrome", 1), ("Chrome", 2)]
assert anki.in_use() == "a"
anki.browsers.choose("b")
assert anki.in_use() == "b"
anki.browsers.remove("a")
assert anki.shown() == [("Chrome", 2)]
anki.open("c", "Chrome")
assert anki.shown() == [("Chrome", 2), ("Chrome", 1)]
assert anki.in_use() == "b"

# Browsers without a name are numbered by themselves, and one of them can be the choice after a restart too.
anki = Anki().open("a").open("b", "Edge").open("c")
assert anki.shown() == [(None, 1), ("Edge", 1), (None, 2)]
anki.browsers.choose("a")
assert anki.saved == browsers.UNNAMED
anki = Anki(anki.saved).open("a").open("b", "Edge")
assert anki.in_use() == "a"

# When the chosen browser's extension sends a name, the choice goes along, for the next start of Anki too.
anki.browsers.choose("a")
anki.browsers.rename("a", "Brave")
assert (anki.in_use(), anki.saved) == ("a", "Brave")

# A browser that has no name only until its message arrives does not take a choice made for one without any.
anki = Anki(saved=browsers.UNNAMED).open("a")
anki.browsers.rename("a", "Chrome")
assert anki.saved == browsers.UNNAMED
anki.open("b")
assert anki.in_use() == "b"

# Another browser's name leaves the choice alone, and so does a name while nothing was chosen.
anki = Anki(saved=browsers.UNNAMED).open("a").open("b")
anki.browsers.rename("b", "Chrome")
assert (anki.in_use(), anki.saved) == ("a", browsers.UNNAMED)
anki = Anki().open("a")
anki.browsers.rename("a", "Chrome")
assert anki.saved is None
anki = Anki(saved="Edge").open("a")
anki.browsers.rename("a", "Chrome")
assert (anki.in_use(), anki.saved) == ("a", "Edge")

# The name a browser gets can be taken, and the same name again changes nothing.
anki = Anki().open("a", "Chrome").open("b")
for _ in range(2):
    anki.browsers.rename("b", "Chrome")
    assert anki.shown() == [("Chrome", 1), ("Chrome", 2)]

# A browser that closed in the meantime is neither chosen nor named.
anki = Anki().open("a", "Chrome")
anki.browsers.choose("closed")
anki.browsers.rename("closed", "Brave")
assert (anki.in_use(), anki.saved, anki.shown()) == ("a", None, [("Chrome", 1)])

print("browsers_test passed")
