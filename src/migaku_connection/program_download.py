"""
Which ffmpeg or ffprobe build to download for this computer, and when to stop downloading one that cannot run here.

On a Mac, a download that arrives but does not run is remembered by its address together with the macOS version and the
processor, and is not downloaded again there, so the user is told once rather than on every start. A macOS update tries
it again, since a build that needs a newer system then runs. Everything else is tried again on the next start: a build
that is not on the server, a download the network cut off, and a build that does not run on another system, where an
antivirus may have stopped it.
"""

import os
import subprocess
import zipfile
from typing import Callable, Iterable, List, Optional, Tuple

ARM64_MACHINES = ("arm64", "aarch64")

# Every way a download can end, for the caller to tell the user about.
WORKS = "works"
CANNOT_RUN = "cannot_run"
NETWORK_FAILED = "network_failed"
NOTHING_TO_TRY = "nothing_to_try"


class NotOnServer(Exception):
    """
    The server has no file at the address, which is not the computer's fault and is tried again on the next start.
    """


def archive_names(system: str, machine: str) -> List[str]:
    """
    The archives to try for `system` ("linux", "mac" or "win") on the processor `machine`, as Python's
    `platform.machine()` names it, best first.

    On Apple silicon the Intel build comes second: it runs only through Rosetta, which not every Mac has.
    """
    if system == "linux":
        return ["linux.zip"]
    if system == "win":
        return ["windows.zip"]
    if system == "mac":
        if machine.lower() in ARM64_MACHINES:
            return ["macos-arm64.zip", "macos.zip"]
        return ["macos.zip"]
    raise NotImplementedError(f"No {system} build")


def download_first_that_runs(
    uris: Iterable[str],
    unusable: Iterable[str],
    install: Callable[[str], None],
    runs: Callable[[], bool],
    system: Optional[str],
) -> Tuple[str, List[str]]:
    """
    Installs the first of `uris` whose program runs, skipping the ones `unusable` lists for `system`, as
    `unusable_entry` names them. `system` is what `remembered_system` answers: without one, nothing is skipped.

    `install` downloads and unpacks one address, raising NotOnServer when the server has no such file and any other
    exception when the download fails. `runs` says whether the installed program now runs.

    Answers how it ended and the entries for addresses newly found to download fine but not run, for the caller to
    remember, which are none without a `system`.
    """
    known_unusable = set(unusable)
    newly_unusable = []
    cannot_run = False
    for uri in uris:
        if system and unusable_entry(uri, system) in known_unusable:
            continue
        try:
            install(uri)
        except NotOnServer:
            continue
        except Exception:
            return NETWORK_FAILED, newly_unusable
        if runs():
            return WORKS, newly_unusable
        cannot_run = True
        if system:
            newly_unusable.append(unusable_entry(uri, system))
    return (CANNOT_RUN if cannot_run else NOTHING_TO_TRY), newly_unusable


def unpack(archive: str, folder: str) -> None:
    """
    Unpacks `archive` into `folder`, which is created if needed.

    ffmpeg and ffprobe unpack into the same folder at the same time. `extractall` alone fails on Python 3.9 when the
    other one creates the folder just before it does.
    """
    os.makedirs(folder, exist_ok=True)
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(folder)


def remembered_system(system: str, mac_version: str, machine: str) -> Optional[str]:
    """
    What a build that does not run is remembered under, or None where it is not remembered.

    Only a Mac has builds that can never run: one for the other processor, or for a newer macOS. On another system an
    antivirus can stop a build that would run, and remembering it would keep it away after the user allowed it.
    """
    return f"mac {mac_version} {machine}" if system == "mac" else None


def program_runs(path: str, call: Callable[[list], object]) -> bool:
    """
    Whether the program at `path` starts and answers `-version`, with `call` raising when the program cannot start or
    exits with an error, as `subprocess.check_call` does.

    A build for another processor fails to start, and one that needs a newer system starts and exits with an error, so
    both count as not running and the next build is tried.
    """
    if not path:
        return False
    try:
        call([path, "-version"])
        return True
    except (OSError, subprocess.SubprocessError):
        return False


def cannot_run_message(on_mac: bool) -> str:
    """
    What the user is told once when no build runs on their computer.
    """
    if on_mac:
        return "Migaku couldn't set up audio conversion on this Mac. Updating macOS should fix this."
    return "Migaku couldn't set up audio conversion on this computer."


def network_failed_message(program_name: str) -> str:
    """
    What the user is told when the download of `program_name` fails.
    """
    return (
        f"Downloading {program_name} failed.\n\n"
        "It is required for converting media files during card creation.\n\n"
        "Please make sure that you are connected to the internet and restart Anki.\n\n"
        f"{program_name} only has to be downloaded once."
    )


def unusable_entry(uri: str, system: str) -> str:
    """
    The entry that remembers a download from `uri` as not running on `system`.
    `system` names the system, its version and the processor, so the entry no longer matches once any of them changes.
    """
    return f"{uri} on {system}"


def with_newly_unusable(unusable: Optional[list], newly_unusable: List[str]) -> list:
    """
    The entries to remember as not running, the earlier ones first, each once.
    """
    earlier = [uri for uri in (unusable or []) if isinstance(uri, str)]
    return earlier + [uri for uri in newly_unusable if uri not in earlier]
