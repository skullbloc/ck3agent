"""The `ck3agent` command on Windows: `serve`, `version` and `doctor`.

`install.ps1` does there what `ck3agent setup` does on Linux, and Steam starts
the game, so the other commands (`cli.py`, written for the Linux launch) say
where to look instead. On every other system this module only calls `cli.main`,
and before `serve` says there too which game's files the server reads.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

GUIDE = "https://github.com/skullbloc/ck3agent/blob/main/docs/windows.md"


def _line() -> str:
    from . import __version__
    from ._bridge_meta import SUPPORTED_GAME_VERSION, SUPPORTED_WINDOWS_CODEVIEW
    return f"ck3agent {__version__} (CK3 {SUPPORTED_GAME_VERSION} windows, CodeView {SUPPORTED_WINDOWS_CODEVIEW})"


def _local(*names: str) -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local").joinpath("ck3agent", *names)


def _game(record: dict) -> tuple[bool, str]:
    from ._bridge_meta import SUPPORTED_WINDOWS_CODEVIEW
    from ._pe import NotAPe, read_pe_identity
    exe = Path(record["game_dir"]) / "binaries" / "ck3.exe"
    try:
        key = read_pe_identity(exe).codeview_key
    except (NotAPe, OSError) as e:
        return False, f"cannot read {exe}: {e}"
    return key == SUPPORTED_WINDOWS_CODEVIEW, f"{exe}, CodeView {key}"


def _library(record: dict) -> tuple[bool, str]:
    dll = Path(record["dll_path"])
    try:
        same = hashlib.sha256(dll.read_bytes()).hexdigest() == record["dll_sha256"]
    except OSError as e:
        return False, f"cannot read {dll}: {e}"
    return same, f"{dll}{'' if same else ' is not the file the installer placed'}"


def _answers() -> tuple[bool, str]:
    from . import bootstrap_server
    bootstrap_server()
    from bridge_client import BridgeClient
    bc = BridgeClient()
    try:
        return bool(bc.connect()), "it listens while the game runs"
    except OSError as e:
        return False, str(e)
    finally:
        bc.close()


def doctor() -> int:
    print(_line())
    at = Path(os.environ.get("CK3AGENT_DATA_DIR") or _local()) / "install.json"
    try:
        record = json.loads(at.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        print(f"FAIL  installation: {e}. Run install.ps1 from the release zip.")
        return 1
    bad = 0
    for what, check in (("game", lambda: _game(record)), ("bridge library", lambda: _library(record)), ("bridge answers", _answers)):
        ok, said = check()
        bad += not ok
        print(f"{'ok  ' if ok else 'FAIL'}  {what}: {said}")
    print(f"bridge log: {_local('bridge.log')}")
    if bad:
        print(f"See {GUIDE}")
    return int(bad > 0)


def _name_the_game_files() -> None:
    """CK3_GAME_DIR for the server, unless it is set: the `game` folder of the install that was set up, which need not
    be in Steam's first library."""
    if os.environ.get("CK3_GAME_DIR"):
        return
    try:
        if sys.platform == "win32":
            at = Path(os.environ.get("CK3AGENT_DATA_DIR") or _local()) / "install.json"
            root = Path(json.loads(at.read_text(encoding="utf-8-sig"))["game_dir"])
        else:
            from ._config import resolve
            root = Path(resolve("ck3_binary").path).parent.parent
    except (OSError, ValueError, KeyError, TypeError):
        return                                    # not set up: the server looks in Steam's own folder
    if (root / "game" / "events").is_dir():
        os.environ["CK3_GAME_DIR"] = str(root / "game")


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["serve"]:
        _name_the_game_files()
    if sys.platform == "win32" and argv[:1] != ["serve"]:
        if argv[:1] == ["doctor"]:
            return doctor()
        if argv[:1] in (["version"], ["--version"]):
            print(_line())
            return 0
        print(f"On Windows `ck3agent` has the commands serve, version and doctor. install.ps1 sets it up, Steam starts "
              f"the game, and `claude` in the play directory plays it. See {GUIDE}", file=sys.stderr)
        return 2
    if sys.platform == "win32":                   # serve, beside a game that takes every processor
        from . import bootstrap_server
        bootstrap_server()
        import own_pace
        own_pace.keep_pace()
        own_pace.trace()
    from .cli import main as linux
    return linux(argv)
