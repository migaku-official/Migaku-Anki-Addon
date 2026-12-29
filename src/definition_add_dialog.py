import copy
import re

from anki.notes import NotetypeDict
import aqt
from aqt.operations import CollectionOp
from aqt.qt import *
from aqt.utils import tooltip

from .languages import Language
from . import config
from . import note_type_mgr
from . import util
from .migaku_connection import ConnectionStatusLabel
from .single_undo_entry import SingleUndoEntry


bracket_regex = re.compile(r"\[[^\[]+?\]")
html_regex = re.compile(r"<[^<]+?>")


def field_words(text):
    text = text.replace(" ", " ")
    text = text.replace("&ensp", " ")
    text = text.replace("\u2002", " ")
    text = text.replace(",", " ")
    text = text.replace("、", " ")

    text = text.strip()
    text = bracket_regex.sub("", text)
    text = html_regex.sub("", text)

    return text.split()


class DefinitionAddDialog(QDialog):
    BATCH_SIZE = 15
    # Each kind of definition by its name in the config, with its label and the field it goes into by default
    OUTPUTS = [
        ("text", "Text Definitions:", "Definitions"),
        ("example_sentences", "Example Sentences:", "Example Sentences"),
        ("word_audio", "Word Audio:", "Word Audio"),
        ("images", "Images:", "Images"),
    ]

    def __init__(self, lang: Language, note_type: NotetypeDict, note_ids, parent=None):
        super().__init__(parent)
        self.lang = lang
        self.note_ids = note_ids

        note_type_fields = [fld["name"] for fld in note_type["flds"]]
        self.note_type_fields = note_type_fields

        self.current_idx = 0
        self.delivered_batch = []
        self.current_batch_notes = []
        self.note_count = len(self.note_ids)
        self.undo_entry = None

        self.progress_string = f"Adding {lang.name_en} Definitions"

        self.setWindowTitle(f"Add {lang.name_en} Definitions")
        self.setWindowIcon(util.default_icon())

        self.config = config.get("definition_adding", {})
        self.saved_fields = self.config.get("output_fields")
        if self.saved_fields is None:
            # Up to 0.7.2 the fields were in "mapping", where the first field was also saved for an output the note type
            # had no field for. Nobody may have chosen it, so only another field of this note type counts.
            old_fields = self.config.get("mapping", {})
            self.saved_fields = {output: field for output, field in old_fields.items() if field in note_type_fields[1:]}

        lyt = QVBoxLayout()
        self.setLayout(lyt)

        top_lyt = QGridLayout()
        lyt.addLayout(top_lyt)

        i = 0
        top_lyt.addWidget(QLabel("Searched Field:"), i, 0)
        self.search_field_box = QComboBox()
        self.search_field_box.addItems(note_type_fields)
        field = self.config.get("search_field", "Target Word")
        if field in note_type_fields:
            self.search_field_box.setCurrentText(field)
        top_lyt.addWidget(self.search_field_box, i, 1)

        i += 1
        top_lyt.addWidget(QLabel("Insert Mode:"), i, 0)
        self.insert_mode_box = QComboBox()
        self.insert_mode_box.addItems(["Append", "Overwrite", "If Empty"])
        self.insert_mode_box.setCurrentIndex(self.config.get("mode", 0))
        top_lyt.addWidget(self.insert_mode_box, i, 1)

        lyt.addWidget(QLabel("<hr>"))

        mapping_lyt = QGridLayout()
        lyt.addLayout(mapping_lyt)

        i = 0
        mapping_lyt.addWidget(QLabel("Definition Type:"), i, 0)
        mapping_lyt.addWidget(QLabel("Output Field:"), i, 1)

        self.output_boxes = {}
        for output, label, default_field in self.OUTPUTS:
            i += 1
            mapping_lyt.addWidget(QLabel(label), i, 0)
            box = QComboBox()
            box.addItem("None", None)
            for name in note_type_fields:
                box.addItem(name, name)
            field = self.saved_fields.get(output, default_field)
            if field in note_type_fields:
                box.setCurrentIndex(note_type_fields.index(field) + 1)
            mapping_lyt.addWidget(box, i, 1)
            self.output_boxes[output] = box

        lyt.addWidget(QLabel("<hr>"))

        lbl = QLabel(
            '<b>Note:</b> The dictionaries that are searched can be configured in the "Automatic definition settings" at the bottom of the card creator of the Migaku dictionary.'
        )
        lbl.setWordWrap(True)
        lyt.addWidget(lbl)

        lyt.addWidget(ConnectionStatusLabel())

        button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        button_box.accepted.connect(self.start)
        button_box.rejected.connect(self.reject)
        lyt.addWidget(button_box)

        self.ok_button = button_box.button(QDialogButtonBox.StandardButton.Ok)
        for box in self.output_boxes.values():
            box.currentIndexChanged.connect(self.update_ok_button)
        self.update_ok_button()

    def update_ok_button(self, _index=None):
        self.ok_button.setEnabled(any(box.currentData() for box in self.output_boxes.values()))

    def start(self):
        aqt.mw.progress.start(
            min=0, max=self.note_count, label=self.progress_string, parent=self
        )

        previous_config = copy.deepcopy(self.config)
        self.config["search_field"] = self.search_field_box.currentText()
        self.config["mode"] = self.insert_mode_box.currentIndex()
        self.output_fields = {output: box.currentData() for output, box in self.output_boxes.items()}
        for output, _, default_field in self.OUTPUTS:
            field = self.output_fields[output]
            # "None" for a field this note type doesn't have leaves the saved field for the note types that have it
            if field or self.saved_fields.get(output, default_field) in self.note_type_fields:
                self.saved_fields[output] = field
        self.config["output_fields"] = self.saved_fields

        self.undo_entry = SingleUndoEntry(f"Added {self.lang.name_en} Definitions")
        # After an error, the same settings go on where they stopped. Notes that are done would get everything twice.
        if self.config != previous_config:
            self.current_idx = 0
        self.request_next_batch()

    def request_next_batch(self):
        current_batch = self.note_ids[
            self.current_idx : self.current_idx + self.BATCH_SIZE
        ]

        batch = {}
        self.current_batch_notes = []

        for note_id in current_batch:
            note = aqt.mw.col.get_note(note_id)
            if note:
                self.current_batch_notes.append(note)
                batch[str(note_id)] = field_words(note[self.config["search_field"]])

        aqt.mw.migaku_connection.request_definitions(
            batch,
            self.lang.code,
            on_done=self.on_batch_delivery,
            on_error=self.on_batch_error,
            callback_on_main_thread=True,
            timeout=60,
        )

    def on_batch_delivery(self, batch):
        self.delivered_batch = batch
        CollectionOp(self, self.handle_batch_delivery_data).success(
            self.on_batch_notes_flushed
        ).failure(lambda error: self.on_batch_error(str(error))).run_in_background()

    def handle_batch_delivery_data(self, col):
        batch = self.delivered_batch
        current_batch_size = len(self.current_batch_notes)

        assert len(batch) == current_batch_size

        mode = self.config["mode"]

        for note in self.current_batch_notes:
            note_id_str = str(note.id)
            if note_id_str in batch:
                for key, mapping in [
                    ("definitions", "text"),
                    ("googleImages", "images"),
                    ("forvo", "word_audio"),
                    ("tatoeba", "example_sentences"),
                ]:
                    field = self.output_fields[mapping]
                    def_text = batch[note_id_str][key]

                    if field and def_text:
                        # Append
                        if mode == 0:
                            if not note[field].strip():
                                note[field] = batch[note_id_str][key]
                            else:
                                note[field] += "<br><br>" + batch[note_id_str][key]
                        # Overwrite
                        elif mode == 1:
                            note[field] = batch[note_id_str][key]
                        # If Empty
                        elif mode == 2:
                            if not note[field].strip():
                                note[field] = batch[note_id_str][key]

        return self.undo_entry.update_notes(col, self.current_batch_notes)

    def on_batch_notes_flushed(self, _result):
        self.current_idx += len(self.current_batch_notes)
        if self.current_idx < self.note_count:
            self.on_progress(self.current_idx)
            self.request_next_batch()
        else:
            self.on_finished()

    def on_batch_error(self, msg):
        aqt.mw.progress.clear()
        util.show_critical(msg)

    def on_progress(self, progress):
        aqt.mw.progress.update(
            value=progress,
            max=self.note_count,
            label=self.progress_string + f"\n({progress}/{self.note_count})",
        )

    def on_finished(self):
        aqt.mw.progress.finish()
        config.set("definition_adding", self.config, do_write=True)
        tooltip("Successfully generated definitions", parent=self.parent())
        self.accept()

    @classmethod
    def show_modal(cls, note_ids, parent=None):
        if note_ids is None or len(note_ids) < 1:
            return

        try:
            note_type_id = aqt.mw.col.models.get_single_notetype_of_notes(note_ids)
        except Exception as e:
            util.show_warning("Please select notes from a single note type.")
            return

        note_type = aqt.mw.col.models.get(note_type_id)
        lang = note_type_mgr.nt_get_lang(note_type)

        if not lang:
            note_type_name = note_type["name"]
            util.show_warning(
                "Please select notes that have an associated language.<br><br>"
                f'If you want to set the language for the "{note_type_name}" note type go to Tools > Manage Note Types > Migaku Options.'
            )
            return

        dlg = cls(lang, note_type, note_ids, parent)
        return dlg.exec()
