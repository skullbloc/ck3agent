"""The game's own text files, read by every rule that quotes them.

On Windows each open of a file can wait: beside a running game that takes every processor, one took a tenth of a second and
more, and the first rule of a session opens some 2,700. So there the files of one part of the game (`events`, one folder
of `common` or one language) are kept together in one file of ours, and the parts are opened instead of the files. A part is made again
when any file in it has another name, size or date than when it was made. Elsewhere the files themselves are read.

    python game_text.py <the game's `game` folder>      makes every part the rules use, best before the game starts
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import time
import zlib
from pathlib import Path
from typing import Optional

#: Where the parts are kept, instead of %LOCALAPPDATA%\\ck3agent\\game-files; `off` reads the files themselves
FOLDER_ENV = "CK3_AGENT_GAME_FILES"
FORMAT = 1
#: What the rules read, made ahead by `make_all`; any other part is made when it is first read
PARTS = ("events", "localization/english", *(f"common/{d}" for d in (
    "activities", "casus_belli_types", "character_interactions", "culture", "decisions", "defines", "laws", "lifestyle_perks",
    "modifiers", "on_action", "opinion_modifiers", "schemes", "script_values", "scripted_effects", "scripted_triggers",
    "story_cycles", "traits")))

_OPEN: dict = {}
_LOCK = threading.RLock()


def _plain(raw: bytes) -> str:
    """What read_text(encoding="utf-8-sig", errors="replace") gives for these bytes."""
    return raw.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")


def _kept_in(name: str = os.name) -> Optional[Path]:
    said = os.environ.get(FOLDER_ENV, "")
    if said:
        return None if said == "off" else Path(said)
    base = os.environ.get("LOCALAPPDATA") if name == "nt" else None
    return Path(base) / "ck3agent" / "game-files" if base else None


def _part_of(path: Path) -> Optional[tuple[Path, str]]:
    """(the part's folder, the file's name in it) for a file under a folder `game`, else None."""
    parts = path.parts
    for i in range(len(parts) - 2, 0, -1):
        if parts[i - 1] == "game" and parts[i] in ("events", "common", "localization"):
            n = i + 1 if parts[i] == "events" else i + 2
            return (Path(*parts[:n]), "/".join(parts[n:])) if len(parts) > n else None
    return None


def _listing(folder: Path) -> list:
    """[name in the part, size, date] of each text file, from the folders alone: no file is opened."""
    out, todo = [], [(folder, "")]
    while todo:
        at, pre = todo.pop()
        with os.scandir(at) as it:
            for e in it:
                if e.is_dir():
                    todo.append((Path(e.path), f"{pre}{e.name}/"))
                elif e.name.endswith((".txt", ".yml")):
                    s = e.stat()
                    out.append([pre + e.name, s.st_size, s.st_mtime_ns])
    return sorted(out)


class _Part:
    def __init__(self, folder: Path, keep: Path) -> None:
        now = _listing(folder)
        self.at = keep / (hashlib.sha256(str(folder).encode()).hexdigest()[:24] + ".part")
        self.fh, self.where = None, {}
        if not self._take(now):
            try:
                self._make(folder, now)
            except PermissionError:                  # Windows, where another server has just made it and holds it open
                pass
            if not self._take(now):
                raise OSError(f"{self.at} does not hold what was written")

    def _take(self, now: list) -> bool:
        try:
            fh = open(self.at, "rb")
        except OSError:
            return False
        try:
            head = json.loads(fh.readline())
            if head["format"] == FORMAT and [f[:3] for f in head["files"]] == now:
                start = fh.tell()
                self.where = {n: (start + at, size, crc) for n, size, _date, at, crc in head["files"]}
                self.fh = fh
                return True
        except (ValueError, KeyError, TypeError):
            pass
        fh.close()
        return False

    def _make(self, folder: Path, now: list) -> None:
        files, blobs, at = [], [], 0
        for name, size, date in now:
            raw = (folder / name).read_bytes()
            if len(raw) != size:
                raise OSError(f"{name} changed while it was read")
            files.append([name, size, date, at, zlib.crc32(raw)])
            blobs.append(raw)
            at += size
        self.at.parent.mkdir(parents=True, exist_ok=True)
        for left in self.at.parent.glob("*.tmp"):    # of a run that was stopped half way
            try:
                if time.time() - left.stat().st_mtime > 3600:
                    left.unlink()
            except OSError:
                pass
        tmp = self.at.with_suffix(f".{os.getpid()}.tmp")
        try:
            with open(tmp, "wb") as fh:
                fh.write(json.dumps({"format": FORMAT, "files": files}).encode() + b"\n")
                fh.writelines(blobs)
            os.replace(tmp, self.at)
        finally:
            tmp.unlink(missing_ok=True)

    def read(self, name: str) -> Optional[str]:
        got = self.where.get(name)
        if got is None:
            return None
        self.fh.seek(got[0])
        raw = self.fh.read(got[1])
        return _plain(raw) if zlib.crc32(raw) == got[2] else None


def _part(folder: Path, keep: Path) -> Optional[_Part]:
    if (folder, keep) not in _OPEN:
        try:
            _OPEN[folder, keep] = _Part(folder, keep)
        except OSError:                              # no room, no right to write, a file in use: the files themselves
            _OPEN[folder, keep] = None
    return _OPEN[folder, keep]


def read(path: Path) -> str:
    """The file's text, as read_text(encoding="utf-8-sig", errors="replace") gives it."""
    keep = _kept_in()
    at = _part_of(path) if keep else None
    if at:
        with _LOCK:
            part = _part(at[0], keep)
            text = part.read(at[1]) if part else None
        if text is not None:
            return text
    return path.read_text(encoding="utf-8-sig", errors="replace")


def make_all(game: Path) -> dict:
    """Makes the parts the rules use; {part: files in it}, None for one that could not be made."""
    keep, out = _kept_in(), {}
    for p in PARTS if keep else ():
        folder = Path(game).joinpath(*p.split("/"))
        if folder.is_dir():
            with _LOCK:
                part = _part(folder, keep)
            out[p] = len(part.where) if part else None
    return out


if __name__ == "__main__":
    if len(sys.argv) != 2 or not (Path(sys.argv[1]) / "events").is_dir():
        sys.exit("usage: game_text.py <the game's `game` folder>")
    done = make_all(Path(sys.argv[1]))
    print(json.dumps({"kept_in": str(_kept_in() or ""), "files": done}))
    sys.exit(1 if None in done.values() else 0)
