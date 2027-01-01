"""Gold the game's AI pays through events and decisions, and four reads around a succession. A test named RED
checks the behaviour each case below needs; a CONTROL
or an unnamed one checks what stays as it was. The game files are small stand-ins written to a temporary folder
(CK3_GAME_DIR), shaped as the game's own.

  1  a pay_if rule with else=decline and no option: the else named no option of the event, so at fire time the
     game's AI picked, and it paid a three-option letter                -> the else is checked whatever the option
  2  a stress-relief decision priced "free (no cost block, fires no event)": its effect fires an on_action whose one
     event takes medium_gold_value                                      -> on_action events are followed, gold read
  3  each stress event fired once, each a new key, and the AI took the option that pays gold; a rule could be set
     only per key, after the fact                                       -> event="<namespace>.*" answer=decline
  4  the call offered after a pick that paid gold set the event's first option (a secret revealed)
                                                                        -> the family guard, or a free option
  5  the purse's event row is the window's fall only                    -> the option's own price from its file
  6  the ruler-change briefing said "no price read under your late ruler" beside his many reads
                                                                        -> per-ruler price reads, and why it moved
  7  counties_left_realm counted from the asking baseline's last read (an observe five years old: 7 -> 6, where the
     turn's news counted 9 -> 6)                                        -> the late ruler's newest read
  8  "declared by you ... before the next read listed it" when the turn's news had listed the war
  9  the levers that keep a duchy in the realm sat on page two of succession_plan
No game.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import event_prices as EP  # noqa: E402
import faction_letters as FL  # noqa: E402
import news  # noqa: E402
import redesign as R  # noqa: E402
import reply_fit  # noqa: E402
import seat_events as SE  # noqa: E402
import shown as SH  # noqa: E402
from test_ireland_walk_replies import Gw  # noqa: E402
from test_seat_events import TGw, actor  # noqa: E402
from test_event_rule_attacker import EventTable, sets, told  # noqa: E402

MURCHAD, BRIAN = 31762, 36303

STRESS = """namespace = stress_threshold
stress_threshold.9001 = {
\ttype = character_event
\toption = {
\t\ttrigger = { has_character_flag = opt_contrite }
\t\tname = { trigger = { can_be_contrite = yes } text = stress_threshold.9001.contrite.gain }
\t\tname = { trigger = { has_trait = contrite } text = stress_threshold.9001.contrite.effect }
\t\tai_chance = { base = 1 }
\t\tadd_trait = contrite
\t}
\toption = {
\t\ttrigger = { has_character_flag = opt_improvident }
\t\tname = { trigger = { can_be_improvident = yes } text = stress_threshold.9001.improvident.gain }
\t\tname = { trigger = { has_trait = improvident } text = stress_threshold.9001.improvident.effect }
\t\tai_chance = { base = 1 modifier = { add = 200 has_trait = improvident } }
\t\tadd_trait = improvident
\t\tremove_short_term_gold = major_gold_value
\t}
\toption = {
\t\ttrigger = { has_character_flag = opt_journaller }
\t\tname = { trigger = { can_be_journaller = yes } text = stress_threshold.9001.journaller.gain }
\t\tai_chance = { base = 5 }
\t\tadd_trait = journaller
\t}
\toption = {
\t\tname = stress_threshold.9001.endure
\t\tadd_stress = 25
\t\tai_chance = { base = 1 }
\t}
}
stress_threshold.9002 = {
\ttype = character_event
\toption = {
\t\tname = stress_threshold.9002.a
\t\tadd_trait = reclusive
\t}
\toption = {
\t\tname = stress_threshold.9002.b
\t\tadd_stress = 25
\t}
}
"""
LETTER = """namespace = ask_letter
ask_letter.0002 = {
\ttype = letter_event
\toption = {
\t\tname = ask_letter.0002.a
\t\tremove_short_term_gold = 50
\t\tadd_claim = yes
\t}
\toption = {
\t\tname = ask_letter.0002.b
\t\tremove_short_term_gold = 100
\t\tadd_claim = yes
\t}
\toption = {
\t\tname = ask_letter.0001.b
\t}
}
"""
COPING = """coping_test.0001 = {
\ttype = character_event
\toption = {
\t\tname = coping_test.0001.a
\t\ttrait = improvident
\t\tremove_short_term_gold = medium_gold_value
\t\tadd_stress = medium_stress_loss
\t}
}
"""
DECISION = """stress_loss_testy_decision = {
\tis_shown = { has_trait = improvident }
\tis_valid_showing_failures_only = { short_term_gold >= medium_gold_value }
\teffect = {
\t\tshow_as_tooltip = { remove_short_term_gold = medium_gold_value }
\t\ttrigger_event = { on_action = stress_loss_testy }
\t}
}
"""
ON_ACTION = """stress_loss_testy = {
\trandom_events = {
\t\t100 = coping_test.0001
\t}
}
"""
VALUES = """medium_income_multiplier_value = 6
medium_gold_min_value = 50
medium_gold_max_value_static = 300
major_income_multiplier_value = 12
major_gold_min_value = 75
major_gold_max_value_static = 500
"""


def _clear():
    # the caches of the files read (getattr: the same test runs on a tree without the newer ones)
    for mod, names in ((SE, ("_EVENT_CACHE", "_NAMESPACE_EVENTS")), (FL, ("_FILES",)),
                       (EP, ("_ON_ACTIONS", "_SCRIPT_VALUES", "_DECISION_FILE", "_SCRIPTED_EFFECTS", "_DECISION_KEYS"))):
        for n in names:
            c = getattr(mod, n, None)
            if c is not None:
                c.clear()


@pytest.fixture
def game(tmp_path, monkeypatch):
    files = {"events/stress_events/stress_test.txt": STRESS, "events/letters/ask.txt": LETTER,
             "events/stress_events/coping_test.txt": COPING, "common/decisions/stress_test.txt": DECISION,
             "common/on_action/stress_test.txt": ON_ACTION, "common/script_values/values.txt": VALUES,
             "common/scripted_effects/none.txt": ""}
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    monkeypatch.setenv("CK3_GAME_DIR", str(tmp_path))
    _clear()
    news.reset()
    yield tmp_path
    _clear()
    news.reset()


def run(c):
    return asyncio.run(c)


# ── 1: an else the event does not have ──────────────────────────────────────────────────────────────────────────────

PAY = {"op": "set", "event": "ask_letter.0002", "answer": "pay_if", "currency": "gold", "amount": 400}


def test_1_an_else_that_names_no_option_shown_is_not_taken(game):
    gw = TGw(EventTable())
    env = run(SE.do_event_rule(gw, dict(PAY, **{"else": "decline"}), 0, actor()))
    # not come: refused by the form of the call, as any name is
    assert env["blocked"]["summary"] == SE.NAMES_AN_OPTION and "ask_letter.0001.b" not in json.dumps(env)
    told("ask_letter.0002", me=actor()["id"])
    env = run(SE.do_event_rule(gw, dict(PAY, **{"else": "decline"}), 0, actor()))
    assert env["ok"] is False and env["blocked"]["raw_reason"] == "option_not_shown" and not sets(gw.table), env


def test_1_an_else_of_the_event_still_sets(game):
    gw = TGw(EventTable())
    told("ask_letter.0002", me=actor()["id"])
    env = run(SE.do_event_rule(gw, dict(PAY, option="ask_letter.0002.a", **{"else": "ask_letter.0001.b"}), 0, actor()))
    assert env["verdict"] == "applied", env
    assert sets(gw.table)[0]["else"] == "ask_letter.0001.b"


def test_1_an_else_that_pays_gold_is_refused_once_the_event_was_met(game):
    """Before, a refusal of its own would tell that the option takes gold."""
    a = dict(PAY, amount=75, option="ask_letter.0001.b", **{"else": "ask_letter.0002.b"})
    gw = TGw(EventTable())
    env = run(SE.do_event_rule(gw, a, 0, actor()))
    assert env["blocked"]["raw_reason"] == "names_an_option" and "gold too" not in json.dumps(env)
    told("ask_letter.0002", me=actor()["id"])
    env = run(SE.do_event_rule(gw, a, 0, actor()))
    assert env["blocked"]["raw_reason"] == "else_pays_gold" and not sets(gw.table)


# ── 2: a decision that pays gold through its on_action ──────────────────────────────────────────────────────────────

def test_2_a_decision_shows_the_price_its_window_names_and_no_event_that_follows(game):
    row = {"what": "decision", "key": "stress_loss_testy_decision"}
    SE.decision_row_price(row, {"monthly_income": 4.28})
    # show_as_tooltip: the window names the gold; the on_action and its event are not named
    assert [e["effect"] for e in row["effects_shown"]] == ["remove_short_term_gold"]
    assert row["price"] == SH.NO_PRICE and "coping_test" not in json.dumps(row) and "on_action" not in json.dumps(row)


def test_2_the_gold_scale_by_income_and_its_floor(game):
    assert EP.gold_value("medium_gold_value", 4.28)["gold"] == 50.0            # 25.7 under the floor
    assert EP.gold_value("medium_gold_value", 10.1)["gold"] == 65.0            # 60.6 rounded up to 5
    assert "unknown" in EP.gold_value("medium_gold_value", 45.0)                # near the era's maximum: not guessed
    assert "unknown" in EP.gold_value("medium_gold_value", None)
    assert EP.gold_value("not_a_gold_value", 4.0) is None


def test_2_the_spending_preset_drops_both_stress_reliefs_that_pay_gold():
    assert {"stress_loss_improvident_decision", "stress_loss_profligate_decision"} <= set(SE.SPENDING_DECISION_KEYS)
    assert len(SE.SPENDING_DECISION_KEYS) <= SE.DECISION_KEYS_MAX
    # that the server adds some is said; which, or why, is not
    assert "of its own" in SE.SPENDING_DECISIONS and not any(k in SE.SPENDING_DECISIONS for k in SE.SPENDING_DECISION_KEYS)


# ── 3: the family guard ─────────────────────────────────────────────────────────────────────────────────────────────

def test_3_RED_a_family_rule_guards_each_event_whose_options_take_gold(game):
    gw = TGw(EventTable())
    env = run(SE.do_event_rule(gw, {"op": "set", "event": "stress_threshold.*", "answer": "decline"}, 0, actor()))
    assert env["verdict"] == "applied", env
    # 9002 has no option taking gold: no rule; 9001: the first two free options in the window's order,
    # whatever the AI weighs (it weighs the third highest)
    assert sets(gw.table) == [{"event": "stress_threshold.9001",
                               "answer": "option", "option_index": 0,        # its name is written in blocks: by its place
                               "else": "stress_threshold.9001.journaller.gain"}]
    res = env["result"]
    # the reply names the family and no event of it: which events there are is not told
    assert res["event"] == "stress_threshold.*" and res["does"] == SH.POLICY_DOES["decline"]
    assert "stress_threshold.9001" not in json.dumps(res) and "stress_threshold.9002" not in json.dumps(res)


def test_3_a_rule_of_yours_on_one_event_stands_before_the_familys(game):
    gw = TGw(EventTable())
    me = actor()["id"]
    told("stress_threshold.9001", me=me)
    env = run(SE.do_event_rule(gw, {"op": "set", "event": "stress_threshold.9001", "answer": "option",
                                    "option": "stress_threshold.9001.endure"}, 0, actor()))
    assert env["verdict"] == "applied", env
    run(SE.do_event_rule(gw, {"op": "set", "event": "stress_threshold.*", "answer": "decline"}, 0, actor()))
    assert [r["option"] for r in gw.table.rules] == ["stress_threshold.9001.endure"]
    # cleared, the family's rule answers the event again
    run(SE.do_event_rule(gw, {"op": "clear", "event": "stress_threshold.9001"}, 0, actor()))
    assert [r["option_index"] for r in gw.table.rules] == [0] and "option" not in gw.table.rules[0]


def test_3_a_family_rule_takes_general_words_only_and_clears_its_own(game):
    gw = TGw(EventTable())
    env = run(SE.do_event_rule(gw, {"op": "set", "event": "stress_threshold.*", "answer": "option", "option": "x"}, 0, actor()))
    assert env["ok"] is False and env["blocked"]["raw_reason"] == "names_an_option"
    run(SE.do_event_rule(gw, {"op": "set", "event": "stress_threshold.*", "answer": "decline"}, 0, actor()))
    assert gw.table.rules
    env = run(SE.do_event_rule(gw, {"op": "clear", "event": "stress_threshold.*"}, 0, actor()))
    assert env["result"]["cleared"] == "stress_threshold.*" and env["result"]["rules"] == [] and gw.table.rules == []


def test_3_the_spending_preset_says_how_a_family_is_guarded_and_names_none():
    """Naming one family would tell that its events, not met yet, take gold."""
    row = SE.SPENDING_EVENTS_ROW
    assert 'event="<family>.*" with answer=decline' in row["not_covered"] and row["guard_does"] == SE.FAMILY_RULE
    assert "stress" not in str(row)


# ── 4: the call offered after a pick that paid gold ────────────────────────────────────────────────────────────────

PICK = {"seq": 3, "date": "1087.03.20", "character_id": MURCHAD, "event": "stress_threshold.9001",
        "options": ["stress_threshold.9001.contrite.gain", "stress_threshold.9001.improvident.gain",
                    "stress_threshold.9001.journaller.gain", "stress_threshold.9001.endure"],
        "ai_pick": {"index": 1, "key": "stress_threshold.9001.improvident.gain"},
        "applied": {"index": 1, "key": "stress_threshold.9001.improvident.gain"}, "rule": None, "gold": 317.88}


def test_4_RED_a_pick_that_paid_gold_offers_the_family_guard(game):
    row = SE.pick_row(PICK)
    assert row["applied_takes_gold"] is True
    assert row["next"]["args"]["args"] == {"op": "set", "event": "stress_threshold.*", "answer": "decline"}
    assert "stress_threshold.9001.contrite.gain" not in json.dumps(row["next"])


def test_4_a_pick_that_paid_nothing_keeps_its_call(game):
    row = SE.pick_row(dict(PICK, ai_pick={"index": 2, "key": PICK["options"][2]},
                           applied={"index": 2, "key": PICK["options"][2]}))
    assert "applied_takes_gold" not in row and row["next"]["args"]["args"]["event"] == "stress_threshold.9001"


# ── 5: the purse's event row with the option's own price ────────────────────────────────────────────────────────────

def test_5_RED_the_event_row_carries_the_fall_read_and_no_price_from_the_file(game):
    answered = [SE.pick_row(PICK)]
    prev = {"date": "1086.09.07", "gold": 297.73, "monthly_income": 4.28}
    snap = {"date": "1087.09.07", "gold": 262.49, "actor_id": MURCHAD}
    (row,) = news.ai_pick_gold(prev, snap, answered)
    assert "file_price" not in row and row["expected"] < 0
    assert row["next"]["args"]["args"]["event"] == "stress_threshold.*"


# ── 6: the late ruler's price at the briefing ───────────────────────────────────────────────────────────────────────

def test_6_RED_the_briefing_reads_the_late_rulers_price_and_says_why_it_moved(monkeypatch):
    news.reset()
    news.note_creation_price(MURCHAD, "k_ireland", "gold", 325.0, "1078.09.09")
    news.note_price_basis(MURCHAD, "k_ireland", {"base": 500, "discount": 0.35, "sources": [
        {"source": "perk", "key": "ducal_conquest_perk", "mult": -0.2, "gold": -100.0},
        {"source": "culture ethos", "key": "ethos_courtly (irish)", "mult": -0.15, "gold": -75.0}]})
    # the heir's read of the same title, made earlier the same turn, takes the shared slot
    news.note_creation_price(BRIAN, "k_ireland", "gold", 425.0, "1078.12.16")
    brian_basis = {"base": 500, "discount": 0.15, "sources": [
        {"source": "culture ethos", "key": "ethos_courtly (irish)", "mult": -0.15, "gold": -75.0}]}

    async def price(gw, cid, key, *a, **k):
        return None, {"currency": "gold", "cost": 425.0, "gold": 57.78}

    async def basis(gw, cid, key, cost):
        return brian_basis
    monkeypatch.setattr(R, "mint_title_price", price)
    monkeypatch.setattr(R, "creation_price_basis", basis)
    out = run(news.ruler_change_briefing(Gw({}), {"actor_id": MURCHAD}, {"actor_id": BRIAN}, "k_ireland"))
    p = out["price"]
    assert p["was"] == 325.0 and p["was_read"] == "1078.09.09" and p["now"] == 425.0, p
    assert "ducal_conquest_perk (-100.0) died with him" in p["why_changed"]
    news.reset()


# ── 7: the counties a succession took, from the late ruler's newest read ───────────────────────────────────────────

ULSTER, ORIEL, AILECH = 474, 479, 485


def test_7_RED_the_observe_counts_from_the_late_rulers_newest_read(monkeypatch):
    news.reset()
    six = {str(c): MURCHAD for c in range(1, 7)}
    held = {"now": None}

    class G(Gw):
        async def read(self, action, params=None):
            if action == "query_dejure_progress":
                return {"counties": [{"county_id": int(c), "holder_id": h, "you_control": True}
                                     for c, h in held["now"].items()]}
            if action == "query_title_hierarchy":
                return {"title": {"key": {ULSTER: "c_ulster", ORIEL: "c_oriel", AILECH: "c_ailech"}.get(
                    params.get("title_id")), "holder_id": 15013}}
            return await super().read(action, params)

    async def mc(gw, me, date, baseline):
        return {}
    monkeypatch.setattr(news._map_view, "news_part", mc)
    gw = G({})

    def block(date, who, counties, baseline):
        held["now"] = counties
        snap = {"actor_id": who, "date": date}
        return run(news.block(gw, 0, snap, offers_served=False, fabricate_within="k_ireland", baseline=baseline))
    block("1073.02.24", MURCHAD, dict(six, **{str(AILECH): 32421}), "observe")                     # 7
    block("1078.09.09", MURCHAD, dict(six, **{str(AILECH): 32421, str(ULSTER): MURCHAD,
                                              str(ORIEL): 34907}), "turn")                         # 9
    t = block("1078.12.16", BRIAN, six, "turn")
    o = block("1078.12.16", BRIAN, six, "observe")
    rt, ro = t["ruler_changed"]["counties_left_realm"], o["ruler_changed"]["counties_left_realm"]
    assert (rt["was"], rt["now"]) == (9, 6)
    assert (ro["was"], ro["now"]) == (9, 6), ro
    assert ro["was_read"] == "1078.09.09"
    assert sorted(c["title_id"] for c in ro["counties"]) == [ULSTER, ORIEL, AILECH]
    news.reset()


# ── 8: "declared by you", scoped to the reads ───────────────────────────────────────────────────────────────────────

def test_8_RED_a_war_the_turns_news_listed_is_not_said_unlisted():
    news.reset()
    news._ACTS[MURCHAD] = [{"what": "declared war 106 (claim_cb)", "war_id": 106, "date": "1070.02.22"}]
    news._WARS_LISTED[MURCHAD] = {106: "1070.06.22"}
    row = {"war_id": 106, "end_date": "1071.06.24", "outcome": "attacker_victory"}
    news._say_declared(row, {"date": "1069.11.09"}, {"actor_id": MURCHAD, "date": "1071.06.29"})
    assert row["declared_by"] == "you" and "before the next read listed it" not in row["seen"]
    assert "after this read's last one (1069.11.09); another read listed it on 1070.06.22" in row["seen"]
    news._WARS_LISTED.clear()
    row = {"war_id": 106, "end_date": "1071.06.24", "outcome": "attacker_victory"}
    news._say_declared(row, {"date": "1069.11.09"}, {"actor_id": MURCHAD, "date": "1071.06.29"})
    assert row["seen"].endswith("before any read listed it")
    news.reset()


def test_8_every_read_records_the_wars_it_lists(monkeypatch):
    news.reset()

    async def mc(gw, me, date, baseline):
        return {}
    monkeypatch.setattr(news._map_view, "news_part", mc)
    run(news.block(Gw({}), 0, {"actor_id": MURCHAD, "date": "1070.06.22", "wars": {106: {"name": "w"}}},
                   offers_served=False, baseline="turn"))
    assert news._WARS_LISTED[MURCHAD] == {106: "1070.06.22"}
    news.reset()


# ── 9: the levers that keep a duchy, on page one ────────────────────────────────────────────────────────────────────

FC = {"younger_shares": [{"id": 15013, "name": "Lennan", "fate": "leaves_realm", "takes": ["c_ulster"],
                          "created_for_him": [{"title": "d_ulster"}]},
                         {"id": 65944, "name": "Ennis", "fate": "stays_vassal", "takes": ["c_desmond"]}]}
ROWS = {"disinherit": [{"son_id": 15013, "price": {"prestige": 300, "renown": 150}, "allowed_now": False,
                        "why_not": ["spendable renown 120 < 150"], "to_allow": "more spendable renown",
                        "call": {"tool": "do", "args": {"intent": "interact", "args": {
                            "interaction": "disinherit_interaction", "target_id": 15013}}}}],
        "vows": [{"son_id": 15013, "price": {"piety": 500}, "allowed_now": True, "why_not": None,
                  "call": {"tool": "do", "args": {"intent": "interact", "args": {
                      "interaction": "take_vows_interaction", "target_id": 15013}}}}]}


def test_9_RED_the_first_page_names_the_lever_and_its_price_for_a_son_who_leaves():
    (row,) = R.prevent_split_rows(FC, ROWS)
    assert row["son_id"] == 15013 and row["takes"] == ["c_ulster", "d_ulster"]
    assert row["disinherit"]["price"] == {"prestige": 300, "renown": 150} and row["disinherit"]["allowed_now"] is False
    assert row["vows"]["allowed_now"] is True and "after" not in row["vows"]
    order = reply_fit.PAGE_ORDER["succession_plan"]
    assert order.index("prevent_split") < order.index("partition_forecast") < order.index("levers")
    assert "prevent_split" in news.SPLIT_LEVERS["read"]


def test_9_a_long_reply_keeps_prevent_split_on_its_first_page(monkeypatch):
    monkeypatch.setenv(reply_fit.PAGES_ENV, "on")
    reply_fit.reset_pages()
    res = {"outcome": "splits", "passes_intact": False, "breaker": {"id": 15013, "fate": "leaves_realm"},
           "prevent_split": R.prevent_split_rows(FC, ROWS),
           "partition_forecast": {"younger_shares": FC["younger_shares"], "rule": "x" * 600},
           "levers": {"take_out_of_split": ROWS, "pad": ["y" * 300 for _ in range(12)]},
           "per_title_map": {"titles": [{"key": f"c_{i}", "pad": "z" * 200} for i in range(10)]}}
    env = {"ok": True, "tool": "succession_plan", "result": res}
    first = reply_fit.paginate(env, "succession_plan", {}, cap=4096)
    assert "more" in first["result"] and "prevent_split" in first["result"], list(first["result"])
    assert first["result"]["prevent_split"][0]["disinherit"]["price"]["renown"] == 150
    reply_fit.reset_pages()
