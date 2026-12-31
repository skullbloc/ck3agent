"""The game's files are read only when they are of the version this package's rules are for."""
import json

import pytest

import game_facts
import seat_events


@pytest.mark.parametrize("version,read", [(game_facts.FACTS_FOR, True), ("1.0.0", False), (None, True)])
def test_files_of_another_version_are_passed_over(tmp_path, monkeypatch, version, read):
    (tmp_path / "game" / "events").mkdir(parents=True)
    if version:
        (tmp_path / "launcher").mkdir()
        (tmp_path / "launcher" / "launcher-settings.json").write_text(json.dumps({"rawVersion": version}))
    monkeypatch.setenv("CK3_GAME_DIR", str(tmp_path / "game"))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.delenv("ProgramFiles(x86)", raising=False)
    assert seat_events.game_dir() == (tmp_path / "game" if read else None)


@pytest.mark.parametrize("cb,tier", [("minor_religious_war", "county"), ("religious_war", "duchy"), ("major_religious_war", "kingdom")])
def test_what_a_holy_war_takes_is_the_file_s_target_whatever_its_faith(cb, tier):
    from pathlib import Path
    import os
    import re
    game = Path(os.environ["CK3_GAME_DIR"])
    if not game.is_dir():
        pytest.skip("no game install")
    text = " ".join(re.sub(r"#.*", "", "\n".join(f.read_text(encoding="utf-8-sig") for f in (game / "common/casus_belli_types").glob("*.txt"))).split())
    body = text[text.index(f" {cb} = {{"):]
    assert re.search(r"target_title_tier = (\w+)", body)[1] == tier
    effects = " ".join((game / "common/scripted_effects/00_war_effects.txt").read_text(encoding="utf-8-sig").split()) \
        if (game / "common/scripted_effects/00_war_effects.txt").is_file() else ""
    taken = re.search(r"add_counties_to_taken_list = \{(.{0,300})", effects)
    assert taken is None or "faith" not in taken[1].split("titles_taken")[0]
    src = (Path(__file__).resolve().parents[2] / "bridge/src/query_handlers.cpp").read_text()
    assert re.search(r'\{"%s", "%s",' % (cb, tier), src)
