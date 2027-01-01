"""do(intent=event_rule / gold_reserve) and their news rows (seat_events.py).

The bridge replies here are the shapes factions.cpp do_set_event_rule /
do_query_event_rules / do_query_ai_budget and action_handlers.cpp do_script_action
(gold_reserve) write; the live replies of a recorded run back the fixture below.

"""
from __future__ import annotations

import asyncio
import json

import pytest

import event_policy as P
import event_prices as EP
import faction_letters as FL
import news
import redesign as R
import seat_events as SE
import shown as SH
from test_event_rule_attacker import EventTable
from test_ireland_walk_replies import Gw

ME = 31506
LETTER = "court_chaplain_task.0301"
OPTS = ["court_chaplain_task.0301.a", "court_chaplain_task.0301.b"]
needs_game = pytest.mark.skipif(SE.game_dir() is None, reason="the game's files are not installed here")


def run(c):
    return asyncio.run(c)


def actor():
    return {"id": ME, "name": "Murchad"}


class TGw(Gw):
    def __init__(self, table, replies=None):
        super().__init__(dict(replies or {}, query_event_rules=table.read))
        self.table = table

    async def write(self, action, params=None):
        self.writes.append((action, dict(params or {})))
        if action == "set_event_rule":
            return self.table.write(dict(params or {}))
        return {"success": True}


def pick(seq, ai, applied, rule=None, why=None, gold=84.0, **kw):
    p = {"seq": seq, "date": "1067.11.27", "character_id": ME, "event": LETTER, "options": OPTS,
         "ai_pick": {"index": ai, "key": OPTS[ai]}, "applied": {"index": applied, "key": OPTS[applied]},
         "rule": rule, "gold": gold, "prestige": 300.0, "piety": 100.0}
    if rule:
        p["why"] = why
    p.update(kw)
    return p


# ── event_rule ────────────────────────────────────────────────────────────────
WATCH = ("set_event_rule", {"character_id": ME, "op": "watch"})
PAIR = "test_family.0001"
FILE = """
test_family.0001 = { option = { name = test_family.0001.a remove_short_term_gold = 25 }
                     option = { name = test_family.0001.b add_prestige = 5 } }
test_family.0002 = { option = { name = test_family.0002.a remove_short_term_gold = { value = 25 } }
                     option = { name = test_family.0002.x-1 } option = { name = test_family.0002.c trigger = { gold > 1 } } }
test_family.0003 = { option = { name = test_family.0003.a remove_short_term_gold = 5 }
                     option = { name = test_family.0003.b remove_short_term_gold = 9 } }
"""


@pytest.fixture
def files(tmp_path, monkeypatch):
    """Three events in a file of their own, beside the claim letter's name."""
    (tmp_path / "events").mkdir()
    (tmp_path / "events" / "t.txt").write_text(FILE + "court_chaplain_task.0301 = { }\n")
    (tmp_path / "common" / "scripted_effects").mkdir(parents=True)
    monkeypatch.setenv("CK3_GAME_DIR", str(tmp_path))
    monkeypatch.setattr(SE, "_EVENT_CACHE", {})
    monkeypatch.setattr(EP, "_SCRIPTED_EFFECTS", {})


def rule(gw, event=PAIR, op="set", **a):
    return SH.clean(run(SE.do_event_rule(gw, {"op": op, "event": event, **a}, 0, actor())))


def came(event=PAIR, options=("a", "b"), applied="a"):
    """The news told the event."""
    keys = [f"{event}.{o}" for o in options]
    return SE.pick_row({"seq": 1, "date": "1067.1.1", "character_id": ME, "event": event, "options": keys,
                        "ai_pick": {"index": 0, "key": keys[0]}, "applied": {"index": 0, "key": f"{event}.{applied}"},
                        "rule": None, "gold": 80.0})


def test_a_policy_on_an_event_not_met_is_answered_in_the_seats_words_and_kept_in_the_bridges(files):
    t = EventTable()
    env = rule(TGw(t), answer="decline")
    assert env["verdict"] == "applied" and env["result"]["rule"] == f"{PAIR}: take no option that takes gold"
    assert env["result"]["rules"] == [{"event": PAIR, "answer": "decline"}]
    assert t.rules == [{"event": PAIR, "answer": "option", "option": PAIR + ".b", "else": "ai"}]
    env = rule(TGw(t), answer="pay_up_to", amount=30, keep=100)
    assert env["result"]["rules"] == [{"event": PAIR, "answer": "pay_up_to", "amount": 30, "keep": 100}]
    assert t.rules == [{"event": PAIR, "answer": "pay_if", "option": PAIR + ".a", "currency": "gold", "amount": 125,
                        "else": PAIR + ".b"}]
    rule(TGw(t), answer="pay_up_to", amount=24)                     # its price is 25: never paid
    assert t.rules == [{"event": PAIR, "answer": "option", "option": PAIR + ".b", "else": "ai"}]
    assert not t.refused


def test_a_policy_that_cannot_be_kept_is_said_only_when_the_event_came(files):
    t = EventTable()
    both = "test_family.0003"
    assert rule(TGw(t), both, answer="decline")["verdict"] == "applied" and t.rules == []
    row = came(both)
    assert row["rule"] == f"{both}: take no option that takes gold" and row["rule_used"] is False
    assert row["why"] == SE.RULE_NOT_USED and row["applied_by"] == SE.APPLIED_BY_AI
    env = rule(TGw(t), both, answer="decline")
    assert env["blocked"]["raw_reason"] == "else_pays_gold" and env["blocked"]["summary"] == SE.NO_FREE_OPTION_SHOWN


@pytest.mark.parametrize("a", [{"answer": "option", "option": PAIR + ".b"}, {"answer": "option"}, {"answer": "option", "option": 7},
                               {"answer": "pay_if", "amount": 9}, {"answer": "pay_if", "amount": 9, "currency": "x"},
                               {"answer": "decline", "option": 0}, {"answer": "decline", "else": PAIR + ".b"},
                               {"answer": "pay_up_to", "amount": 9, "currency": "piety"}])
def test_an_event_not_met_takes_no_rule_that_names_an_option(files, a):
    gw = TGw(EventTable())
    env = rule(gw, **a)
    assert env["blocked"]["raw_reason"] == "names_an_option" and env["blocked"]["summary"] == SE.NAMES_AN_OPTION
    assert gw.writes == []


def test_a_met_events_options_are_the_ones_shown(files):
    three = "test_family.0002"
    row = came(three, ("a", "x-1", "c"))
    assert row["options"] == [three + ".a", three + ".x-1"]         # the third has a condition: not told
    t = EventTable()
    for o in (2, 5, -1, three + ".c", "nothing"):
        env = rule(TGw(t), three, answer="option", option=o)
        assert env["blocked"]["raw_reason"] == "option_not_shown" and SE.NOT_AN_OPTION_SHOWN in env["blocked"]["summary"]
        assert ".0002.c" not in json.dumps(env)
    # a hyphen is part of a key, and the seat reads its own words
    env = rule(TGw(t), three, answer="option", option=1)
    assert env["verdict"] == "applied" and env["result"]["rules"] == [{"event": three, "answer": "option", "option": three + ".x-1"}]
    assert t.rules == [{"event": three, "answer": "option", "option": three + ".x-1", "else": "ai"}] and not t.refused


def test_pay_if_on_a_met_event_never_falls_back_to_gold(files):
    came()
    t = EventTable()
    env = rule(TGw(t), answer="pay_if", amount=96)
    assert env["verdict"] == "applied" and t.rules == [
        {"event": PAIR, "answer": "pay_if", "option": PAIR + ".a", "currency": "gold", "amount": 96, "else": PAIR + ".b"}]
    both = "test_family.0003"
    came(both)
    env = rule(TGw(t), both, answer="pay_if", amount=50, option=0)
    assert env["blocked"]["raw_reason"] == "else_pays_gold" and len(t.rules) == 1
    env = rule(TGw(t), answer="pay_if", amount=50, currency="x")
    assert env["blocked"]["raw_reason"] == "bad_currency"


def test_a_rule_whose_reason_was_not_shown_is_not_taken_and_says_so(files, monkeypatch):
    came()
    monkeypatch.setattr(FL, "window_shut", lambda e, o=None: "what a player is not told")
    env = rule(TGw(EventTable()), answer="option", option=0)
    assert env["blocked"]["raw_reason"] == "rule_not_taken" and env["blocked"]["summary"] == SE.NOT_TAKEN
    assert "a player is not told" not in json.dumps(env)


def test_the_limit_the_list_and_the_clear_are_of_the_seats_own_rules(files):
    t = EventTable()
    gw = TGw(t)
    assert rule(gw, "test_family.*", answer="decline")["verdict"] == "applied"
    assert {r["event"] for r in t.rules} == {PAIR, "test_family.0002"}
    for i in range(SE.RULES_MAX - 1):
        assert rule(gw, f"no_such.{i:04d}", answer="decline")["verdict"] == "applied", i
    assert rule(gw, "no_such.0099", answer="decline")["blocked"]["raw_reason"] == "too_many_rules"
    # an event of the family is not a rule of the seat's: clearing it is answered as any other name's
    one, none = rule(gw, PAIR, op="clear"), rule(gw, "no_such.0077", op="clear")
    assert one == none and one["blocked"]["raw_reason"] == "no_rule_for_event" and len(t.rules) == 2
    assert len(one["result"]["rules"]) == SE.RULES_MAX
    assert rule(gw, "test_family.*", op="clear")["verdict"] == "applied" and t.rules == []


def test_a_rule_set_before_this_server_started_goes_with_its_name(files):
    t = EventTable()
    for e in (PAIR, "other.0001"):
        t.write({"character_id": ME, "op": "set", "event": e, "answer": "option", "option_index": 0})
    gw = TGw(t)
    env = rule(gw, "test_family.0002", answer="decline")
    assert [r["event"] for r in env["result"]["rules"]] == ["test_family.0002"] and len(t.rules) == 3
    rule(gw, PAIR, op="clear")
    assert {r["event"] for r in t.rules} == {"other.0001", "test_family.0002"}


def test_a_single_rule_takes_the_place_of_a_familys(files, monkeypatch):
    """The table is full: a rule on one event finds a place in it, whatever families hold."""
    monkeypatch.setattr(SE, "namespace_events", lambda ns: [f"{ns}.{i:04d}" for i in range(1, P.TABLE_MAX + 30)] if ns == "big" else [])
    real = P.choice
    monkeypatch.setattr(P, "choice", lambda e, r, learning=None: {"answer": "option", "option_index": 0} if e.startswith("big.")
                        else real(e, r, learning))
    t = EventTable()
    gw = TGw(t)
    rule(gw, "big.*", answer="decline")
    assert len(t.rules) == P.TABLE_MAX
    rule(gw, answer="decline")
    assert len(t.rules) == P.TABLE_MAX and t.rules[-1]["event"] == PAIR and not t.refused
    came()
    rule(gw, answer="option", option=0)
    assert [r["option"] for r in t.rules if r["event"] == PAIR] == [PAIR + ".a"] and len(t.rules) == P.TABLE_MAX


@needs_game
@pytest.mark.parametrize("letter", SH.CLAIM_LETTERS)
def test_the_claim_letter_is_paid_only_up_to_the_sum_and_from_a_purse_that_keeps(letter):
    """Both forms get the rule; its price is the most the chaplain can ask, his learning read in the background."""
    t = EventTable()
    council = {"query_council": {"success": True, "council": [
        {"position_key": "councillor_court_chaplain", "holder_id": 5, "skills": {"learning": 12}}]}}
    env = rule(TGw(t, council), letter, answer="pay_up_to", amount=1000, keep=20)
    assert env["verdict"] == "applied" and {r["event"] for r in t.rules} == set(SH.CLAIM_LETTERS)
    for r in t.rules:
        assert r["answer"] in ("pay_if", "option") and (r["answer"] == "option" or r["amount"] > 20)
        assert not P.key_takes_gold(r["event"], r["else"] if r["answer"] == "pay_if" else r["option"])


@needs_game
@pytest.mark.parametrize("plain,real", sorted(SH.PLAIN_NAMES.items()))
def test_a_plain_name_sets_and_clears_the_rule_and_no_reply_gives_the_script_name(plain, real):
    """Set by the plain name, the game's own table holds the event's; the seat reads the plain one back, in every list."""
    t = EventTable()
    gw = TGw(t)
    said = [rule(gw, plain.replace("_", " ").title(), answer="decline")]
    ns = real.split(".")[0]
    assert said[0]["verdict"] == "applied" and t.rules and all(r["event"].startswith(ns + ".") for r in t.rules)
    said.append(run(SE.do_event_rule(gw, {"op": "list"}, 0, actor())))
    assert said[1]["result"]["rules"] == [{"event": plain, "answer": "decline"}]
    SH.inherit(ME, 77)
    assert SH.rules(77) == [{"event": plain, "answer": "decline"}]
    said.append(run(SE.do_event_rule(gw, {"op": "clear", "event": plain}, 0, actor())))
    assert said[2]["result"]["cleared"] == plain and not t.rules
    said.append(run(SE.do_event_rule(gw, {"op": "set", "answer": "decline"}, 0, actor())))
    assert said[3]["blocked"]["raw_reason"] == "event_required" and plain in said[3]["blocked"]["summary"]
    assert ns not in json.dumps(said)
    # CONTROL: the event's own name still sets it, and is read back as it was written
    rule(gw, real, answer="decline")
    assert SH.rules(ME) == [{"event": real, "answer": "decline"}]


@pytest.mark.parametrize("a", [{"answer": "pay_up_to"}, {"answer": "pay_if"}, {"answer": "pay_up_to", "amount": "x"}])
def test_no_amount_refuses_and_sends_nothing(files, a):
    gw = TGw(EventTable())
    env = rule(gw, **a)
    assert env["ok"] is False and env["blocked"]["gate"] == "missing_required_argument"
    assert gw.writes == []


def test_a_bad_answer_refuses(files):
    gw = TGw(EventTable())
    env = rule(gw, LETTER, answer="ai")
    assert env["ok"] is False and env["blocked"]["gate"] == "invalid_argument" and gw.writes == []


def test_an_event_not_in_the_game_files_is_answered_as_any_other_not_met(files):
    """A refusal would tell that the event does not exist, and so that another does."""
    got = {}
    for e in (PAIR, "no_such.0001"):
        SH.reset()
        t = EventTable()
        got[e] = json.dumps(rule(TGw(t), e, answer="decline")).replace(e, "E")
        assert len(t.rules) == (e == PAIR)
    assert got[PAIR] == got["no_such.0001"]


def test_unreadable_game_files_refuse_the_rule_and_say_so(monkeypatch):
    monkeypatch.setattr(SE, "event_in_files", lambda e: (None, "not readable here"))
    gw = TGw(EventTable())
    env = run(SE.do_event_rule(gw, {"event": LETTER, "answer": "decline"}, 0, actor()))
    assert env["verdict"] == "rejected" and "did not read" in env["blocked"]["summary"] and gw.writes == []


def test_the_event_check_reads_the_real_files_when_present(tmp_path, monkeypatch):
    ev = tmp_path / "events" / "x"
    ev.mkdir(parents=True)
    (ev / "a.txt").write_text("namespace = t\n" + LETTER + " = {\n type = letter_event\n}\n")
    monkeypatch.setenv("CK3_GAME_DIR", str(tmp_path))
    SE._EVENT_CACHE.clear()
    assert SE.event_in_files(LETTER) == (True, "events/x/a.txt")
    assert SE.event_in_files("court_chaplain_task.0399")[0] is False
    SE._EVENT_CACHE.clear()


def test_a_bridge_refusal_is_typed():
    class Refusing(TGw):
        async def write(self, action, params=None):
            self.writes.append((action, params))
            return {"success": False, "action": "set_event_rule", "reason": "event_hook_not_installed"}
    gw = Refusing(EventTable())
    env = run(SE.do_event_rule(gw, {"op": "watch"}, 0, actor()))
    assert env["ok"] is False and env["blocked"]["gate"] == "bridge_fault"
    assert env["blocked"]["raw_reason"] == "event_hook_not_installed"


def test_a_readback_without_the_rule_is_not_applied(files):
    class Forgetful(EventTable):
        def write(self, p):
            out = super().write(p)
            for t in self.seats.values():
                t.clear()
            return out
    came()
    env = rule(TGw(Forgetful()), answer="option", option=0)
    assert env["ok"] is False and env["blocked"]["gate"] == "write_not_applied"


@needs_game
def test_list_shows_rules_and_the_picks_with_the_next_call():
    t = EventTable(seated=[ME], picks=[pick(1, 0, 0), pick(2, 0, 1, rule="option option=1", why="applied", answered_by="event_rule")])
    env = run(SE.do_event_rule(TGw(t), {"op": "list"}, 0, actor()))
    res = env["result"]
    assert res["watched"] is True and res["picks_total"] == 2 and res["rules"] == [] and res["earlier_rules"] == SH.EARLIER_NOTE
    first, second = res["picks"]
    assert "ai_would_pick" not in first and first["applied"] == OPTS[0] and first["rule"] is None
    assert first["next"]["args"]["intent"] == "event_rule" and first["next"]["args"]["args"]["event"] == LETTER
    assert second["applied"] == OPTS[1] and second["rule"] == SE.EARLIER_RULE and second["rule_used"] is True and "next" not in second


def test_every_bridge_code_has_a_gate():
    for code, gate in SE.REFUSALS.items():
        assert gate in R.GATE_TABLE, code
        assert R.RAW_REASON_TO_GATE.get(code) == gate, code


# ── news ──────────────────────────────────────────────────────────────────────
def test_news_names_the_picks_since_the_last_read_once():
    prev = SE.snapshot_part(ME, {"success": True, "seats": [{"character_id": ME, "rules": []}],
                                 "picks": [pick(1, 0, 0)]}, None)
    now = SE.snapshot_part(ME, {"success": True, "seats": [{"character_id": ME, "rules": []}],
                                "picks": [pick(1, 0, 0), pick(2, 0, 1, rule="decline option=0", why="applied")]},
                           None)
    out = SE.news_part(prev, now)
    assert [r["applied"] for r in out["events_answered"]] == [OPTS[1]]
    assert SE.news_part(now, now) == {}


def test_news_says_nothing_of_events_for_an_unwatched_ruler():
    snap = SE.snapshot_part(ME, {"success": True, "seats": [], "picks": []}, None)
    assert SE.news_part(snap, snap) == {}


def test_an_unread_table_after_a_watch_is_unread_not_none():
    prev = SE.snapshot_part(ME, {"success": True, "seats": [{"character_id": ME, "rules": []}], "picks": []}, None)
    now = SE.snapshot_part(ME, None, None)
    assert "events_answered_unread" in SE.news_part(prev, now)


BUDGET = {"success": True, "action": "query_ai_budget", "character_id": ME, "gold": 84.0,
          "buckets": {"reserved": 60.0, "war_chest": 0.0, "long_term": 0.0, "short_term": 24.0},
          "buckets_sum_to_gold": True, "reserved_max": 200, "war_chest_target": 25.0}


def test_the_purse_shows_the_buckets_only_with_a_reserve():
    snap = SE.snapshot_part(ME, None, BUDGET)
    assert SE.news_part(snap, snap)["budget"]["reserved"] == 60.0
    none = dict(BUDGET, reserved_max=0, buckets=dict(BUDGET["buckets"], reserved=0.0))
    s2 = SE.snapshot_part(ME, None, none)
    assert "budget" not in SE.news_part(s2, s2)


def test_the_news_block_carries_events_and_budget():
    news.reset()
    base = dict(actor_id=ME, chr_sect={"gold": 84.0}, wars={}, claims={}, council=None, heir=None)
    ev1 = {"success": True, "seats": [{"character_id": ME, "rules": []}], "picks": []}
    ev2 = dict(ev1, picks=[pick(1, 0, 1, rule="decline option=0", why="applied")])
    gw = Gw()
    run(news.block(gw, 0, news.snapshot(date="1066.09.15", event_rules=ev1, ai_budget=BUDGET, **base),
                   offers_served=False))
    out = run(news.block(gw, 0, news.snapshot(date="1066.11.27", event_rules=ev2, ai_budget=BUDGET, **base),
                         offers_served=False))
    assert out["events_answered"][0]["event"] == LETTER
    assert out["purse"]["budget"]["reserved_max"] == 200
    news.reset()


# ── gold_reserve ──────────────────────────────────────────────────────────────
def test_reserve_without_amount_reads_the_reserve_and_not_how_his_ai_divides_the_rest():
    gw = TGw(EventTable(), {"query_ai_budget": BUDGET})
    env = run(SE.do_gold_reserve(gw, {}, 0, actor()))
    assert env["result"]["budget"] == {"reserved": 60.0, "reserved_max": 200} and gw.writes == []
    assert not {"war_chest", "long_term", "short_term"} & set(json.dumps(env).replace('"', " ").split())
    assert "Forced charges" in env["result"]["note"]


def test_reserve_sends_the_template_and_reads_the_maximum_back(monkeypatch):
    monkeypatch.setattr(R, "_SLEEP", lambda s: asyncio.sleep(0))
    reads = iter([dict(BUDGET, reserved_max=0), BUDGET])

    class Sgw(TGw):
        async def write(self, action, params=None):
            self.writes.append((action, dict(params or {})))
            return {"success": True, "action": "script_action", "template": "gold_reserve", "token": "SACT_3",
                    "guard": "ran", "marks": [], "errors": [], "script_log_channel": {"state": "open"}}
    gw = Sgw(EventTable(), {"query_ai_budget": lambda p: next(reads)})
    env = run(SE.do_gold_reserve(gw, {"amount": 200, "move": True}, 0, actor()))
    assert env["verdict"] == "applied", json.dumps(env)[:800]
    assert gw.writes == [("script_action", {"actor_id": ME, "amount": 200, "move": True,
                                            "template": "gold_reserve"})]
    assert env["result"]["budget_before"]["reserved_max"] == 0


def test_reserve_whose_maximum_did_not_change_is_not_applied(monkeypatch):
    monkeypatch.setattr(R, "_SLEEP", lambda s: asyncio.sleep(0))

    class Sgw(TGw):
        async def write(self, action, params=None):
            return {"success": True, "action": "script_action", "template": "gold_reserve", "token": "SACT_3",
                    "guard": "ran", "marks": [], "errors": [], "script_log_channel": {"state": "open"}}
    gw = Sgw(EventTable(), {"query_ai_budget": dict(BUDGET, reserved_max=0)})
    env = run(SE.do_gold_reserve(gw, {"amount": 200}, 0, actor()))
    assert env["ok"] is False and env["blocked"]["gate"] == "write_not_applied"


def test_reserve_read_back_from_a_suspect_layout_is_unread_not_not_applied(monkeypatch):
    # The script ran, the budget read's buckets did not sum to the gold
    # field, and the seat was told "not applied". A suspect read says nothing either way.
    monkeypatch.setattr(R, "_SLEEP", lambda s: asyncio.sleep(0))

    class Sgw(TGw):
        async def write(self, action, params=None):
            return {"success": True, "action": "script_action", "template": "gold_reserve", "token": "SACT_3",
                    "guard": "ran", "marks": [], "errors": [], "script_log_channel": {"state": "open"}}
    gw = Sgw(EventTable(), {"query_ai_budget": dict(BUDGET, reserved_max=0, buckets_sum_to_gold=False)})
    env = run(SE.do_gold_reserve(gw, {"amount": 200}, 0, actor()))
    assert (env.get("blocked") or {}).get("gate") != "write_not_applied", json.dumps(env)[:800]
    assert env["verdict"] != "applied"
    # the control: the same reply with a layout that sums is still "not applied"
    gw2 = Sgw(EventTable(), {"query_ai_budget": dict(BUDGET, reserved_max=0)})
    env2 = run(SE.do_gold_reserve(gw2, {"amount": 200}, 0, actor()))
    assert env2["blocked"]["gate"] == "write_not_applied"


@pytest.mark.parametrize("bad", [-1, 100001, "x", None])
def test_reserve_bad_amounts_refuse(bad):
    gw = TGw(EventTable(), {"query_ai_budget": BUDGET})
    a = {"amount": bad} if bad is not None else {"amount": 5, "move": "yes"}
    env = run(SE.do_gold_reserve(gw, a, 0, actor()))
    assert env["ok"] is False and env["blocked"]["gate"] == "invalid_argument" and gw.writes == []


def test_both_intents_are_declared_and_tabled():
    import do_intent_args as D
    assert "event_rule" in R.INTENTS and "gold_reserve" in R.INTENTS
    t = D.table_text()
    assert "event_rule: args.{" in t and "gold_reserve: args.{amount, move}" in t


# ── the live X1 run ─────────────────────────────────────────────
LIVE = json.load(open(__import__("pathlib").Path(__file__).with_name("fixtures") / "seat_event_replies.json"))


def _bridge_pick_from_live(row: dict, seq: int) -> dict:
    """the bridge's pick shape rebuilt from a recorded seat row (the keys pick_row read)"""
    opts = row["options"]
    idx = lambda v: {"index": opts.index(v), "key": v} if isinstance(v, str) else {"index": v}  # noqa: E731
    p = {"seq": seq, "date": row["date"], "character_id": ME, "event": row["event"], "options": opts,
         "ai_pick": idx(row["ai_would_pick"]), "applied": idx(row["applied"]), "rule": row["rule"],
         "gold": row.get("gold_at_pick")}
    if row["rule"]:
        p["why"] = row["why"]
        if "covered" in row:
            p["covered"] = row["covered"]
    return p


def test_live_a_one_option_event_offers_no_rule_call():
    """A recorded game, 1066.11.06: marriage_interaction.0010 has one option (EXCELLENT); the reply offered a
    `next` that sets a rule for it, a call that can change nothing."""
    rows = LIVE["list_t14"]["reply"]["result"]["result"]["picks"]
    one = next(r for r in rows if r["event"] == "marriage_interaction.0010")
    assert "next" in one                      # the recorded defect
    assert "next" not in SE.pick_row(_bridge_pick_from_live(one, 1))
    got = [SE.pick_row(_bridge_pick_from_live(r, i)) for i, r in enumerate(rows, 2) if not r["rule"]]
    assert all(("next" in r) == (len(r["options"]) >= 2) for r in got), got       # shown one option: nothing to choose


@needs_game
def test_live_the_two_claim_letters_reshape_without_the_ais_own_pick():
    rows = [r for r in LIVE["list_t14"]["reply"]["result"]["result"]["picks"]
            if r["event"] == "court_chaplain_task.0301"]
    assert [(r["ai_would_pick"], r["applied"], r["why"]) for r in rows] == [
        ("court_chaplain_task.0301.b", "court_chaplain_task.0301.b", "same_as_ai"),
        ("court_chaplain_task.0301.a", "court_chaplain_task.0301.a", "same_as_ai")]
    for i, r in enumerate(rows):
        again = SE.pick_row(_bridge_pick_from_live(r, i + 1))
        same = [k for k in r if k in ("date", "event", "applied", "gold_at_pick")]
        assert {k: again.get(k) for k in same} == {k: r[k] for k in same}
        assert "ai_would_pick" not in again and set(again["options"]) <= set(r["options"])


def test_live_the_reserve_reply_read_the_maximum_back():
    res = LIVE["reserve_t03"]["reply"]["result"]
    assert res["verdict"] == "applied"
    assert res["result"]["readback"]["reserved_max"] == 200
    assert res["result"]["raw"]["template"] == "gold_reserve"
