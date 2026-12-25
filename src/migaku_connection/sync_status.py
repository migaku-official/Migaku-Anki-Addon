"""
Tracks whether Anki is syncing with AnkiWeb.

A normal sync holds the collection for its whole run, so a read on the main thread would freeze Anki,
its sync dialog included, until the sync ends. A full sync closes the collection. Routes that read the
collection check this first and answer at once instead of waiting. Those of the import into Migaku wait, see
OpenCollectionHandler.
"""

import aqt

syncing = False


def register_hooks() -> None:
    """
    A module that reads the flag from its own sync hooks calls this before registering them,
    so the flag is up to date when they run. Registering twice is harmless: both copies set the same flag.
    """
    aqt.gui_hooks.sync_will_start.append(on_sync_will_start)
    aqt.gui_hooks.sync_did_finish.append(on_sync_did_finish)


def on_sync_will_start() -> None:
    global syncing
    syncing = True


def on_sync_did_finish() -> None:
    global syncing
    syncing = False
