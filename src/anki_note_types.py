"""
Finds or installs the Migaku note type of a language, for the /anki-note-types route.
"""

from anki.collection import Collection

from . import note_type_mgr
from .languages import Languages
from .note_fields import NOTE_TYPE_PREFIX
from .request_error import invalid, json_object


def parse_note_type_request(body: bytes):
    """
    The language of a request, or raises RequestError.
    """
    code = json_object(body).get("language")
    if not isinstance(code, str) or code not in Languages.entries:
        raise invalid("language")
    return Languages[code]


def note_type_for_language(col: Collection, lang):
    """
    The note type named "Migaku <Language>", installed when the collection has none of that name.

    A note type of that name is answered as it is and never changed, even one the user made or edited, since the
    installer would rename it out of the way.
    """
    name = NOTE_TYPE_PREFIX + lang.name_en
    created = col.models.by_name(name) is None
    if created:
        note_type_mgr.install(lang)
    note_type = col.models.by_name(name)
    return {
        "noteTypeId": note_type["id"],
        "name": note_type["name"],
        "fieldNames": [field["name"] for field in note_type["flds"]],
        "created": created,
    }
