import aqt

from . import sync_status
from .main_thread import run_on_main
from .migaku_http_handler import MigakuHTTPHandler

# Answered as codes, which clients turn into text in the user's language.
SYNCING = "anki_busy"
CLOSED = "collection_closed"
RETRY_AFTER_SECONDS = 10


class CollectionHandler(MigakuHTTPHandler):
    async def use_collection(self, work):
        """
        Runs work(col) on Anki's main thread and answers with its result.
        While Anki syncs, or no collection is open, it answers 503 at once with its code and a Retry-After header.
        The sync is checked again on the main thread, where a sync starts, so the work never waits on one.
        """
        if sync_status.syncing:
            self.refuse(SYNCING)
            return
        result = await run_on_main(lambda: run_unless_busy(work))
        if result in (SYNCING, CLOSED):
            self.refuse(result)
        else:
            self.finish(result)

    def refuse(self, reason):
        self.set_status(503)
        self.set_header("Retry-After", str(RETRY_AFTER_SECONDS))
        self.finish({"error": reason})


def run_unless_busy(work):
    if sync_status.syncing:
        return SYNCING
    col = aqt.mw.col
    # A full sync leaves the collection object in place with its database closed.
    if col is None or col.db is None:
        return CLOSED
    return work(col)
