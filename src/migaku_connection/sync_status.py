"""
Tracks whether Anki is syncing with AnkiWeb.

A normal sync holds the collection for its whole run, so a read on the main thread would freeze Anki,
its sync dialog included, until the sync ends. A full sync closes the collection. Routes that read the
collection check this first and answer at once instead of waiting.
"""

import aqt

syncing = False


def register_hooks() -> None:
    aqt.gui_hooks.sync_will_start.append(on_sync_will_start)
    aqt.gui_hooks.sync_did_finish.append(on_sync_did_finish)


def on_sync_will_start() -> None:
    global syncing
    syncing = True


def on_sync_did_finish() -> None:
    global syncing
    syncing = False
