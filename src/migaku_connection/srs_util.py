import hashlib
import html
import os
import re
import requests
import time
import urllib.parse
from threading import Lock
from concurrent.futures import ThreadPoolExecutor
import tornado.ioloop

import aqt

from .. import note_type_mgr
from ..note_fields import ADDED_FIELDS
from ..languages import Languages
from ..migaku_day import migaku_days_until
from ..review_data import CARD_TYPES
from ..util import temporary_workspace

# An address in either kind of quotes or without them. A ">" in the quotes of another attribute doesn't end the image.
ATTRIBUTES = r"""(?:[^>"']|"[^"]*"|'[^']*')*"""
IMG_RE = re.compile(
    rf"""<img\s(?:{ATTRIBUTES}?\s)?src\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+)){ATTRIBUTES}>""", re.IGNORECASE
)
SOUND_RE = re.compile(r"\[sound:(.*?)\]")


auto_field_map = [
    ("Sentence", "Sentence"),
    ("Translation", "Translated Sentence"),
    ("Target Word", "Word"),
    ("Definitions", "Definitions"),
    ("Screenshot", "Images"),
    ("Sentence Audio", "Sentence Audio"),
    ("Word Audio", "Word Audio"),
    ("Images", "Images"),
    ("Example Sentences", "Example Sentences"),
]


async def build_syntax_cache(entries):
    if not aqt.mw.migaku_connection.is_connected() or not entries:
        return {}

    entries_list = list(entries)
    lang = entries_list[0][0]

    t = time.time()

    lock = Lock()

    result = {}

    def on_done(syntax_data):
        nonlocal result
        if isinstance(syntax_data, list) and len(syntax_data) == len(entries_list):
            result = {e: syntax_data[i]["42"] for i, e in enumerate(entries_list)}
        lock.release()

    def on_error(_reason):
        lock.release()

    # beautiful
    def do_request():
        def do_main():
            aqt.mw.migaku_connection.request_syntax(
                [{"42": e[1]} for e in entries_list],
                lang,
                on_done=on_done,
                on_error=on_error,
            )

        lock.acquire()
        aqt.mw.taskman.run_on_main(do_main)
        lock.acquire()

    await tornado.ioloop.IOLoop.current().run_in_executor(None, do_request)

    print("syntax took", time.time() - t)

    return result


async def get_syntax(lang, text):
    if not aqt.mw.migaku_connection.is_connected():
        return None

    t = time.time()

    lock = Lock()

    result = None

    def on_done(syntax_data):
        nonlocal result
        if isinstance(syntax_data, list) and len(syntax_data) == 1:
            result = syntax_data[0].get("42")
        lock.release()

    def on_error(_reason):
        lock.release()

    # beautiful
    def do_request():
        def do_main():
            aqt.mw.migaku_connection.request_syntax(
                [{"42": text}], lang, on_done=on_done, on_error=on_error
            )

        lock.acquire()
        aqt.mw.taskman.run_on_main(do_main)
        lock.acquire()

    await tornado.ioloop.IOLoop.current().run_in_executor(None, do_request)

    print("syntax took", time.time() - t)

    return result


upload_host = "https://file-sync-worker-api.migaku.com/data/SRSMEDIA"
upload_num_threads = 25

first_timeout = 10


def request_retry(method, url, max_retries=5, retry_on=requests.exceptions.Timeout, **kwargs):
    """
    The answer to a request, which is asked again after a failure in `retry_on` or an error of the server.
    A failure on the last try is raised, and any other failure at once.
    """
    sleep_time = 0.25
    timeout_time = first_timeout

    for i in range(max_retries):
        is_last_try = i == max_retries - 1
        try:
            r = requests.request(method=method, url=url, timeout=timeout_time, **kwargs)
        except retry_on as e:
            print(f"Request failed ({i+1}): {method} {url} -> {e}")
            if is_last_try:
                raise
            timeout_time *= 1.5
        else:
            if r.ok:
                return r

            # no point in retrying on client errors
            if r.status_code >= 400 and r.status_code < 500:
                print(f"Request failed (client error): {method} {url} -> {r.status_code}")
                return r

            print(f"Request failed ({i+1}): {method} {url} -> {r.status_code}")
            if is_last_try:
                return r

        time.sleep(sleep_time)
        sleep_time *= 2


def is_remote(fname):
    return fname.startswith(("http://", "https://"))


def download_remote_media(url):
    """
    The content of a file a card links to on another website, or None when it can't be fetched for whatever reason.
    A website that is gone must not keep the card from being imported.
    """
    try:
        r = request_retry("GET", url, max_retries=2, retry_on=requests.exceptions.RequestException)
    # Some addresses fail in the parser below requests, with errors that are not its own
    except Exception as e:
        print(f"Request failed: GET {url} -> {e}")
        return None
    return r.content if r.ok else None


def remote_media_name(url):
    """
    The name for a file from another website: the last part of its address, or a made up one when that is empty or too
    long for a file name.
    """
    name = os.path.basename(urllib.parse.urlparse(url).path)
    if name and len(name) <= MAX_NAME_LENGTH:
        return name
    return hashlib.sha1(url.encode()).hexdigest()


MAX_NAME_LENGTH = 200
SAFE_ENDING_RE = re.compile(r"\.[a-zA-Z0-9]{1,10}$")


def media_sources(pattern, text):
    """
    The files or web addresses of a field's pictures or sounds. A field is HTML, where "&" in a name is "&amp;".
    """
    return [html.unescape(code[code.lastindex]) for code in pattern.finditer(text)]


def without_media(pattern, text):
    """
    A field without the codes of its pictures or sounds, for when none of the files could be found.
    It is empty when only markup is left, such as the line break between two pictures.
    """
    left = pattern.sub("", text)
    if left == text or re.sub(r"<[^>]*>", "", left).strip():
        return left.strip()
    return ""


def _upload_media_single_attempt(fname, user_token, is_audio=False):
    headers = {"Authorization": f"Bearer {user_token}"}

    if is_remote(fname):
        data = download_remote_media(fname)
        if data is None:
            return None
        fname = remote_media_name(fname)
    else:
        media_dir = aqt.mw.col.media.dir()
        path = os.path.join(media_dir, fname)
        if not os.path.isfile(path):
            # ignore missing media
            return None
        with open(path, "rb") as file:
            data = file.read()

    with temporary_workspace() as workspace:
        # Not under the file's own name, which this computer may not allow. The ending helps ffmpeg to read it.
        ending = SAFE_ENDING_RE.search(fname)
        in_path = os.path.join(workspace, "source" + (ending[0] if ending else ""))
        with open(in_path, "wb") as file:
            file.write(data)

        try:
            if fname.endswith(".webp") or fname.endswith(".m4a"):
                # if file is already in target format, use it directly
                with open(in_path, "rb") as file:
                    data = file.read()
            elif is_audio:
                fname = os.path.splitext(fname)[0] + ".m4a"
                out_path = os.path.join(workspace, "converted.m4a")
                # The arguments to ffmpeg are the same as in MM
                r = aqt.mw.migaku_connection.ffmpeg.call(
                    "-y",
                    "-i",
                    in_path,
                    "-vn",
                    "-b:a",
                    "128k",
                    out_path,
                )
                if r != 0:
                    # ignore failed conversions, most likely bad audio
                    return None

                with open(out_path, "rb") as file:
                    data = file.read()

            else:
                # We assume that if something is not audio, it is a picture
                fname = os.path.splitext(fname)[0] + ".webp"
                out_path = os.path.join(workspace, "converted.webp")

                # The arguments to ffmpeg are the same as in MM
                r = aqt.mw.migaku_connection.ffmpeg.call(
                    "-y",
                    "-i",
                    in_path,
                    "-vf",
                    "scale='min(800,iw)':-1",
                    out_path,
                )
                if r != 0:
                    # ignore failed conversions, most likely bad audio
                    return None

                with open(out_path, "rb") as file:
                    data = file.read()
        except Exception as e:
            print(f"File conversion failed: {e}")
            # use original file in case of error
            with open(in_path, "rb") as file:
                data = file.read()

        quoted = urllib.parse.quote(fname)
        r = request_retry(
            "PUT",
            f"{upload_host}/{quoted}",
            headers=headers,
            data=data,
        )

        if not r.ok:
            raise Exception(f"upload failed, requests, {r.status_code}, {r.text}")

        upload_info = r.json()
        file_path = upload_info["filePath"]

        return "r2://" + file_path


def _upload_media(fname, user_token, is_audio=False, max_attempts=5):
    sleep_time = 0.25

    for i in range(max_attempts):
        try:
            return _upload_media_single_attempt(fname, user_token, is_audio)
        except Exception as e:
            print(f"WARNING: Upload failed ({i +1}):", e)

            if i == max_attempts - 1:
                # RIP
                raise e

            time.sleep(sleep_time)
            sleep_time *= 2

    return None


async def upload_media(fname, user_token, is_audio=False):
    return await tornado.ioloop.IOLoop.current().run_in_executor(
        None, _upload_media, fname, user_token, is_audio
    )


def _build_media_cache(media, user_token):
    r = {}

    def do_upload(fname, is_audio):
        r[fname] = _upload_media(fname, user_token, is_audio)

    with ThreadPoolExecutor(upload_num_threads) as executor:
        futures = []

        for fname, is_audio in media:
            futures.append(executor.submit(do_upload, fname, is_audio))

        for future in futures:
            future.result()

    return r


async def build_media_cache(media, user_token):
    return await tornado.ioloop.IOLoop.current().run_in_executor(
        None, _build_media_cache, media, user_token
    )


def nt_migaku_lang(nt):
    if not nt["name"].startswith(note_type_mgr.NOTE_TYPE_PREFIX):
        return None
    if not nt["css"].startswith(note_type_mgr.NOTE_TYPE_MARK_CSS):
        return None
    lang = note_type_mgr.nt_get_lang(nt)
    if not lang:
        return None
    # The fields Migaku adds with the user's consent may sit anywhere: the add-on's own update appends a missing
    # language field after them, and users can move fields. Everything else is the language's fields, as before.
    own = [f["name"] for f in nt["flds"] if f["name"] not in ADDED_FIELDS]
    if len(lang.fields) != len(own):
        return None
    for fld_name in lang.fields:
        if fld_name not in own:
            return None
    return lang


# Anki counts its days from the collection's creation, so no day comes near this, and every time since 2001 is past it.
FIRST_DUE_TIME = 1_000_000_000


def days_until_due(col, card):
    """
    How many days after Migaku's today a review or relearning card is due, 0 when it is due already.

    A card in a filtered deck has its place in that deck in `due` and its real one in `odue`, which some Anki versions
    leave at 0 once the card was answered there. Either holds a time in seconds rather than a day while the card waits
    for a relearning step today, also when it was buried meanwhile, so the value says which it is and the queue does not.
    """
    due = card.odue if card.odid and card.odue else card.due
    if due > FIRST_DUE_TIME:
        return 0
    return max(0, migaku_days_until(col, due))


async def handle_card(
    cid,
    user_token=None,
    srs_today=None,
    lang=None,
    mappings=None,
    card_types=None,
    preview=False,
    gather_media=None,
    gather_syntax=None,
    media_cache=None,
    syntax_cache=None,
):
    if not mappings:
        mappings = []
    if not card_types:
        card_types = []

    if not media_cache:
        media_cache = {}
    if not syntax_cache:
        syntax_cache = {}

    card = aqt.mw.col.get_card(cid)
    note = card.note()
    note_type = note.note_type()

    dst_id = None
    src_id = None
    field_map = None

    # try to use automatic mapping
    nt_lang = nt_migaku_lang(note_type)  # only set if note type is a Migaku note type
    if nt_lang:
        sub_id = 0
        if note["Is Vocabulary Card"]:
            sub_id += 1
        if note["Is Audio Card"]:
            sub_id += 2
        for ctype in card_types:
            if (
                ctype["lang"] == nt_lang.code.split("_")[0]
                and ctype["id"] & 0xF == sub_id
            ):
                dst_id = ctype["id"]
                src_id = f"{note.mid}\u001f{card.ord}"
                field_map = []
                for src, dst in auto_field_map:
                    for i, field in enumerate(note_type["flds"]):
                        if field["name"] == src:
                            src_idx = i
                            break
                    else:
                        continue
                    for i, field in enumerate(ctype["fields"]):
                        if field["name"] == dst:
                            dst_idx = i
                            break
                    else:
                        continue
                    field_map.append(
                        {
                            "srcIdx": src_idx,
                            "dstIdx": dst_idx,
                        }
                    )
                break

    # Also set if note type is not a Migaku note type but has the JS applied
    lang_obj = nt_lang or note_type_mgr.nt_get_lang(note_type)
    if lang_obj:
        if lang_obj.code.split("_")[0] != lang:
            print(
                f"skipped {card.id}: note type language does not match current language",
                lang_obj.code,
                lang,
            )
            return None
    if lang_obj is None:
        for lang_candidate in Languages:
            if lang_candidate.code.split("_")[0] == lang:
                lang_obj = lang_candidate
                break
    if lang_obj is None:
        print(f"skipped {card.id}: no anki side language found")
        return None

    # try to use manual mapping
    if not dst_id:
        # get the correct mapping
        src_id = f"{note.mid}\u001f{card.ord}"

        for mapping in mappings:
            if mapping["srcId"] == src_id:
                field_map = mapping["fields"]
                dst_id = mapping["dstId"]
                break

    # no usable mapping found
    if not dst_id:
        print(f"skipped {card.id}: no mapping for {src_id}")
        return None

    # get the correct card type
    for ctype in card_types:
        if ctype["id"] == dst_id:
            card_type = ctype
            break
    else:
        print(f"skipped {card.id}: no card type for {dst_id}")
        return None

    data = [""] * len(card_type["fields"])

    for fm in field_map:
        src_idx = fm["srcIdx"]
        dst_idx = fm["dstIdx"]
        if data[dst_idx]:
            data[dst_idx] += "<br>"
        data[dst_idx] += note.fields[src_idx].strip()

    # recovered audio/images get appended to the first fitting field
    recovered_audio_src = []
    recovered_images_src = []

    for i, field in enumerate(card_type["fields"]):
        if not field["type"].startswith("IMAGE"):
            recovered_images_src += media_sources(IMG_RE, data[i])
            data[i] = IMG_RE.sub("", data[i])
        if not field["type"].startswith("AUDIO"):
            recovered_audio_src += media_sources(SOUND_RE, data[i])
            data[i] = SOUND_RE.sub("", data[i])

    # upload media, including recovered, format as required by field type
    for i, field in enumerate(card_type["fields"]):
        if field["type"].startswith("IMAGE"):
            hashes = []
            srcs = media_sources(IMG_RE, data[i]) + recovered_images_src
            recovered_images_src = []
            for src in srcs:
                if preview:
                    hashes.append(src if is_remote(src) else aqt.mw.serverURL() + src)
                else:
                    if gather_media is None:
                        if src in media_cache:
                            hash_ = media_cache[src]
                        else:
                            hash_ = await upload_media(src, user_token)
                        if hash_:
                            hashes.append(hash_)
                    else:
                        gather_media.add((src, False))
            if hashes:
                data[i] = "|".join(hashes)
            else:
                data[i] = without_media(IMG_RE, data[i])

        elif field["type"].startswith("AUDIO"):
            hashes = []
            srcs = media_sources(SOUND_RE, data[i]) + recovered_audio_src
            recovered_audio_src = []
            for src in srcs:
                if preview:
                    hashes.append(src if is_remote(src) else aqt.mw.serverURL() + src)
                else:
                    if gather_media is None:
                        if src in media_cache:
                            hash_ = media_cache[src]
                        else:
                            hash_ = await upload_media(src, user_token, is_audio=True)
                        if hash_:
                            hashes.append(hash_)
                    else:
                        gather_media.add((src, True))
            if hashes:
                data[i] = "|".join(hashes)
            else:
                data[i] = without_media(SOUND_RE, data[i])

        elif field["type"] == "SYNTAX":
            if data[i].strip() and not "[" in data[i]:
                if gather_syntax is None:
                    syntax = syntax_cache.get((lang, data[i]))
                    if syntax is None:
                        # proc = await get_syntax(lang, data[i])
                        # print('proc', proc)

                        # We do the syntax processing in the core now
                        syntax = data[i]
                        # print('unproc', data[i])
                    if syntax:
                        data[i] = syntax
                else:
                    gather_syntax.add((lang, data[i]))
        else:
            data[i] = lang_obj.remove_syntax(data[i])

    if (not gather_syntax is None) or (not gather_media is None):
        return None


    card_data = {
        "deckId": 0,  # set by core
        "typeId": dst_id,
        "fields": data,
    }

    # preview cards are not supplied with any scheduling data
    if preview:
        return card_data

    # New (0), Learning (1), Review (2), Relearning (3), Answered In A Preview Deck (4), User Buried (-2),
    # Sched Buried (-3)
    if card.queue in (0, 1, 2, 3, 4, -2, -3):
        if card.type in (0, 1):
            due = 0
            interval = 0
        else:
            due = srs_today + days_until_due(aqt.mw.col, card)
            interval = max(1, card.ivl)
    else:
        print(f"skipped {card.id}: unsupported queue {card.queue}")
        return None

    anki_type_str = CARD_TYPES.get(card.type, "NEW")

    if card.queue in (1, 3):
        if card.type == 3:
            anki_type_str = "RELEARNING"
        else:
            anki_type_str = "LEARNING"

    return {
        "first": card_data,
        "second": {
            "due": due,
            "interval": interval,
            "ankiTypeId": src_id,
            "ankiType": anki_type_str,
            "ankiPreviousInterval": max(1, card.ivl) if card.type == 3 else None
        },
    }
