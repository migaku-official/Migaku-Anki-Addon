import logging
from aqt.qt import QGridLayout, QWidget, QLabel, QPushButton, Qt
from aqt import mw
from anki.utils import is_win

from .. import config

from .key_sequence import KeySequence
from .typing_filter import TypingFilter

logger = logging.getLogger("migaku.hotkeys")

# Initialize hotkey handler with error handling
hotkey_handler = None
try:
    # The keyboard library connects to the display when it is imported, which fails on a Linux desktop without an
    # X server, so the import belongs inside the try as much as starting the handler does.
    from .hotkeys import HotkeyHandler

    logger.info("Initializing global hotkey handler...")
    hotkey_handler = HotkeyHandler(mw)
    logger.info(f"Hotkey handler initialized successfully. Available: {hotkey_handler.is_available()}")
    if is_win:
        mw.app.installEventFilter(TypingFilter(hotkey_handler.keyboard_handler, mw))
except Exception as e:
    logger.error(f"Failed to initialize hotkey handler: {type(e).__name__}: {e}", exc_info=True)
    # Continue without hotkeys rather than crashing the entire addon
    logger.warning("Continuing without global hotkey support")


class HotkeyConfigWidget(QWidget):
    def __init__(self, handler, parent=None):
        super().__init__(parent)

        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

        self.hotkey_handler = handler

        lyt = QGridLayout()
        self.setLayout(lyt)

        self.current_idx = None
        self.buttons = []
        self.idx_for_button = {}

        i = 0
        for j, (_, _, text) in enumerate(self.hotkey_handler.hotkeys):
            lyt.addWidget(QLabel(text + ":"), i, 0)
            sequence = self.sequence_for_idx(j)
            btn = QPushButton(sequence.to_user_string())
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.clicked.connect(self.on_button_pressed)
            self.idx_for_button[btn] = j
            self.buttons.append(btn)
            lyt.addWidget(btn, i, 1)

            i += 1

        self.hotkey_handler.keyboard_handler.key_pressed.connect(self.on_key_pressed)

    def hideEvent(self, event):
        """
        Ends a recording when its page or window is closed, so that a key pressed later doesn't become the hotkey.
        """
        if self.current_idx is not None:
            self.hotkey_handler.keyboard_handler.block_actions = False
            self.buttons[self.current_idx].setText(self.sequence_for_idx(self.current_idx).to_user_string())
            self.current_idx = None
        super().hideEvent(event)

    def sequence_for_idx(self, idx):
        hotkey = self.hotkey_handler.hotkeys[idx]

        sequence_tuple = config.get("hotkey_" + hotkey[0])
        if sequence_tuple:
            return KeySequence(*sequence_tuple, name=config.get(f"hotkey_{hotkey[0]}_name"))
        return hotkey[1]

    def on_button_pressed(self):
        self.hotkey_handler.keyboard_handler.block_actions = False
        btn = self.sender()
        new_idx = self.idx_for_button[btn]

        if self.current_idx is not None or new_idx == self.current_idx:
            text = self.sequence_for_idx(self.current_idx).to_user_string()
            self.buttons[self.current_idx].setText(text)

        if new_idx != self.current_idx:
            btn = self.sender()
            btn.setText("[...]")
            self.hotkey_handler.keyboard_handler.block_actions = True
            self.current_idx = new_idx
        else:
            self.on_key_pressed(KeySequence(None))

    def on_key_pressed(self, sequence, pressed_key=None):
        if self.current_idx is None:
            return

        sequence.name = self.hotkey_handler.keyboard_handler.key_name(pressed_key)

        self.hotkey_handler.keyboard_handler.block_actions = False

        btn = self.buttons[self.current_idx]
        btn.setText(sequence.to_user_string())

        hotkey = self.hotkey_handler.hotkeys[self.current_idx]
        config.set("hotkey_" + hotkey[0], [sequence.key, sequence.modifiers])
        config.set(f"hotkey_{hotkey[0]}_name", sequence.name)
        self.hotkey_handler.keyboard_handler.add_action(
            hotkey[0], sequence, remove_existing=True
        )

        self.current_idx = None
