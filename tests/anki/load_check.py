"""
Starts a real Anki with the add-on installed, headless, and checks that the add-on loads and its server answers, and
that none of the add-on's log lines reach Anki's output, where some Anki versions show each one in an error dialog.

It builds a throwaway Anki folder with a ready profile, copies the add-on in with its first-run messages turned off,
and adds a small checker add-on that asks /srs-check before Anki shows any window, writes what it got, and quits Anki.
Run it with the Python of an Anki install from PyPI, for example `pip install "aqt[qt]==26.9.5"`, then
`python tests/anki/load_check.py --expect-tested true`. Pass `--expect-tested any` for releases outside the range.
"""

import argparse
import ast
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

root = Path(__file__).parents[2]

LOADED_LINE = "Migaku Anki Addon loaded successfully"
# A line the root logger would write for the add-on's loggers, such as "INFO:migaku.addon:...".
ADDON_LOG_LINE = re.compile(r"\b(DEBUG|INFO|WARNING|ERROR|CRITICAL):migaku[.:]")
TIMEOUT_SECONDS = 180
# Read from the add-on's source, because importing it needs a running Anki.
PORTS = ast.literal_eval(re.search(r"^PORTS = (.+)$", (root / "src" / "util.py").read_text(), re.MULTILINE)[1])

CHECKER = '''
import json
import os
import sys
import threading
import time
import urllib.request


def ask():
    # The server starts on its own thread, so it may take a moment to listen. It listens on the first port it gets, and
    # another program's outgoing connection can hold one of them.
    errors = {}
    for attempt in range(30):
        for port in json.loads(os.environ["MIGAKU_LOAD_CHECK_PORTS"]):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/srs-check", timeout=10) as response:
                    return {"status": response.status, "body": json.loads(response.read()), "headers": dict(response.headers)}
            except Exception as error:
                errors[port] = repr(error)
        time.sleep(0.5)
    return {"error": str(errors)}


def check():
    result = ask()
    # The file appears under its real name only once it is complete, because whoever waits for it reads it straight away.
    result_path = os.environ["MIGAKU_LOAD_CHECK_RESULT"]
    with open(result_path + ".part", "w") as file:
        json.dump(result, file)
    os.replace(result_path + ".part", result_path)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)


# Asked as soon as the add-ons are imported, before Anki shows its main window: Qt's web views crash under the
# offscreen platform once a window shows. The Migaku server starts when its add-on is imported.
threading.Thread(target=check, daemon=True).start()
'''


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--expect-tested", choices=["true", "false", "any"], required=True)
    expect_tested = parser.parse_args().expect_tested

    if taken := taken_ports():
        fail(f"a program already listens on port {' and '.join(map(str, taken))}, maybe an open Anki. Close it first")

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from anki.buildinfo import version as anki_version
    from aqt.profiles import ProfileManager

    base = Path(tempfile.mkdtemp(prefix="migaku-load-check-"))
    profiles = ProfileManager(base)
    profiles.setupMeta()
    profiles.meta["firstRun"] = False
    profiles.meta["defaultLang"] = "en_US"
    profiles.create("Test")
    profiles.load("Test")
    profiles.save()

    addons = base / "addons21"
    shutil.copytree(root / "src", addons / "migaku", ignore=shutil.ignore_patterns("meta.json", "__pycache__"))
    meta = {"config": {"first_run": False, "ignore_version_check": {anki_version: True}}}
    (addons / "migaku" / "meta.json").write_text(json.dumps(meta))
    (addons / "zz_load_check").mkdir()
    (addons / "zz_load_check" / "__init__.py").write_text(CHECKER)

    result_path = base / "result.json"
    anki = Path(sys.executable).with_name("anki")
    env = {
        **os.environ,
        "MIGAKU_LOAD_CHECK_RESULT": str(result_path),
        "MIGAKU_LOAD_CHECK_PORTS": json.dumps(PORTS),
        **own_instance(base.name),
    }
    # Output goes to a file because Anki's child processes, such as Qt's web engine helpers, keep inherited pipes
    # open after Anki itself has exited.
    log_path = base / "anki-output.log"
    with open(log_path, "w") as log:
        process = subprocess.Popen([str(anki), "-b", str(base), "-p", "Test"], env=env, stdout=log, stderr=log)
        # The check is over once the checker has written its result; Anki is stopped from here either way.
        deadline = time.monotonic() + TIMEOUT_SECONDS
        while not result_path.exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(1)
        time.sleep(1)
        process.kill()
        process.wait()
    output = log_path.read_text(errors="replace")
    if not result_path.exists():
        fail(f"the checker wrote no result within {TIMEOUT_SECONDS} s", output)

    addon_log = base / "Test" / "migaku_addon.log"
    if not addon_log.exists() or LOADED_LINE not in addon_log.read_text(errors="replace"):
        fail("the add-on did not finish loading", output)
    if ADDON_LOG_LINE.search(output):
        fail("the add-on's log lines reached Anki's output", output)
    result = json.loads(result_path.read_text())
    if "error" in result:
        fail(f"/srs-check did not answer: {result['error']}", output)
    if result["status"] != 200 or set(result["body"]) != {"ok", "version"}:
        fail(f"/srs-check answered {result['status']} {result['body']}", output)
    headers = {key.lower(): value for key, value in result["headers"].items()}
    if headers.get("x-migaku-anki-version") != anki_version:
        fail(f"X-Migaku-Anki-Version is {headers.get('x-migaku-anki-version')}, Anki is {anki_version}", output)
    if expect_tested != "any" and headers.get("x-migaku-anki-tested") != expect_tested:
        fail(f"X-Migaku-Anki-Tested is {headers.get('x-migaku-anki-tested')}, expected {expect_tested}", output)

    shutil.rmtree(base, ignore_errors=True)
    print(f"load_check passed on Anki {anki_version}")


def taken_ports():
    """
    The add-on's ports that a program on this computer already listens on. With one taken, the check could read the
    answer of an Anki that was open before.
    """
    taken = []
    for port in PORTS:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.settimeout(5)
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                taken.append(port)
    return taken


def own_instance(name):
    """
    Environment that gives the started Anki a single instance of its own. Anki runs one instance per user and hands a
    second start to the running one, which only brings its window to the front, so without this the check would raise
    the user's own Anki and never load the add-on. Anki keys the instance on `ANKI_SINGLE_INSTANCE_KEY`, or on older
    versions on the user name, which `getpass.getuser()` reads from these variables.
    """
    return {key: f"migaku-load-check-{name}" for key in ("ANKI_SINGLE_INSTANCE_KEY", "LOGNAME", "USER", "LNAME", "USERNAME")}


def fail(reason, output=""):
    print(output[-6000:])
    print(f"load_check failed: {reason}")
    sys.exit(1)


if __name__ == "__main__":
    main()
