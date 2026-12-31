"""`retry` of a refusal: "never" is kept for what the game's own rule shuts for good. Every gate is walked from the code."""
from __future__ import annotations

import ast
import asyncio
import json
from pathlib import Path

import pytest

import event_twins as ET
import mcp_server as M
import parity_reads as P
import redesign as R

HERE = Path(R.__file__).parent
ME = 31762
#: The two the game's rule shuts for good: a dead man stays dead; no one becomes a man's descendant
FOR_GOOD = {"character_dead", "target_not_own_descendant"}
#: Names of the gates that said "never" and rest on the moment, an argument or a read
WAS_NEVER = ("mint_cost_unverified", "unbounded_eval_refused", "missing_required_argument", "decision_unavailable", "engine_refused",
             "missing_innovation", "council_seat_vacant", "war_not_found", "bridge_fault", "unmapped_refusal")


def test_every_gate_that_does_not_say_retry_has_its_row():
    shut = {g for g, m in R.GATE_TABLE.items() if not m["retryable"]}
    assert shut <= set(R.GATE_RETRY), sorted(shut - set(R.GATE_RETRY))
    assert set(R.GATE_RETRY) <= set(R.GATE_TABLE), sorted(set(R.GATE_RETRY) - set(R.GATE_TABLE))


def test_never_is_said_by_two_gates_and_by_no_other():
    said = {g for g in R.GATE_TABLE if R.why_blocked(g)["retry"] == R.RETRY_NEVER}
    assert said == FOR_GOOD
    for raw, g in R.RAW_REASON_TO_GATE.items():
        assert (R.map_raw_reason(raw)["retry"] == R.RETRY_NEVER) is (g in FOR_GOOD), raw


def test_no_code_writes_never_beside_the_table():
    """Enumerated from the source: the word is a constant, used in the table alone."""
    uses = []
    for f in sorted(HERE.glob("*.py")):
        if f.name.startswith("test_"):
            continue
        for n in ast.walk(ast.parse(f.read_text())):
            if isinstance(n, ast.Dict):
                uses += [(f.name, n.lineno) for k, v in zip(n.keys, n.values)
                         if isinstance(k, ast.Constant) and k.value == "retry" and isinstance(v, ast.Constant) and v.value == "never"]
            if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and n.value.value == "never":
                uses.append((f.name, n.lineno, ast.unparse(n.targets[0])))
    assert [u[2:] for u in uses] == [("RETRY_NEVER",)], uses


def test_not_possible_is_said_only_of_what_this_toolkit_keeps_shut():
    for g in R.GATE_TABLE:
        b = R.why_blocked(g)
        if b.get("next") == R.NOT_POSSIBLE:
            assert R.GATE_RETRY[g] == R.RETRY_CLOSED, g
    assert "for this character" not in R.NOT_POSSIBLE and "not by the game" in R.NOT_POSSIBLE


@pytest.mark.parametrize("gate", WAS_NEVER)
def test_a_refusal_that_can_pass_does_not_close_the_door(gate):
    b = R.why_blocked(gate)
    assert b["retry"] != R.RETRY_NEVER and b.get("next") != R.NOT_POSSIBLE


def test_an_unread_price_asks_for_the_act_again():
    b = R.why_blocked("mint_cost_unverified", summary="the game's price for k_ireland could not be read (x); the mint was not sent")
    assert b["retry"] == "now" and b["retryable"] is True and b["next"].startswith("send it again")


def test_decisions_without_names_say_what_to_send():
    class Gw:
        health = "ok"

        def game(self):
            return {}
    env = asyncio.run(R._do_enumerate(Gw(), "decisions", ME, [], {"id": ME}))
    b = env["blocked"]
    assert b["gate"] == "unbounded_eval_refused" and b["retry"] == R.RETRY_ARGS and "candidates=" in b["next"]


def test_a_refusal_after_a_lost_read_keeps_no_word_of_a_shut_door():
    token = M._FAILED.set(["query_character"])
    try:
        raw = M._say_unread({"ok": False, "blocked": R.why_blocked("speed_registered")}, ["query_character"])
    finally:
        M._FAILED.reset(token)
    assert raw["blocked"]["retry"] == "now" and "next" not in raw["blocked"]


def test_a_rule_refused_for_a_twin_does_not_say_that_there_is_one():
    twin = ET.GROUPS[0].split()[0]
    assert ET.is_twin(twin)
    for f in ("event_twins.py", "seat_events.py", "shown.py", "faction_letters.py"):
        for n in ast.walk(ast.parse((HERE / f).read_text())):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and "same words" in n.value:
                assert n.value.lstrip()[:1].isupper() or "\n" in n.value or "`" in n.value or len(n.value) > 300, (f, n.lineno, n.value)
    assert not any(w in ET.SAME_WORDS for w in ("another", "same", "apart", "either", "two"))


def test_no_sentence_gives_the_days_an_ai_takes_to_answer():
    for f in sorted(HERE.glob("*.py")):
        if f.name.startswith("test_"):
            continue
        tree = ast.parse(f.read_text())
        docs = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                and n.body and isinstance(n.body[0], ast.Expr)}
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
                assert "4-9 days" not in n.value and "one to three days" not in n.value, (f.name, n.lineno)
    levers = HERE.parent / "knowledge/levers.md"
    if levers.is_file():                 # the levers sheet does not ship
        assert "4-9" not in levers.read_text()
    assert json.dumps(P.SCRUBBED)


def test_a_condition_the_game_asks_of_ai_rulers_alone_is_not_told():
    env = {"verdict": "rejected", "blocked": {"gate": "engine_refused", "raw_reason": "ai_no_valid_target"}}
    R._explain_interaction_refusal(env, R.CONVERT_AT_WAR)
    said = json.dumps(env)
    assert "why is not told" in said and not any(w in said for w in ("zeal", "fervor", "unreformed", "a player"))


def test_what_time_or_another_target_can_change_is_retryable():
    """The word and the flag say one thing: a refusal of the game's that rests on the moment is no closed door."""
    session = {"owned_by_other", "not_in_roster", "not_owned_by_session", "actor_not_claimed", "no_ruler_bound", "realm_unresolved",
               "heir_outside_realm", "ownership_divergence", "ai_controller_unbound", "ai_path_no_target"}
    state = {g for g, w in R.GATE_RETRY.items() if w == R.RETRY_STATE} - session
    assert "cb_invalid_for_target" in state and "engine_refused" in state
    for g in state:
        b = R.why_blocked(g)
        assert b["retryable"] is True and b["severity"] != "invalid", g


def test_a_refusal_that_may_be_the_price_or_a_condition_is_not_called_the_price():
    for raw in ("not_allowed_or_unaffordable", "rejected_or_unaffordable"):
        b = R.map_raw_reason(raw)
        assert b["gate"] == "engine_refused" and "which is not told" in b["note"]
