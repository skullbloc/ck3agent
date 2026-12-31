"""A health is told by the window's word, of the seat's own ruler too; a change of health by the game's word for it."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

import event_prices as EP
import parity_reads as P
import redesign as R
import ruler_death as RD
import ruler_health as RH
import seat_events as SE
import succession_reads as SR

ME, HIM = 31762, 555


def _own(health, **more):
    return {"id": ME, "name": "Murchad", "alive": True, "age": 51, "health": health, "stress": 40, "gold": 12.5, **more}


# ── the word alone ──────────────────────────────────────────────────────────
@pytest.mark.parametrize("own", [True, False])
def test_no_reply_holds_the_number_whoever_he_is(own):
    row = _own(2.5) if own else {**_own(2.5), "id": HIM}
    for got in (P.received("query_character", {"character_id": row["id"]}, dict(row), [ME]),
                P.scrub("inspect", {"subject": "character", "character_id": row["id"]}, {"result": dict(row)}, [ME])["result"],
                P.scrub("observe", {}, {"result": {"actor": dict(row)}}, [ME])["result"]["actor"]):
        assert "health" not in got and got["health_in_words"] == "Poor", got
        assert "2.5" not in json.dumps(got).replace("12.5", "")
    kept = P.received("query_character", {"character_id": ME}, _own(2.5), [ME])
    assert kept["stress"] == 40 and kept["gold"] == 12.5 and "hidden_from_player" not in kept      # his own numbers stand


def test_two_healths_of_one_word_give_one_reply():
    """Nothing served may turn on the number more finely than the word does."""
    def told(h):
        ch = _own(h, traits=[{"name": "ill"}])
        heir = {**_own(h), "id": HIM, "age": 9}
        return json.dumps([P.received("query_character", {"character_id": ME}, dict(ch), [ME]), RD.health_view(ch),
                           SR.heir_facts(heir),
                           SR.heir_and_factions(heir=heir, factions=[{"faction_id": 1, "power_ratio": 60.0}], gold=10.0, monthly_income=2.0, ruler={"age": 51})],
                          sort_keys=True, default=str)
    assert told(1.01) == told(2.0) == told(3.0)
    assert told(3.01) == told(5.0) != told(3.0)
    assert told(5.01) == told(7.0) != told(7.01)


def test_a_health_that_did_not_read_is_said_and_never_dying():
    assert RD.health_view(_own(0.0))["health_in_words"] == RD.health_view(_own(None))["health_in_words"] == "not read"
    assert P.health_shown(_own(2.0, alive=False)) is None
    assert P.health_shown({"health_in_words": "Fine"}) == "Fine"


def test_the_words_and_their_levels_are_the_game_files():
    root = SE.game_dir()
    if root is None:
        pytest.skip("no game install here")
    text = (root / "common/defines/00_defines.txt").read_text(encoding="utf-8-sig")

    def nums(name):
        return [float(x) for x in re.search(name + r"\s*=\s*\{([^}]*)\}", text)[1].split()]

    def keys(name):
        return re.findall(r'"(\w+)"', re.search(name + r"\s*=\s*\{([^}]*)\}", text)[1])
    said = {}
    for f in ("gui/character_window_l_english.yml", "modifiers/modifier_value_format_l_english.yml"):
        for k, v in re.findall(r'^\s*(HEALTH_\w+):\d*\s*"([^"]*)"', (root / "localization/english" / f).read_text(encoding="utf-8-sig"), re.M):
            said[k] = re.sub(r"#!|#\w ", "", v).strip()
    assert [x for x, _w in P.HEALTH_WORDS] == nums("HEALTH_STATE_LEVELS_VALUES")
    assert [w for _x, w in P.HEALTH_WORDS] + [P.HEALTH_TOP] == [said[k] for k in keys("HEALTH_STATE_LEVELS_TEXTS")]
    assert [x for x, _w in P.HEALTH_CHANGE_WORDS] == nums("HEALTH_VALUE_FORMAT_THRESHOLDS")
    assert [w for _x, w in P.HEALTH_CHANGE_WORDS] + [P.HEALTH_CHANGE_TOP] == [said[k] for k in keys("HEALTH_VALUE_FORMAT_KEYS")]
    d = (root / "common/modifier_definition_formats/00_definitions.txt").read_text(encoding="utf-8-sig")
    worded = {n for line in re.findall(r"^#(.*) - Has custom code overwrite", d, re.M) for n in re.findall(r"\w*health\w*", line)}
    assert worded == P.HEALTH_MODIFIERS


# ── a change of health ──────────────────────────────────────────────────────
@pytest.mark.parametrize("amount, words", [(-7, "The Reaper Approaches"), (-2, "Severe Penalty"), (-1, "Severe Penalty"), (-0.5, "Moderate Penalty"),
                                           (-0.1, "Tiny Penalty"), (0.05, "Tiny Boost"), (0.1, "Small Boost"), (0.25, "Small Boost"),
                                           (0.5, "Medium Boost"), (1, "Huge Boost"), (3, "Godlike Boost")])
def test_a_change_of_health_is_in_the_games_words(amount, words):
    """The program takes the first threshold that is not under the amount: 0.25 itself is a small boost."""
    assert P.health_change_words(amount) == words


def test_the_medicine_focus_and_a_modifier_give_the_word(monkeypatch):
    assert RH.medicine_lever(None, True, True)["effect"] == "health: Small Boost, learning +1 while it is the focus"
    monkeypatch.setattr(EP, "_MODIFIERS", {"zz": [("health", "-1"), ("negate_health_penalty_add", "0.5"), ("diplomacy", "2"),
                                                  ("icon", "x"), ("ai_boldness", "10")]})
    assert EP.modifier_does("zz") == {"health": "Severe Penalty", "negate_health_penalty_add": "Medium Boost", "diplomacy": "2"}


def test_the_server_words_a_health_in_one_place():
    here = Path(R.__file__).parent
    at = {f.name for f in here.glob("*.py") if not f.name.startswith("test_") and re.search(r"HEALTH_WORDS\b(?!\))", re.sub(r"#.*", "", f.read_text()))}
    assert at == {"parity_reads.py"}
