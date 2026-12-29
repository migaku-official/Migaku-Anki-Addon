import os
import platform
from pathlib import Path
import subprocess
import requests
import appdirs
from threading import Lock

import aqt
from anki.utils import is_lin, is_mac, is_win

from .. import util
from .. import config
from . import program_download
from .program_download import CANNOT_RUN, NETWORK_FAILED, NOTHING_TO_TRY, WORKS, NotOnServer


# Migaku addition to prevent window flashing
class subp:
    if hasattr(subprocess, "STARTUPINFO"):
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW

        @classmethod
        def check_call(cls, *args, **kwargs):
            return subprocess.check_call(*args, **kwargs, startupinfo=cls.startupinfo)

    else:

        @classmethod
        def check_call(cls, *args, **kwargs):
            return subprocess.check_call(*args, **kwargs)


class ProgramManager(aqt.qt.QObject):
    BASE_DOWNLOAD_URI = "https://migaku-public-data.migaku.com/"
    UNUSABLE_DOWNLOADS_KEY = "unusable_program_downloads"
    lock = Lock()
    total_progress_dict = {}
    progress_dict = {}
    # Set once the user was told that the download failed, until one works
    DOWNLOAD_FAILED_SHOWN_KEY = "program_download_failed_shown"
    # Why ffmpeg or ffprobe is missing since this start of Anki, or None. They fail together, so one message stands for both.
    problem = None

    def __init__(self, program_name: str, parent=None):
        super().__init__(parent)

        self.program_path = None
        self.program_name = program_name
        self.download_uri = self.BASE_DOWNLOAD_URI + program_name + "/"

        self.program_executable_name = f"{program_name}.exe" if is_win else program_name

        self.local_program_path = util.user_path(self.program_executable_name)

        self.migaku_shared_path = appdirs.user_data_dir("MigakuShared", "Migaku")
        self.shared_user_program_name = os.path.join(
            self.migaku_shared_path, self.program_executable_name
        )

        self.make_available()

    def is_available(self):
        return self.program_path is not None

    def call(self, *args, **kwargs):
        assert self.is_available()
        return subp.check_call([self.program_path, *args], **kwargs)

    def make_available(self):
        # Attempt global installation
        if self.check_set_program_path(self.program_executable_name):
            return

        # Attempt local installation
        if self.check_set_program_path(self.local_program_path):
            return

        if self.check_set_program_path(self.shared_user_program_name):
            return

        # Install ffmpeg
        self.start_download()

    def start_download(self):
        class DownloadThread(aqt.qt.QThread):
            def __init__(self, target=None, parent=None):
                super().__init__(parent)
                self.target = target

            def run(self):
                self.target()

        aqt.mw.progress.start(label=f"Downloading ffmpeg and ffprobe", max=100)

        self.program_path = self.migaku_shared_path + "/" + self.program_executable_name
        print(self.program_path)
        # What the download answers unless it stops before deciding
        self.download_outcome, self.newly_unusable = NETWORK_FAILED, []
        download_thread = DownloadThread(self._download, self.parent())
        download_thread.finished.connect(self.finished_download)
        download_thread.start()

    def finished_download(self):
        aqt.mw.progress.finish()

        if self.newly_unusable:
            config.set(
                self.UNUSABLE_DOWNLOADS_KEY,
                program_download.with_newly_unusable(config.get(self.UNUSABLE_DOWNLOADS_KEY), self.newly_unusable),
                do_write=True,
            )
        if self.download_outcome == WORKS:
            # Not when the other program has just failed
            if ProgramManager.problem is None:
                self.set_download_failed_shown(False)
        elif self.download_outcome == CANNOT_RUN:
            self.report(program_download.cannot_run_message(is_mac))
        elif self.download_outcome == NOTHING_TO_TRY and config.get(self.UNUSABLE_DOWNLOADS_KEY):
            # The user was already told, at an earlier start, that the builds don't run here
            self.report(program_download.cannot_run_message(is_mac), silent=True)
        elif self.download_outcome == NETWORK_FAILED:
            already_shown = config.get(self.DOWNLOAD_FAILED_SHOWN_KEY)
            self.set_download_failed_shown(True)
            self.report(program_download.network_failed_message(self.program_name), silent=already_shown)

    def report(self, problem, silent=False):
        """
        Keeps the first problem of this start for the settings, and shows it unless it is `silent`.
        """
        if ProgramManager.problem is None:
            ProgramManager.problem = problem
            if not silent:
                util.show_critical(problem)

    def set_download_failed_shown(self, shown):
        if config.get(self.DOWNLOAD_FAILED_SHOWN_KEY, False) != shown:
            config.set(self.DOWNLOAD_FAILED_SHOWN_KEY, shown, do_write=True)

    def _download(self):
        self.download_outcome, self.newly_unusable = program_download.download_first_that_runs(
            self.os_download_uris(),
            config.get(self.UNUSABLE_DOWNLOADS_KEY) or [],
            self._install,
            lambda: self.check_set_program_path(self.shared_user_program_name),
            program_download.remembered_system(system_name(), platform.mac_ver()[0], platform.machine()),
        )

    def _install(self, uri):
        """
        Downloads the archive at `uri` and unpacks it into the shared folder, raising NotOnServer for a missing file.
        """

        def fmt_mb(n):
            return f"{n//1000000}MB"

        download_path = util.tmp_path(f"{self.program_name}-download")
        with open(download_path, "wb") as f:
            with requests.get(uri, stream=True, timeout=(10, 30)) as r:
                if r.status_code == 404:
                    raise NotOnServer(uri)
                r.raise_for_status()
                total = int(r.headers["Content-Length"])
                overall_total = 0
                print(f"Downloading {fmt_mb(total)} for {self.program_name}")
                with self.lock:
                    self.total_progress_dict[self.program_name] = total
                for chunk in r.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
                        pos = f.tell()
                        with self.lock:
                            for program_name in self.total_progress_dict:
                                if program_name != self.program_name:
                                    overall_total = (
                                        total
                                        + self.total_progress_dict[program_name]
                                    )
                            self.progress_dict[self.program_name] = pos
                            for key in self.progress_dict:
                                if key != self.program_name:
                                    pos += self.progress_dict[key]

                        label = f"Downloading ffmpeg and ffprobe\n({fmt_mb(pos)}/{fmt_mb(overall_total)})"

                        aqt.mw.taskman.run_on_main(
                            lambda: aqt.mw.progress.update(
                                value=pos, max=overall_total, label=label
                            )
                        )

        # extract ffmpeg executable from downloaded zip into user_data
        aqt.mw.taskman.run_on_main(
            lambda: aqt.mw.progress.update(
                value=0, max=0, label=f"Extracting {self.program_name}"
            )
        )

        program_download.unpack(download_path, self.migaku_shared_path)

        # make program executable
        if not is_win:
            try:
                os.chmod(self.shared_user_program_name, 0o755)
            except OSError:
                pass

    def os_download_uris(self):
        names = program_download.archive_names(system_name(), platform.machine())
        return [self.download_uri + name for name in names]

    def check_set_program_path(self, path):
        if not program_download.program_runs(path, subp.check_call):
            return False
        self.program_path = path
        return True


def system_name():
    """
    The system as the downloads name it: "linux", "mac" or "win".
    """
    return "linux" if is_lin else "mac" if is_mac else "win" if is_win else platform.system()
