"""
Anki's own sync server in place of AnkiWeb, and devices that share its one account.
"""

import os
import socket
import subprocess
import sys
import tempfile
import time

from anki.collection import Collection


# The server runs under a small process that waits for its input to close, which happens however the test ends.
# On Windows, a server with that same input would not start while the process reads from it.
SERVE_UNTIL_THE_TEST_ENDS = """
import subprocess, sys
server = subprocess.Popen([sys.executable, "-m", "anki.syncserver"], stdin=subprocess.DEVNULL)
sys.stdin.read()
server.kill()
server.wait()
"""


class AnkiWeb:
    def __init__(self):
        self.base = tempfile.mkdtemp()
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            self.port = free.getsockname()[1]
        self.start()

    def start(self):
        env = {
            **os.environ, "SYNC_USER1": "test:test", "SYNC_BASE": self.base, "SYNC_HOST": "127.0.0.1",
            "SYNC_PORT": str(self.port),
        }
        self.process = subprocess.Popen(
            [sys.executable, "-c", SERVE_UNTIL_THE_TEST_ENDS],
            env=env, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        for _ in range(200):
            try:
                socket.create_connection(("127.0.0.1", self.port), 0.2).close()
                return
            except OSError:
                time.sleep(0.05)
        raise AssertionError("the sync server did not start")

    def stop(self):
        self.process.stdin.close()
        self.process.wait()


class Device:
    def __init__(self, ankiweb):
        self.col = Collection(os.path.join(tempfile.mkdtemp(), "collection.anki2"))
        self.auth = self.col.sync_login("test", "test", f"http://127.0.0.1:{ankiweb.port}/")

    def sync(self, choose=None):
        """
        Syncs, and answers Anki's question about a full sync when it comes. Returns whether it came.
        """
        output = self.col.sync_collection(self.auth, False)
        if output.required == output.NO_CHANGES:
            return False
        assert choose is not None, "Anki asked for a full sync"
        self.col.close_for_full_sync()
        self.col.full_upload_or_download(auth=self.auth, server_usn=None, upload=choose == "upload")
        self.col.reopen(after_full_sync=True)
        return True

    def review(self):
        # A review's id is its time in milliseconds
        time.sleep(0.005)
        card = self.col.sched.getCard()
        card.start_timer()
        self.col.sched.answerCard(card, 3)
        return self.col.db.scalar("select max(id) from revlog")

    def reviews(self):
        return set(self.col.db.list("select id from revlog"))
