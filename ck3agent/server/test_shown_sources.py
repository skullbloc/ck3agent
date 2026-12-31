"""Every source serves only what a window shows: the last door (shown.clean) finds nothing to take out.

The door knows closed keys, event ids and script text by shape; it cannot know text of an unknown shape. So the sources
are held by two proofs, over every event, decision, interaction letter, casus belli and law of the installed game:

* the replies built from the files pass the door and nothing is taken out (shown.taken() stays empty);
* the replies are the same, byte for byte, from files whose hidden blocks are emptied and whose conditions, weights
  and AI blocks are blinded: no word, count, order or notice hangs on what is hidden.

Each has a control that puts one leak back and must see it. One kind is walked at a time and its parsed files dropped.
Activities, schemes, titles and council work are not read from the files here: their words stand in this server's code,
and are read there.
"""
from __future__ import annotations

import ast
import gc
import json
import re
from pathlib import Path

import pytest

import declare_gates as DG
import event_prices as EP
import faction_letters as FL
import news as N
import redesign as R
import seat_events as SE
import shown as SH
from test_shown import CONDITIONS, GAME, HIDDEN, ME, WEIGHTS, blinded, decision_rows, met_rows, needs_game, player_decisions

AI_BLOCKS = {"ai_potential", "ai_accept", "ai_targets", "ai_target_quick_trigger", "ai_score", "ai_score_mult",
             "ai_frequency", "ai_recipients", "ai_maybe", "ai_min_reply_days", "ai_max_reply_days", "ai"}
#: Caches of event_prices that are built from parsed files
CACHES = ("_LETTERS", "_LAWS", "_CB_BODIES", "_EFFECT_TEXT", "_MODIFIERS", "_ON_ACTIONS")


def letters_only(node: list, effects) -> list:
    """A hidden block with nothing left but what sends a letter: that the letter came, the seat sees."""
    out = []
    for k, v in node:
        if k == "trigger_event" or (k in effects and v == "yes"):
            out.append((k, v))
        elif isinstance(v, list):
            out.append((k, letters_only(v, effects)))
    return out


def blind_tree(node: list, effects=None, top=True) -> list:
    """The file with its hidden blocks emptied (with `effects`, but for the letters sent), conditions and weights one word,
    AI blocks gone. At the `top` of a file stand names (a decision may be named ai_...), not AI blocks."""
    out = []
    if ("hide_effects", "yes") in node:              # a modifier whose tooltip does not say what it does
        return [("hide_effects", "yes")]
    for k, v in node:
        if not top and (k in AI_BLOCKS or str(k).startswith("ai_") and k not in WEIGHTS and k not in EP._SCRIPTED_EFFECTS):
            continue
        if k in HIDDEN and isinstance(v, list):
            out.append((k, letters_only(v, effects) if effects else []))
        elif isinstance(v, list) and k not in CONDITIONS and k not in WEIGHTS and k != "random_list":
            out.append((k, blind_tree(v, effects, False)))
        else:
            out.extend(blinded([(k, v)]))
    return out


class Kind:
    """The files of one kind as the server reads them, whole or blinded; forget() drops them."""

    def __init__(self, monkeypatch):
        self.mp, self.read, self.trees = monkeypatch, FL._parsed, {}
        self.effects = {False: dict(EP._scripted_effects() or {})}
        self.blind()
        self.use(False)

    def blind(self, letters=False) -> None:
        self.letters = self.effects[False] if letters else None
        self.effects[True] = {k: blind_tree(v, self.letters, False) for k, v in self.effects[False].items()}

    def _tree(self, path, blind):
        if not blind:
            return self.read(path)
        if path not in self.trees:
            self.trees[path] = blind_tree(self.read(path), self.letters)
        return self.trees[path]

    def use(self, blind: bool) -> None:
        self.mp.setattr(FL, "_parsed", lambda path: self._tree(path, blind))
        self.mp.setattr(EP, "_SCRIPTED_EFFECTS", self.effects[blind])
        for name in CACHES:
            getattr(EP, name).clear()

    def forget(self) -> None:
        self.trees.clear()
        FL._FILES.clear()
        for name in CACHES:
            getattr(EP, name).clear()
        gc.collect()


@pytest.fixture
def kind(monkeypatch):
    SH.reset()
    k = Kind(monkeypatch)
    yield k
    k.forget()
    SH.reset()


# ── the replies of each kind ──────────────────────────────────────────────────
def say(name: str, reply) -> str:
    """The reply as it leaves the server, through the door, as bytes."""
    return json.dumps(SH.clean(reply, name), ensure_ascii=False, default=str)


def events(kind, only=None):
    """(name, build) of each event of each file in turn; the file is dropped after."""
    for f in sorted((GAME / "events").rglob("*.txt")):
        rel = str(f.relative_to(GAME))
        for k, v in kind.read(f):
            if isinstance(k, str) and re.fullmatch(r"[a-z_0-9]+\.\d+", k) and isinstance(v, list) \
                    and (only is None or k.split(".")[0] in only):
                keys = [EP.option_key(o) for kk, o in v if kk == "option" and isinstance(o, list)]
                if any(keys):
                    SE._EVENT_CACHE[k] = (True, rel)
                    yield k, lambda k=k, keys=keys: event_replies(k, keys)
        kind.trees.pop(f, None)
        FL._FILES.pop(f, None)


def event_replies(event: str, keys: list) -> list:
    out = met_rows(event, keys)                    # each reset forgets what was met and counted: counted below
    SH.note_picks({"picks": [{"character_id": ME, "event": event, "applied": {"key": k}} for k in keys if k]})
    for k in keys:
        SH.options(event, keys, k, ME)              # each option was taken once, as in the rows above
    out.append(SH.rule_reply(ME, event))
    for k in [k for k in keys if k]:
        out.append({"gives": EP.option_gold_given(event, k, 10.0), "may_move_gold": EP.option_gold(event, k),
                    "prestige": SH.option_moves(event, k, "add_prestige"), "piety": SH.option_moves(event, k, "add_piety")})
    return out


def decisions(_kind, only=None):
    for d in player_decisions():
        if only is None or d in only:
            yield d, lambda d=d: decision_rows(d) + [{"unasked": EP.decision_unasked(d)}]


def interactions(_kind, only=None):
    """Every letter an interaction's file names: the purse's rows for it."""
    text = "".join(f.read_text(encoding="utf-8-sig", errors="replace")
                   for f in sorted((GAME / "common" / "character_interactions").glob("*.txt")))
    for e in sorted(set(re.findall(r"\b(?:trigger_event|id)\s*=\s*([a-z][a-z_0-9]*\.\d+)", text))):
        if only is None or e in only:
            yield e, lambda e=e: letter_replies(e)


def letter_replies(event: str) -> list:
    SH.note_picks({"picks": [{"character_id": ME, "event": event}]})
    li = EP.interaction_letter(event) or {}
    out = []
    for c in ("gold", "prestige", "piety"):
        out.append(N.letter_rows({"date": "1067.1.1"}, {"date": "1067.2.1", "actor_id": ME},
                                 {"events_answered": [{"event": event, "date": "1067.1.9", "applied": "x"}]}, c))
        out += [EP.letter_charge(event, c, s["interaction"]) for s in li.get("senders") or [li] if s]
    return out


def wars(kind, only=None):
    names = [k for f in sorted((GAME / "common" / "casus_belli_types").glob("*.txt")) for k, v in kind.read(f)
             if isinstance(k, str) and isinstance(v, list)]
    for cb in names:
        if only is None or cb in only:
            yield cb, lambda cb=cb: [DG.outcome_from_files(cb), DG.outcome_price(cb)] + [
                N.war_end_prestige({"_cb": cb, "my_side": s, "outcome": o})
                for s in ("attacker", "defender") for o in ("attacker_victory", "white_peace", "defender_victory")] + (
                [R.loss_price(cb)] + [R.peace_prices(cb, s, ["we_win", "white_peace", "we_yield"])
                                            for s in ("attacker", "defender")] if cb in R.PEACE_PRICE else [])


def laws(kind, only=None):
    names = [k for f in sorted((GAME / "common" / "laws").glob("*.txt")) for k, v in kind.read(f)
             if isinstance(k, str) and isinstance(v, list)]
    assert names and all(EP.law_pass_cost(n) is not None for n in names), "a law's price is not found"
    for law in dict.fromkeys(names):
        if only is None or law in only:
            yield law, lambda law=law: [EP.law_pass_cost(law), N.law_row(
                law, {"date": "1067.1.1"}, {"date": "1067.2.1", "actor_id": ME})]


KINDS = {"event": (events, 8000), "decision": (decisions, 300), "interaction": (interactions, 100), "casus belli": (wars, 90),
         "law": (laws, 50)}


def walk(kind, name: str, only=None) -> tuple:
    """(walked, {what the door took out}, [what differs from the blinded files])."""
    taken, moved, n = {}, [], 0
    todo = []
    if name == "interaction":
        kind.blind(letters=True)

    def both(rows):
        whole = {}
        for blind in (False, True):
            kind.use(blind)
            for key, build in rows:
                SH.reset()
                got = [say(key, r) for r in build()]
                if not blind:
                    whole[key] = got
                    taken.update(SH.taken())
                elif got != whole[key]:
                    moved.append((key, next(((a, b) for a, b in zip(whole[key], got) if a != b), "rows")))
        kind.use(False)
    for key, build in KINDS[name][0](kind, only):
        n += 1
        todo.append((key, build))
        if name != "event":
            continue                                 # one kind's files are few: walked at once
        both(todo)
        todo = []
    both(todo)
    kind.forget()
    return n, taken, moved


@needs_game
@pytest.mark.parametrize("name", sorted(KINDS))
def test_the_door_finds_nothing_and_nothing_moves_with_what_is_hidden(kind, monkeypatch, name):
    # met_rows and decision_rows pass the door themselves: here it is counted, not worked
    counted = []
    door = SH.clean
    monkeypatch.setattr(SH, "clean", lambda v, reply="": (lambda out: (counted.append(SH.taken()), out)[1])(door(v, reply)))
    n, taken, moved = walk(kind, name)
    counted = [c for c in counted if c]
    print(f"{name}: {n} walked, taken out by the door: {sum(taken.values()) + sum(sum(c.values()) for c in counted)}, "
          f"differing from the blinded files: {len(moved)}")
    assert n >= KINDS[name][1], (name, n)
    assert not taken and not counted, (name, len(taken) or len(counted), list(taken.items())[:5] or counted[:3])
    assert not moved, (name, len(moved), moved[:3])


# ── the controls: one source put back ─────────────────────────────────────────
@needs_game
def test_the_door_counts_a_source_put_back(kind, monkeypatch):
    """The price of a letter told with its file and scope, as it once was: the count rises."""
    monkeypatch.setitem(EP.SERVED, "law", EP.SERVED["law"] + ("basis",))
    real = EP.served
    monkeypatch.setattr(EP, "served", lambda k, row: real(k, dict(row, basis="common/laws/00_realm_laws.txt scope:x")
                                                          if k == "law" else row))
    _n, taken, _moved = walk(kind, "law")
    print("control, a law's price told with its file:", len(taken), "taken out, such as", next(iter(taken), None))
    assert len(taken) > 0


@needs_game
def test_the_door_counts_a_decisions_event_put_back(kind, monkeypatch, caplog):
    monkeypatch.setattr(SH, "effect_rows", lambda rows, traits=False: [{"effect": r["effect"], "value": r.get("value")} for r in rows or []])
    SH.reset()
    say("control", {"effects": SH.decision_shown("commission_epic_decision")})
    print("control, a decision's event put back:", SH.taken())
    assert any(re.fullmatch(r"[a-z_]+\.\d+", what) for _r, what in SH.taken()), SH.taken()
    assert "left out of the reply control" in caplog.text


@needs_game
def test_a_notice_that_hangs_on_a_hidden_block_is_seen(kind, monkeypatch):
    """`what is not told is left out`, said only where the file hides something: no word of it is script, and the door
    lets it pass; the comparison does not."""
    real = SH.decision_shown

    def noticed(key):
        rows = real(key)
        f = EP.decision_file(key)
        body = next((v for k, v in FL._parsed(f) if k == key), [])
        hides = any(k in HIDDEN and v for k, v in FL._walk(body))
        return rows + ([{"effect": "the rest is left out", "on": "you"}] if hides else [])
    monkeypatch.setattr(SH, "decision_shown", noticed)
    n, taken, moved = walk(kind, "decision")
    print("control, a notice that hangs on a hidden block:", len(moved), "of", n, "decisions differ, such as", moved[:1])
    assert not taken and moved, (n, len(moved))


# ── the words of this server's own code: activities, schemes, titles, council work and the rest ────────────
#: Sentences that name script and are this server's own keys to the files, never served
OWN_KEYS = re.compile(r"\A(?:common/[a-z_/]+|scope:[a-z_]+|\d\d_[a-z_]+\.txt|scope:cb_prestige_factor|"
                      r"\.local/share/Steam/steamapps/common/Crusader Kings III/game|"
                      r"unread: not found in common/modifiers|lists no event or effect in common/on_action.*|"
                      r" \(the early era's maximum\), rounded up to 5 \(01_dynamic_values\.txt\))\Z", re.S)


def sentences(path: Path) -> list:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
            and n.body and isinstance(n.body[0], ast.Expr)}
    return [(f"{path.name}:{n.lineno}", n.value) for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]


@needs_game
def test_a_decision_only_the_games_ai_sees_is_told_nothing_of():
    only_ai = sorted(EP.decision_keys() - set(player_decisions()))
    assert only_ai == [
        "ai_enshrine_artifact_decision", "ai_movement_petition_change_laws_decision", "ai_remove_capital_household_decision",
        "ai_remove_capital_villages_decision", "ai_remove_enshrined_artifact_decision", "gdp_oust_from_trade_post_decision",
        "pam_proclaim_crusade_age_tenet_decision"]
    for d in only_ai:
        row = {"what": "decision", "key": d}
        SE.decision_row_price(row, {})
        assert row == {"what": "decision", "key": d, "price_unknown": EP.DECISION_NO_WINDOW} and not EP.decision_unasked(d)


def test_no_sentence_of_this_server_holds_script():
    here = Path(__file__).parent
    said = [x for f in sorted(here.glob("*.py")) if not f.name.startswith(("test_", "conftest")) and f.name != "shown.py"
            for x in sentences(f)]
    bad = [(at, s[:90]) for at, s in said if SH.SCRIPT_TEXT.search(s) and not OWN_KEYS.match(s)]
    assert len(said) > 10000 and not bad, bad
    # nor an event he may not have met (event_twins holds the server's own list of names)
    named = [(at, m[0]) for at, s in said if " " in s.strip() and not at.startswith("event_twins.py")
             for m in SH.EVENT_ID.finditer(s) if SH._is_event(m[1])]
    assert not named, named
    # nor do the tool list and the notes: the few they speak of go by a plain name
    import mcp_server as M
    import notes as N
    doc = N.load()
    told = [json.dumps(M.registered_tool_definitions())] + [
        n["text"] for n in [*doc["notes"], *(n for s in doc["sets"].values() for n in s["add"])]]
    assert [m[0] for s in told for m in SH.EVENT_ID.finditer(s) if SH._is_event(m[1])] == []
    assert not any("stress_threshold" in s or "court_chaplain_task" in s for s in told)
    assert sum("claim_letter" in s for s in told) >= 2
    # the control: a sentence as it stood here
    assert SH.SCRIPT_TEXT.search("the game's ducal_conquest_cb cost (00_conquest.txt)")


def test_a_met_event_worded_as_another_keeps_its_name_and_its_option_keys():
    SH.reset()
    row = SE.pick_row({"date": "1067.1.1", "character_id": ME, "event": "stewardship_duty.4016", "rule": None,
                       "options": ["stewardship_duty.4015.a"], "applied": {"index": 0, "key": "stewardship_duty.4015.a"}})
    got = SH.clean(row, "observe")
    assert got["options"] == ["stewardship_duty.4015.a"] and SH.UNNAMED not in json.dumps(got) and not SH.taken()
    # an option named after a sister event leaves as it is, or no rule could name it
    SH.reset()
    assert SH.options("a_family.4012", ["a_family.4011.a"], "a_family.4011.a", ME) and not SH.taken()
    assert SH.clean({"option": "stewardship_duty.4011.a"}, "do") == {"option": SH.UNNAMED}
    SH.reset()


def test_the_shipped_notes_hold_no_script():
    here = Path(__file__).parent
    texts = [n["text"] for n in json.loads((here / "notes.json").read_text())["notes"]]
    assert texts and not [t for t in texts if SH.SCRIPT_TEXT.search(t)]


def test_what_the_door_takes_is_counted_and_logged_and_never_said(caplog):
    SH.reset()
    out = SH.clean({"ai_score": 3, "why": "as 00_x_values.txt says, scope:actor has_trait = yes"}, "observe")
    assert out == {"why": f"as {SH.SCRIPT_LEFT_OUT} says, {SH.SCRIPT_LEFT_OUT} {SH.SCRIPT_LEFT_OUT}"}
    assert SH.taken() == {("observe", "ai_score"): 1, ("observe", "00_x_values.txt"): 1, ("observe", "scope:actor"): 1,
                          ("observe", "has_trait = yes"): 1}
    assert caplog.text.count("left out of the reply observe") == 4
    assert SH.clean({"text": "scope:x"}, "note_read") == {"text": "scope:x"}      # his own words
    SH.reset()


@pytest.mark.parametrize("text", ["munster.1066.ck3", "autosave_1.1066", "x1.250", "v1.180", "0.1234", "d_munster.1066",
                                  "1066.9.15", "1.18.3.1", "health_events.txt", "gold = 5", "k_ireland"])
@needs_game
def test_the_door_leaves_what_is_no_script_alone(text):
    SH.reset()
    assert SH.clean({"a": text}, "observe") == {"a": text} and not SH.taken()
