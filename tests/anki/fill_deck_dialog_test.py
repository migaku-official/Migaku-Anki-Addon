"""
Drives the Fill Deck dialog and a whole run on a real collection, with Qt offscreen and the extension replaced by a
stand-in that answers each batch, so nothing reaches Migaku.
Needs Anki's Qt package: run it with a Python that has `aqt[qt]` installed, for example
`pip install "aqt[qt]==26.9.5"`, then `QT_QPA_PLATFORM=offscreen python tests/anki/fill_deck_dialog_test.py`.
"""

import importlib
import os
import sys
import tempfile
import base64
import threading
import types
from concurrent.futures import Future
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import aqt
from anki.collection import Collection
from aqt.qt import QApplication, QIcon, QObject, QWidget, pyqtSignal, sip

root = Path(__file__).parents[2]
sys.path.insert(0, str(root / "src" / "lib" / "shared"))

app = QApplication([])

# Load the dialog without the add-on's package __init__ files, config and connection, which need Anki's main window.
addon = types.ModuleType("addon")
addon.__path__ = [str(root / "src")]
config = types.ModuleType("addon.config")
config_values = {}
config.get = lambda key, default=None: config_values.get(key, default)
config.set = lambda key, value, do_write=False: config_values.__setitem__(key, value)
connection_package = types.ModuleType("addon.migaku_connection")
connection_package.__path__ = [str(root / "src" / "migaku_connection")]
fill_deck_package = types.ModuleType("addon.fill_deck")
fill_deck_package.__path__ = [str(root / "src" / "fill_deck")]
sys.modules.update(
    {
        "addon": addon,
        "addon.config": config,
        "addon.migaku_connection": connection_package,
        "addon.fill_deck": fill_deck_package,
    }
)
util = importlib.import_module("addon.util")
criticals = []
util.default_icon = QIcon
util.show_critical = criticals.append
dialog = importlib.import_module("addon.fill_deck.dialog")
user_text = importlib.import_module("addon.user_text")
ExtensionRefusal = importlib.import_module("addon.migaku_connection.extension_refusal").ExtensionRefusal


class Extension(QObject):
    """
    Stands in for the extension: records each batch and answers it with `answer(items)`, or refuses with `refusal`.
    """

    fill_deck_changed = pyqtSignal(bool)

    def __init__(self):
        super().__init__()
        self.fill_deck_max_notes = 3
        self.batches = []
        self.refusal = None
        # The number of batches answered before the refusal, so a run can fail part way.
        self.answered_before_refusal = 0
        self.while_waiting = None
        # When set, a batch waits here for the test to answer it, as one still with the extension does.
        self.held = None
        self.hold = False
        # Audio each answer carries, by the note's text.
        self.audio = {}

    def request_fill_notes(self, items, lang_code, on_done, on_error, callback_on_main_thread, timeout):
        self.batches.append({"items": items, "lang": lang_code, "on_main_thread": callback_on_main_thread})
        if self.hold:
            self.held = lambda: on_done([answer(item, self.audio) for item in items])
            return
        # What the user does while this batch is with the extension.
        if self.while_waiting:
            self.while_waiting()
        if self.refusal is not None and len(self.batches) > self.answered_before_refusal:
            on_error(self.refusal)
        else:
            on_done([answer(item, self.audio) for item in items])


def answer(item, audio):
    result = {"noteId": item["noteId"]}
    for kind in item["kinds"]:
        result[kind] = None if item["text"] == "unknown" else f"{kind} of {item['text']}"
    result.pop("audio", None)
    if item["text"] in audio:
        result["audio"] = {"fileName": audio[item["text"]], "data": base64.b64encode(b"ID3").decode()}
    return result


class TaskManager:
    """
    Runs a background task at once, where Anki would run it on another thread and call on_done on the main thread.
    """

    def __init__(self):
        self.uses_collection = []

    def run_on_main(self, task):
        # Called on the main thread, Anki runs the task at once, inside whatever is under way, such as a hook call.
        task()

    def run_in_background(self, task, on_done, uses_collection=True):
        self.uses_collection.append(uses_collection)
        future = Future()
        try:
            future.set_result(task())
        except Exception as error:
            future.set_exception(error)
        on_done(future)


tooltips = []
changes_announced = []
dialog.tooltip = lambda text, **_: tooltips.append(text)
dialog.announce_changes = changes_announced.append
stored_audio = []


def store_audio(data, name, suffix):
    with open(os.path.join(col.media.dir(), name), "wb") as file:
        file.write(data)
    stored_audio.append(name)
    return name


dialog.handle_audio_file = store_audio
# The hooks the add-on registers when it loads.
dialog.register_hooks()

col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
note_type = col.models.new("Vocab")
for name in ("Target Word", "Word Audio", "Definitions", "Notes", "Extra"):
    col.models.add_field(note_type, col.models.new_field(name))
template = col.models.new_template("Card 1")
template["qfmt"] = "{{Target Word}}"
template["afmt"] = "{{Definitions}}"
col.models.add_template(note_type, template)
col.models.add(note_type)
vocab = col.models.by_name("Vocab")
deck = col.decks.id("Japanese")

extension = Extension()
# Anki's main window, which owns the progress window.
aqt.mw = QWidget()
aqt.mw.col = col
aqt.mw.migaku_connection = extension
aqt.mw.taskman = TaskManager()


def add(word, **fields):
    note = col.new_note(vocab)
    note["Target Word"] = word
    for name, value in fields.items():
        note[name] = value
    col.add_note(note, deck)
    return note.id


def open_dialog(language="ja", audio=True):
    """
    Opens the dialog with every kind going to its field, or audio to none when `audio` is False, whatever an earlier
    test saved as the note type's picks. The stand-in extension answers audio only for the texts a test gives it.
    """
    dlg = dialog.FillDeckDialog(deck_id=deck, note_type_id=vocab["id"])
    if language:
        dlg.language_box.setCurrentIndex(dlg.language_box.findData(language))
    for kind, field in (("audio", "Word Audio" if audio else None), ("definitions", "Definitions"), ("aiNotes", "Notes")):
        dlg.target_boxes[kind].setCurrentIndex(dlg.target_boxes[kind].findData(field))
    return dlg


def test_guesses_fields_from_their_names():
    dlg = open_dialog()
    assert dlg.source_box.currentText() == "Target Word"
    assert dlg.targets() == dialog.Targets(audio="Word Audio", definitions="Definitions", ai_notes="Notes")
    dlg.reject()


def test_run_fills_up_to_the_cap_and_reports_what_is_left():
    ids = [add(f"w{i}") for i in range(5)]
    dlg = open_dialog()
    dlg.target_boxes["audio"].setCurrentIndex(0)
    assert dlg.targets().audio is None
    assert dlg.count_label.text() == "5 notes have empty fields. Migaku fills up to 3 per run."
    dlg.start()

    assert [len(batch["items"]) for batch in extension.batches] == [3]
    assert extension.batches[0]["lang"] == "ja"
    assert [col.get_note(i)["Definitions"] for i in ids] == ["definitions of w0", "definitions of w1",
                                                             "definitions of w2", "", ""]
    assert col.get_note(ids[0])["Notes"] == "aiNotes of w0"
    assert tooltips[-1] == "Filled 3 notes.<br>2 notes still have empty fields. Run Fill Deck again for the rest."
    # The picks are kept for this note type.
    assert config_values["fill_deck"]["noteTypes"][str(vocab["id"])]["audio"] is None

    # Undo takes back the batch as one step.
    assert col.undo_status().undo == user_text.FILL_DECK_UNDO
    col.undo()
    assert col.get_note(ids[0])["Definitions"] == ""
    for note_id in ids:
        col.remove_notes([note_id])
    extension.batches.clear()


def test_run_sends_batches_and_counts_nothing_found():
    extension.fill_deck_max_notes = 50
    ids = [add("unknown")] + [add(f"x{i}") for i in range(dialog.BATCH_SIZE)]
    dlg = open_dialog(audio=False)
    dlg.start()
    assert [len(batch["items"]) for batch in extension.batches] == [dialog.BATCH_SIZE, 1]
    assert tooltips[-1] == f"Filled {dialog.BATCH_SIZE} notes.<br>Nothing found for 1 note."
    assert not dlg.run.window.isVisible()
    col.remove_notes(ids)
    extension.batches.clear()


def test_refusal_and_lost_connection_say_why():
    note_id = add("y")
    extension.refusal = ExtensionRefusal("not_allowed")
    open_dialog().start()
    assert criticals[-1] == user_text.FILL_DECK_FAILED.format(reason=user_text.FILL_DECK_NOT_ALLOWED)
    extension.refusal = ExtensionRefusal("generation_failed")
    open_dialog().start()
    assert criticals[-1] == user_text.FILL_DECK_FAILED.format(reason=user_text.FILL_DECK_TRY_AGAIN)
    extension.refusal = "Browser Extension disconnected."
    open_dialog().start()
    assert criticals[-1] == user_text.FILL_DECK_FAILED.format(reason="Browser Extension disconnected.")
    assert col.get_note(note_id)["Definitions"] == ""
    extension.refusal = None
    col.remove_notes([note_id])


def test_one_note_reads_in_the_singular():
    extension.fill_deck_max_notes = 50
    note_id = add("solo")
    dlg = open_dialog(audio=False)
    assert dlg.count_label.text() == "1 note has empty fields. Migaku fills up to 50 per run."
    dlg.start()
    assert tooltips[-1] == "Filled 1 note."
    col.remove_notes([note_id])
    extension.batches.clear()


def test_a_run_that_stops_after_filling_says_how_many_it_filled():
    extension.fill_deck_max_notes = 50
    ids = [add(f"s{i}") for i in range(dialog.BATCH_SIZE + 1)]
    extension.refusal = "Browser Extension disconnected."
    extension.answered_before_refusal = 1
    open_dialog().start()
    assert criticals[-1] == f"Filled {dialog.BATCH_SIZE} notes, then stopped. Browser Extension disconnected."
    assert col.get_note(ids[-1])["Definitions"] == ""
    extension.refusal = None
    extension.answered_before_refusal = 0
    col.remove_notes(ids)
    extension.batches.clear()


def test_a_write_that_fails_ends_the_run_and_says_so():
    extension.fill_deck_max_notes = 50
    note_id = add("w")
    write_results = dialog.notes.write_results

    def failing_write(*args):
        raise RuntimeError("database is locked")

    dialog.notes.write_results = failing_write
    dlg = open_dialog()
    try:
        dlg.start()
    finally:
        dialog.notes.write_results = write_results
    assert criticals[-1] == user_text.FILL_DECK_FAILED.format(reason=user_text.FILL_DECK_TRY_AGAIN)
    assert not dlg.run.window.isVisible()
    col.remove_notes([note_id])
    extension.batches.clear()


def test_two_kinds_cannot_share_a_field():
    note_id = add("v")
    dlg = open_dialog()
    dlg.target_boxes["audio"].setCurrentIndex(dlg.target_boxes["audio"].findData("Definitions"))
    assert dlg.count_label.text() == user_text.FILL_DECK_SAME_FIELD
    assert not dlg.fill_button.isEnabled()
    dlg.target_boxes["audio"].setCurrentIndex(0)
    assert dlg.fill_button.isEnabled()
    dlg.reject()
    col.remove_notes([note_id])


def test_no_language_is_guessed_for_a_note_type_without_one():
    config_values.pop("fill_deck", None)
    note_id = add("l")
    dlg = open_dialog(language=None)
    assert dlg.language_box.currentIndex() == -1
    assert not dlg.fill_button.isEnabled()
    dlg.language_box.setCurrentIndex(dlg.language_box.findData("ko"))
    assert dlg.fill_button.isEnabled()
    dlg.start()
    assert extension.batches[-1]["lang"] == "ko"
    # The language picked for this note type is picked again next time.
    again = open_dialog(language=None)
    assert again.language_box.currentData() == "ko"
    # Moving to a note type with no language of its own and no saved pick leaves the language unpicked again.
    plain = col.models.by_name("Basic")
    again.note_type_box.setCurrentIndex(again.note_type_box.findData(plain["id"]))
    assert again.language_box.currentIndex() == -1
    again.reject()
    col.remove_notes([note_id])
    extension.batches.clear()


def test_cancel_ends_the_run_after_the_batch_under_way():
    extension.fill_deck_max_notes = 50
    ids = [add(f"c{i}") for i in range(dialog.BATCH_SIZE + 2)]
    dlg = open_dialog()
    # The stand-in never answers audio, so only the kinds it answers count as filled.
    dlg.target_boxes["audio"].setCurrentIndex(0)
    extension.while_waiting = lambda: dlg.run.window.cancel()
    try:
        dlg.start()
    finally:
        extension.while_waiting = None
    assert len(extension.batches) == 1
    assert [col.get_note(i)["Definitions"] != "" for i in ids] == [True] * dialog.BATCH_SIZE + [False, False]
    assert tooltips[-1] == f"Filled {dialog.BATCH_SIZE} notes.<br>2 notes still have empty fields. Run Fill Deck again for the rest."
    col.remove_notes(ids)
    extension.batches.clear()


def test_nothing_can_be_filled_while_the_extension_allows_no_run():
    note_id = add("n")
    extension.fill_deck_max_notes = None
    dlg = open_dialog()
    assert not dlg.fill_button.isEnabled()
    assert dlg.count_label.text() == user_text.FILL_DECK_NOTHING_TO_FILL
    extension.fill_deck_max_notes = 50
    dlg.reject()
    col.remove_notes([note_id])


def test_a_run_writes_on_the_main_thread_and_converts_audio_off_the_collection():
    extension.fill_deck_max_notes = 50
    note_id = add("m")
    changes_announced.clear()
    open_dialog().start()
    assert extension.batches[-1]["on_main_thread"] is True
    assert aqt.mw.taskman.uses_collection[-1] is False
    # Anki's screens hear about each written batch, as after its own editor saves.
    assert len(changes_announced) == 1
    col.remove_notes([note_id])
    extension.batches.clear()


def test_the_next_run_size_is_the_cap_when_more_notes_are_left_than_it():
    extension.fill_deck_max_notes = 2
    ids = [add(f"k{i}") for i in range(5)]
    open_dialog(audio=False).start()
    assert tooltips[-1] == "Filled 2 notes.<br>3 notes still have empty fields. Run Fill Deck again for the next 2."
    col.remove_notes(ids)
    extension.batches.clear()
    extension.fill_deck_max_notes = 50


def test_a_late_error_from_an_earlier_run_leaves_the_next_run_alone():
    earlier_note = add("earlier")
    extension.refusal = "Browser Extension is not connected."
    earlier = open_dialog()
    earlier.start()
    extension.refusal = None
    later_note = add("later")
    extension.hold = True
    later = open_dialog()
    later.start()
    # The earlier run's request times out after it already failed.
    earlier.run.on_error("Request timed out.")
    assert dialog.FillRun.active is later.run
    blocked = open_dialog()
    assert not blocked.fill_button.isEnabled()
    extension.hold = False
    extension.held()
    # The dialog that waited is usable again once the run ends.
    assert blocked.count_label.text() != user_text.FILL_DECK_RUNNING
    blocked.reject()
    col.remove_notes([earlier_note, later_note])
    extension.batches.clear()


def test_a_failure_after_writing_still_ends_the_run():
    note_id = add("e")
    announce = dialog.announce_changes

    def failing_announce(changes):
        raise RuntimeError("a screen could not update")

    dialog.announce_changes = failing_announce
    try:
        open_dialog().start()
    finally:
        dialog.announce_changes = announce
    assert dialog.FillRun.active is None
    assert criticals[-1] == counted_stopped(1)
    col.remove_notes([note_id])
    extension.batches.clear()


def counted_stopped(filled):
    return user_text.counted(user_text.FILL_DECK_STOPPED, filled, reason=user_text.FILL_DECK_TRY_AGAIN)


def test_only_one_run_goes_at_a_time_until_its_last_answer():
    first = add("first")
    extension.hold = True
    running = open_dialog()
    running.start()
    # Cancel hides the progress, but the batch is still with the extension and paid for.
    running.run.window.cancel()
    second = open_dialog()
    assert second.count_label.text() == user_text.FILL_DECK_RUNNING
    assert not second.fill_button.isEnabled()
    second.reject()

    extension.hold = False
    extension.held()
    assert col.get_note(first)["Definitions"] == "definitions of first"
    again = open_dialog()
    assert dialog.FillRun.active is None
    assert again.count_label.text() != user_text.FILL_DECK_RUNNING
    again.reject()
    col.remove_notes([first])
    extension.batches.clear()


def test_audio_no_field_took_is_deleted_and_a_taken_name_is_never_written_over():
    note_id = add("a")
    taken = add("b")
    with open(os.path.join(col.media.dir(), "migaku-taken.mp3"), "wb") as file:
        file.write(b"the user's")
    extension.audio = {"a": "migaku-late.mp3", "b": "migaku-taken.mp3"}

    def fill_audio_meanwhile():
        note = col.get_note(note_id)
        note["Word Audio"] = "[sound:mine.mp3]"
        col.update_note(note)

    extension.while_waiting = fill_audio_meanwhile
    try:
        open_dialog().start()
    finally:
        extension.while_waiting = None
        extension.audio = {}
    assert not os.path.exists(os.path.join(col.media.dir(), "migaku-late.mp3"))
    with open(os.path.join(col.media.dir(), "migaku-taken.mp3"), "rb") as file:
        assert file.read() == b"the user's"
    assert col.get_note(taken)["Word Audio"] == ""
    assert col.get_note(taken)["Definitions"] == "definitions of b"
    col.remove_notes([note_id, taken])
    extension.batches.clear()


def test_a_name_taken_in_any_case_or_as_its_converted_mp3_is_never_written_over():
    def convert_to_mp3(data, name, suffix):
        # Converts as the user's settings do by default: every file becomes an mp3.
        converted = name.rsplit(".", 1)[0] + ".mp3"
        with open(os.path.join(col.media.dir(), converted), "wb") as file:
            file.write(data)
        return converted

    upper = add("upper")
    converted = add("conv")
    fresh = add("fresh")
    for name in ("MIGAKU-UPPER.mp3", "migaku-conv.mp3"):
        with open(os.path.join(col.media.dir(), name), "wb") as file:
            file.write(b"the user's")
    extension.audio = {"upper": "migaku-upper.mp3", "conv": "migaku-conv.wav", "fresh": "migaku-fresh.wav"}
    dialog.handle_audio_file = convert_to_mp3
    try:
        open_dialog().start()
    finally:
        dialog.handle_audio_file = store_audio
        extension.audio = {}
    for name in ("MIGAKU-UPPER.mp3", "migaku-conv.mp3"):
        with open(os.path.join(col.media.dir(), name), "rb") as file:
            assert file.read() == b"the user's", name
    assert col.get_note(upper)["Word Audio"] == ""
    assert col.get_note(converted)["Word Audio"] == ""
    assert col.get_note(fresh)["Word Audio"] == "[sound:migaku-fresh.mp3]"
    col.remove_notes([upper, converted, fresh])
    extension.batches.clear()


def test_closing_browse_mid_run_changes_nothing():
    note_id = add("browse")
    browse = QWidget()
    extension.hold = True
    running = dialog.FillDeckDialog(deck_id=deck, note_type_id=vocab["id"], parent=browse)
    running.language_box.setCurrentIndex(running.language_box.findData("ja"))
    running.start()
    assert running.run.window.parent() is aqt.mw
    sip.delete(browse)
    extension.hold = False
    extension.held()
    assert col.get_note(note_id)["Definitions"] == "definitions of browse"
    assert dialog.FillRun.active is None
    col.remove_notes([note_id])
    extension.batches.clear()


def test_an_answer_after_anki_deleted_the_run_window_still_ends_the_run():
    note_id = add("quit")
    extension.hold = True
    running = open_dialog()
    running.start()
    # Qt deletes the main window's children as Anki quits.
    sip.delete(running.run.window)
    extension.hold = False
    extension.held()
    assert col.get_note(note_id)["Definitions"] == "definitions of quit"
    assert dialog.FillRun.active is None
    col.remove_notes([note_id])
    extension.batches.clear()


def test_switching_profile_with_a_batch_out_writes_nothing_to_either_profile():
    note_id = add("switch")
    other = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
    extension.audio = {"switch": "migaku-switch.mp3"}
    extension.hold = True
    try:
        open_dialog().start()
        aqt.gui_hooks.profile_will_close()
        aqt.mw.col = other
        extension.hold = False
        extension.held()
    finally:
        aqt.mw.col = col
        extension.audio = {}
    assert col.get_note(note_id)["Definitions"] == ""
    assert os.listdir(other.media.dir()) == []
    assert not os.path.exists(os.path.join(col.media.dir(), "migaku-switch.mp3"))
    other.close()
    col.remove_notes([note_id])
    extension.batches.clear()


def test_an_answer_arriving_while_the_profile_closes_is_dropped():
    ids = [add(f"late{i}") for i in range(dialog.BATCH_SIZE + 1)]
    extension.audio = {"late0": "migaku-late0.mp3"}
    extension.hold = True
    stored_before = len(stored_audio)
    try:
        open_dialog().start()
        errors_before = len(criticals)
        # The collection is still open while Anki runs the closing sync, when this answer lands.
        aqt.gui_hooks.profile_will_close()
        extension.hold = False
        extension.held()
    finally:
        extension.audio = {}
    assert col.get_note(ids[0])["Definitions"] == ""
    assert len(stored_audio) == stored_before
    assert len(extension.batches) == 1
    assert len(criticals) == errors_before
    col.remove_notes(ids)
    extension.batches.clear()


def test_the_notes_left_count_as_none_once_the_profile_closed():
    note_id = add("left")
    run = dialog.FillRun(
        note_ids=[note_id], source=open_dialog().source(), targets=dialog.Targets(definitions="Definitions"),
        max_notes=50, count_left=lambda: dialog.notes.plan(aqt.mw.col, deck, vocab["id"], None, None, 50).total,
    )
    aqt.mw.col = None
    try:
        assert run._left() == 0
    finally:
        aqt.mw.col = col
    col.remove_notes([note_id])


def test_a_closed_profile_ends_the_run_with_text_and_deletes_its_audio():
    note_id = add("closed")
    extension.audio = {"closed": "migaku-closed.mp3"}

    def close_profile():
        aqt.mw.col = None

    extension.while_waiting = close_profile
    try:
        open_dialog().start()
    finally:
        extension.while_waiting = None
        extension.audio = {}
        aqt.mw.col = col
    assert criticals[-1] == user_text.FILL_DECK_FAILED.format(reason=user_text.FILL_DECK_TRY_AGAIN)
    assert dialog.FillRun.active is None
    assert not os.path.exists(os.path.join(col.media.dir(), "migaku-closed.mp3"))
    col.remove_notes([note_id])
    extension.batches.clear()


def test_audio_is_deleted_when_storing_or_writing_its_batch_fails():
    note_id = add("fails")
    extension.audio = {"fails": "migaku-fails.mp3"}
    store_audio_results = dialog.notes.store_audio
    write_results = dialog.notes.write_results

    def store_then_fail(results, store):
        store_audio_results(results, store)
        raise RuntimeError("the disk is full")

    def failing_write(*args):
        raise RuntimeError("database is locked")

    try:
        for name, patch in (("store_audio", store_then_fail), ("write_results", failing_write)):
            setattr(dialog.notes, name, patch)
            try:
                open_dialog().start()
            finally:
                dialog.notes.store_audio = store_audio_results
                dialog.notes.write_results = write_results
            assert not os.path.exists(os.path.join(col.media.dir(), "migaku-fails.mp3")), name
            assert dialog.FillRun.active is None
    finally:
        extension.audio = {}
    col.remove_notes([note_id])
    extension.batches.clear()


def test_a_run_where_nothing_was_found_says_so_first():
    note_id = add("unknown")
    dlg = open_dialog()
    dlg.target_boxes["audio"].setCurrentIndex(0)
    dlg.start()
    assert tooltips[-1] == "Nothing found for 1 note."
    col.remove_notes([note_id])
    extension.batches.clear()


def test_the_run_window_blocks_anki_and_cancel_waits_for_the_batch_out():
    note_id = add("modal")
    extension.hold = True
    running = open_dialog()
    running.start()
    window = running.run.window
    assert window.windowModality() == dialog.Qt.WindowModality.ApplicationModal
    assert not window.windowFlags() & dialog.Qt.WindowType.WindowCloseButtonHint
    window.show()
    # Only the run closes its window.
    window.close()
    assert window.isVisible()
    window.reject()
    assert window.label.text() == user_text.FILL_DECK_STOPPING
    assert not window.cancel_button.isEnabled()
    assert dialog.FillRun.active is running.run
    extension.hold = False
    extension.held()
    assert not window.isVisible()
    assert dialog.FillRun.active is None
    assert col.get_note(note_id)["Definitions"] == "definitions of modal"
    col.remove_notes([note_id])
    extension.batches.clear()


def test_a_delete_that_fails_after_a_write_failure_still_ends_the_run():
    note_id = add("undeletable")
    extension.audio = {"undeletable": "migaku-undeletable.mp3"}
    write_results = dialog.notes.write_results
    remove = dialog.os.remove

    def failing_write(*args):
        raise RuntimeError("database is locked")

    def failing_remove(path):
        raise PermissionError(path)

    dialog.notes.write_results = failing_write
    dialog.os.remove = failing_remove
    try:
        open_dialog().start()
    finally:
        dialog.notes.write_results = write_results
        dialog.os.remove = remove
        extension.audio = {}
    assert dialog.FillRun.active is None
    assert criticals[-1] == user_text.FILL_DECK_FAILED.format(reason=user_text.FILL_DECK_TRY_AGAIN)
    os.remove(os.path.join(col.media.dir(), "migaku-undeletable.mp3"))
    col.remove_notes([note_id])
    extension.batches.clear()


def test_the_profile_close_backstop_never_raises_and_stays_registered():
    note_id = add("backstop")
    extension.hold = True
    running = open_dialog()
    running.start()
    run = running.run
    sip.delete(run.window)
    aqt.gui_hooks.profile_will_close()
    assert run.ended
    assert dialog.FillRun.active is None
    assert dialog.on_profile_will_close in aqt.gui_hooks.profile_will_close._hooks
    extension.hold = False
    extension.held()
    col.remove_notes([note_id])
    extension.batches.clear()


def test_a_profile_that_closes_while_audio_converts_gets_nothing_written():
    note_id = add("converting")
    extension.audio = {"converting": "migaku-converting.mp3"}
    store_audio_results = dialog.notes.store_audio

    def close_while_converting(results, store):
        aqt.gui_hooks.profile_will_close()
        store_audio_results(results, store)

    dialog.notes.store_audio = close_while_converting
    errors_before = len(criticals)
    try:
        open_dialog().start()
    finally:
        dialog.notes.store_audio = store_audio_results
        extension.audio = {}
    assert col.get_note(note_id)["Definitions"] == ""
    assert not os.path.exists(os.path.join(col.media.dir(), "migaku-converting.mp3"))
    assert len(criticals) == errors_before
    col.remove_notes([note_id])
    extension.batches.clear()


def test_a_request_that_fails_after_the_profile_closed_shows_nothing():
    note_id = add("failslate")
    extension.hold = True
    running = open_dialog()
    running.start()
    aqt.gui_hooks.profile_will_close()
    errors_before = len(criticals)
    running.run.on_error("Request timed out.")
    assert len(criticals) == errors_before
    extension.hold = False
    col.remove_notes([note_id])
    extension.batches.clear()


def test_audio_that_takes_too_long_to_convert_is_left_out_and_the_rest_written():
    note_id = add("slow")
    extension.audio = {"slow": "migaku-slow.mp3"}
    timeout = dialog.CONVERSION_TIMEOUT_SECONDS
    finished = threading.Event()

    def hung_conversion(data, name, suffix):
        finished.wait(5)
        return name

    warnings = []
    warn = dialog.logger.warning
    dialog.logger.warning = warnings.append
    dialog.CONVERSION_TIMEOUT_SECONDS = 0.1
    dialog.handle_audio_file = hung_conversion
    try:
        open_dialog().start()
    finally:
        finished.set()
        dialog.CONVERSION_TIMEOUT_SECONDS = timeout
        dialog.handle_audio_file = store_audio
        dialog.logger.warning = warn
        extension.audio = {}
    assert len(warnings) == 1
    note = col.get_note(note_id)
    assert note["Word Audio"] == ""
    assert note["Definitions"] == "definitions of slow"
    assert dialog.FillRun.active is None
    # Left out, not remembered: the next run asks for the audio again.
    assert dialog.notes.request_items(col, [note_id], open_dialog().source(), dialog.Targets(audio="Word Audio"))
    col.remove_notes([note_id])
    extension.batches.clear()


def test_a_run_whose_first_request_fails_still_ends():
    note_id = add("first")
    request_items = dialog.notes.request_items

    def failing_request(*args):
        raise RuntimeError("the collection is busy")

    dialog.notes.request_items = failing_request
    running = open_dialog()
    criticals.clear()
    try:
        running.start()
    finally:
        dialog.notes.request_items = request_items
    assert dialog.FillRun.active is None
    assert not running.run.window.isVisible()
    assert criticals[-1] == user_text.FILL_DECK_FAILED.format(reason=user_text.FILL_DECK_TRY_AGAIN)
    col.remove_notes([note_id])


def test_dialog_closes_when_the_extension_withdraws_fill_deck():
    add("z")
    dlg = open_dialog()
    dlg.show()
    assert dlg.fill_button.isEnabled()
    extension.fill_deck_max_notes = None
    extension.fill_deck_changed.emit(False)
    assert not dlg.isVisible()


for name, test in list(globals().items()):
    if name.startswith("test_"):
        test()
print("fill_deck_dialog_test passed")
