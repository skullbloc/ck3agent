"""The server imports, registers its tools and takes its ledgers' lock on a system that lacks what only POSIX has.

A child Python loses the modules and names Windows does not have, before anything of ours is imported; a stand-in
`msvcrt` keeps a one-byte lock per file. A module that reaches for a missing name at import, or in the paths driven
here, fails the child. What Windows itself does is seen on Windows; this keeps a new `import fcntl` from shipping."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.name == "nt", reason="Windows lacks them by itself")

SERVER = Path(__file__).resolve().parent
WITHOUT = r'''
import sys, os, signal, socket, types, asyncio, logging, mcp.server.fastmcp, anyio   # the libraries' own imports first
for m in ("fcntl", "pwd", "grp", "termios", "resource", "tty", "pty", "syslog"):
    sys.modules[m] = None                       # `import m` raises ImportError
for n in ("geteuid", "getuid", "getgid", "getegid", "fork", "killpg", "setsid", "getpgid", "fchmod", "chown", "O_NOFOLLOW",
          "O_DIRECTORY", "O_NONBLOCK", "O_CLOEXEC", "uname", "sched_getaffinity"):
    if hasattr(os, n): delattr(os, n)
for n in ("SIGHUP", "SIGKILL", "SIGUSR1", "SIGUSR2", "SIGALRM", "SIGCHLD", "SIGPIPE"):
    if hasattr(signal, n): delattr(signal, n)
_pair, _unix = socket.socketpair, socket.AF_UNIX
socket.socketpair = lambda *a: _pair(_unix)     # the event loop of this system wants one
for n in ("AF_UNIX", "SO_PEERCRED"):
    if hasattr(socket, n): delattr(socket, n)
held = {}
def locking(fd, mode, n):
    assert os.lseek(fd, 0, os.SEEK_CUR) == 0 and n == 1
    key = os.fstat(fd).st_ino
    if mode == 0: assert held.pop(key) == fd; return
    if key in held: raise PermissionError(13, "held")
    held[key] = fd
sys.modules["msvcrt"] = types.SimpleNamespace(locking=locking, LK_NBLCK=2, LK_UNLCK=0)
sys.path.insert(0, sys.argv[1])
'''


def child(body, tmp_path, **env):
    e = {**os.environ, "LOCALAPPDATA": str(tmp_path), "HOME": str(tmp_path), "CK3_INSTANCE_LAYOUT": "user",
         "CK3_RELEASE_ON_EXIT": "1", "PYTHONPATH": os.pathsep.join(p for p in sys.path if p), **env}
    e.pop("XDG_RUNTIME_DIR", None)
    return subprocess.run([sys.executable, "-c", WITHOUT + body, str(SERVER)], capture_output=True, text=True, env=e,
                          cwd=tmp_path, timeout=120)


def test_the_server_imports_and_lists_its_tools(tmp_path):
    r = child("import mcp_server as m\nprint('TOOLS', len(asyncio.run(m.mcp.list_tools())))", tmp_path)
    assert r.returncode == 0, r.stderr[-1500:]
    assert "TOOLS 13" in r.stdout


def test_the_ledgers_lock_and_let_go(tmp_path):
    r = child("import channel, guide\n"
              "l = channel.Ledger('led.jsonl', episode_id='e')\n"
              "l.append({'a': 1}); l.append({'a': 2}); assert [x['a'] for x in l.records()] == [1, 2]\n"
              "guide.append('g.jsonl', {'b': 1}); assert not held; print('OK')", tmp_path)
    assert r.returncode == 0 and "OK" in r.stdout, r.stderr[-1500:]


def test_a_held_lock_is_waited_for(tmp_path):
    r = child("import threading, time, file_lock as f\n"
              "a, b = open('x', 'a+'), open('x', 'a+'); f.lock(a); got = []\n"
              "t = threading.Thread(target=lambda: (f.lock(b), got.append(1))); t.start(); time.sleep(.2); assert not got\n"
              "f.unlock(a); t.join(5); assert got; f.unlock(b); print('OK')", tmp_path)
    assert r.returncode == 0 and "OK" in r.stdout, r.stderr[-1500:]


@pytest.mark.parametrize("line", ["import fcntl", "os.O_NOFOLLOW", "os.geteuid()", "signal.SIGHUP", "socket.AF_UNIX"])
def test_CONTROL_the_child_really_lacks_them(tmp_path, line):
    r = child(line, tmp_path)
    assert r.returncode != 0 and ("ModuleNotFoundError" in r.stderr or "AttributeError" in r.stderr), r.stderr[-300:]
