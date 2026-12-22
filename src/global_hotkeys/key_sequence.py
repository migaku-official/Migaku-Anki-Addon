from typing import Optional
from anki.utils import is_win, is_mac


class KeySequence:
    Shift = 1 << 0
    Alt = 1 << 1
    Ctrl = 1 << 2
    Meta = 1 << 3

    def __init__(self, key: Optional[str] = None, modifiers: int = 0, name: Optional[str] = None):
        """
        The key is what the pressed key types while the modifiers are held, such as "@" for Shift+2, and decides which
        sequences are the same.
        The name is only shown to the user, and is the key when there is none.
        """
        self.key = key
        self.modifiers = modifiers
        self.name = name

    def __hash__(self):
        return hash((self.key, self.modifiers))

    def __eq__(self, other):
        return self.key == other.key and self.modifiers == other.modifiers

    def is_disabled(self):
        return self.key is None

    def to_user_string(self):
        if self.is_disabled():
            return "Disabled"

        key_strings = []
        if is_mac:
            join_char = ""
            if self.modifiers & self.Ctrl:
                key_strings.append("⌃")
            if self.modifiers & self.Alt:
                key_strings.append("⌥")
            if self.modifiers & self.Shift:
                key_strings.append("⇧")
            if self.modifiers & self.Meta:
                key_strings.append("⌘")
        else:
            join_char = "+"
            if self.modifiers & self.Ctrl:
                key_strings.append("Ctrl")
            if self.modifiers & self.Alt:
                key_strings.append("Alt")
            if self.modifiers & self.Shift:
                key_strings.append("Shift")
            if self.modifiers & self.Meta:
                key_strings.append("Win" if is_win else "Meta")

        name = self.name or self.key
        if len(name) == 1:
            # The upper case of "ß" is "SS", which no key types.
            upper = name.upper()
            key_strings.append(upper if len(upper) == 1 else name)
        else:
            key_strings.append(" ".join(seg.capitalize() for seg in name.split("_")))

        return join_char.join(key_strings)

    def __repr__(self):
        return f"<{type(self).__name__} {self.to_user_string()}>"
