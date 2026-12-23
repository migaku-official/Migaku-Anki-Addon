import ctypes

from aqt.qt import QEvent, QObject, Qt

from .key_sequence import KeySequence


class TypingFilter(QObject):
    """
    Keeps a hotkey from typing over the text the user selected in Anki, for as long as its key is held.

    Windows reports a key with Alt or Ctrl+Alt as typed text, the latter because it also stands for AltGr.
    A character the keyboard layout really has on Ctrl+Alt with that key can still be typed.
    """

    MODIFIERS = (
        (Qt.KeyboardModifier.ShiftModifier, KeySequence.Shift),
        (Qt.KeyboardModifier.AltModifier, KeySequence.Alt),
        (Qt.KeyboardModifier.ControlModifier, KeySequence.Ctrl),
        (Qt.KeyboardModifier.MetaModifier, KeySequence.Meta),
    )

    def __init__(self, keyboard_handler, parent=None):
        super().__init__(parent)
        self.keyboard_handler = keyboard_handler
        self.held = None

    def eventFilter(self, _receiver, event):
        if event.type() == QEvent.Type.KeyRelease:
            if self.held and event.nativeVirtualKey() == self.held[0] and not event.isAutoRepeat():
                self.held = None
            return False
        # Qt sends the first of these for every press, and the second one only when no shortcut of Anki uses the keys.
        if event.type() not in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress):
            return False
        press = self.press_of(event)
        if self.is_a_hotkey(event) and not self.types_own_character(event):
            self.held = press
            return event.type() == QEvent.Type.KeyPress
        if press != self.held:
            self.held = None
            return False
        # The key of the hotkey is still held with other modifiers, and would now type or run another shortcut of Anki.
        # Accepting the event keeps that shortcut from running.
        event.accept()
        return True

    def press_of(self, event):
        """
        Returns the same value for a key as long as it is held.

        Once a modifier goes up, Qt reports the key that is still held as a new press, and may never report it released.
        The listener does, so the time of its last release tells the same press from a new one.
        """
        return event.nativeVirtualKey(), self.keyboard_handler.key_released_at

    def is_a_hotkey(self, event):
        modifiers = sum(flag for modifier, flag in self.MODIFIERS if event.modifiers() & modifier)
        if not modifiers & KeySequence.Alt:
            return False
        key = self.keyboard_handler.key_for_code(event.nativeVirtualKey())
        return KeySequence(key, modifiers) in self.keyboard_handler.actions

    def types_own_character(self, event):
        # Where the layout has no character for Ctrl+Alt with the key, Qt gives the plain one.
        if not event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            return False
        text = event.text()
        return text.isprintable() and text.lower() not in ("", plain_character(event.nativeVirtualKey()).lower())


def plain_character(code):
    """
    Returns the character Windows gives for a virtual key code without any modifier, a Latin letter for a letter key.
    """
    code_to_character = 2
    # The highest bit marks a dead key.
    return chr(ctypes.windll.user32.MapVirtualKeyW(code, code_to_character) & 0x7FFF)
