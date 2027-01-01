"""The `ck3agent` command as Windows runs it (ck3agent/_windows.py)."""
import hashlib
import json
import os
import sys

import pytest

from ck3agent import _windows as W
from ck3agent._bridge_meta import SUPPORTED_WINDOWS_CODEVIEW


@pytest.fixture
def windows(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("CK3AGENT_DATA_DIR", str(tmp_path))
    return tmp_path


def test_version_names_the_windows_build(windows, capsys):
    assert W.main(["version"]) == 0
    out = capsys.readouterr().out
    assert SUPPORTED_WINDOWS_CODEVIEW in out and "linux" not in out


def test_a_linux_command_says_where_to_look(windows, capsys):
    assert W.main(["launch"]) == 2
    assert "docs/windows.md" in capsys.readouterr().err


def test_doctor_without_an_installation(windows, capsys):
    assert W.main(["doctor"]) == 1
    assert "install.ps1" in capsys.readouterr().out


@pytest.mark.parametrize("changed", [False, True])
def test_doctor_reads_the_game_and_the_library(windows, capsys, monkeypatch, changed):
    from types import SimpleNamespace

    from ck3agent import _pe
    dll = windows / "msacm32.dll"
    dll.write_bytes(b"dll")
    (windows / "install.json").write_text(json.dumps(
        {"game_dir": str(windows), "dll_path": str(dll), "dll_sha256": hashlib.sha256(b"dll").hexdigest()}))
    if changed:
        dll.write_bytes(b"other")
    key = "0" * 40 if changed else SUPPORTED_WINDOWS_CODEVIEW
    monkeypatch.setattr(_pe, "read_pe_identity", lambda p: SimpleNamespace(codeview_key=key))
    monkeypatch.setattr(W, "_answers", lambda: (True, "yes"))
    assert W.main(["doctor"]) == int(changed)
    assert capsys.readouterr().out.count("FAIL") == 2 * changed


def test_elsewhere_the_command_is_the_cli(capsys):
    if sys.platform == "win32":
        pytest.skip("this is the other system")
    assert W.main(["version"]) == 0
    assert "linux" in capsys.readouterr().out


@pytest.mark.parametrize("said", [None, "elsewhere"])
def test_serve_reads_the_files_of_the_game_that_was_set_up(windows, monkeypatch, said):
    (windows / "far" / "game" / "events").mkdir(parents=True)
    (windows / "install.json").write_text(json.dumps({"game_dir": str(windows / "far")}))
    monkeypatch.setenv("CK3_GAME_DIR", said or "")
    W._name_the_game_files()
    assert os.environ["CK3_GAME_DIR"] == (said or str(windows / "far" / "game"))


def test_serve_elsewhere_reads_the_files_beside_the_binary(tmp_path, monkeypatch):
    if sys.platform == "win32":
        pytest.skip("this is the other system")
    (tmp_path / "game" / "events").mkdir(parents=True)
    monkeypatch.setenv("CK3_BINARY", str(tmp_path / "binaries" / "ck3"))
    monkeypatch.setenv("CK3_GAME_DIR", "")
    W._name_the_game_files()
    assert os.environ["CK3_GAME_DIR"] == str(tmp_path / "game")
