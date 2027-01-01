"""What the seat is told of a rule, a cause or a standing answer before it matters: the rules an AI ruler alone meets, the
settings that end with a ruler, how a realm grew, and prices read again after an act."""
import ast
import re
from pathlib import Path

import pytest

import activities as ACT
import ai_terms as A
import army_orders
import do_intent_args as D
import law_line_reads as L
import news as N
import parity_reads as P
import redesign as R
from test_ai_terms import _blocks, _files, needs_game

HERE = Path(__file__).resolve().parent


# ── titles ───────────────────────────────────────────────────────────────────
def test_the_kingdom_of_ireland_asks_an_ai_ruler_for_goidelic_heritage():
    r = A.creation_rule("k_ireland", {})
    assert r["met"] is None and "Goidelic" in r["rule"] and "a player is not asked" in r["rule"] and r["unread"]
    assert A.creation_rule("k_alba", {}) is None


@needs_game
def test_a_culture_is_judged_by_its_heritage():
    assert A.creation_rule("k_ireland", {"culture_key": "irish"}) is None
    assert A.creation_rule("k_ireland", {"culture_key": "english"})["met"] is False
    assert A.creation_rule("k_ireland", {"culture_key": "a_culture_made_in_play"})["met"] is None
    assert A.creation_rule("k_frisia", {"culture_key": "frisian"}) is None and A.creation_rule("k_saxony", {}) is None


@needs_game
def test_the_titles_with_such_a_rule_are_the_games():
    found = {}

    def walk(rows):
        for k, v in rows:
            if isinstance(v, list):
                for kk, vv in v:
                    if kk == "can_create" and re.search(r"\bis_ai\b", str(vv)):
                        found[k] = str(vv)
                walk(v)
    import faction_letters as FL
    import seat_events
    for f in sorted((Path(seat_events.game_dir()) / "common" / "landed_titles").glob("*.txt")):
        walk(FL.parse(f.read_text(encoding="utf-8-sig")))
    assert set(found) == set(A.AI_CREATE)
    for t, (asks, _w) in A.AI_CREATE.items():
        for a in (asks,) if isinstance(asks, str) else asks or ():
            assert a in found[t], (t, a)


def test_the_heir_row_carries_the_goal_titles_rule(monkeypatch):
    monkeypatch.setenv("CK3_GOAL_TITLE", "k_ireland")
    monkeypatch.setattr("event_prices.culture_pillars", lambda k: {"heritage": "heritage_goidelic" if k == "irish" else "heritage_norse"})
    row = L._person({"id": 2, "age": 20, "culture_key": "norse"}, {"dynasty_id": 1})
    assert row["goal_title_rule"]["met"] is False and " him " in row["goal_title_rule"]["rule"]
    assert "goal_title_rule" not in L._person({"id": 2, "age": 20, "culture_key": "irish"}, {"dynasty_id": 1})
    monkeypatch.delenv("CK3_GOAL_TITLE")
    assert "goal_title_rule" not in L._person({"id": 2, "age": 20, "culture_key": "norse"}, {"dynasty_id": 1})


# ── council tasks that end by themselves ──────────────────────────────────────
def test_develop_county_is_said_to_end_at_each_level():
    for t in ("task_develop_county", " Task_Develop_County ", "task_develop_county_minister_of_works"):
        assert "ends by itself" in R.task_ends(t) and "set it again" in R.task_ends(t)
    assert R.task_ends("task_collect_taxes") is None and R.task_ends(None) is None


@needs_game
def test_the_tasks_that_end_for_an_ai_ruler_are_the_games():
    """is_ai = yes in what a task does when it finishes, or month by month: on the list, and no other."""
    n = 0
    for k, body in {k: str(v) for k, v in _files("council_tasks").items() if k.startswith("task_")}.items():
        b = _blocks(body)
        own = any(re.search(r"\bis_ai\s*=\s*yes", v) for s, v in b.items() if s.startswith(("on_finish", "on_monthly", "on_start")))
        cloned = re.search(r"clone\s*=\s*task_develop_county", body) is not None
        assert bool(R.task_ends(k)) == (own or cloned), k
        n += own
    assert n == 1


# ── the settings that stand ────────────────────────────────────────────────────
#: Orders that are done when they are given, or end in a record of their own
ONE_OFF = {"answer_proposal", "build", "call_ally", "cancel_pending", "change_law", "council_task", "end_war", "hire_merc", "host_activity",
           "interact", "join_war", "lifestyle", "make_peace", "men_at_arms", "mint_title", "scheme", "take_decision"}


def test_every_setting_that_stands_is_told_of_at_a_new_ruler():
    intents = set(D._declared_intents((HERE / "redesign.py").read_text(encoding="utf-8")))
    assert intents | {"set_phase", "steer"} == ONE_OFF | set(N.STANDING) and not ONE_OFF & set(N.STANDING)
    src = (HERE / "news.py").read_text(encoding="utf-8")
    block = next(ast.get_source_segment(src, n) for n in ast.walk(ast.parse(src))
                 if isinstance(n, ast.If) and "out[\"ruler_changed\"] = {" in (ast.get_source_segment(src, n) or "") and
                 ast.get_source_segment(src, n).startswith("if prev.get(\"actor_id\") != snap"))
    drops = ast.get_source_segment(src, next(n for n in ast.parse(src).body if getattr(n, "name", "") == "answers_dropped"))
    for intent, key in N.STANDING.items():
        assert f'"{key}"' in block or f'"{key}"' in drops or f'STANDING["{intent}"]' in block, intent


def test_the_answer_to_demands_is_named_as_lost():
    row = N.answers_dropped({"actor_id": 1, "demand_response": "refuse"}, {"actor_id": 2, "demand_response": "ai"})["demand_answer_not_carried"]
    assert row["was"] == "refuse" and row["next"]["args"]["args"] == {"action": "respond_demand", "response": "refuse"}
    assert N.answers_dropped({"actor_id": 1, "demand_response": "refuse"}, {"actor_id": 2})["demand_answer_not_carried"]["now"] == "unread"
    for was, now in (("ai", "ai"), (None, "ai"), ("refuse", "refuse")):
        assert "demand_answer_not_carried" not in N.answers_dropped({"actor_id": 1, "demand_response": was},
                                                                    {"actor_id": 2, "demand_response": now})


def test_a_standing_answer_to_offers_is_named_as_lost(monkeypatch):
    import proposals as Q
    monkeypatch.setattr(Q, "declared", lambda *a: True)
    c = next(iter(Q.CLASSES))
    held = {1: {c: {"answer": "refuse", "set_at": "x"}}}

    class S:
        def policy_view(self, a):
            return {k: ({"answer": held[a][k]["answer"], "source": "set"} if k in held.get(a, {}) else
                        {"answer": Q.DEFAULT_POLICY, "source": "default"}) for k in Q.CLASSES}
    monkeypatch.setattr(Q, "state", lambda: S())
    row = N.answers_dropped({"actor_id": 1}, {"actor_id": 2})["proposal_answers_not_carried"]
    assert row["was"] == {c: "refuse"} and row["next"]["args"]["intent"] == "set_policy"
    assert N.answers_dropped({"actor_id": 2}, {"actor_id": 3}) == {}


def test_an_order_on_an_army_is_said_to_stay_with_it():
    assert army_orders.listed({"CK3_BRIDGE_ARMY_HOLD": "1"}) and "stand" in N.ARMY_ORDERS_STAY


# ── how the realm grew ─────────────────────────────────────────────────────────
A0, A1 = {"actor_id": 9, "realm_counties": 5, "date": "1070.01.01"}, {"actor_id": 9, "realm_counties": 7, "date": "1070.06.01"}


def test_how_the_realm_grew_is_told_only_from_the_holder_changes():
    row = N.realm_grew(A0, A1, {}, None)
    assert "how" not in row and row["not_read"].startswith("how:")
    N._VJ_NAMED.clear()
    row = N.realm_grew(A0, A1, {}, [{"county": "c_x", "holder_was": 4, "holder_now": 4}])
    assert "the same holder" in row["how"][0]["what"] and row["not_read"].startswith("how the rest")
    N._VJ_NAMED.clear()
    row = N.realm_grew(A0, A1, {}, [{"county": "c_x", "holder_was": 4, "holder_now": 4}, {"county": "c_y", "holder_was": 3, "holder_now": 4}])
    assert "not_read" not in row and "went from 3" in row["how"][1]["what"]


def test_an_offer_sent_is_not_told_as_the_cause():
    N._VJ_NAMED.clear()
    snap = {**A1, "ai_vassal_offers_sent": [{"count": 2, "last": "1070.03.01"}]}
    row = N.realm_grew({**A0, "ai_vassal_offers_sent": []}, snap, {}, None)
    assert "whether one was accepted is not read" in row["offers_sent"] and "how" not in row
    assert N.realm_grew(A0, A1, {"titles_gained": [{"key": "c_z"}]}, None) is None


# ── the character browser's cut ────────────────────────────────────────────────
def _rows(*gold):
    return {"sort": "gold", "sort_order": "desc", "returned": len(gold),
            "characters": [{"id": i, "name": n, "gold": g} for i, (n, g) in enumerate(gold)]}


def test_a_purse_list_is_cut_on_the_value_as_shown():
    assert P.rows_to_ask({"sort": "gold", "max_results": 2}) == 102 and P.rows_to_ask({"sort": "military", "max_results": 2}) is None
    got = P.ties_by_name(_rows(("Z", 100), ("B", 50), ("A", 50)), 2, 102)
    assert [r["name"] for r in got["characters"]] == ["Z", "A"] and got["returned"] == 2       # B was first by the exact value
    cut = P.ties_by_name(_rows(("Z", 100), ("B", 50), ("A", 50)), 2, 3)                          # the bridge's list was full too
    assert [r["name"] for r in cut["characters"]] == ["Z"] and "left_out" in cut


# ── why no activity ────────────────────────────────────────────────────────────
def test_an_activitys_cause_says_what_a_player_knows_and_no_weight():
    for c in ("EARLY", "BUILD_FOCUS", "CONQUEROR"):
        assert ACT.GATES[c].startswith(ACT.THROUGH_AI)
    assert "first years" in ACT.GATES["EARLY"] and "building" in ACT.GATES["BUILD_FOCUS"] and "steer" in ACT.AI_TEMPER
    assert "not told" in ACT.AI_UNTOLD and "waiting does not change" in ACT.AI_TEMPER
    said = " ".join([*ACT.GATES.values(), ACT.AI_TEMPER, ACT.AI_UNTOLD])
    assert not re.search(r"another time|sociab|boldness|zeal|\b100\b|conqueror", said)


# ── prices are read again after an act ──────────────────────────────────────────
def test_prices_kept_for_the_day_are_dropped_after_an_act():
    R._CLAIM_FACTS[(1, "d")], R._CB_PRICES[(1, "d")] = {"x": 1}, {"y": 2}
    R.drop_price_facts()
    assert not R._CLAIM_FACTS and not R._CB_PRICES
    src = (HERE / "redesign.py").read_text(encoding="utf-8")
    assert src.count("drop_price_facts()") >= 3


def test_a_revocations_wait_after_another_hostile_act_is_told():
    assert "10 days of another hostile act of yours" in (HERE / "redesign.py").read_text(encoding="utf-8")


@pytest.mark.parametrize("culture,met", [("irish", "none told"), ("english", False), (None, None)])
def test_the_titles_requirements_name_the_rule_unless_he_meets_it(monkeypatch, culture, met):
    import asyncio
    import test_land_the_game_asks as G
    monkeypatch.setattr("event_prices.culture_pillars", lambda k: {"heritage": "heritage_goidelic" if k == "irish" else "heritage_west_germanic"})
    gw = G.Gateway(G.reply(G.land(5, 35.0), valid=False, reasons=["no"]), dejure=G.held())
    was = gw.read

    async def read(action, params=None):
        r = await was(action, params)
        if action == "query_character":
            return {"success": True, "id": G.MURCHAD, "alive": True, **({"culture_key": culture} if culture else {})}
        return r
    gw.read = read
    row, _ = asyncio.run(R.title_requirements(gw, G.MURCHAD, "k_ireland"))
    got = [q for q in row["requirements"] if q["requirement"] == "ruler_rule"]
    assert (got[0]["met"] if got else "none told") == met
