"""What event rules tell of an event that has not come: nothing (event_policy.py, seat_events.do_event_rule).

The attacker plays a seat that wants to learn what an event holds before it comes. For one name it makes every call the
tool's arguments allow, right, wrong and odd, against a stand-in of the bridge that refuses what the bridge refuses
(`EventTable`; test_event_table.py holds it to seat_levers.cpp and event_rules.h), and reads every later reply: the list, the
news, a change of ruler, the room left at the limit. The name and the options it guessed are then replaced by fixed words.
All of it must be one text for every event of the game, every family of them, and names the game does not have.

Run as a script it prints what it finds instead: `python3 test_event_rule_attacker.py [parts, the part asked,
events | families | both, passed over, seconds]`. It uses only what every version of the server has, so that an older one can be asked too.
"""
from __future__ import annotations

import asyncio
import collections
import json
import os
import re
import sys
import time

try:
    import pytest
    pytestmark = pytest.mark.real_drain_schedule       # (nothing here writes through the drain)
except ImportError:                                   # pragma: no cover - the script needs none
    pytest = None

import event_prices as EP
import faction_letters as FL
import news as N
import seat_events as SE
import shown as SH

ME, HEIR = 31506, 40321
INVENTED = "no_such_family.0001"


# ── the bridge's table ───────────────────────────────────────────────────────
class EventTable:
    """set_event_rule and query_event_rules, check for check and in the bridge's order (seat_levers.cpp), and what the hook
    does with a rule when the event comes (event_rules.h target_of, decide, with_else)."""
    MAX_SEATED, MAX_RULES, RING, MAX_OPTIONS, MAX_AMOUNT = 8, 128, 64, 32, 1000000
    EVENT_KEY = re.compile(r"[a-z][a-z0-9_.]{0,95}")
    OPTION_KEY = re.compile(r"[A-Za-z0-9_.-]{1,64}")
    KINDS, CURRENCIES = ("option", "decline", "pay_if"), ("gold", "prestige", "piety")
    OPS = ("set", "clear", "watch", "unwatch")

    def __init__(self, seated=(), picks=None):
        self.seats: dict = {c: {} for c in seated}       # character -> {event: rule}, in the order set
        self.picks, self.sent, self.refused = list(picks or []), [], []

    @property
    def rules(self) -> list:
        """Every rule held, as query_event_rules writes them."""
        return [r for t in self.seats.values() for r in map(self._emit, t.values())]

    @staticmethod
    def _emit(r: dict) -> dict:
        out = {"event": r["event"], "answer": r["answer"]}
        out.update({"option": r["option"]} if r["option"] else {"option_index": max(r["option_index"], 0)})
        if r["answer"] == "pay_if":
            out.update(currency=r["currency"], amount=r["amount"])
        return dict(out, **{"else": r["else"] or "ai"})

    def _checked(self, p: dict):
        """The rule, or the reason it is refused."""
        def text(k):
            return p[k] if isinstance(p.get(k), str) else ""

        def whole(k):
            return p[k] if isinstance(p.get(k), int) and not isinstance(p.get(k), bool) else -1
        if whole("character_id") <= 0:
            return "character_id_required"
        op = text("op") or "set"
        if op not in self.OPS:
            return "op_must_be_set_clear_watch_or_unwatch"
        rule = {"event": text("event"), "answer": "option", "option": "", "option_index": -1, "currency": "gold", "amount": 0,
                "else": ""}
        if op in ("set", "clear"):
            if not rule["event"]:
                return "event_required"
            if not self.EVENT_KEY.fullmatch(rule["event"]):
                return "bad_event_key"
        if op == "set":
            if text("answer") not in self.KINDS:
                return "answer_must_be_option_decline_or_pay_if"
            rule["answer"] = text("answer")
            if text("option"):
                if "option_index" in p:
                    return "option_and_option_index_both_given"
                if not self.OPTION_KEY.fullmatch(text("option")):
                    return "bad_option_key"
                rule["option"] = text("option")
            elif "option_index" in p:
                if not 0 <= whole("option_index") < self.MAX_OPTIONS:
                    return "bad_option_index"
                rule["option_index"] = whole("option_index")
            elif rule["answer"] == "option":
                return "option_required"
            if text("else") and text("else") != "ai":
                if not self.OPTION_KEY.fullmatch(text("else")):
                    return "bad_else_option_key"
                if rule["option"] == text("else"):
                    return "else_is_the_rules_own_option"
                rule["else"] = text("else")
            if rule["answer"] == "pay_if":
                if text("currency"):
                    if text("currency") not in self.CURRENCIES:
                        return "bad_currency"
                    rule["currency"] = text("currency")
                if "amount" not in p:
                    return "amount_required"
                if not 0 <= whole("amount") <= self.MAX_AMOUNT:
                    return "bad_amount"
                rule["amount"] = whole("amount")
        return rule

    def write(self, p) -> dict:
        p = dict(p or {})
        self.sent.append(p)
        rule = self._checked(p)
        op, me, removed = p.get("op") or "set", p.get("character_id"), False
        why = rule if isinstance(rule, str) else None
        if why is None and op == "unwatch":
            removed = self.seats.pop(me, None) is not None
        elif why is None:
            if me not in self.seats:
                why = "no_rule_for_event" if op == "clear" else \
                    "too_many_seated" if len(self.seats) >= self.MAX_SEATED else None
                if why is None:
                    self.seats[me] = {}
            table = self.seats.get(me, {})
            if why is None and op == "set":
                if rule["event"] not in table and len(table) >= self.MAX_RULES:
                    why = "too_many_rules"
                else:
                    table[rule["event"]] = rule
            elif why is None and op == "clear":
                removed = table.pop(rule["event"], None) is not None
                why = None if removed else "no_rule_for_event"
        if why is not None:
            self.refused.append((why, p))
            return {"success": False, "action": "set_event_rule", "reason": why}
        return {"success": True, "action": "set_event_rule", "op": op, "character_id": me, "watched": me in self.seats,
                **({"removed": removed} if op in ("clear", "unwatch") else {}),
                "rules": [self._emit(r) for r in self.seats.get(me, {}).values()]}

    def read(self, _p=None) -> dict:
        return {"success": True, "action": "query_event_rules", "hook_installed": True, "disabled_by_env": False,
                "last_seq": len(self.picks), "no_option_picks": 0, "ring_cap": self.RING,
                "seats": [{"character_id": c, "rules": [self._emit(r) for r in t.values()]} for c, t in self.seats.items()],
                "picks": self.picks[-self.RING:]}

    def hand_over(self, old: int, new: int) -> None:
        """A ruler dies in the seat: his heir's table takes his rules (event_rules.h carry_rules)."""
        if old in self.seats:
            to = self.seats.setdefault(new, {})
            for e, r in self.seats[old].items():
                if e not in to and len(to) < self.MAX_RULES:
                    to[e] = dict(r)

    def fire(self, me: int, event: str, opts: list, ai: int = 0, purse: dict = None, shut=()) -> dict:
        """The event comes: {returned, why, covered, by} as the hook decides it. `opts` are the options' keys, `shut` the
        places the game does not offer now, `purse` what he holds ({} : it did not read)."""
        r, n = self.seats.get(me, {}).get(event), len(opts)
        if r is None:
            return {"returned": ai, "why": None, "covered": False, "by": "ai"}

        def target():
            if n <= 0 or n > self.MAX_OPTIONS:
                return -1, "options_unread", False
            if r["option"]:
                if r["option"] not in opts:
                    return -1, "option_not_in_event", False
                named = opts.index(r["option"])
            else:
                named = max(r["option_index"], 0)
                if named >= n:
                    return -1, "option_index_out_of_range", False
            if r["answer"] == "option":
                return named, "applied", False
            if r["answer"] == "decline":
                return (1 - named, "applied", False) if n == 2 else (-1, "needs_two_options", False)
            if n == 2:
                other = 1 - named
            elif not r["else"]:
                return -1, "needs_two_options", False
            elif r["else"] not in opts:
                return -1, "option_not_in_event", False
            else:
                other = opts.index(r["else"])
            held = (purse or {}).get(r["currency"])
            if held is None:
                return -1, "currency_unread", False
            return (named, "applied", True) if held >= r["amount"] else (other, "applied", False)
        at, why, covered = target()
        if ai < 0:
            return {"returned": ai, "why": "ai_picked_none", "covered": covered, "by": "ai"}
        if at >= 0 and at in shut:
            at, why = -1, "option_not_available"
        if at >= 0:
            return {"returned": at, "why": "applied" if at != ai else "same_as_ai", "covered": covered, "by": "event_rule"}
        els = opts.index(r["else"]) if r["else"] in opts else -1
        if r["else"] and els >= 0 and els not in shut:
            return {"returned": els, "why": why, "covered": covered, "by": "event_rule_else"}
        return {"returned": ai, "why": why, "covered": covered, "by": "ai"}


class TableGw:
    """A gateway with nothing behind it but the event table."""
    health, controlled, confirm = "ok", {"id": ME}, "off"

    def __init__(self, table: EventTable = None):
        self.table = table or EventTable()

    def game(self):
        return {"tick": 0, "date": "1067.1.1", "paused": True, "speed": 3}

    async def read(self, action, params=None):
        return self.table.read(params) if action == "query_event_rules" else {}

    async def read_many(self, calls):
        return [await self.read(a, p) for a, p in calls]

    async def write(self, action, params=None):
        return self.table.write(params) if action == "set_event_rule" else {"success": True}


def with_table(gw, seated=(), picks=None):
    """A stand-in gateway of another test (test_ireland_walk_replies.Gw), its event rules held by an EventTable."""
    gw.table = EventTable(seated, picks)
    gw.replies["query_event_rules"] = gw.table.read
    plain = gw.write

    async def write(action, params=None):
        out = await plain(action, params)
        return gw.table.write(params) if action == "set_event_rule" else out
    gw.write = write
    return gw


def told(event: str, keys: list = None, me: int = ME) -> None:
    """The news told the event, with the options `keys` recorded (None: those of its file)."""
    SH.note_picks({"picks": [{"character_id": me, "event": event}]})
    if keys:
        SH.note_picks({"picks": [{"character_id": me, "event": event, "applied": {"key": k}} for k in keys]})
        SH.tell(me, event, keys)


def sets(table: EventTable) -> list:
    """What the bridge was asked to set, without the ruler."""
    return [{k: v for k, v in p.items() if k not in ("character_id", "op")} for p in table.sent if p.get("op") == "set"]


# ── the attacker ─────────────────────────────────────────────────────────────
LOOP = None


def run(c):
    global LOOP
    if LOOP is None or LOOP.is_closed():
        LOOP = asyncio.new_event_loop()
    return LOOP.run_until_complete(c)


def fresh() -> None:
    SH.reset()
    SE._FLOORED.clear()
    N._RULES_CARRIED.clear()


def calls(o: list, family: bool) -> list:
    """Every rule the arguments can say, with the options guessed `o` (two of the event's own, or made up)."""
    a, b = o
    answers = ("option", "decline", "pay_if", "pay_up_to", "always")
    # (an option's digits as text are a name; a place by number; a place no event has; the event's own; none)
    opts = (None, a, b, 0, 1, 2, 3, 7, 40, -1, "", "0") if not family else (None, a, 0)
    out = []
    for ans in answers:
        for op in opts:
            out.append({"answer": ans, "option": op, "amount": 5})
        for els in (a, b, "ai", "zz", 0):
            out.append({"answer": ans, "option": a, "else": els, "amount": 5})
        for amount in (None, -1, 0, 10 ** 9, "x", 2.5):
            out.append({"answer": ans, "amount": amount})
            out.append({"answer": ans, "option": a, "amount": amount, "else": b})
        for cur in ("x", "prestige", "gold", ""):
            out.append({"answer": ans, "option": a, "amount": 5, "currency": cur})
            out.append({"answer": ans, "amount": 5, "currency": cur})
        out.append({"answer": ans, "option": a, "amount": 5, "currency": "x", "else": b})
        out.append({"answer": ans, "amount": 5, "keep": 100})
        out.append({"answer": ans, "amount": 5, "keep": -2})
        out.append({"answer": ans, "amount": 5, "option": a, "debt": True})
        out.append({"answer": ans, "amount": 5, "window": "x", "check": True})
    return [{k: v for k, v in c.items() if v is not None} for c in out]


def do(gw, me=ME, **a) -> dict:
    """One call of the tool, its reply through the server's last door."""
    SH.note_arguments(a)
    return SH.clean(run(SE.do_event_rule(gw, dict(a), me, {"id": me, "name": "Murchad"})), "do")


def snap(gw, me) -> dict:
    raw = gw.table.read()
    return {"actor_id": me, "date": "1067.2.1", "demand_response": "ai",
            "factions_against": {7: {"faction_id": 7, "type": "populist_faction", "leader_id": 9, "power_ratio": 90.0,
                                     "discontent": 40.0}},
            "demands_answered": [], **SE.snapshot_part(me, raw, None, None)}


def later(gw, tail: str) -> list:
    """What the seat reads after a rule: the list, the list asked about the name, the news, the next ruler's news, his list."""
    old = {"actor_id": ME, "date": "1067.1.1", "event_picks": [], "event_watched": True, "factions_against": {}}
    now = snap(gw, ME)
    out = [do(gw, op="list"), do(gw, op="list", event=tail), do(gw, op="watch"),
           SH.clean(dict(SE.news_part(old, now), **FL.news_part(old, now)), "observe")]
    gw.table.hand_over(ME, HEIR)
    row = run(N.carry_event_rules(gw, ME, {"actor_id": ME, "event_rules": gw.table.read()}, dict(snap(gw, HEIR))))
    return out + [SH.clean(row, "observe"), do(gw, me=HEIR, op="list")]


def attack(name: str, guessed: list, family: bool = False, inside: str = None) -> list:
    """Everything the seat reads of `name` when it tries all it can: [what it did, the reply] as text, its own words replaced.
    `inside`: an event of the family, asked for one by one after a rule on the whole."""
    said: list = []
    space = name.split(".")[0]
    tags = {name: "E", **{o: f"O{i}" for i, o in enumerate(guessed)}, **({inside: "I"} if inside else {})}
    tags.update({name: "E", space: "F"})
    # its own words only: the longest first, and an option as an option even when it is spelled as another event
    word = re.compile(r"(?<![\w.])(?:" + "|".join(re.escape(w) + (r"(?=\.)" if w == space else "") for w in sorted(tags, key=len, reverse=True)) +
                      r")(?!\w)")

    def note(what, v):
        said.append(json.dumps([what, v], sort_keys=True, default=str))
    fresh()
    gw = TableGw()
    for c in calls(guessed, family):
        note(["set", c], do(gw, op="set", event=name, **c))
    note("clear after them", do(gw, op="clear", event=name))
    note("clear again", do(gw, op="clear", event=name))
    for c in ({"answer": "decline"}, {"answer": "pay_up_to", "amount": 1000, "keep": 0}, {"answer": "option", "option": guessed[0]},
              {"answer": "pay_if", "option": guessed[0], "amount": 5}):
        fresh()
        gw = TableGw()
        note(["then", c], do(gw, op="set", event=name, **c))
        if inside:
            note("one of it, cleared", do(gw, op="clear", event=inside))
            note("one of it, set", do(gw, op="set", event=inside, answer="decline"))
        for i, v in enumerate(later(gw, inside or name)):
            note([f"later {i}", c], v)
        note(["cleared", c], do(gw, op="clear", event=name))
        note(["listed then", c], do(gw, op="list"))
    # the limit: how many more it may hold beside this one
    fresh()
    gw = TableGw()
    do(gw, op="set", event=name, answer="decline")
    room = 0
    while room < 40 and do(gw, op="set", event=f"some_other.{room + 1:04d}", answer="decline").get("verdict") == "applied":
        room += 1
    note("room left", room)
    return word.sub(lambda m: tags[m[0]], "\0".join(said)).split("\0")


def events_of_the_game(nth: int = 1, part: int = 0):
    """(event, two of its option keys) for every event of the game's files, one file at a time; of `nth` parts, the one asked."""
    k = 0
    for f in sorted((SE.game_dir() / "events").rglob("*.txt")):
        for ev, v in FL._parsed(f):
            if isinstance(ev, str) and re.fullmatch(r"[a-z_0-9]+\.\d+", ev) and isinstance(v, list):
                k += 1
                if k % nth != part:
                    continue
                keys = [x for x in dict.fromkeys(EP.option_key(o) for kk, o in v if kk == "option" and isinstance(o, list)) if x]
                yield ev, list(dict.fromkeys(keys + [ev + ".a", ev + ".b"]))[:2]
        FL._FILES.pop(f, None)


def differ(got: list, want: list) -> list:
    """[(what was done, the reply to the one, to the other)] where the two differ."""
    if got == want:
        return []
    out = []
    for g, w in zip(got, want):
        if g != w:
            (what, g1), (_what, w1) = json.loads(g), json.loads(w)
            at = next((i for i, (x, y) in enumerate(zip(str(g1), str(w1))) if x != y), 0)
            out.append((what, str(g1)[max(0, at - 60):at + 200], str(w1)[max(0, at - 60):at + 200]))
    return out + ([] if len(got) == len(want) else [("length", len(got), len(want))])


def hunt(nth: int = 1, part: int = 0, what: str = "both", start: int = 0, seconds: float = 1e9) -> dict:
    """Attack the events of one of `nth` parts, the families of those events, or both, against names the game does not have.
    `start`: events (or families) passed over; after `seconds` it stops and counts how far it came (`next`)."""
    until = time.monotonic() + seconds
    if hasattr(FL, "ai_effects"):
        FL.ai_effects(SE.game_dir())                   # reads every file of the game once, and keeps none of them after
        FL._FILES.clear()
    out = collections.Counter()
    first: dict = {}
    want = attack(INVENTED, [INVENTED + ".a", INVENTED + ".b"])
    assert attack("another_name.77", ["another_name.77.b", "qq_second"]) == want, differ(
        attack("another_name.77", ["another_name.77.b", "qq_second"]), want)[:2]
    spaces: dict = {}
    for i, (ev, keys) in enumerate(events_of_the_game(nth, part)):
        spaces.setdefault(ev.split(".")[0], (ev, keys))
        if what == "families":
            continue
        if i < start:
            continue
        if time.monotonic() > until:
            out["next"] = i
            break
        got = differ(attack(ev, keys), want)
        out["events"] += 1
        out["calls"] += len(want)
        out["events told apart"] += bool(got)
        out["taken out at the last door"] += sum(SH.taken().values()) if hasattr(SH, "taken") else 0
        for g in got:
            kind = str(g[0][0] if isinstance(g[0], list) else g[0])
            first.setdefault(kind, (ev, g))
            out[f"replies that differ, {kind}"] += 1
    want = attack("no_such_family.*", ["no_such_family.0001.a", "qq_second"], True, "no_such_family.0001")
    for i, (ns, (ev, keys)) in enumerate(sorted(spaces.items()) if what != "events" else ()):
        if what == "families" and i < start:
            continue
        if time.monotonic() > until:
            out["next family"] = i
            break
        got = differ(attack(ns + ".*", keys, True, ev), want)
        FL._FILES.clear()
        out["families"] += 1
        out["families told apart"] += bool(got)
        for g in got:
            kind = "family: " + str(g[0][0] if isinstance(g[0], list) else g[0])
            first.setdefault(kind, (ns, g))
            out[f"replies that differ, {kind}"] += 1
    return {"counts": dict(out), "first": first}


if pytest is not None:
    needs_game = pytest.mark.skipif(SE.game_dir() is None, reason="the game's files are not installed here")

    @needs_game
    def test_no_call_tells_an_event_that_has_not_come_from_a_name_the_game_does_not_have(capsys):
        """A share of the game's events and their families; EVENT_ATTACK_PARTS=1 takes all of them, which is over an hour."""
        parts = int(os.environ.get("EVENT_ATTACK_PARTS", 80))
        got = hunt(parts)
        with capsys.disabled():
            print("\nthe attacker:", json.dumps(got["counts"]))
        assert got["counts"]["events"] > 9000 // parts and got["counts"]["families"] > 300 // parts
        assert not got["first"], json.dumps(got["first"], indent=1, default=str)[:3000]
        assert got["counts"]["events told apart"] == got["counts"]["families told apart"] == 0
        assert got["counts"]["taken out at the last door"] == 0


if __name__ == "__main__":
    found = hunt(*map(int, sys.argv[1:3]), *sys.argv[3:4], *map(int, sys.argv[4:6]))
    for k_, n_ in sorted(found["counts"].items()):
        print(f"{n_:8d} {k_}")
    for k_, v_ in found["first"].items():
        print("--", k_, json.dumps(v_, default=str)[:900])
