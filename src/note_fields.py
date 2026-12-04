"""
The fields that reach existing Migaku note types only when the user agrees.

Adding a field to a note type changes the collection's schema, so the next AnkiWeb sync has to replace
the whole collection on one side. Note types created from now on get these fields from the start,
and existing ones get them when the user agrees to that sync.
"""

from typing import TYPE_CHECKING, List

from anki.models import NotetypeDict

if TYPE_CHECKING:
    from anki.collection import Collection

NOTE_TYPE_PREFIX = "Migaku "
NOTE_TYPE_MARK_CSS = "/* Managed Migaku Note Type */"

ADDED_FIELDS = ["Source", "Frequency", "Frequency Rank"]

# A note type is a Migaku one when its name says so, or when it has the fields only Migaku's layout uses,
# which also catches the copies users make of Migaku note types under their own names.
MIGAKU_NAME_START = "Migaku"
MIGAKU_LAYOUT_FIELDS = ["Target Word", "Is Vocabulary Card", "Is Audio Card"]


def migaku_note_types(col: "Collection") -> List[NotetypeDict]:
    return [note_type for note_type in col.models.all() if is_migaku_note_type(note_type)]


def note_types_missing_fields(col: "Collection") -> List[NotetypeDict]:
    """
    Returns the Migaku note types that lack any of the added fields.
    """
    return [note_type for note_type in migaku_note_types(col) if missing_field_names(note_type)]


def is_migaku_note_type(note_type: NotetypeDict) -> bool:
    if note_type["name"].startswith(MIGAKU_NAME_START):
        return True
    present = field_names(note_type)
    return all(name.casefold() in present for name in MIGAKU_LAYOUT_FIELDS)


def add_missing_fields(col: "Collection", note_types: List[NotetypeDict]) -> None:
    """
    Appends the added fields each note type lacks, after the user has agreed to the full sync this causes.
    Anki changes the schema on save without asking, so the user's answer in the dialog is the only confirmation.
    """
    for note_type in note_types:
        append_missing_fields(col, note_type)
        col.models.update_dict(note_type)


def append_missing_fields(col: "Collection", note_type: NotetypeDict) -> None:
    """
    Appends the added fields a note type lacks, without saving it.
    On a note type that is not in the collection yet this is no schema change.
    """
    for name in missing_field_names(note_type):
        col.models.add_field(note_type, col.models.new_field(name))


def missing_field_names(note_type: NotetypeDict) -> List[str]:
    # Anki treats field names that differ only in case as one, and would save a second Source as Source+.
    present = field_names(note_type)
    return [name for name in ADDED_FIELDS if name.casefold() not in present]


def field_names(note_type: NotetypeDict) -> set:
    return {field["name"].casefold() for field in note_type["flds"]}
