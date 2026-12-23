import logging
from time import monotonic

from aqt.qt import QObject, QTimer, pyqtSignal
from magicy.keyboard import Key, Listener

from .key_sequence import KeySequence

logger = logging.getLogger("migaku.hotkeys.keyboard")

modifier_map = {
    Key.shift: 1 << 0,
    Key.alt: 1 << 1,
    Key.ctrl: 1 << 2,
    Key.cmd: 1 << 3,
}

# X reports a key that repeats as released and pressed again at once, so a release only counts after this time
RELEASE_MILLISECONDS = 30


class KeyboardHandler(QObject):
    # The sequence, and the key as the listener reported it
    key_pressed = pyqtSignal(KeySequence, object)

    # The number of key events so far
    keys_released = pyqtSignal(int)

    # Sent on the main thread, once every key of the hotkey is up. An action may press keys itself, and a letter that is
    # still held would then be typed over the text the user selected.
    action_fired = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)

        self.block_actions = False
        self.actions = {}
        self.modifiers = 0
        self.key_held = False
        self.key_released_at = 0
        self.events = 0
        # The action of the hotkey that was pressed and is not fully released yet, and the modifiers of that hotkey
        self.waiting_action = None
        self.waiting_modifiers = 0
        self.keys_released.connect(self.on_keys_released)

        try:
            logger.info("Creating keyboard listener...")
            self.listener = Listener(on_press=self.on_press, on_release=self.on_release)
            logger.info("Starting keyboard listener thread...")
            self.listener.start()
            logger.info("Keyboard listener thread started successfully")
        except Exception as e:
            logger.error(f"Failed to start keyboard listener: {type(e).__name__}: {e}", exc_info=True)
            raise

    def is_available(self):
        if hasattr(self.listener, "IS_TRUSTED") and not self.listener.IS_TRUSTED:
            return False
        return True

    def on_press(self, pressed_key):
        self.events += 1
        raw_key = self.listener.canonical(pressed_key)
        modifier = modifier_map.get(raw_key, 0)

        if modifier:
            self.modifiers |= modifier
        else:
            still_held = self.key_held or monotonic() - self.key_released_at < RELEASE_MILLISECONDS / 1000
            self.key_held = True
            sequence = KeySequence(self.parse_raw_key(raw_key), self.modifiers)
            self.key_pressed.emit(sequence, pressed_key)
            if self.block_actions:
                self.waiting_action = None
            elif self.waiting_action is None or not still_held or self.modifiers == self.waiting_modifiers:
                # Any other key cancels the waiting action, which would otherwise run later, maybe in another app.
                self.waiting_action = self.actions.get(sequence)
                self.waiting_modifiers = self.modifiers
            # Otherwise the held letter repeats while the modifiers go up, and the hotkey keeps waiting.

    def on_release(self, raw_key):
        self.events += 1
        modifier = modifier_map.get(self.listener.canonical(raw_key), 0)

        if modifier:
            self.modifiers &= ~modifier
        else:
            # Not compared with the pressed key: once Shift is up, the same key reports another character.
            self.key_held = False
            self.key_released_at = monotonic()

        if self.can_run():
            self.keys_released.emit(self.events)

    def on_keys_released(self, events):
        QTimer.singleShot(RELEASE_MILLISECONDS, lambda: self.run_waiting_action(events))

    def run_waiting_action(self, events):
        if events == self.events:
            action, self.waiting_action = self.waiting_action, None
            self.action_fired.emit(action)

    def can_run(self):
        return self.waiting_action is not None and not self.key_held and not self.modifiers

    def key_name(self, pressed_key):
        """
        Returns the name of a key itself, whatever it types while modifiers are held, or None if it is not known.

        Call it on the main thread, because it may read the keyboard layout.
        """
        if isinstance(pressed_key, Key):
            return self.parse_raw_key(pressed_key)
        if pressed_key is None:
            return None
        return self.listener.base_char(pressed_key)

    def key_for_code(self, code):
        """
        Returns the key of a Windows virtual key code, as a key sequence has it when the listener reports that key.
        """
        return self.parse_raw_key(self.listener.canonical(self.listener.key_from_vk(code)))

    def add_action(
        self,
        action: str,
        sequence: KeySequence,
        remove_existing: bool = False,
    ):
        if remove_existing:
            self.remove_action(action)
        self.actions[sequence] = action

    def remove_action(self, action):
        for test_sequence, test_action in list(self.actions.items()):
            if test_action == action:
                del self.actions[test_sequence]

    @classmethod
    def parse_raw_key(cls, key):
        raw = str(key)
        if raw.startswith("Key."):
            raw = raw[4:]
        elif len(raw) >= 3:
            return raw[1:-1]
        return raw
