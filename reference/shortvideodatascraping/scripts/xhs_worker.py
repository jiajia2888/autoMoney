"""Run only the Xiaohongshu queue, sharing the workbench database and key."""
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.db import database
from app.security import cipher
from app.xhs.models import Base
from app.xhs.worker import Worker


def main():
    directory = Path(os.getenv("CHANNELS_DATA_DIR", "data")).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    engine, factory = database(os.getenv("DATABASE_URL") or f"sqlite:///{directory / 'channels.db'}")
    Base.metadata.create_all(engine)
    try:
        asyncio.run(Worker(factory, cipher(directory), directory / "xhs-media").run())
    except KeyboardInterrupt:
        pass
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
