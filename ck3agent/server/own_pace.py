"""The server's place beside the game on Windows.

CK3 can take every processor of the machine (without a graphics card it does), and Windows then gives this server's threads
a small share: 0.6 s of pure work took 8 to 14 s beside a running game, and 0.6 s one class above normal. Through the whole
server that was a start of 18 s for 25 and a heavy first read of 2.3 s for 4 to 6. It works for moments and waits otherwise,
so it takes that class for itself; what it starts does not inherit it.
"""
from __future__ import annotations

import os
import sys
import threading
import time
import traceback

ABOVE_NORMAL_PRIORITY_CLASS = 0x8000


def keep_pace(name: str = os.name, api=None) -> bool:
    """Raise this process above normal on Windows; True when it was done. Elsewhere, and when Windows refuses, nothing."""
    if name != "nt":
        return False
    try:
        if api is None:
            import ctypes
            api = ctypes.WinDLL("kernel32", use_last_error=True)
            api.GetCurrentProcess.restype = ctypes.c_void_p
            api.SetPriorityClass.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
        return bool(api.SetPriorityClass(api.GetCurrentProcess(), ABOVE_NORMAL_PRIORITY_CLASS))
    except (OSError, AttributeError):
        return False


#: A file to write what the server is doing to, every ten seconds: for finding out why a reply took minutes
TRACE_ENV = "CK3_AGENT_TRACE_FILE"


def trace(path: str = "", every: float = 10.0, stop=None) -> bool:
    """With TRACE_ENV set, a thread writes the main thread's stack there (function names and lines, no values)."""
    path = path or os.environ.get(TRACE_ENV, "")
    if not path:
        return False
    main, stop = threading.main_thread().ident, stop or threading.Event()

    def run() -> None:
        while not stop.wait(every):
            frame = sys._current_frames().get(main)
            where = [f"{os.path.basename(f.filename)}:{f.lineno} {f.name}" for f in traceback.extract_stack(frame)] if frame else []
            try:
                with open(path, "a", encoding="utf-8") as fh:
                    fh.write(f"{time.strftime('%H:%M:%S')} cpu {time.process_time():.1f} s: {' < '.join(reversed(where[-14:]))}\n")
            except OSError:
                return
    threading.Thread(target=run, daemon=True, name="trace").start()
    return True
