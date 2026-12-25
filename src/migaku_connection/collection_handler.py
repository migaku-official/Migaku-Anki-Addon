import aqt
import aqt.operations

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
        result = await self.run_in_collection(work)
        if result in (SYNCING, CLOSED):
            self.refuse(result)
        else:
            self.finish(result)

    async def run_in_collection(self, work):
        """
        Runs work(col) on Anki's main thread and returns its result, or SYNCING or CLOSED when Anki is busy.
        """
        return await run_on_main(lambda: run_unless_busy(work))

    def refuse(self, reason):
        self.set_status(503)
        self.set_header("Retry-After", str(RETRY_AFTER_SECONDS))
        self.finish({"error": reason})


class OpenCollectionHandler(CollectionHandler):
    """
    For routes that read `aqt.mw.col` themselves. A request that fails because no collection is open, or because it was
    closed meanwhile, is answered 503 instead of 500.
    A sync is waited for instead of refused, since the clients of these routes go on without what was refused.
    """

    def write_error(self, status_code, **kwargs):
        if status_code == 500 and is_collection_closed():
            self.refuse(CLOSED)
        else:
            super().write_error(status_code, **kwargs)


def is_collection_closed():
    # A full sync leaves the collection object in place with its database closed.
    col = aqt.mw.col
    return col is None or col.db is None


def run_unless_busy(work):
    if sync_status.syncing:
        return SYNCING
    if is_collection_closed():
        return CLOSED
    return work(aqt.mw.col)


def announce_changes(changes):
    """
    Runs what Anki runs after one of its own operations, such as saving in the Add window, so Undo names the change and
    each screen updates only what changed: filling a field redraws a card under review on the side it shows, where a
    full reset would go back to the question.
    """
    aqt.operations.on_op_finished(aqt.mw, changes, None)
