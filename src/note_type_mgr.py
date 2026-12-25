import copy
import filecmp
import os
import re
import shutil
import time
from typing import List, Dict, Optional, Union

import aqt
from anki.models import NotetypeDict

from . import util
from .languages import Languages, Language
from .note_fields import (
    NOTE_TYPE_MARK_CSS,
    NOTE_TYPE_PREFIX,
    append_missing_fields,
    migaku_note_types,
    missing_field_names,
    names_missing_from,
)

TEMPLATE_NAME = "Standard"

# The element whose options the card scripts read for the field in it. It can have other classes and attributes too.
FIELD_TAG = r'<div\b(?=[^>]*\sclass="(?:[^"]*\s)?field(?:\s[^"]*)?")[^>]*>'
FIELD_NAME = r"{{(?!#|/|\^|FrontSide|Tags)([^{}\n]*)}}"
FIELD_RE = re.compile(rf"({FIELD_TAG})(\s*){FIELD_NAME}(?=\s*</div>)|{FIELD_NAME}")
SETTINGS_RE = re.compile(r'\sdata-([\w-]+)="([^"]*)"')
# Add-ons 0.6.0 to 0.7.2 put an element with the user's choice into an element like that
WRAPPED_TWICE_RE = re.compile(
    rf'({FIELD_TAG})<div class="field"((?: data-[\w-]+="[^"]*")+)>({FIELD_NAME})</div></div>'
)
FORMAT_RE = re.compile(
    r"<!--###MIGAKU (.*?) SUPPORT JS STARTS###.*?SUPPORT JS ENDS###.*?-->", re.DOTALL
)
STYLE_RE = re.compile(
    r"/\*###MIGAKU (.*?) SUPPORT CSS STARTS###.*?SUPPORT CSS ENDS###.*?\*/", re.DOTALL
)


def is_installed(lang: Language) -> bool:
    nt_mgr = aqt.mw.col.models
    nt = nt_mgr.by_name(NOTE_TYPE_PREFIX + lang.name_en)

    if nt is None:
        return False

    return nt["css"].startswith(NOTE_TYPE_MARK_CSS)


def install(lang: Language) -> None:
    if is_installed(lang):
        return

    nt_name = NOTE_TYPE_PREFIX + lang.name_en
    nt_mgr = aqt.mw.col.models
    nt = nt_mgr.by_name(nt_name)

    # Legacy note type, rename it
    if not nt is None:
        i = 0
        while True:
            old_name = nt["name"] + " (old"
            if i > 0:
                old_name += " " + str(i)
            old_name += ")"

            if nt_mgr.by_name(old_name) is None:
                break
            i += 1

        nt["name"] = old_name
        nt_mgr.update_dict(nt)

    # Create note type
    nt = nt_mgr.new(nt_name)
    nt_update(nt, lang)
    append_missing_fields(aqt.mw.col, nt)
    add_with_id(nt, lang.note_type_id)
    nt_mgr.update_dict(nt)


def add_with_id(nt: NotetypeDict, note_type_id: int) -> None:
    """
    Adds the note type under its language's fixed id, or under a new id when another note type already has it.

    Saving a note type with an id Anki does not know, with `preserve_usn=True`, adds it under that id without touching
    the schema time. Saving one with an id Anki knows replaces that note type, so a taken id is never used.
    That save keeps the sync state and change time it is given, so they are set here: a note type left unmarked never
    syncs while its notes do, and every sync then fails, even after the user undoes the install's next step.
    The save also clears Anki's undo history.
    """
    nt_mgr = aqt.mw.col.models
    if nt_mgr.get(note_type_id) is None:
        nt["id"] = note_type_id
        nt["usn"] = -1
        nt["mod"] = int(time.time())
        nt_mgr.update(nt, preserve_usn=True)
    else:
        nt_mgr.add(nt)


def nt_update(nt: NotetypeDict, lang: Language) -> None:
    # It is the reserved, read-only note type, e.g. "Migaku Japanese".
    # Custom notetypes are cloned from this one.
    is_base_tmpl = nt["name"] == NOTE_TYPE_PREFIX + lang.name_en
    nt_mgr = aqt.mw.col.models

    # Assure required fields exist
    def field_exists(name):
        return any([fld["name"] == name for fld in nt["flds"]])

    if is_base_tmpl:
        # Assure fields
        for field_name in lang.fields:
            if field_exists(field_name):
                continue

            field = nt_mgr.new_field(field_name)
            nt_mgr.add_field(nt, field)

        # Set CSS
        css_path = lang.file_path("card", "styles.css")
        with open(css_path, "r", encoding="utf-8") as file:
            css_data = file.read()

        nt["css"] = NOTE_TYPE_MARK_CSS + "\n\n" + css_data

    if not nt["tmpls"]:
        nt["tmpls"].append(nt_mgr.new_template(TEMPLATE_NAME))
    template_idx = migaku_template_index(nt, is_base_tmpl)

    # Set template html
    if template_idx is not None:
        for fmt, html_name in [("qfmt", "front.html"), ("afmt", "back.html")]:
            # The base template is always reset to the default:
            # User may not change it, except for setting Migaku Options which are applied by the nt_set_tmpl_lang call below
            if is_base_tmpl:
                html_path = lang.file_path("card", html_name)
                with open(html_path, "r", encoding="utf-8") as file:
                    html = file.read()
                fields_settings = nt_migrate_tmpl_fields_settings(
                    nt["tmpls"][template_idx][fmt], html
                )
                nt["tmpls"][template_idx][fmt] = html
            else:
                fields_settings = nt_get_tmpl_fields_settings(
                    nt, template_idx, fmt
                )

            nt_set_tmpl_lang(
                nt,
                lang,
                template_idx,
                fmt,
                fields_settings,
                settings_mismatch_ignore=True,
                commit=False,
            )

    # Set template css
    nt_set_css_lang(nt, lang, commit=False)

    # Copy the fonts additively. Do not delete older collection media here:
    # customized note types can retain references to legacy asset filenames.
    # A file already there with the same content is left alone, so Anki's media sync has nothing new to check.
    for source in lang.card_fonts():
        target = util.col_media_path(os.path.basename(source))
        if not os.path.exists(target) or not filecmp.cmp(source, target, shallow=False):
            shutil.copy(source, target)


def migaku_template_index(nt: NotetypeDict, is_base_tmpl: bool) -> Optional[int]:
    """
    Finds the card template the add-on keeps up to date: the one with its name or, after the user renamed it in the
    add-on's own note type, the one with its scripts. Returns None when the user removed it, since adding a card
    template changes the schema.
    """
    templates = nt["tmpls"]
    for index, template in enumerate(templates):
        if template["name"] == TEMPLATE_NAME:
            return index
    if is_base_tmpl:
        for index, template in enumerate(templates):
            if FORMAT_RE.search(template["qfmt"]):
                return index
    return None


def nt_get_lang(nt: NotetypeDict) -> Optional[Language]:
    lang_match = STYLE_RE.search(nt["css"])
    if lang_match:
        found = lang_match.groups()[0].lower()
        for lang in Languages:
            if found in [
                lang.code.lower(),
                lang.name_en.lower(),
                lang.name_native.lower(),
            ]:
                return lang
    return None


def nt_set_css_lang(nt: NotetypeDict, lang: Optional[Language], commit=True) -> None:
    # User CSS
    css_data = STYLE_RE.sub("", nt["css"]).rstrip()

    if lang:
        card_css_path = lang.file_path("card", "support.css")

        with open(card_css_path, "r", encoding="utf-8") as file:
            card_css = file.read()

        css_data += f"\n\n/*###MIGAKU {lang.name_en.upper()} SUPPORT CSS STARTS###*/"
        css_data += card_css
        css_data += f"/*###MIGAKU {lang.name_en.upper()} SUPPORT CSS ENDS###*/"

    nt["css"] = css_data

    if commit:
        nt_mgr = aqt.mw.col.models
        nt_mgr.update_dict(nt)


def nt_set_tmpl_lang(
    nt: NotetypeDict,
    lang: Optional[Language],
    tmpl_idx: int,
    fmt: str,
    fields_settings: Union[
        List[Dict[str, str]], Dict[str, Dict[str, str]]
    ],
    settings_mismatch_ignore=False,
    commit=True,
) -> None:
    if not fmt in ["qfmt", "afmt"]:
        raise ValueError("Invalid format")

    fmt_data = nt["tmpls"][tmpl_idx][fmt]

    # Remove Formatting
    fmt_data = unwrap_fields(FORMAT_RE.sub("", fmt_data).rstrip())

    field_count = len(FIELD_RE.findall(fmt_data))

    skip_field_replacement = False

    settings_by_name = isinstance(fields_settings, dict)

    if settings_by_name and not fields_settings:
        skip_field_replacement = True
    elif not settings_by_name and len(fields_settings) != field_count:
        if settings_mismatch_ignore:
            skip_field_replacement = True
        else:
            raise ValueError(
                f"Expected {field_count} fields, got {len(fields_settings)}"
            )

    if not skip_field_replacement:
        field_i = 0
        text_i = 0
        while True:
            match = FIELD_RE.search(fmt_data, text_i)
            if not match:
                break

            tag, space, tagged_name, bare_name = match.groups()
            field_name = tagged_name or bare_name

            if settings_by_name:
                if field_name not in fields_settings:
                    text_i = match.end()
                    continue
                field_settings = fields_settings[field_name]
            else:
                field_settings = fields_settings[field_i]

            field_replace = "{{" + field_name + "}}"
            if tag:
                field_replace = with_options(tag, field_settings) + space + field_replace
            elif field_settings:
                field_replace = with_options('<div class="field">', field_settings) + field_replace + "</div>"

            fmt_data = (
                fmt_data[: match.start()] + field_replace + fmt_data[match.end() :]
            )
            text_i = match.start() + len(field_replace)
            if not settings_by_name:
                field_i += 1

    # Insert Formatting
    if lang:
        card_js_path = lang.file_path("card", "support.html")
        with open(card_js_path, "r", encoding="utf-8") as file:
            card_js = file.read()

        fmt_data += f"\n\n<!--###MIGAKU {lang.name_en.upper()} SUPPORT JS STARTS###-->"
        fmt_data += card_js
        fmt_data += f"<!--###MIGAKU {lang.name_en.upper()} SUPPORT JS ENDS###-->"

    nt["tmpls"][tmpl_idx][fmt] = fmt_data

    if commit:
        nt_mgr = aqt.mw.col.models
        nt_mgr.update_dict(nt)


def unwrap_fields(html: str) -> str:
    """
    Gives a field that add-ons 0.6.0 to 0.7.2 wrapped twice one element, with the options the user chose.

    Those versions showed the options of such a field as off until the first choice, and saved them all with it. So the
    user may never have chosen one that is off in the inner element, and the option the card shows today stays.
    """

    def merged(match):
        chosen = {name: value for name, value in SETTINGS_RE.findall(match[2]) if value != "no"}
        return with_options(match[1], {**dict(SETTINGS_RE.findall(match[1])), **chosen}) + match[3] + "</div>"

    return WRAPPED_TWICE_RE.sub(merged, html)


def with_options(tag: str, options: Dict[str, str]) -> str:
    """
    The opening `tag` of a field with exactly these `data-` attributes. Everything else in the tag stays.
    """
    present = {name for name, _ in SETTINGS_RE.findall(tag)}
    kept = SETTINGS_RE.sub(lambda match: attribute(match[1], options[match[1]]) if match[1] in options else "", tag)
    added = "".join(attribute(name, value) for name, value in options.items() if name not in present)
    return kept[:-1] + added + ">"


def attribute(name: str, value: str) -> str:
    return f' data-{name}="{value}"'


def tmpl_get_fields_settings(fmt_data: str, field_names: bool = False):
    fmt_data = unwrap_fields(FORMAT_RE.sub("", fmt_data))

    matches = FIELD_RE.findall(fmt_data)

    ret = []

    for tag, _, tagged_name, bare_name in matches:
        field_name = tagged_name or bare_name
        field_settings = dict(SETTINGS_RE.findall(tag))

        if field_names:
            ret.append((field_name, field_settings))
        else:
            ret.append(field_settings)

    return ret


def nt_get_tmpl_fields_settings(
    nt: NotetypeDict, tmpl_idx: int, fmt: str, field_names: bool = False
):
    return tmpl_get_fields_settings(
        nt["tmpls"][tmpl_idx][fmt], field_names=field_names
    )


def nt_migrate_tmpl_fields_settings(
    current_fmt: str, next_fmt: str
) -> Dict[str, Dict[str, str]]:
    current_settings = dict(
        tmpl_get_fields_settings(current_fmt, field_names=True)
    )
    next_settings = dict(tmpl_get_fields_settings(next_fmt, field_names=True))

    sentence_field = "editable:Sentence"
    word_audio_field = "editable:Word Audio"
    sentence_settings = current_settings.get(sentence_field, {})
    word_audio_settings = current_settings.get(word_audio_field, {})
    next_sentence_settings = next_settings.get(sentence_field, {})
    next_word_audio_settings = next_settings.get(word_audio_field, {})

    settings_were_shifted = (
        not sentence_settings
        and bool(word_audio_settings)
        and word_audio_settings == next_sentence_settings
        and not next_word_audio_settings
    )
    if settings_were_shifted:
        current_settings[sentence_field] = word_audio_settings
        current_settings[word_audio_field] = {}

    return current_settings


def nt_was_installed(nt: NotetypeDict) -> bool:
    lang = nt_get_lang(nt)
    if not lang:
        return False
    return nt["name"] == NOTE_TYPE_PREFIX + lang.name_en


def missing_fields(col, with_added_fields: bool) -> Dict[int, List[str]]:
    """
    Returns the fields each Migaku note type lacks, by the note type's id, without the note types that lack none.
    Those of `ADDED_FIELDS` count only with `with_added_fields`.
    """
    missing = {
        nt["id"]: missing_own_fields(nt) + (missing_field_names(nt) if with_added_fields else [])
        for nt in migaku_note_types(col)
    }
    return {note_type_id: fields for note_type_id, fields in missing.items() if fields}


def missing_own_fields(nt: NotetypeDict) -> List[str]:
    """
    Returns the fields of its language that a Migaku note type lacks, because the user deleted them or because it comes
    from an add-on version without them. A user's copy has no fields it must have.
    """
    return names_missing_from(nt, nt_get_lang(nt).fields) if is_managed(nt) else []


def add_fields(col, fields: Dict[int, List[str]]) -> None:
    """
    Adds the `fields` of each note type, by its id, after the user has agreed to the full sync this causes.
    A sync since then can have given a note type another name, or a field the name of one of these.
    Anki changes the schema on save without asking, so the user's answer in the dialog is the only confirmation.
    The design of the cards catches up with the next `update_all_installed()`.
    """
    for note_type_id, names in fields.items():
        nt = col.models.get(note_type_id)
        for name in names_missing_from(nt, names):
            col.models.add_field(nt, col.models.new_field(name))
        col.models.update_dict(nt)


def is_managed(nt: NotetypeDict) -> bool:
    """
    Whether this is a note type the add-on installs and keeps up to date, such as "Migaku Japanese".
    A copy the user made has the same mark in its CSS but another name, and an old or own note type can have the name
    without the mark.
    """
    return nt["css"].startswith(NOTE_TYPE_MARK_CSS) and nt_was_installed(nt)


def update_all_installed() -> None:
    """
    Brings every Migaku note type up to the add-on's current templates and styles.
    One that lacks a field of its language stays as it is: the templates need that field, and adding a field makes Anki
    replace the whole collection on the next sync, which only the user can agree to.
    A note type is saved only when that changes it, because Anki marks every saved note type for sync and makes the
    saved copy win over edits made on other devices.
    """
    nt_mgr = aqt.mw.col.models

    for nt in nt_mgr.all():
        lang = nt_get_lang(nt)

        if not lang or not is_installed(lang):
            continue
        if is_managed(nt) and not set(lang.fields) <= {field["name"] for field in nt["flds"]}:
            continue

        stored = copy.deepcopy(nt)
        nt_update(nt, lang)
        if nt != stored:
            nt_mgr.update_dict(nt)
