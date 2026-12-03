import asyncio

import aqt


async def run_on_main(func):
    """
    Runs func on Anki's main thread and returns its result, or raises its exception, on the calling event loop.
    Collection reads go through here so they never run alongside the main thread's own collection work.
    """
    loop = asyncio.get_running_loop()
    future = loop.create_future()

    def run():
        try:
            result = func()
        except Exception as error:
            loop.call_soon_threadsafe(future.set_exception, error)
        else:
            loop.call_soon_threadsafe(future.set_result, result)

    aqt.mw.taskman.run_on_main(run)
    return await future
