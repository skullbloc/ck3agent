"""A rule answers an event only with what a player's window would let him choose (faction_letters.window_shut)."""
import pytest

import faction_letters as FL
import event_prices as EP
import seat_events as SE

FILE = """
namespace = zz
zz.1 = { option = { name = zz.1.a } option = { name = zz.1.b trigger = { is_ai = yes } }
         option = { name = zz.1.c trigger = { NAND = { is_ai = yes gold < 5 } OR = { is_ai = no gold > 9 } } } }
zz.2 = { hidden = yes option = { name = zz.2.a } }
zz.3 = { option = { name = zz.3.a exclusive = yes trigger = { gold > 1 } } option = { name = zz.3.b } }
zz.4 = { option = { name = zz.4.a trigger = { gold > 1 } } option = { name = zz.4.b fallback = yes } }
zz.5 = { trigger = { is_ai = yes } option = { name = zz.5.a } }
zz.6 = { option = { name = zz.6.a trigger = { trigger_if = { limit = { is_ai = no } gold > 99 } } }
         option = { name = zz.6.b trigger = { trigger_if = { limit = { is_ai = yes } gold > 99 } } }
         option = { name = zz.6.c trigger = { trigger_if = { limit = { is_ai = yes } gold > 1 } trigger_else = { gold > 99 } } }
         option = { name = zz.6.d trigger = { scope:friend = { is_ai = yes } } }
         option = { name = zz.6.e trigger = { NOT = { is_ai = no } } } }
zz.7 = { option = { name = zz.7.a if = { limit = { is_ai = no } add_gold = -18 } else = { add_gold = -12 } }
         option = { name = zz.7.b outer_effect = yes } option = { name = zz.7.c add_gold = 1 ai_chance = { is_ai = yes } }
         option = { name = { trigger = { gold > 1 } text = zz.7.d } name = { text = zz.7.d2 } plain_effect = yes }
         option = { name = { text = zz.7.e } inner_effect = yes } }
"""
EFFECTS = """
inner_effect = { if = { limit = { is_ai = yes } add_prestige = 9 } }
outer_effect = { hidden_effect = { inner_effect = yes } }
plain_effect = { add_gold = 1 }
"""


@pytest.fixture(autouse=True)
def files(tmp_path, monkeypatch):
    (tmp_path / "events").mkdir()
    (tmp_path / "events" / "zz.txt").write_text(FILE)
    (tmp_path / "common" / "scripted_effects").mkdir(parents=True)
    (tmp_path / "common" / "scripted_effects" / "e.txt").write_text(EFFECTS)
    monkeypatch.setenv("CK3_GAME_DIR", str(tmp_path))
    monkeypatch.setattr(SE, "_EVENT_CACHE", {})
    monkeypatch.setattr(EP, "_SCRIPTED_EFFECTS", {})


@pytest.mark.parametrize("option,shut", [
    ("zz.1.a", False), ("zz.1.b", True), (1, True), ("zz.1.c", False), ("zz.2.a", True), ("zz.3.a", False),
    ("zz.3.b", True), ("zz.4.a", False), ("zz.4.b", True), ("zz.5.a", True), ("zz.6.a", True), ("zz.6.b", False),
    ("zz.6.c", True), ("zz.6.d", False), ("zz.6.e", True),
    # what it does asks who runs the ruler, itself or two effects deep; a name given as blocks is found by every text
    ("zz.7.a", True), ("zz.7.b", True), ("zz.7.c", False), ("zz.7.d", False), ("zz.7.d2", False), ("zz.7.e", True),
    ("zz.7.none", True)])
def test_what_the_window_would_not_let_a_player_choose(option, shut):
    event = "zz.1" if option == 1 else option.rsplit(".", 1)[0]
    assert bool(FL.window_shut(event, option)) is shut


def test_a_policy_takes_only_an_option_the_window_offers():
    """zz.7: of the options without gold a player's window offers .c and .d; .d, whose name is given as blocks, is the second
    choice by its first text."""
    import event_policy as P
    assert P.choice("zz.7", {"answer": "decline"}) == {"answer": "option", "option": "zz.7.c", "else": "zz.7.d"}
    assert P.choice("zz.1", {"answer": "decline"}) is None          # no option takes gold: nothing to keep
