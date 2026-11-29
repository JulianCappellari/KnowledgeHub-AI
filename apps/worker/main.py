import logging
import signal
from threading import Event

from apps.api.app.config import Settings
from apps.api.app.db import Database
from apps.api.app.providers import make_provider
from apps.api.app.worker import Worker


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    stop = Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    settings = Settings()
    database = Database(settings)
    database.migrate()
    Worker(database, make_provider(settings)).run(stop)


if __name__ == "__main__":
    main()
