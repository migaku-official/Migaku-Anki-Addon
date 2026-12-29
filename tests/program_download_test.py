"""
Which ffmpeg build is downloaded for a computer, and that a build which cannot run there is downloaded only once.
"""

import importlib.util
import os
import tempfile
import zipfile
from pathlib import Path

root = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location(
    "program_download", root / "src" / "migaku_connection" / "program_download.py"
)
program_download = importlib.util.module_from_spec(spec)
spec.loader.exec_module(program_download)

archive_names = program_download.archive_names
download = program_download.download_first_that_runs
NotOnServer = program_download.NotOnServer

# Apple silicon gets its own build first, and the Intel one only for a Mac that has Rosetta.
assert archive_names("mac", "arm64") == ["macos-arm64.zip", "macos.zip"]
assert archive_names("mac", "x86_64") == ["macos.zip"]
assert archive_names("linux", "aarch64") == ["linux.zip"]
assert archive_names("win", "AMD64") == ["windows.zip"]


class Computer:
    """
    A server with some archives and a computer that runs some of the builds, recording each download.
    """

    def __init__(self, on_server, runnable, offline=False):
        self.on_server = on_server
        self.runnable = runnable
        self.offline = offline
        self.downloads = []
        self.installed = None

    def install(self, uri):
        if self.offline:
            raise ConnectionError("offline")
        if uri not in self.on_server:
            raise NotOnServer(uri)
        self.downloads.append(uri)
        self.installed = uri

    def runs(self):
        return self.installed in self.runnable

    def start(self, unusable=(), system="Darwin 15.2 arm64"):
        return download(["arm64", "intel"], unusable, self.install, self.runs, system)


# A Mac with Rosetta before the Apple silicon build is on the server takes the Intel one.
mac = Computer(on_server={"intel"}, runnable={"intel"})
assert mac.start() == (program_download.WORKS, []), mac.start()

# The Apple silicon build is preferred once it is there, and the Intel one is never downloaded.
mac = Computer(on_server={"arm64", "intel"}, runnable={"arm64", "intel"})
assert mac.start() == (program_download.WORKS, [])
assert mac.downloads == ["arm64"], mac.downloads

# A Mac without Rosetta downloads the Intel build once, is told it cannot run, and never downloads it again.
mac = Computer(on_server={"intel"}, runnable=set())
outcome, unusable = mac.start()
assert (outcome, unusable) == (program_download.CANNOT_RUN, ["intel on Darwin 15.2 arm64"]), (outcome, unusable)
assert mac.start(unusable) == (program_download.NOTHING_TO_TRY, [])
assert mac.downloads == ["intel"], mac.downloads

# A system update tries the build again, since one that needs a newer system may run there.
assert mac.start(unusable, system="Darwin 16.0 arm64") == (program_download.CANNOT_RUN, ["intel on Darwin 16.0 arm64"])
assert mac.downloads == ["intel", "intel"], mac.downloads

# On Windows an antivirus can stop a build that would run, and Linux has similar blocks, so the build is downloaded again
# on the next start and works once the user has allowed it.
assert program_download.remembered_system("win", "10", "AMD64") is None
assert program_download.remembered_system("linux", "6.8", "x86_64") is None
assert program_download.remembered_system("mac", "15.2", "arm64") == "mac 15.2 arm64"
windows = Computer(on_server={"arm64", "intel"}, runnable=set())
assert windows.start(system=None) == (program_download.CANNOT_RUN, [])
windows.runnable.add("arm64")
assert windows.start(system=None) == (program_download.WORKS, [])
assert windows.downloads == ["arm64", "intel", "arm64"], windows.downloads

# Once the Apple silicon build is uploaded, that Mac gets it on its next start.
mac.on_server.add("arm64")
mac.runnable.add("arm64")
assert mac.start(unusable) == (program_download.WORKS, [])

# A download the network cuts off is tried again on the next start and remembers nothing.
mac = Computer(on_server={"arm64", "intel"}, runnable={"arm64"}, offline=True)
assert mac.start() == (program_download.NETWORK_FAILED, [])

# The remembered list keeps earlier addresses first, each once, and drops anything that is not an address.
assert program_download.with_newly_unusable(None, ["a"]) == ["a"]
assert program_download.with_newly_unusable(["a", 3], ["a", "b"]) == ["a", "b"]

import subprocess


def calling(error):
    def call(args):
        assert args[1:] == ["-version"], args
        if error:
            raise error

    return call


# A build that starts and answers runs. One for another processor fails to start, and one that needs a newer system
# starts and exits with an error; both count as not running, so the next build is tried rather than the run stopping.
assert program_download.program_runs("/shared/ffmpeg", calling(None))
assert not program_download.program_runs("/shared/ffmpeg", calling(OSError(86, "Bad CPU type in executable")))
assert not program_download.program_runs("/shared/ffmpeg", calling(subprocess.CalledProcessError(134, "ffmpeg")))
assert not program_download.program_runs("", calling(None))

# Only a Mac is told that updating the system should fix it.
assert program_download.cannot_run_message(True) == (
    "Migaku couldn't set up audio conversion on this Mac. Updating macOS should fix this."
)
assert program_download.cannot_run_message(False) == "Migaku couldn't set up audio conversion on this computer."

# The message for a failed download names the program.
message = program_download.network_failed_message("ffprobe")
assert message.startswith("Downloading ffprobe failed.") and message.endswith("ffprobe only has to be downloaded once.")

# ffmpeg and ffprobe unpack into the same new folder, and one can create it right after the other found it missing.
with tempfile.TemporaryDirectory() as base:
    archive, folder = os.path.join(base, "windows.zip"), os.path.join(base, "MigakuShared")
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("ffprobe.exe", "ffprobe")
    really_exists = os.path.exists

    def exists_until_the_other_creates_it(path):
        answer = really_exists(path)
        if os.path.normpath(path) == folder and not answer:
            os.mkdir(folder)
        return answer

    os.path.exists = exists_until_the_other_creates_it
    try:
        program_download.unpack(archive, folder)
    finally:
        os.path.exists = really_exists
    assert os.listdir(folder) == ["ffprobe.exe"], os.listdir(folder)

print("program_download_test passed")
