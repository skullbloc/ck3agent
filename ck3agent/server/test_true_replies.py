"""Sentences and numbers a seat is told that stood beside what the game holds: each is held to it here."""
import asyncio
import json
import re
from pathlib import Path

import pytest

import declare_gates as DG
import news as N
import redesign as R
from test_ireland_walk_replies import Gw as Reads
from test_script_actions import FOE, ME, Gw, ran


def run(c):
    return asyncio.run(c)


# ── a regiment's price ───────────────────────────────────────────────────────────────────────────────────────

def types(**kw):
    t = {"maa_type": "bowmen", "recruit_cost": 75.0, "upkeep_per_stack": 1.0, "fielded_regiments": 0, **kw}
    return {"actor_id": ME, "gold": 60.0, "prestige": 400.0, "currency": t.get("currency", "gold"), "types": [t],
            "government": "tribal_government" if t.get("currency") == "prestige" else "feudal_government",
            "regiment_refs": {"personal": 1, "title": 0}}


def reads(mt):
    return Reads({"query_maa_types": mt, "query_innovation_progress": {"innovations": []},
                  "query_character": {"id": ME, "name": "Murchad", "alive": True, "gold": 60.0, "ruler_tier": 3}})


def test_the_check_of_a_tribal_rulers_regiment_gives_its_price_in_prestige():
    mt = types(price=150.0, currency="prestige", affordable=True)
    got = run(R.do_impl(reads(mt), intent="men_at_arms", character_id=ME,
                        args={"maa_type": "bowmen", "check": True}))["result"]
    assert got["price"] == 150.0 and got["currency"] == "prestige" and got["prestige"] == 400.0
    assert "recruit_cost" not in got and "gold" not in got and got["affordable"] is True


def test_the_check_and_the_list_give_the_same_price():
    for t in (dict(price=150.0, currency="prestige", affordable=False), dict(price=75.0, currency="gold", affordable=False)):
        gw = reads(types(**t))
        check = run(R.do_impl(gw, intent="men_at_arms", character_id=ME, args={"maa_type": "bowmen", "check": True}))["result"]
        env = run(R.do_impl(gw, action_class="men_at_arms", character_id=ME))["result"]
        (row,) = env["available"] + env["unchecked"] + env["unavailable"]
        assert {k: check.get(k) for k in ("price", "recruit_cost", "currency")} == \
            {k: row.get(k) for k in ("price", "recruit_cost", "currency")}


def test_what_a_tribal_ruler_keeps_a_regiment_for_is_gold_at_the_games_share():
    assert R.maa_price_of({"price": 150.0, "currency": "prestige", "upkeep_per_stack": 1.0})["upkeep_per_stack"] == 0.7
    assert R.maa_price_of({"recruit_cost": 75.0, "upkeep_per_stack": 1.0}) == {"recruit_cost": 75.0, "currency": "gold",
                                                                              "upkeep_per_stack": 1.0}


# ── what is left after a declaration ─────────────────────────────────────────────────────────────────────────

def test_the_prestige_left_after_a_declaration_is_told_where_the_defeats_is_not_read():
    p = {"have": 400.0, "declare": -150.0, "defeat": DG.LOSS_SHOWN, "monthly": 1.0}
    got = DG.loss_after(p, "claim_cb")
    assert got["prestige_after_declare"] == 250.0 and got["claim"] == "lost" and "not read" in got["after_loss"]
    assert DG.loss_after(p, "individual_duchy_de_jure_cb").get("claim") is None
    assert DG.loss_after({**p, "declare": "unread"}, "claim_cb") is None
    assert DG.loss_after({**p, "defeat": "unread"}, "claim_cb") is None


# ── the counties he holds ────────────────────────────────────────────────────────────────────────────────────

def test_the_counties_he_holds_and_his_realms_are_two_numbers():
    assert R.realm_counties_of({"realm_total_counties": 9}) == {"realm_counties": 9}
    assert R.realm_counties_of({}) == {"realm_counties": None}


# ── a surrender ──────────────────────────────────────────────────────────────────────────────────────────────

def test_a_surrender_asks_one_thing_and_both_routes_say_it():
    assert R.peace_term_needs("surrender", -20)["needs"] == R.END_WAR_TERM_NEEDS["we_yield"] == R.SURRENDER_NEEDS
    assert "casus belli" in R.SURRENDER_NEEDS and "always" not in R.SURRENDER_NEEDS


# ── the war a declaration made ───────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("war,his", [
    ({"defender_id": FOE, "cb_type": "claim_cb", "target_titles": [1141]}, True),
    ({"defender_id": FOE + 1, "cb_type": "claim_cb", "target_titles": [9]}, False),     # his AI's own, against another
    ({"defender_id": FOE, "cb_type": "raid_cb", "target_titles": [9]}, False)])         # against him, for something else
def test_only_a_war_on_the_one_named_for_the_reason_named_is_the_one_declared(war, his):
    def on_write(st, _p):
        st["wars"].append({"war_id": 77, "attacker_id": ME, "name": "War", **war})
    env = run(R.declare_war_impl(Gw(ran("declare_war"), on_write=on_write), ME, target_id=FOE, cb="claim_cb", cb_title_id=1141))
    assert (env["verdict"] == "applied") is his, env
    assert ("77" in json.dumps(env.get("result") or {})) is his or not his


def test_no_reply_says_what_only_the_one_who_sets_the_speed_can_use():
    import inspect
    assert "speed_safe" not in inspect.getsource(R)


# ── the first culture and faith of the game have the id 0; the highest rank is 6 ─────────────────────────────

def test_a_neighbour_of_the_akan_culture_has_a_culture():
    import threats as TH
    asked = []

    class Gw:
        async def read(self, action, params):
            asked.append((action, params))
            return {"innovations": [{"name": "innovation_african_canoes", "is_known": True}]}

    got = asyncio.run(TH._vassalization(Gw(), {"id": 33774, "culture_id": 0, "ruler_tier": 4}, 3, 5))
    assert asked == [("query_innovation_progress", {"character_id": 33774})] and "unread" not in got
    asked.clear()
    asyncio.run(TH._vassalization(Gw(), {"id": 1, "culture_id": 12, "ruler_tier": 4}, 3, 5))
    assert asked == [("query_innovation_progress", {"culture_id": 12})]
    assert asyncio.run(TH._vassalization(Gw(), {"id": 1, "ruler_tier": 4}, 3, 5))["unread"] == "his culture was not read"


def test_a_hegemony_is_a_rank_and_has_its_word():
    assert R.title_tier_of_key("h_china") == 6 and R._TIER_WORD[6] == "hegemony" == N._TIER_WORD[6]
    assert R.dejure_need(100, R.title_tier_of_key("h_china")) == 81


def test_no_read_of_the_library_stops_at_an_empire_or_takes_the_id_0_for_no_faith():
    src = Path(__file__).resolve().parents[2] / "bridge" / "src"
    for f in src.glob("*.cpp"):
        text = f.read_text(encoding="utf-8")
        assert not re.search(r"tier <= 5\b|tier > 5\b", text), f.name
        assert not re.search(r"\b\w*(?:faith|culture)(?:_id)?(?:_raw)? [!=]= 0 (?:&&|\|\|)", text), f.name


# ── several spouses; a day of birth; a listing by age ───────────────────────────────────────────────────────────

SRC = Path(__file__).resolve().parents[2] / "bridge" / "src"


def test_a_ruler_with_two_spouses_is_told_both_and_not_one_as_the_spouse():
    """36303 of a recorded game had two wives and read "spouse 74728", the first of the list; in saves of 1066 to 1170 the first
    is not always the primary, and a sole living spouse always was (25,798 of 25,798)."""
    from test_marriage import SON

    async def read(action, params):
        return {"id": ME, "age": 32, "is_female": False, "children": [SON], "spouse_id": None, "primary_spouse_unread": True,
                "spouses": [{"id": 74728, "alive": True}, {"id": 5, "alive": False}, {"id": 74727, "alive": True}]} if params["character_id"] == ME else {}
    out = json.dumps(asyncio.run(R.marriage_rows({"actor_id": ME, "candidates": []}, read)))
    assert "you are married (spouses 74728, 74727)" in out
    for f in ("query_handlers.cpp", "observation.cpp"):
        text = (SRC / f).read_text(encoding="utf-8")
        assert "first_alive_spouse" not in text and "living_spouses == 1" in text, f


def test_a_listing_by_age_is_ordered_by_the_day_of_birth():
    """par-4-b, 1080.10.13: marriage_candidates sort=age gave 30 of 101, aged 50, 47, 46, 68, 50; the key was -1 for everyone."""
    q = (SRC / "query_handlers.cpp").read_text(encoding="utf-8")
    key = q[q.index("static int64_t extract_sort_key("):]
    key = key[key.index('strcmp(sort_field, "age")'):][:300]
    assert "ck3::character::BIRTH_DATE)" in key
    assert not [f.name for f in SRC.glob("*.cpp") if "BIRTH_DATE_SHORT" in f.read_text(encoding="utf-8")]
