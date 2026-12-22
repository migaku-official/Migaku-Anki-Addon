from anki.collection import Collection, OpChanges


class SingleUndoEntry:
    """
    Saves notes in several batches that one Undo takes back together.

    When something else is saved between two batches, such as a card the browser extension sends, the batches after it
    get an entry of their own, so that no Undo takes the other change back with them.
    """

    def __init__(self, name: str):
        self.name = name
        self.entry_id = None

    def update_notes(self, col: Collection, notes) -> OpChanges:
        if not notes:
            return OpChanges()
        if self.entry_id is None or col.undo_status().last_step != self.entry_id:
            self.entry_id = col.add_custom_undo_entry(self.name)
        col.update_notes(notes)
        # Anki keeps a limited number of undo entries and drops the oldest, so each batch joins the first right away.
        return col.merge_undo_entries(self.entry_id)
