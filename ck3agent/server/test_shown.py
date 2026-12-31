"""Nothing the game's script files hold beside a window reaches a reply (shown.py).

The walk takes every event option and every decision of the installed game and builds what the seat could be told of it
once it met the event or saw the decision taken. It does so twice: from the files as they are, and from the files with
every hidden block emptied, every condition made one word and every weight made one number. A reply that differs
between the two holds something no window shows. The same check is run with the filter taken out, and must find leaks:
a check that cannot fail tells nothing.

The files are read one at a time and dropped again: parsed whole, all of them together are too large to keep.
"""
from __future__ import annotations

import asyncio
import json
import re

import pytest

import event_prices as EP
import faction_letters as FL
import seat_events as SE
import shown as SH
from parity_reads import undisclosed
from test_event_rule_attacker import EventTable, TableGw, do

ME = 31506
GAME = SE.game_dir()
needs_game = pytest.mark.skipif(GAME is None, reason="the game's files are not installed here")

#: What no window shows, by the game's own words for it
HIDDEN = {"hidden_effect", "hidden_effect_new_object"}
CONDITIONS = {"trigger", "limit", "alternative_limit", "ai_potential", "is_valid", "is_shown"}
WEIGHTS = {"ai_chance", "ai_will_do", "weight_multiplier", "ai_value_modifier"}


def run(c):
    return asyncio.run(c)


def blinded(node: list) -> list:
    """A parsed file without what no window shows: hidden blocks empty, conditions and weights a fixed word."""
    out = []
    for k, v in node:
        if k in HIDDEN:
            out.append((k, []))
        elif k in CONDITIONS and isinstance(v, list):
            out.append((k, [("always", "yes")]))
        elif k in WEIGHTS:
            out.append((k, [("base", "1")] if isinstance(v, list) else "1"))
        elif k == "random_list" and isinstance(v, list):
            out.append((k, [("1", blinded(x)) if isinstance(x, list) else (kk, x) for kk, x in v]))
        elif isinstance(v, list):
            out.append((k, blinded(v)))
        else:
            out.append((k, v))
    return out


class Files:
    """The parsed files as the server reads them, whole or blinded, the events' one at a time."""

    def __init__(self, monkeypatch):
        self.mp, self.read, self.blind, self.kept = monkeypatch, FL._parsed, {}, {}
        self.effects = {False: dict(EP._scripted_effects() or {})}
        self.effects[True] = {k: blinded(v) for k, v in self.effects[False].items()}
        self.use(False)

    def _tree(self, path, blind: bool):
        if not blind:
            return self.read(path)
        if path not in self.blind:
            self.blind[path] = blinded(self.read(path))
        return self.blind[path]

    def use(self, blind: bool) -> None:
        self.mp.setattr(FL, "_parsed", lambda path: self._tree(path, blind))
        self.mp.setattr(EP, "_SCRIPTED_EFFECTS", self.effects[blind])

    def events(self, only=None):
        """({event: [option keys]}) of each file of the game's events in turn; the file is dropped after."""
        for f in sorted((GAME / "events").rglob("*.txt")):
            self.use(False)
            here = {}
            for k, v in self.read(f):
                if isinstance(k, str) and re.fullmatch(r"[a-z_0-9]+\.\d+", k) and isinstance(v, list):
                    keys = [EP.option_key(o) for kk, o in v if kk == "option" and isinstance(o, list)]
                    if keys and (only is None or k.split(".")[0] in only):
                        SE._EVENT_CACHE[k] = (True, str(f.relative_to(GAME)))
                        here[k] = keys
            if here:
                yield here
            self.blind.pop(f, None)
            FL._FILES.pop(f, None)


@pytest.fixture
def files(monkeypatch):
    SH.reset()
    yield Files(monkeypatch)
    SH.reset()


def met_rows(event: str, keys: list) -> list:
    """What the seat is told of an event it met: the answered row for each option taken, and the event as shown."""
    named = [k for k in keys if k]
    out = []
    for i, k in enumerate(named):
        SH.reset()
        p = {"seq": 1, "date": "1067.1.1", "character_id": ME, "event": event, "options": named,
             "ai_pick": {"index": 0, "key": named[0]}, "applied": {"index": i, "key": k}, "rule": None, "gold": 100.0}
        out.append(SH.clean(SE.pick_row(p)))
        out.append(SH.clean(SH.event_shown(ME, event, named)))
    return out


def player_decisions() -> list:
    """Every decision but those the game shows to its own AI alone. Of these nothing at all is told, which their
    conditions decide, so they are judged by themselves (test_shown_sources)."""
    return [d for d in sorted(EP.decision_keys()) if not EP.no_player_sees(
        next(v for k, v in FL._parsed(EP.decision_file(d)) if k == d and isinstance(v, list)))]


def decision_rows(key: str) -> list:
    SH.reset()
    row = {"date": "1067.1.1", "what": "decision", "key": key}
    SE.decision_row_price(row, {"actor_id": ME})
    return [SH.clean(row), SH.clean({"effects_shown": SH.decision_shown(key)})]


def judge(leaks: dict, name: str, whole, blind, keys=()) -> None:
    if whole != blind:
        leaks.setdefault("moves with what is hidden", []).append(name)
    text = json.dumps(whole, ensure_ascii=False, default=str)
    # some options are named after a sister event: the key is told as it is, and names no more than that
    own = {name} | {m[0] for k in keys if k for m in SH.EVENT_ID.findall(k)}
    if {m[0] for m in SH.EVENT_ID.findall(text) if SH._is_event(m[0])} - own:
        leaks.setdefault("names an event not met", []).append(name)
    if any(f'"{k}"' in text for k in SH.CLOSED_KEYS):
        leaks.setdefault("a key that is closed", []).append(name)
    if re.search(r"[<>]=? ?-?\d|\bscope:|\w = \{|\w = (yes|no)\b", text):
        leaks.setdefault("script text", []).append(name)


def walk(files, decisions, only=None) -> tuple:
    """({what leaked: [where]}, events walked, options walked)."""
    leaks: dict = {}
    n = o = 0
    for here in files.events(only):
        n, o = n + len(here), o + sum(map(len, here.values()))
        whole = {e: met_rows(e, k) for e, k in here.items()}
        files.use(True)
        for e, k in here.items():
            judge(leaks, e, whole[e], met_rows(e, k), k)
    for d in decisions:
        files.use(False)
        whole = decision_rows(d)
        files.use(True)
        judge(leaks, d, whole, decision_rows(d))
    files.use(False)
    return leaks, n, o


@needs_game
def test_no_option_and_no_decision_tells_what_its_window_does_not(files):
    # which options this server never takes for the seat is read from the conditions (FL.window_shut, in place here): no
    # row and no offered call moves with it
    decisions = player_decisions()
    leaks, n, o = walk(files, decisions)
    assert n > 8000 and o > 20000 and len(decisions) > 300, (n, o, len(decisions))
    assert leaks == {}, {k: (len(v), v[:5]) for k, v in leaks.items()}


@needs_game
def test_the_walk_finds_the_leaks_when_the_filter_is_out(files, monkeypatch, capsys):
    """The control: the same walk, over a few families, with the filter's functions passing everything through."""
    # (_branch is a running number, different at every read: left out, or every row would count as moved)
    monkeypatch.setattr(SH, "effect_rows", lambda rows, traits=False: [{k: v for k, v in dict(r, on=r.get("where")).items()
                                                                        if k != "_branch"} for r in rows or []])
    monkeypatch.setattr(SH, "options", lambda event, recorded, applied=None, me=None: list(recorded or []))
    monkeypatch.setattr(SH, "clean", lambda v, reply="": v)
    leaks, n, _o = walk(files, ["isolate_family_decision", "commission_epic_decision", "borrow_from_holy_order_decision"],
                        {"epidemic_events", "health", "stewardship_duty", "feast_default", "stress_threshold"})
    with capsys.disabled():
        print("\nthe filter taken out,", n, "events:", {k: len(v) for k, v in leaks.items()})
    assert len(leaks.get("moves with what is hidden", [])) > 20
    assert leaks.get("script text") and leaks.get("names an event not met")
    assert "isolate_family_decision" in leaks["moves with what is hidden"]


# ── a rule on an event not met (what every call tells: test_event_rule_attacker.py) ──
def rule(event: str, answer="decline", **kw) -> dict:
    return do(TableGw(EventTable()), op="set", event=event, answer=answer, **kw)


@needs_game
def test_the_claim_letter_says_no_price():
    for a in ({"answer": "decline"}, {"answer": "pay_up_to", "amount": 10}):
        for e in SH.CLAIM_LETTERS:
            SH.reset()
            got = rule(e, **a)
            assert got["verdict"] == "applied"
            text = json.dumps(got)
            assert not re.search(r"learning|40 -|x 3|\d{2,} gold", text.replace("up to 10 gold", "")), text


def test_the_rules_held_are_said_as_the_seat_set_them_and_pass_to_his_heir():
    SH.reset()
    SH.note_asked(ME, "a.0001", {"answer": "option", "option": "a.0001.z"})
    SH.note_asked(ME, "guarded.*", {"answer": "decline"})
    SH.note_asked(ME, "a.0001", {"answer": "decline"})
    want = [{"event": "a.0001", "answer": "decline"}, {"event": "guarded.*", "answer": "decline"}]
    assert SH.rules(ME) == want and SH.rule_on(ME, "guarded.0002") == ("guarded.*", {"answer": "decline"})
    SH.inherit(ME, 77)
    assert SH.rules(77) == want
    assert SH.forget_asked(77, "guarded.*") and not SH.forget_asked(77, "guarded.*")
    SH.inherit(ME, 77)                          # a rule cleared since does not come back
    assert SH.rules(77) == want[:1]


def came_row(event: str) -> dict:
    """The news row of an event that came, as it leaves the server: each event of the same words under one name."""
    return SH.clean(undisclosed(SE.pick_row({"character_id": ME, "event": event, "options": ["x", "y"], "applied": {"key": "x"}})))


@needs_game
def test_an_event_worded_as_another_is_answered_alike_until_the_name_told_came():
    """stewardship_duty.4015 and .4016 are one window: the seat is told the first name, and the second stays a name it was
    never told, so nothing says that the two are one."""
    def text(e, **a):
        return json.dumps(rule(e, **a)).replace(e, "E")
    alike = {k: text("no_such_family.0001", **a) for k, a in (("p", {}), ("o", {"answer": "option", "option": "x"}))}
    for came in (None, "stewardship_duty.4015", "stewardship_duty.4016"):
        SH.reset()
        if came:
            row = came_row(came)
            assert row["event"] == "stewardship_duty.4015" and "options" not in row and "applied" not in row
        assert text("stewardship_duty.4016") == alike["p"], came
        assert text("stewardship_duty.4016", answer="option", option="x") == alike["o"], came
        SH.forget_asked(ME, "stewardship_duty.4016")
        told = rule("stewardship_duty.4015")
        assert (told["verdict"] == "rejected" and "option_not_for_a_player" in json.dumps(told)) is bool(came), came


@needs_game
def test_which_of_two_events_in_the_same_words_came_is_not_told_by_a_rule():
    """A rule on either name, and the row of either event: one row."""
    for on in ("stewardship_duty.4015", "stewardship_duty.4016", "stewardship_duty.*"):
        rows = set()
        for came in ("stewardship_duty.4015", "stewardship_duty.4016"):
            SH.reset()
            rule(on)
            rows.add(json.dumps(came_row(came)))
        assert len(rows) == 1, (on, rows)


@needs_game
def test_the_window_of_an_event_that_came_names_the_trait_it_gives(files):
    """A trait an option gives is printed by its window; the rows of a decision or an event that has not come say none."""
    named = 0
    for here in files.events({"stress_threshold", "health"}):
        for e, keys in here.items():
            if SH.met(ME, e):
                continue
            assert SH.event_shown(ME, e) is None
            SH.note_picks({"picks": [{"character_id": ME, "event": e, "applied": {"key": keys[0]}}]})
            for rows in (SH.event_shown(ME, e, keys) or {"options": {}})["options"].values():
                named += sum(1 for r in rows if r["effect"] == "add_trait" and r.get("trait"))
    assert named > 5


# ── the door ──────────────────────────────────────────────────────────────────
def test_the_door_takes_out_closed_keys_and_unmet_names():
    SH.reset()
    SH.note_picks({"picks": [{"character_id": ME, "event": "bishop.2002", "applied": {"key": "bishop.2002.a"}}]})
    SH.note_arguments({"args": {"event": "stress_threshold.*", "note": "health.6200"}})
    out = SH.clean({"ai_would_pick": "x",
                    "row": [{"ai_score": 1, "say": "bishop.2002 then epidemic_events.0100, health.6200"}],
                    "epidemic_events.0101": 1, "date": "1066.09.15", "file": "a.txt", "n": 1.25})
    assert out == {"row": [{"say": f"bishop.2002 then {SH.UNNAMED}, health.6200"}], SH.UNNAMED: 1,
                   "date": "1066.09.15", "file": "a.txt", "n": 1.25}


def test_a_tools_reply_passes_the_door(monkeypatch):
    """The call path itself: a closed key and an event not met do not leave the server; with the door open they do."""
    from test_player_view_gate import _server
    SH.reset()
    call, ran = _server(monkeypatch, {"ok": True, "result": {"fires": "x", "say": "epidemic_events.0100"}})
    got = json.dumps(call("discover", {"what": "notes"}))
    assert ran and "fires" not in got and "epidemic_events.0100" not in got and SH.UNNAMED in got
    monkeypatch.setattr(SH, "clean", lambda v, reply="": v)
    assert "epidemic_events.0100" in json.dumps(call("discover", {"what": "notes"}))


def test_a_condition_the_game_words_in_the_wrong_voice_is_said_of_whom_it_means():
    # the reply of 27 December to court_interaction on a man a befriend was running on
    raw = "You are already Scheming against you(BUG: can_target_character_with_scheme missing perspective)"
    out = SH.clean({"blocked": {"summary": f"the game refuses it: {raw}; and another line"}}, "do")
    assert out["blocked"]["summary"] == f"the game refuses it: {SH.SCHEMING_ALREADY}; and another line"
    assert SH.clean({"a": "He is a prisoner (BUG: is_imprisoned missing perspective)"}) == {"a": "He is a prisoner"}
    same = {"a": "You are already scheming against Conchobar", "b": "a (small) thing"}
    assert SH.clean(same) == same                        # CONTROL: the game's words without the note are left as they are
