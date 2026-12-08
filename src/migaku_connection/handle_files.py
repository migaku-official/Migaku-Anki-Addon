from pydub import AudioSegment
import time
import os
import re

import aqt

from .. import config
from .. import util

image_formats = ["jpg", "gif", "png"]
audio_formats = ["mp3", "ogg", "wav"]


def move_file_to_media_dir(file_body, filename):
    file_path = util.col_media_path(filename)
    with open(file_path, "wb") as file_handle:
        file_handle.write(file_body)


def move_file_to_tmp_dir(file_body, filename, workspace):
    file_path = os.path.join(workspace, os.path.basename(filename))
    with open(file_path, "wb") as file_handle:
        file_handle.write(file_body)
    return file_path


def check_file_exists(source):
    now = time.time()
    while True:
        if os.path.exists(source):
            return True
        if time.time() - now > 15:
            return False


def move_extension_mp3_to_media_folder(source, filename, workspace):
    output_path = os.path.join(workspace, "converted.mp3")
    result = aqt.mw.migaku_connection.ffmpeg.call("-y", "-i", source, output_path)
    if result != 0:
        raise RuntimeError("Audio conversion failed.")
    util.publish_file_atomically(output_path, util.col_media_path(filename))


def move_extension_mp3_normalize_to_media_folder(source, filename, workspace):
    output_path = os.path.join(workspace, "normalized.mp3")
    def match_target_amplitude(sound, target_dBFS):
        change_in_dBFS = target_dBFS - sound.dBFS
        return sound.apply_gain(change_in_dBFS)

    sound = AudioSegment.from_file(source)
    normalized_sound = match_target_amplitude(sound, -25.0)
    with open(output_path, "wb") as file:
        normalized_sound.export(file, format="mp3")
    util.publish_file_atomically(output_path, util.col_media_path(filename))


def alert(msg: str):
    """
    Shows `msg` on Anki's main thread, which is the only one that may open a window; audio is converted on others.
    """
    aqt.mw.taskman.run_on_main(lambda: util.show_info(msg, "Condensed Audio Export"))


def handle_audio_file(file, filename, suffix):
    filename = os.path.basename(filename.replace("\\", "/"))
    if config.get("normalize_audio", True) or (
        config.get("convert_audio_mp3", True) and suffix != "mp3"
    ):
        with util.temporary_workspace() as workspace:
            audio_temp_path = move_file_to_tmp_dir(file, filename, workspace)
            if not check_file_exists(audio_temp_path):
                alert(filename + " could not be converted to an mp3.")
                return

            parts = filename.split(".")
            parts.pop()
            filename = ".".join(parts) + ".mp3"

            if config.get("normalize_audio", True):
                move_extension_mp3_normalize_to_media_folder(
                    audio_temp_path, filename, workspace
                )
            else:
                move_extension_mp3_to_media_folder(audio_temp_path, filename, workspace)
    else:
        move_file_to_media_dir(file, filename)
    
    return filename

def handle_file(file_data, only_move=False):
    file_name = file_data["filename"]
    file_body = file_data["body"]

    if re.search(r'\?source=.*$', file_name):
        file_name = file_name.split("?source=")[0]
    file_name = os.path.basename(file_name.replace("\\", "/"))

    suffix = file_name[-3:]

    if suffix in image_formats or only_move:
        move_file_to_media_dir(file_body, file_name)
    elif suffix in audio_formats:
        handle_audio_file(file_body, file_name, suffix)

def handle_files(file_dict, only_move=False):
    if not file_dict:
        return

    for subs in file_dict.values():
        for sub in subs:
            handle_file(sub, only_move)
