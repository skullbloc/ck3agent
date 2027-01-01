"""game_text: the same text as the files give, from few opens; made again when the game's files change; never a wrong text."""
import os
import re
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import game_text as GT  # noqa: E402

BODIES = {"events/a.txt": b"\xef\xbb\xbfnamespace = a\r\na.1 = { }\r\n", "events/dlc/b.txt": b"b.1 = {\n\xff }\n",
          "common/laws/00_laws.txt": b"law = { }", "localization/english/x_l_english.yml": "\ufeffl_english:\n é:0 \"É\"\n".encode()}


@pytest.fixture
def game(tmp_path, monkeypatch):
    root = tmp_path / "game"
    for n, b in BODIES.items():
        (root / n).parent.mkdir(parents=True, exist_ok=True)
        (root / n).write_bytes(b)
    monkeypatch.setenv(GT.FOLDER_ENV, str(tmp_path / "kept"))
    monkeypatch.setattr(GT, "_OPEN", {})
    return root


def straight(p):
    return p.read_text(encoding="utf-8-sig", errors="replace")


@pytest.fixture
def opened(monkeypatch):
    seen, real = [], Path.read_text
    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: seen.append(self) or real(self, *a, **k))
    return seen


def test_every_text_is_what_the_file_gives_and_comes_from_the_kept_part(game, opened):
    want = {n: straight(game / n) for n in BODIES}
    opened.clear()
    assert {n: GT.read(game / n) for n in BODIES} == want and opened == []
    assert len(list((game.parent / "kept").iterdir())) == 3          # events, one of common, one language


def test_a_second_server_opens_the_part_and_none_of_the_files(game, monkeypatch):
    GT.read(game / "events/a.txt")
    monkeypatch.setattr(GT, "_OPEN", {})
    monkeypatch.setattr(GT._Part, "_make", lambda *a: pytest.fail("made again though nothing changed"))
    assert GT.read(game / "events/dlc/b.txt") == straight(game / "events/dlc/b.txt")


@pytest.mark.parametrize("change", ["edited", "added", "removed", "same size, later date"])
def test_a_changed_game_is_read_anew(game, monkeypatch, change):
    a, new = game / "events/a.txt", game / "events/c.txt"
    GT.read(a)
    if change == "edited":
        a.write_bytes(b"a.2 = { }")
    elif change == "added":
        new.write_bytes(b"c.1 = { }")
    elif change == "removed":
        (game / "events/dlc/b.txt").unlink()
    else:
        a.write_bytes(a.read_bytes().replace(b"a.1", b"a.9"))
        s = a.stat()
        os.utime(a, ns=(s.st_atime_ns, s.st_mtime_ns + 10**9))
    monkeypatch.setattr(GT, "_OPEN", {})
    for p in (game / "events").rglob("*.txt"):
        assert GT.read(p) == straight(p)


@pytest.mark.parametrize("harm", [lambda b: b[:-3], lambda b: b[:-3] + b"xyz", lambda b: b"", lambda b: b"[]\n", lambda b: b"\xff\n"])
def test_a_harmed_part_never_gives_a_wrong_text(game, monkeypatch, harm):
    GT.read(game / "events/a.txt")
    kept = next((game.parent / "kept").iterdir())
    monkeypatch.setattr(GT, "_OPEN", {})
    kept.write_bytes(harm(kept.read_bytes()))
    for p in (game / "events").rglob("*.txt"):
        assert GT.read(p) == straight(p)


def test_the_second_of_two_makers_uses_what_the_first_made(game, monkeypatch, opened):
    real = os.replace

    def held(src, dst):                              # the other server was first, and Windows lets nobody replace an open file
        real(src, dst)
        raise PermissionError(13, "in use", str(dst))
    monkeypatch.setattr(GT.os, "replace", held)
    assert GT.read(game / "events/a.txt").startswith("namespace") and opened == []


def test_what_a_stopped_run_left_goes_and_a_running_one_stays(game):
    kept = game.parent / "kept"
    kept.mkdir()
    old, new = kept / "x.1.tmp", kept / "y.2.tmp"
    old.write_bytes(b"x"), new.write_bytes(b"y")
    os.utime(old, (1, 1))
    GT.read(game / "events/a.txt")
    assert not old.exists() and new.exists()


def test_where_nothing_can_be_kept_the_files_are_read(game, monkeypatch, tmp_path):
    (tmp_path / "taken").write_text("a file, not a folder")
    monkeypatch.setenv(GT.FOLDER_ENV, str(tmp_path / "taken"))
    assert GT.read(game / "events/a.txt") == straight(game / "events/a.txt")
    assert set(GT.make_all(game).values()) == {None}


def test_off_and_every_system_but_windows_read_the_files(monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", "/x")
    monkeypatch.delenv(GT.FOLDER_ENV, raising=False)
    assert GT._kept_in("posix") is None and GT._kept_in("nt") == Path("/x/ck3agent/game-files")
    monkeypatch.setenv(GT.FOLDER_ENV, "off")
    assert GT._kept_in("nt") is None


def test_a_missing_file_is_still_an_oserror(game):
    with pytest.raises(OSError):
        GT.read(game / "events/none.txt")


def test_no_rule_opens_the_games_files_on_its_own():
    for p in HERE.glob("*.py"):
        if not p.name.startswith("test_") and p.name != "game_text.py":
            assert not re.search(r'read_text\(\s*encoding="utf-8-sig",\s*errors', p.read_text(encoding="utf-8")), p.name
