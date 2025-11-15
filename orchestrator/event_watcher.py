import asyncio
import logging
import os
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
import aiohttp

logger = logging.getLogger("autobench-lite-watcher")

WATCH_DIR = "/app/watch"

class WatchHandler(FileSystemEventHandler):
    def on_created(self, event):
        if event.is_directory:
            return
        filename = os.path.basename(event.src_path)
        rule_id = os.path.splitext(filename)[0]
        asyncio.create_task(trigger_rule(rule_id))

async def trigger_rule(rule_id):
    url = f"http://localhost:8080/trigger/{rule_id}"
    async with aiohttp.ClientSession() as session:
        try:
            async with session.post(url) as resp:
                text = await resp.text()
                logger.info(f"📁 File event triggered rule {rule_id}: {text}")
        except Exception as e:
            logger.error(f"Failed to trigger rule {rule_id}: {e}")

async def start_watcher():
    """Starts the watchdog observer in a background thread."""
    if not os.path.exists(WATCH_DIR):
        os.makedirs(WATCH_DIR)

    event_handler = WatchHandler()
    observer = Observer()
    observer.schedule(event_handler, WATCH_DIR, recursive=False)
    observer.start()
    logger.info(f"👀 Watching directory: {WATCH_DIR}")

    try:
        while True:
            await asyncio.sleep(1)
    except asyncio.CancelledError:
        observer.stop()
        observer.join()
        logger.info("🛑 Watcher stopped cleanly.")
