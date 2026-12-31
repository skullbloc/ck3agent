"""The one advisory lock of the ledgers (channel, guide, notepad): `fcntl.flock` where there is one, a one-byte
`msvcrt` lock on Windows, which has no `fcntl` and no shared mode (a reader there waits for a reader too).

    with open(lock_path, "a+") as fh:
        lock(fh)
        try: ...
        finally: unlock(fh)

Both block until the lock is theirs, and both are gone when the process that holds them ends."""
from __future__ import annotations

import os
import time
from typing import IO

try:
    import fcntl
except ImportError:                       # Windows
    fcntl = None                          # type: ignore[assignment]
    import msvcrt

#: how long a waiting Windows caller sleeps between two tries
RETRY_S = 0.02


def lock(fh: IO, *, shared: bool = False) -> None:
    if fcntl is not None:
        fcntl.flock(fh.fileno(), fcntl.LOCK_SH if shared else fcntl.LOCK_EX)
        return
    while True:
        os.lseek(fh.fileno(), 0, os.SEEK_SET)      # the lock is of the byte at the file's position
        try:
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            return
        except PermissionError:                    # held by another
            time.sleep(RETRY_S)


def unlock(fh: IO) -> None:
    if fcntl is not None:
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        return
    os.lseek(fh.fileno(), 0, os.SEEK_SET)
    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
