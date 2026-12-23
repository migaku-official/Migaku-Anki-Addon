import aqt
from aqt.qt import *

from .settings_widget import SettingsWidget
from .languages import Languages
from .migaku_connection import ConnectionStatusLabel
from .global_hotkeys import HotkeyConfigWidget, hotkey_handler

from . import config, util, note_type_mgr, user_text


class WelcomeWidget(SettingsWidget):
    TITLE = "Welcome to Migaku"

    def init_ui(self):
        logo_lbl = QLabel()
        logo_lbl.setPixmap(util.make_pixmap("migaku_logo.svg"))
        self.lyt.addWidget(logo_lbl)

        self.add_label(user_text.SETUP_WELCOME_TEXT)


class LanguageWidget(SettingsWidget):
    TITLE = "Language Selection"

    def init_ui(self):
        self.add_label(user_text.LANGUAGES_TEXT)

        self.lang_list = QListWidget()
        self.lang_list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        util.style_list_checkboxes(self.lang_list)
        self.lyt.addWidget(self.lang_list)

        self.setup_langs()

    def setup_langs(self):
        self.lang_list.clear()

        for lang in Languages:
            is_installed = note_type_mgr.is_installed(lang)
            text = lang.name_en
            if lang.name_native and lang.name_native != lang.name_en:
                text += f" ({lang.name_native})"
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, lang.code)
            item.setCheckState(
                Qt.CheckState.Checked if is_installed else Qt.CheckState.Unchecked
            )
            if is_installed:
                item.setFlags(
                    item.flags()
                    & ~(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                )
            self.lang_list.addItem(item)

    def save(self):
        for i in range(self.lang_list.count()):
            item = self.lang_list.item(i)
            lang_code = item.data(Qt.ItemDataRole.UserRole)
            if item.checkState() == Qt.CheckState.Checked:
                lang = Languages[lang_code]
                note_type_mgr.install(lang)
        self.setup_langs()


class ExtensionWidget(SettingsWidget):
    TITLE = "Browser Extension"

    EXTENSION_URL = "https://chromewebstore.google.com/detail/migaku-really-learn-langu/lkhiljgmbeecmljiogckofcalncmfnfo"

    BOTTOM_STRETCH = False

    def init_ui(self, parent=None):
        self.add_label(user_text.EXTENSION_TEXT.format(url=self.EXTENSION_URL))

        self.lyt.addStretch()
        self.lyt.addWidget(ConnectionStatusLabel(user_text.EXTENSION_NOT_CONNECTED_SHORT))


class GlobalHotkeysWidget(SettingsWidget):
    TITLE = "Global Hotkeys"

    BOTTOM_STRETCH = False

    def init_ui(self, parent=None):
        if hotkey_handler is None:
            self.add_label(user_text.HOTKEYS_UNAVAILABLE_TEXT)
            self.lyt.addStretch()
            return

        if not hotkey_handler.is_available():
            self.add_label(user_text.HOTKEYS_PERMISSION_TEXT)
            self.lyt.addStretch()
            return

        self.add_label(user_text.HOTKEYS_TEXT)

        self.hotkey_config = HotkeyConfigWidget(hotkey_handler)
        self.lyt.addWidget(self.hotkey_config)

        self.add_label(user_text.HOTKEYS_CHANGE_TEXT)

        self.lyt.addStretch()
        self.lyt.addWidget(ConnectionStatusLabel())


class SyntaxWidget(SettingsWidget):
    TITLE = "Language Syntax"

    def init_ui(self, parent=None):
        lbl1 = QLabel(
            "Migaku Anki offers card syntax that can be used in fields to add information to your flashcard fields. "
            "This information includes (depending on the language): Readings, tone/pitch/gender coloring, "
            "part of speech and more.<br><br>"
            "Generally the syntax is added after words, enclosed in square brackets like this:"
        )
        lbl1.setWordWrap(True)
        self.lyt.addWidget(lbl1)

        lbl2 = QLabel(
            "This[this,pron,ðɪs;ðɪs] is[be,aux,ɪz;ɪz] a[a,x,ʌ;eɪ] test[test,noun,test]."
        )
        lbl2.setStyleSheet("background-color:#202020; color:#F8F8F8;")
        lbl2.setWordWrap(True)
        self.lyt.addWidget(lbl2)

        lbl3 = QLabel(
            "<br>On your cards the information in the brackets is displayed in a popup over the word, as ruby text or changes the color of the word, depending on the language:"
        )
        lbl3.setWordWrap(True)
        self.lyt.addWidget(lbl3)

        lbl4 = QLabel()
        lbl4.setPixmap(util.make_pixmap("syntax_displayed_small_example.png"))
        self.lyt.addWidget(lbl4)


class SyntaxAddRemoveWidget(SettingsWidget):
    TITLE = "Add/Remove Language Syntax"

    def init_ui(self):
        lbl1 = QLabel(
            "To add or update syntax of your cards go to any editor window in Anki, select a field and press F2 or press this button (icons vary depending on language):"
        )
        lbl1.setWordWrap(True)
        self.lyt.addWidget(lbl1)

        lbl2 = QLabel()
        lbl2.setPixmap(util.make_pixmap("syntax_buttons_example.png"))
        self.lyt.addWidget(lbl2)

        lbl3 = QLabel(
            "<br>Make sure the browser extension is connected when using these features.<br><br>"
            "To remove syntax either press F4 or press the right button."
        )
        lbl3.setWordWrap(True)
        self.lyt.addWidget(lbl3)


class InplaceEditorWidget(SettingsWidget):
    TITLE = "Inplace Editor"

    def init_ui(self):
        self.add_label(
            "With Migaku Anki you can edit your flash cards during your reviews.<br><br>"
            "To do so simply double click any field on your card. A cursor will appear and you can freely edit the field and even paste images and audio files. "
            "Simply click out of the field to finish editing.<br><br>"
            'If you want to add editing support to your own note types add the "editable" filter before the field names:'
        )

        lbl = QLabel("{{ExampleField}} -> {{editable:ExampleField}}")
        lbl.setStyleSheet("background-color:#202020; color:#F8F8F8;")
        lbl.setWordWrap(True)
        self.lyt.addWidget(lbl)

        self.add_label("")

        self.add_label(
            "By enabling the following option you can also edit empty fields on your cards:"
        )

        show_empty_fields = QCheckBox("Show empty fields")
        show_empty_fields.setChecked(
            config.get("inplace_editor_show_empty_fields", False)
        )
        show_empty_fields.toggled.connect(
            lambda checked: config.set("inplace_editor_show_empty_fields", checked)
        )
        self.lyt.addWidget(show_empty_fields)

    def save(self):
        from .inplace_editor import update_show_empty_fields

        update_show_empty_fields()


class ReviewWidget(SettingsWidget):
    TITLE = "Review Settings"

    def init_ui(self):
        self.add_label(user_text.PASS_FAIL_TEXT)

        pass_fail = QCheckBox("Enable Pass/Fail (Recommended)")
        pass_fail.setChecked(config.get("reviewer_pass_fail", True))
        pass_fail.toggled.connect(
            lambda checked: config.set("reviewer_pass_fail", checked)
        )
        self.lyt.addWidget(pass_fail)

        self.add_label("<hr>")

        colored_buttons = QCheckBox("Colored Grading Buttons")
        colored_buttons.setChecked(config.get("reviewer_button_coloring", True))
        colored_buttons.toggled.connect(
            lambda checked: config.set("reviewer_button_coloring", checked)
        )
        self.lyt.addWidget(colored_buttons)


class FirstCardWidget(SettingsWidget):
    TITLE = user_text.FIRST_CARD_TITLE

    def init_ui(self):
        self.steps = self.add_label("")

    def showEvent(self, event):
        # Read when the page shows, because an extension can connect on an earlier page.
        # Only a connected extension tells where its cards get their deck.
        connection = aqt.mw.migaku_connection
        if not connection.is_connected():
            text = user_text.FIRST_CARD_NOT_CONNECTED_TEXT
        elif connection.card_creator_uses_migaku_settings():
            text = user_text.FIRST_CARD_DECK_IN_CARD_CREATOR_TEXT
        else:
            text = user_text.FIRST_CARD_DECK_IN_ANKI_TEXT
        self.steps.setText(text)
        super().showEvent(event)


TUTORIAL_WIDGETS = [
    WelcomeWidget,
    LanguageWidget,
    ExtensionWidget,
    GlobalHotkeysWidget,
    ReviewWidget,
    FirstCardWidget,
]
