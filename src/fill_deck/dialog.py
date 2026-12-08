"""
The Fill Deck dialog: the user picks a deck, a note type, the field holding the word or sentence and the fields to
fill, and Migaku fills the empty ones in batches, up to the number of notes per run the extension allows.
"""

import logging
import os
import threading
from typing import Callable, List, Optional

import aqt
from aqt.qt import *
from aqt.utils import tooltip

from .. import config
from .. import note_type_mgr
from .. import util
from ..languages import Language, Languages
from ..migaku_connection.collection_handler import announce_changes
from ..migaku_connection.extension_refusal import ExtensionRefusal
from ..migaku_connection.handle_files import handle_audio_file
from ..migaku_fields import infer_migaku_type
from ..user_text import (
    FILL_DECK_AI_NOTES,
    FILL_DECK_AUDIO,
    FILL_DECK_CANCEL,
    FILL_DECK_COUNT,
    FILL_DECK_DECK,
    FILL_DECK_DEFINITIONS,
    FILL_DECK_DONE,
    FILL_DECK_DONT_FILL,
    FILL_DECK_FAILED,
    FILL_DECK_FILL_BUTTON,
    FILL_DECK_LANGUAGE,
    FILL_DECK_MORE_LEFT,
    FILL_DECK_MORE_LEFT_REST,
    FILL_DECK_NOT_ALLOWED,
    FILL_DECK_NOTE_TYPE,
    FILL_DECK_NOTHING_FOUND,
    FILL_DECK_NOTHING_TO_FILL,
    FILL_DECK_PICK_LANGUAGE,
    FILL_DECK_PROGRESS,
    FILL_DECK_RUNNING,
    FILL_DECK_SAME_FIELD,
    FILL_DECK_SOURCE,
    FILL_DECK_STOPPING,
    FILL_DECK_STOPPED,
    FILL_DECK_TEXT,
    FILL_DECK_TITLE,
    FILL_DECK_TRY_AGAIN,
    FILL_DECK_UNDO,
    counted,
)
from . import notes
from .notes import Targets

logger = logging.getLogger("migaku.fill_deck")

CONFIG_KEY = "fill_deck"

# Notes per request to the extension. Each note can take speech and AI generation, so a batch has to finish well inside
# BATCH_TIMEOUT_SECONDS: a timed-out batch is paid for and thrown away.
BATCH_SIZE = 5

# The extension generates audio and AI text for each note of a batch, which can take a while.
BATCH_TIMEOUT_SECONDS = 180

# A file converts in a second or two; one that takes this long is left out, to be asked for again on the next run.
CONVERSION_TIMEOUT_SECONDS = 30

# The error code the extension answers with when the user may not fill decks.
NOT_ALLOWED = "not_allowed"


class FillDeckDialog(QDialog):
    def __init__(self, deck_id: Optional[int] = None, note_type_id: Optional[int] = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(FILL_DECK_TITLE)
        self.setWindowIcon(util.default_icon())
        self.saved = config.get(CONFIG_KEY, {})
        self.plan = notes.Plan(note_ids=[], total=0)

        layout = QVBoxLayout(self)
        text = QLabel(FILL_DECK_TEXT)
        text.setWordWrap(True)
        layout.addWidget(text)

        form = QFormLayout()
        layout.addLayout(form)
        self.deck_box = QComboBox()
        for deck in sorted(aqt.mw.col.decks.all_names_and_ids(include_filtered=False), key=lambda d: d.name):
            self.deck_box.addItem(deck.name, deck.id)
        form.addRow(FILL_DECK_DECK, self.deck_box)
        self.note_type_box = QComboBox()
        for note_type in sorted(aqt.mw.col.models.all_names_and_ids(), key=lambda n: n.name):
            self.note_type_box.addItem(note_type.name, note_type.id)
        form.addRow(FILL_DECK_NOTE_TYPE, self.note_type_box)
        self.language_box = QComboBox()
        self.language_box.setPlaceholderText(FILL_DECK_PICK_LANGUAGE)
        for lang in Languages:
            self.language_box.addItem(lang.name_en, lang.code)
        form.addRow(FILL_DECK_LANGUAGE, self.language_box)
        self.source_box = QComboBox()
        form.addRow(FILL_DECK_SOURCE, self.source_box)
        self.target_boxes = {}
        for kind, label in ((notes.AUDIO, FILL_DECK_AUDIO), (notes.DEFINITIONS, FILL_DECK_DEFINITIONS),
                            (notes.AI_NOTES, FILL_DECK_AI_NOTES)):
            box = QComboBox()
            self.target_boxes[kind] = box
            form.addRow(label, box)

        self.count_label = QLabel()
        self.count_label.setWordWrap(True)
        layout.addWidget(self.count_label)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.fill_button = buttons.addButton(FILL_DECK_FILL_BUTTON, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(self.start)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._select(self.deck_box, deck_id or self.saved.get("deckId"))
        self._select(self.note_type_box, note_type_id or self.saved.get("noteTypeId"))
        self.on_note_type_changed()
        self.deck_box.currentIndexChanged.connect(self.update_count)
        self.language_box.currentIndexChanged.connect(self.update_count)
        self.note_type_box.currentIndexChanged.connect(self.on_note_type_changed)
        self.source_box.currentIndexChanged.connect(self.update_count)
        for box in self.target_boxes.values():
            box.currentIndexChanged.connect(self.update_count)
        aqt.mw.migaku_connection.fill_deck_changed.connect(self.on_fill_deck_changed)
        run_state.ended.connect(self.update_count)

    def on_note_type_changed(self):
        """
        Lists the note type's fields and picks, for each choice, what the user picked last time for this note type,
        else the field whose name says what it holds.
        """
        note_type = aqt.mw.col.models.get(self.note_type_box.currentData())
        names = [field["name"] for field in note_type["flds"]] if note_type else []
        saved = self.saved.get("noteTypes", {}).get(str(self.note_type_box.currentData()), {})
        guessed = {infer_migaku_type(name): name for name in reversed(names)}

        # A guessed language would be paid for in the wrong language and fill the fields for good, so none is guessed.
        lang = note_type_mgr.nt_get_lang(note_type) if note_type else None
        self.language_box.setCurrentIndex(-1)
        self._select(self.language_box, saved.get("language") or (lang.code if lang else None))

        for box in [self.source_box, *self.target_boxes.values()]:
            box.blockSignals(True)
            box.clear()
        self.source_box.addItems(names)
        source = saved.get("source") or guessed.get("targetWord") or guessed.get("sentence")
        self._select_text(self.source_box, source)
        audio_kind = "sentenceAudio" if infer_migaku_type(self.source_box.currentText()) == "sentence" else "wordAudio"
        defaults = {
            notes.AUDIO: guessed.get(audio_kind),
            notes.DEFINITIONS: guessed.get("definitions"),
            notes.AI_NOTES: guessed.get("notes"),
        }
        for kind, box in self.target_boxes.items():
            box.addItem(FILL_DECK_DONT_FILL, None)
            for name in names:
                box.addItem(name, name)
            self._select_text(box, saved.get(kind, defaults[kind]))
        for box in [self.source_box, *self.target_boxes.values()]:
            box.blockSignals(False)
        self.update_count()

    def update_count(self):
        if FillRun.active is not None:
            # A second run would pay again for the notes the first one still has with the extension.
            self.plan = notes.Plan(note_ids=[], total=0)
            self.count_label.setText(FILL_DECK_RUNNING)
            self.fill_button.setEnabled(False)
            return
        max_notes = aqt.mw.migaku_connection.fill_deck_max_notes
        targets = self.targets()
        fields = list(targets.by_kind().values())
        if len(set(fields)) < len(fields):
            # Both kinds would be paid for, and only the first answer could ever be written.
            self.plan = notes.Plan(note_ids=[], total=0)
            self.count_label.setText(FILL_DECK_SAME_FIELD)
            self.fill_button.setEnabled(False)
            return
        if max_notes is None or not fields or self.source_box.currentIndex() < 0:
            self.plan = notes.Plan(note_ids=[], total=0)
        else:
            self.plan = notes.plan(
                aqt.mw.col,
                self.deck_box.currentData(),
                self.note_type_box.currentData(),
                self.source(),
                targets,
                max_notes,
            )
        if self.plan.total:
            self.count_label.setText(counted(FILL_DECK_COUNT, self.plan.total, max_notes=max_notes))
        else:
            self.count_label.setText(FILL_DECK_NOTHING_TO_FILL)
        self.fill_button.setEnabled(bool(self.plan.note_ids) and self.language_box.currentIndex() >= 0)

    def on_fill_deck_changed(self, allowed: bool):
        if not allowed:
            self.reject()
        else:
            self.update_count()

    def source(self) -> notes.Source:
        """
        The word or sentence field, read with the picked language's syntax rule, or the plain bracket rule until a
        language is picked.
        """
        code = self.language_box.currentData()
        remove_syntax = Languages[code].remove_syntax if code else Language._remove_syntax_brackets
        return notes.Source(self.source_box.currentText(), code or "", remove_syntax)

    def targets(self) -> Targets:
        return Targets(
            audio=self.target_boxes[notes.AUDIO].currentData(),
            definitions=self.target_boxes[notes.DEFINITIONS].currentData(),
            ai_notes=self.target_boxes[notes.AI_NOTES].currentData(),
        )

    def start(self):
        self.save_picks()
        source, targets, max_notes = self.source(), self.targets(), aqt.mw.migaku_connection.fill_deck_max_notes
        deck_id, note_type_id = self.deck_box.currentData(), self.note_type_box.currentData()
        self.run = FillRun(
            note_ids=self.plan.note_ids,
            source=source,
            targets=targets,
            max_notes=max_notes,
            count_left=lambda: notes.plan(aqt.mw.col, deck_id, note_type_id, source, targets, max_notes).total,
        )
        self.run.start()
        self.accept()

    def save_picks(self):
        note_types = self.saved.setdefault("noteTypes", {})
        note_types[str(self.note_type_box.currentData())] = {
            "language": self.language_box.currentData(),
            "source": self.source_box.currentText(),
            **{kind: box.currentData() for kind, box in self.target_boxes.items()},
        }
        self.saved["deckId"] = self.deck_box.currentData()
        self.saved["noteTypeId"] = self.note_type_box.currentData()
        config.set(CONFIG_KEY, self.saved, do_write=True)

    def done(self, result):
        aqt.mw.migaku_connection.fill_deck_changed.disconnect(self.on_fill_deck_changed)
        run_state.ended.disconnect(self.update_count)
        super().done(result)

    @staticmethod
    def _select(box: QComboBox, data):
        index = box.findData(data)
        if index >= 0:
            box.setCurrentIndex(index)

    @staticmethod
    def _select_text(box: QComboBox, text):
        index = box.findText(text) if text else -1
        if index >= 0:
            box.setCurrentIndex(index)


class RunState(QObject):
    # Emitted when a run ends, so a dialog that waits for it can be used again.
    ended = pyqtSignal()


run_state = RunState()


class RunWindow(QDialog):
    """
    The window a run shows while it goes. It is application-modal and cannot be closed, so while a run goes the user
    cannot close Browse, switch profile, sync or quit. The extension's routes can still write notes meanwhile, which
    the checks at write time cover. Cancel, or Escape, asks the run to stop after the batch the extension is working
    on.
    """

    def __init__(self, total: int):
        super().__init__(aqt.mw)
        self.setWindowTitle(FILL_DECK_TITLE)
        self.setWindowIcon(util.default_icon())
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setWindowFlag(Qt.WindowType.WindowCloseButtonHint, False)
        self.canceled = False
        self.closing = False
        layout = QVBoxLayout(self)
        self.label = QLabel()
        layout.addWidget(self.label)
        self.bar = QProgressBar()
        self.bar.setRange(0, total)
        layout.addWidget(self.bar)
        buttons = QDialogButtonBox()
        self.cancel_button = buttons.addButton(FILL_DECK_CANCEL, QDialogButtonBox.ButtonRole.RejectRole)
        self.cancel_button.clicked.connect(self.cancel)
        layout.addWidget(buttons)

    def show_progress(self, done: int, total: int):
        self.bar.setValue(done)
        self.label.setText(FILL_DECK_PROGRESS.format(done=done, total=total))

    def cancel(self):
        self.canceled = True
        self.label.setText(FILL_DECK_STOPPING)
        self.cancel_button.setEnabled(False)

    def reject(self):
        # Escape stops the run the way Cancel does; only the run closes this window.
        self.cancel()

    def close_for_good(self):
        self.closing = True
        self.close()

    def closeEvent(self, event):
        if self.closing:
            event.accept()
        else:
            event.ignore()


class FillRun:
    """
    One run: asks the extension for each batch, converts the audio away from the main thread, then writes the answer
    into the empty fields on the main thread as one Undo step per batch.

    The run's window is application-modal, so Anki's own events cannot reach it while it goes: Browse cannot close and
    the profile cannot change. Cancel stops it after the batch the extension is working on, and the window stays until
    that batch is answered or times out, so a new run can never ask for the same notes while they are still paid for.
    Should the profile close anyway, as when Anki is stopped by the system, Windows shuts down while Anki syncs, or
    another add-on closes it, the run ends at once and writes nothing more. Every path ends the run, and no cleanup
    raises.
    """

    # The run under way, from either menu, until its last answer or its timeout. Only one runs at a time.
    active: Optional["FillRun"] = None

    def __init__(self, note_ids: List[int], source: notes.Source, targets: Targets, max_notes: int,
                 count_left: Callable[[], int]):
        """
        `count_left` counts the notes that still have fields to fill, for the summary at the end.
        """
        self.note_ids = note_ids
        self.source = source
        self.targets = targets
        self.max_notes = max_notes
        self.count_left = count_left
        # Kept from the start, so the run can delete the audio it stored even once the collection is gone. A conversion
        # left running past its limit is not among them: its late file is left for Check Media.
        self.media_dir = aqt.mw.col.media.dir()
        self.sent = 0
        self.filled = 0
        self.nothing_found = 0
        self.requested = []
        self.window = None
        self.ended = False

    def start(self):
        FillRun.active = self
        self.window = RunWindow(len(self.note_ids))
        self.window.show_progress(0, len(self.note_ids))
        self.window.show()
        # Nothing but the run can close its window, so a failure here must end the run.
        try:
            self.request_next_batch()
        except Exception:
            logger.exception("Fill Deck could not start")
            self.fail(FILL_DECK_TRY_AGAIN)

    def request_next_batch(self):
        if self.sent >= len(self.note_ids) or self.window.canceled:
            self.finish()
            return
        batch = self.note_ids[self.sent : self.sent + BATCH_SIZE]
        self.sent += len(batch)
        self.requested = notes.request_items(aqt.mw.col, batch, self.source, self.targets)
        if not self.requested:
            self.request_next_batch()
            return
        aqt.mw.migaku_connection.request_fill_notes(
            self.requested,
            self.source.language,
            on_done=self.on_delivery,
            on_error=self.on_error,
            callback_on_main_thread=True,
            timeout=BATCH_TIMEOUT_SECONDS,
        )

    def on_delivery(self, results):
        if self.ended:
            # The profile closed while the batch was out, so its audio is not stored at all. A conversion already left
            # running past its limit may still write its file, unused, into whichever profile is open.
            return
        aqt.mw.taskman.run_in_background(
            lambda: notes.store_audio(results, lambda name, data: store_audio_file(name, data, self.media_dir)),
            lambda future: self.on_audio_stored(future, results),
            # Converting only touches files, so the user's reviews and edits go on meanwhile.
            uses_collection=False,
        )

    def on_audio_stored(self, future, results):
        """
        Writes an answer whose audio is stored, then asks for the next batch. Audio this batch stored that no field
        took is deleted whatever happens, and every failure ends the run.
        """
        written = None
        try:
            if not self.ended:
                future.result()
                written = notes.write_results(
                    aqt.mw.col, results, self.targets, self.requested, self.source, FILL_DECK_UNDO
                )
                self.filled += written.filled
                self.nothing_found += written.nothing_found
        except Exception:
            logger.exception("Fill Deck could not write a batch")
        finally:
            delete_audio_files(
                notes.stored_audio(results) if written is None else written.unused_audio, self.media_dir
            )
        if self.ended:
            return
        if written is None:
            self.fail(FILL_DECK_TRY_AGAIN)
            return
        try:
            if written.changes is not None:
                announce_changes(written.changes)
            self.window.show_progress(self.sent, len(self.note_ids))
            self.request_next_batch()
        except Exception:
            logger.exception("Fill Deck could not go on after a batch")
            self.fail(FILL_DECK_TRY_AGAIN)

    def on_error(self, reason):
        """
        `reason` is the connection's own sentence, or the code the extension refused the batch with.
        """
        if self.ended:
            # The profile closed, so there is no one to tell.
            return
        if isinstance(reason, ExtensionRefusal):
            reason = FILL_DECK_NOT_ALLOWED if reason.code == NOT_ALLOWED else FILL_DECK_TRY_AGAIN
        self.fail(reason)

    def fail(self, reason):
        self._end()
        if self.filled:
            util.show_critical(counted(FILL_DECK_STOPPED, self.filled, reason=reason))
        else:
            util.show_critical(FILL_DECK_FAILED.format(reason=reason))

    def finish(self):
        self._end()
        if self.nothing_found and not self.filled:
            lines = [counted(FILL_DECK_NOTHING_FOUND, self.nothing_found)]
        else:
            lines = [counted(FILL_DECK_DONE, self.filled)]
            if self.nothing_found:
                lines.append(counted(FILL_DECK_NOTHING_FOUND, self.nothing_found))
        left = self._left()
        if left > self.max_notes:
            lines.append(counted(FILL_DECK_MORE_LEFT, left, next=self.max_notes))
        elif left:
            lines.append(counted(FILL_DECK_MORE_LEFT_REST, left))
        tooltip("<br>".join(lines), parent=aqt.mw, period=6000)

    def end_for_closing_profile(self):
        """
        Ends the run without a word when its profile closes in spite of the window, and makes every answer still on
        its way do nothing.
        """
        self._end()

    def _left(self) -> int:
        try:
            return self.count_left()
        except Exception:
            # The profile closed, so there is nothing left to count in it.
            logger.exception("Fill Deck could not count the notes left")
            return 0

    def _end(self):
        """
        Releases the one-run guard and closes the window. Never raises, since it runs on every way out.
        """
        self.ended = True
        if FillRun.active is self:
            FillRun.active = None
            run_state.ended.emit()
        try:
            # Qt has deleted the window when Anki deleted its main window first.
            if self.window is not None:
                self.window.close_for_good()
        except Exception:
            logger.exception("Fill Deck could not close its window")


def store_audio_file(name: str, data: bytes, media_dir: str) -> Optional[str]:
    """
    Stores an audio file the way every audio file Migaku delivers is stored, converted and levelled as the user's
    settings say, and returns its name in the media folder. Returns None when that name is taken, or when converting
    takes longer than CONVERSION_TIMEOUT_SECONDS: the audio is then asked for again on the next run, and the
    conversion is left running. It may still write its file later, unused, into whichever profile is open then, where
    Anki's Check Media finds and removes it.
    """
    stem, suffix = name.rsplit(".", 1)
    # Converting may change the extension to mp3, and the media folder tells names apart without case on macOS and
    # Windows, so a file under either name would be written over.
    taken = {existing.lower() for existing in os.listdir(media_dir)}
    if name.lower() in taken or f"{stem}.mp3".lower() in taken:
        return None
    # ffmpeg and pydub take no timeout, and the run's window holds Anki until the batch is written, so a conversion
    # that hangs is left running in its own thread rather than stopped.
    stored = []

    def convert():
        try:
            stored.append(handle_audio_file(data, name, suffix))
        except Exception:
            logger.exception("Fill Deck could not convert an audio file")

    worker = threading.Thread(target=convert, name="fill-deck-audio", daemon=True)
    worker.start()
    worker.join(CONVERSION_TIMEOUT_SECONDS)
    if worker.is_alive():
        logger.warning("Fill Deck left an audio file behind after converting it took too long")
        return None
    return stored[0] if stored else None


def delete_audio_files(names: List[str], media_dir: str) -> None:
    """
    Deletes audio files a batch stored that no field took. A file that cannot be deleted is logged and left, since
    this runs on every way out of a batch.
    """
    for name in names:
        try:
            path = os.path.join(media_dir, name)
            if os.path.exists(path):
                os.remove(path)
        except Exception:
            logger.exception("Fill Deck could not delete an audio file it stored")


def register_hooks() -> None:
    """
    Registers Fill Deck's hook once, when the add-on loads. Anki calls a hook list while looping over it, so a hook
    added or removed during that loop would make it skip another add-on's hook.
    """
    aqt.gui_hooks.profile_will_close.append(on_profile_will_close)


def on_profile_will_close() -> None:
    # A last resort: the run's window keeps the user from closing the profile, but Anki closes it anyway when it is
    # stopped by the system, when Windows shuts down while it syncs, or when another add-on closes it.
    # Ending a run never raises, so this hook never stops the ones after it.
    if FillRun.active is not None:
        FillRun.active.end_for_closing_profile()
