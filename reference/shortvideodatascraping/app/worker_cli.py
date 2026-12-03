import asyncio
import os
from pathlib import Path
from .db import database
from .security import cipher
from .worker import Worker


def main():
    directory = Path(os.getenv("CHANNELS_DATA_DIR", "data")).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    engine, factory = database(os.getenv("DATABASE_URL") or f"sqlite:///{directory / 'channels.db'}")
    worker = Worker(factory, cipher(directory), media_dir=directory / "media")
    try:
        asyncio.run(worker.run())
    except KeyboardInterrupt:
        pass
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
