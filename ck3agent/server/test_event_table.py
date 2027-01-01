"""The stand-in of the bridge's event table is as strict as the bridge, and a rule in general words does in the game what its
words say, on every event of the game (event_policy.choice)."""
from __future__ import annotations

import asyncio
import hashlib
import re
import sys
import time
from pathlib import Path

import pytest

import event_policy as P
import event_prices as EP
import faction_letters as FL
import seat_events as SE
import shown as SH
from test_event_rule_attacker import ME, EventTable, TableGw, do, events_of_the_game

BRIDGE = Path(__file__).resolve().parents[2] / "bridge"
needs_game = pytest.mark.skipif(SE.game_dir() is None, reason="the game's files are not installed here")

sys.path.insert(0, str(BRIDGE / "scripts"))
import cpp_strip  # noqa: E402  (the one C++ tokenizer of the tree)


def source(name: str) -> str:
    return cpp_strip.strip((BRIDGE / name).read_text(encoding="utf-8"), keep_strings=True)


def body(text: str, head: str) -> str:
    """The function's text from its head to its closing brace, its blanks made one."""
    i = text.index(head)
    return re.sub(r"\s+", " ", text[i:text.index("\n}\n", i)])


def test_the_stand_in_refuses_what_the_bridge_refuses_in_its_order():
    cpp = body(source("src/seat_levers.cpp"), "bool do_set_event_rule(")
    reasons = re.findall(r'return fail\("(\w+)"\)', cpp)
    me = {"character_id": ME}
    s = dict(me, op="set", event="a.1")
    pay = dict(s, answer="pay_if")
    #: one call for each reason of the bridge, in the order it checks them; the first three are the bridge's own state
    asks = [("character_id_required", {}), ("op_must_be_set_clear_watch_or_unwatch", dict(me, op="x")),
            ("event_required", dict(me, op="set")), ("bad_event_key", dict(me, op="set", event="A.1")),
            ("answer_must_be_option_decline_or_pay_if", s),
            ("option_and_option_index_both_given", dict(s, answer="option", option="x y", option_index=99)),
            ("bad_option_key", dict(s, answer="option", option="stewardship duty.b")),
            ("bad_option_index", dict(s, answer="option", option_index=32)), ("option_required", dict(s, answer="option")),
            ("bad_else_option_key", dict(pay, option="x", **{"else": "x y"})),
            ("else_is_the_rules_own_option", dict(pay, option="x", currency="x", **{"else": "x"})),
            ("bad_currency", dict(pay, currency="x")), ("amount_required", dict(pay, currency="gold")),
            ("bad_amount", dict(pay, amount=1000001)), ("no_rule_for_event", dict(me, op="clear", event="a.1"))]
    assert [r for r in reasons if r not in ("event_rules_disabled", "event_hook_not_installed", "not_a_controlled_character",
                                         # only with the switch of the other acts on (test_reopened.py, test_played_acts_switch.py)
                                         "bad_needs", "asked_as_played_unavailable")
            ] == [r for r, _p in asks] + ["too_many_seated", "too_many_rules", "no_rule_for_event"]
    for want, p in asks:
        assert EventTable().write(p).get("reason") == want, p
    full = EventTable(seated=range(1, 9))
    assert full.write(dict(s, answer="decline"))["reason"] == "too_many_seated"
    t = EventTable()
    for i in range(EventTable.MAX_RULES):
        assert t.write(dict(s, event=f"a.{i}", answer="decline"))["success"]
    assert t.write(dict(s, event="b.1", answer="decline"))["reason"] == "too_many_rules"
    assert t.write(dict(s, event="a.3", answer="option", option_index=0))["success"]             # a set again takes no place
    assert t.write(dict(me, op="clear", event="b.2"))["reason"] == "no_rule_for_event"


def test_the_stand_ins_limits_and_words_are_the_bridges():
    h = source("include/event_rules.h")
    number = {n: int(v) for n, v in re.findall(r"inline constexpr \w+ (k\w+) = (\d+);", h)}
    assert (number["kMaxSeated"], number["kMaxRulesPerChar"], number["kPickRingCap"], number["kMaxOptions"], number["kMaxAmount"]) \
        == (EventTable.MAX_SEATED, EventTable.MAX_RULES, EventTable.RING, EventTable.MAX_OPTIONS, EventTable.MAX_AMOUNT)
    assert (P.TABLE_MAX, P.OPTIONS_MAX, P.AMOUNT_MAX) == (number["kMaxRulesPerChar"], number["kMaxOptions"], number["kMaxAmount"])
    assert re.findall(r'n == "(\w+)"', body(h, "inline bool kind_by_name")) == list(EventTable.KINDS)
    assert re.findall(r'n == "(\w+)"', body(h, "inline bool currency_by_name")) == list(EventTable.CURRENCIES)

    def cls(head):
        """(longest, the characters it takes, those it takes first) of a key check, from its own conditions."""
        b = body(h, head)
        first, rest = (b.split("for (char c", 1) + [""])[:2]

        def chars(t):
            return {chr(c) for lo, hi in re.findall(r">= '(.)' && [ck\[0\]]+ <= '(.)'", t) for c in range(ord(lo), ord(hi) + 1)} \
                | set(re.findall(r"c == '(.)'", t))
        return int(re.search(r"k\.size\(\) > (\d+)", b)[1]), chars(rest), chars(first)
    for head, pat in (("inline bool event_key_ok", EventTable.EVENT_KEY), ("inline bool option_key_ok", EventTable.OPTION_KEY)):
        longest, chars, first = cls(head)
        assert len(chars) >= 38
        for c in map(chr, range(32, 127)):
            assert bool(pat.fullmatch("a" + c)) == (c in chars), (head, c)
            assert bool(pat.fullmatch(c)) == (c in (first or chars)), (head, c)
        assert pat.fullmatch("a" * longest) and not pat.fullmatch("a" * (longest + 1)) and not pat.fullmatch("")
    assert P.OPTION_KEY.pattern == EventTable.OPTION_KEY.pattern


#: The text the stand-in's `fire` and `hand_over` were written from. A change there is read and brought over here first.
FIRED_BY = "c91ea0ffcc0e5609"


def test_the_stand_in_fires_as_the_text_it_was_written_from():
    h = source("include/event_rules.h")
    text = "\n".join(body(h, f"inline {f}(") for f in ("Target target_of", "Decision decide", "Fallback with_else",
                                                       "size_t carry_rules"))
    assert hashlib.sha256(text.encode()).hexdigest()[:16] == FIRED_BY


def test_what_the_stand_in_does_when_an_event_comes():
    """The cases of the bridge's own test of the hook's decision (bridge/test/test_event_rules.cpp), a few of each kind."""
    t = EventTable()
    s = {"character_id": ME, "op": "set", "event": "a.1"}
    two, three = ["a", "b"], ["a", "b", "c"]
    t.write(dict(s, answer="decline"))
    assert t.fire(ME, "a.1", two)["returned"] == 1 and t.fire(ME, "a.1", three)["why"] == "needs_two_options"
    t.write(dict(s, answer="pay_if", option="a", amount=50))
    assert t.fire(ME, "a.1", two, 0, {"gold": 49})["returned"] == 1 and t.fire(ME, "a.1", two, 1, {"gold": 50})["returned"] == 0
    assert t.fire(ME, "a.1", two, 0, {})["why"] == "currency_unread"
    t.write(dict(s, answer="option", option="b", **{"else": "c"}))
    assert t.fire(ME, "a.1", three, 0, shut={1}) == {"returned": 2, "why": "option_not_available", "covered": False,
                                                     "by": "event_rule_else"}
    assert t.fire(ME, "a.1", three, 0, shut={1, 2})["by"] == "ai" and t.fire(ME, "a.1", two, -1)["returned"] == -1


@needs_game
def test_a_rule_in_general_words_does_what_it_says_on_every_event(capsys):
    """Every event whose options take gold, each purse and each option the game may keep from him: a rule of the seat's never
    takes gold it did not say, nor from a purse below the price and what is kept; and the bridge refuses none of it. Counts
    the option keys the bridge does not take."""
    P.warm()
    n = pays = kept = refused_keys = 0
    odd, families = [], {}
    rules = [{"answer": "decline"}] + [{"answer": "pay_up_to", "amount": a, "keep": k} for a, k in
                                       ((0, 0), (5, 0), (10, 100), (150, 7), (1000000, 0), (1000000, 1000000))]
    for ev, _keys in events_of_the_game():
        opts, local = P._options(ev)
        keys = [EP.option_key(o) or "" for o in opts]
        refused_keys += sum(bool(k) and not EventTable.OPTION_KEY.fullmatch(k) for k in keys)
        gold = [P.takes_gold(o, local) for o in opts]
        n += 1
        for rule in rules:
            row = P.choice(ev, rule, 12.0)
            if not any(gold):
                assert row is None
                continue
            if row is None:
                continue
            kept += rule["answer"] == "decline"
            t = EventTable()
            assert t.write({"character_id": ME, "op": "set", "event": ev, **row})["success"], (ev, row)
            if rule["answer"] == "decline":
                families[ev.split(".")[0]] = families.get(ev.split(".")[0], 0) + 1
            need = row.get("amount", 0)
            for purse in {0, need - 1, need, need + 1000}:
                for ai in range(len(opts)):
                    for shut in [()] + [(i,) for i in range(len(opts))] + [(i, j) for i in range(len(opts)) for j in range(i)]:
                        f = t.fire(ME, ev, keys, ai, {"gold": purse}, shut)
                        if f["by"] == "ai" or not gold[f["returned"]]:
                            continue
                        pays += 1
                        cost = P.price(ev, f["returned"], opts[f["returned"]], local, 12.0)
                        if rule["answer"] == "decline" or cost is None or cost > rule["amount"] or purse < cost + rule["keep"]:
                            odd.append((ev, rule, row, purse, f))
    with capsys.disabled():
        print(f"\n{n} events; {kept} hold a decline rule; {refused_keys} option keys the bridge does not take; the rule paid "
              f"{pays} times; families that need more than {P.TABLE_MAX} places: "
              f"{ {k: v for k, v in families.items() if v > P.TABLE_MAX} }")
    assert n > 9000 and kept > 800 and pays > 20 and not odd, odd[:3]


@needs_game
def test_the_fallback_that_takes_gold_is_found_when_it_is_put_back(monkeypatch):
    """The control: with the options that take gold through an effect of the game's not known, a rule pays."""
    ev = next(e for e, _k in events_of_the_game() if P.choice(e, {"answer": "decline"}) and
              any(P.takes_gold(o, P._options(e)[1]) and not SE._PAYS_GOLD.search(FL._flat(o)) for o in P._options(e)[0]))
    opts, local = P._options(ev)
    gold = [P.takes_gold(o, local) for o in opts]
    monkeypatch.setattr(P, "takes_gold", lambda o, loc=(): False)
    monkeypatch.setattr(P, "_CHOICES", {})
    assert any(gold) and P.choice(ev, {"answer": "decline"}) is None


# ── the time a reply takes ───────────────────────────────────────────────────
class SlowGw(TableGw):
    async def write(self, action, params=None):
        if (params or {}).get("op") in ("set", "clear"):
            await asyncio.sleep(0.05)
        return await super().write(action, params)


@needs_game
def test_the_reply_leaves_at_one_time_whatever_the_table_needs(monkeypatch):
    """A family of many guards on a bridge that is slow to take them, and a family the game does not have."""
    monkeypatch.setattr(P, "REPLY_AFTER", 0.5)
    P.warm()
    took = {}

    async def ask(ns):
        SH.reset()
        gw = SlowGw()
        t0 = time.monotonic()
        got = await SE.do_event_rule(gw, {"op": "set", "event": ns + ".*", "answer": "decline"}, ME, {"id": ME})
        took[ns] = time.monotonic() - t0
        assert got["verdict"] == "applied"
        at = len(gw.table.rules)
        while P._TASKS:
            await asyncio.sleep(0.05)
        return at, len(gw.table.rules)
    first = asyncio.run(ask("no_such_family"))
    many = asyncio.run(ask("stress_threshold"))
    assert first == (0, 0) and many[0] < many[1] and many[1] > 15           # it left before the table was written
    assert abs(took["no_such_family"] - took["stress_threshold"]) < 0.15 and min(took.values()) >= 0.5, took


@needs_game
def test_how_long_the_table_takes_to_work_out(capsys):
    """The longest any family takes to be looked up, against the time every reply waits."""
    P.warm()
    worst = {}
    for ns in {e.split(".")[0] for e in SE._EVENT_INDEX[SE.game_dir()]}:
        FL._FILES.clear()
        SH.reset()
        P._CHOICES.clear()
        SH.note_asked(ME, ns + ".*", {"answer": "decline"})
        t0 = time.thread_time()          # its own work, not the machine's load
        P.plan(ME)
        worst[ns] = time.thread_time() - t0
    FL._FILES.clear()
    with capsys.disabled():
        print("\nlongest:", sorted(((round(v, 2), k) for k, v in worst.items()), reverse=True)[:5])
    assert max(worst.values()) < 5
