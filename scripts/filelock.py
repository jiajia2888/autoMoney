"""Exclusive whole-process file lock that works on macOS/Linux (flock) and Windows (msvcrt)."""
import sys
import time

if sys.platform == 'win32':
    import msvcrt

    def exclusive(f):
        """Block until this process holds the lock on open file f (released on close)."""
        f.seek(0)
        while True:
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                return
            except OSError:
                time.sleep(0.5)
else:
    import fcntl

    def exclusive(f):
        fcntl.flock(f, fcntl.LOCK_EX)
