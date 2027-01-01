"""Where a read cannot settle a move, the reply gives the read and says whose working out it is."""
from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest

import activities as A
import buildings_read as B
import law_reach as L
import partition_forecast as PF
import threats as T
from test_ai_terms import needs_game  # noqa: E402

GAME = Path(os.environ.get("CK3_GAME_DIR") or Path.home() / ".local/share/Steam/steamapps/common/Crusader Kings III/game")


def test_an_innovation_some_cultures_do_without_does_not_rule_a_law_out():
    got = L.reach("high_partition_succession_law", government="feudal", laws=["crown_authority_1"], innovations=set())
    assert got["possible"] is None and "some cultures need no innovation for it" in got["missing"][0]
    # the control: the level its window asks for is missing too, which no culture does without
    got = L.reach("high_partition_succession_law", government="feudal", laws=["crown_authority_0"], innovations=set())
    assert got["possible"] is False


def test_a_law_of_another_government_is_said_as_the_files_read():
    (why,) = L.refusal_reasons("partition_succession_law", government="tribal", laws=[], innovations=set())
    assert why.startswith("as the game's files read") and "never" not in why


def test_a_bar_of_his_ai_is_not_told_as_the_games_when_the_games_check_passes():
    price = {"short_term": 500.0}
    _, no, _ = A._rows(["FEAST_CAN_HOST", "AT_WAR", "RAN"], price, 3, "feudal_government")
    feast = next(r for r in no if r["activity"] == "feast")
    assert feast["game_can_host"] is True and feast["blocked"]["summary"].startswith("the game says he can host it, but this call goes")
    _, no, _ = A._rows(["FEAST_CAN_HOST_NOT", "AT_WAR", "RAN"], price, 3, "feudal_government")
    feast = next(r for r in no if r["activity"] == "feast")
    assert feast["blocked"]["summary"] == "your ruler is at war"


def test_an_empty_building_list_says_the_game_was_not_asked():
    class Gw:
        async def read(self, action, params=None):
            if action == "query_building_types":
                return {"building_types": [{"name": "holy_site_cathedral"}]}
            assert action == "query_county_details", action
            return {"counties": [{"title_id": 1, "key": "c_x", "holdings": [
                {"barony_title_id": 2, "holding_type": "castle_holding", "buildings": [{"type": None}]}]}]}
    out, errors = asyncio.run(B.buildings_reply(Gw(), 7, 1))
    assert out["can_build"] == [] and out["why"] == B.NOTHING_ASKED and not errors


def test_a_realm_over_the_vassalization_limit_is_not_told_that_no_war_takes_it_as_vassal():
    class Gw:
        async def read(self, action, params=None):
            return {"innovations": [{"name": "innovation_casus_belli", "is_known": True}]}
    row = asyncio.run(T._vassalization(Gw(), {"culture_id": 5, "ruler_tier": 4}, 2, 30))
    assert row["closed_by"] and row["forced"] == T.FORCED_CLOSED and "subjugation" in row["forced"]
    assert "subjugation" in T.vassalization_summary(2, 30, [7])["rule"]


def test_an_estimated_price_bars_no_disinheriting_and_the_dynastys_head_does():
    fc = {"younger_shares": [{"id": 9, "name": "Tadc", "fate": "stays_vassal", "why": PF.STAYS, "takes": ["c_x"]}]}
    kw = {"ruler": {"id": 1, "prestige": 5.0, "piety": 0.0, "ruler_tier": 3, "dynasty_id": 4},
          "children": [{"id": 9, "age": 20, "dynasty_id": 4}]}
    (row,) = PF.lever_rows(fc, dynasty={"head_character_id": 1, "renown": 3.0}, **kw)["disinherit"]
    assert row["allowed_now"] is None and "the game's own check of the send was not read" in row["why_not"]
    (row,) = PF.lever_rows(fc, dynasty={"head_character_id": 2, "renown": 3.0}, **kw)["disinherit"]
    assert row["allowed_now"] is False


class _Building:
    """query_building_types, query_county_details and construction_check for one empty castle."""

    def __init__(self, *types, checks=()):
        self.types, self.checks, self.asked, self.writes = types, dict(checks), [], []

    async def read(self, action, params=None):
        self.asked.append((action, params))
        if action == "query_building_types":
            return {"building_types": [{"name": n} for n in self.types]}
        if action == "query_county_details":
            return {"counties": [{"title_id": 10, "holdings": [{"barony_title_id": 11, "building_slots_total": 3, "buildings": []}]}]}
        return {"success": True, "rows": [{"building": b, "success": True, "price": {"gold": 100}, **self.checks[b]} for b in params["buildings"]]}


def test_a_building_the_game_refuses_for_gold_alone_is_not_promised_for_gold():
    """opt4: about 190 buildings no player is shown there (elephant_pens_01 by terrain, tribe_01 by `always = no`) read
    "Missing gold N" and nothing else, for the rule that shuts them carries no words."""
    gw = _Building("elephant_pens_01", "walls_01", checks={"elephant_pens_01": {"buildable": False, "engine_reasons": ["Missing gold 50"]}})
    out, _ = asyncio.run(B.buildings_reply(gw, 1, title_id=11))
    (row,) = out["can_build_with_gold"]
    assert row["gold_missing"] == 50 and "terrain" in out["can_build_with_gold_note"] and "ask again" in out["can_build_with_gold_note"]


def test_the_scenery_round_a_holding_is_no_building_to_order():
    ok = {"buildable": True, "price": {"gold": 0}}
    gw = _Building("pastures_01", *B.BACKDROPS, checks={"pastures_01": ok, **{b: ok for b in B.BACKDROPS}})
    out, _ = asyncio.run(B.buildings_reply(gw, 1, title_id=11))
    assert [r["building"] for r in out["can_build"]] == ["pastures_01"]


@pytest.mark.skipif(not (GAME / "common").is_dir(), reason="no game files here")
def test_the_backdrops_are_the_games():
    import re
    found = set()
    for f in (GAME / "common/buildings").glob("*.txt"):
        for m in re.finditer(r"(?m)^(\w+) = \{(.*?)^\}", f.read_text(encoding="utf-8-sig"), re.S):
            if re.search(r"(?m)^\s*is_graphical_background = yes", m.group(2)):
                found.add(m.group(1))
    assert found == B.BACKDROPS


@needs_game
def test_a_decision_only_his_ai_declines_says_what_was_not_asked():
    import redesign as R
    row = {"name": "meditate_in_seclusion_decision", "shown": True, "valid": True, "available": False, "afford_ok": True, "failures": ["ai_potential_not_met"]}
    said = R._decision_row(row)["blocked"]["summary"]
    assert "whether the wait since its last use has passed" in said and "could take it now" not in said


def test_a_decision_only_his_ai_declines_is_not_told_as_the_games_refusal(monkeypatch):
    import event_prices as P, redesign as R                                                                            # noqa: E401
    monkeypatch.setattr(P, "decision_unasked", lambda key: "")
    row = {"name": "meditate_in_seclusion_decision", "shown": True, "valid": True, "available": False}
    said = lambda **kw: R._decision_row(dict(row, **kw))["blocked"]["summary"]                                        # noqa: E731
    assert "a player could take it now" in said(failures=["ai_potential_not_met"], afford_ok=True)
    assert "a player could take it now if he can pay it (the price was not read)" in said(failures=["ai_potential_not_met"], afford_ok=None)
    for kw in ({"failures": ["cannot_afford_decision", "ai_potential_not_met"], "afford_ok": False}, {"failures": ["ai_potential_not_met"], "afford_ok": False}):
        assert "a player could" not in said(**kw)


def test_the_activities_this_toolkit_does_not_host_are_said():
    for name in ("funeral", "tour", "grand tournament"):
        assert name in A.OTHERS_NOT_HOSTED
    assert "this toolkit hosts only" in A.OTHERS_NOT_HOSTED
