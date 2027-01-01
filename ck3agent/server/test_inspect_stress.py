"""inspect(subject="health"): stress, its level and the game's stress-relief decisions.

The stress is query_character's `stress` (build_char_profile, the read observe uses). The decision rows are
the bridge's list_decisions_annotated reply in the keys enumerate_decisions_annotated writes (query_handlers.cpp:
name, hash, shown, valid, cost_ok, afford_ok, available, failures, cost; the trailer's count, considered,
partial, budget_ms, eval_errors, valid_only, unmatched) — the shape test_decision_rows_named records.
"""
import re

import pytest

import redesign as R
import ruler_health as RH
import tool_text as TT
from test_inspect_truces_health import CHARS, ME, RAIDER, Gw, game_file, run

DRUNK = "stress_loss_drunkard_decision"
ATHL = "stress_loss_athletic_decision"
IMPR = "stress_loss_improvident_decision"


def _reply(rows, *, unmatched=None, partial=False):
    out = {"action": "list_decisions", "character_id": ME,
           "current": {"gold": 120.5, "piety": 49.31, "prestige": 1080.94},
           "cost_mapping_confidence": "medium", "decisions": rows, "count": len(rows), "considered": len(rows),
           "partial": partial, "budget_ms": 2000, "eval_errors": 0, "valid_only": False}
    if unmatched is not None:
        out["unmatched"] = unmatched
    return out


def _row(name, *, shown, available, failures=()):
    return {"name": name, "hash": abs(hash(name)) % 2**32, "shown": shown, "valid": not failures,
            "cost_ok": True, "afford_ok": True, "available": available, "failures": list(failures), "cost": {}}


def _rows_all_hidden_but(**shown):
    return [_row(n, shown=n in shown, available=shown.get(n, (False, ()))[0], failures=shown.get(n, (False, ()))[1])
            for n in RH.STRESS_DECISIONS]


class StressGw(Gw):
    def __init__(self, decisions=None, stress=None, traits=None, **kw):
        super().__init__(**kw)
        self.decisions = decisions
        self.stress = stress
        self.traits = traits

    async def read(self, action, params=None):
        if action == "list_decisions_annotated":
            self.reads.append((action, dict(params or {})))
            return self.decisions
        out = await super().read(action, params)
        if action == "query_character" and int((params or {}).get("character_id") or ME) == ME:
            if self.stress is not None:
                out["stress"] = self.stress
            if self.traits is not None:
                out["traits"] = self.traits
        return out


def _health(gw, **kw):
    env = run(R.inspect_impl(gw, "health", **kw))
    assert env["ok"] is True, env
    return env["result"]


@pytest.mark.parametrize("stress,level,nxt", [(0, 0, 100), (99, 0, 100), (150, 1, 200), (230, 2, 300),
                                              (310, 3, None), (420, 3, None)])
def test_stress_level_is_stress_over_100_capped_at_3(stress, level, nxt):
    res = _health(StressGw(stress=stress, decisions=_reply(_rows_all_hidden_but())))
    assert res["stress"]["value"] == stress and res["stress"]["level"] == level
    assert res["stress"].get("next_level_at") == nxt


def test_stress_absent_is_not_read_never_zero():
    assert "stress" not in CHARS[ME]
    assert _health(StressGw(decisions=_reply([])))["stress"] == "not read"


def test_the_shown_decisions_carry_the_games_verdict_and_a_do_call():
    rows = _rows_all_hidden_but(**{DRUNK: (True, ()), ATHL: (True, ()), IMPR: (False, ["COOLDOWN"])})
    gw = StressGw(stress=180, decisions=_reply(rows, unmatched=[]))
    sd = _health(gw)["stress_decisions"]
    asked = [p for a, p in gw.reads if a == "list_decisions_annotated"]
    assert asked == [{"character_id": ME, "decisions": list(RH.STRESS_DECISIONS)}]
    by = {r["decision"]: r for r in sd["shown"]}
    assert set(by) == {DRUNK, ATHL, IMPR} and sd["not_shown"] == 11
    assert by[DRUNK]["available"] is None and by[DRUNK]["blocked"] is None and "wait" in by[DRUNK]["not_checked"]
    assert by[DRUNK]["coping_trait"] == "drunkard"
    assert by[DRUNK]["do_call"] == {"tool": "do", "args": {"intent": "take_decision",
                                                           "args": {"decision": DRUNK}}}
    assert by[IMPR]["available"] is False and "COOLDOWN" in by[IMPR]["blocked"]["summary"]
    assert by[ATHL]["available"] is False and "this toolkit does not take" in by[ATHL]["blocked"]["summary"]
    assert "not_reached" not in sd and "unevaluated" not in sd
    assert sd["cooldown_days"] == RH.STRESS_DECISION_COOLDOWN_DAYS
    assert gw.writes == []


def test_a_partial_evaluation_names_what_it_did_not_reach():
    rows = [_row(DRUNK, shown=True, available=True)]
    sd = _health(StressGw(decisions=_reply(rows, unmatched=[], partial=True)))["stress_decisions"]
    assert [r["decision"] for r in sd["shown"]] == [DRUNK]
    assert len(sd["not_reached"]) == 13 and DRUNK not in sd["not_reached"]


@pytest.mark.parametrize("reply", [None, {}, {"error": "bridge_busy"},
                                   {"action": "list_decisions", "decisions": [{"name": DRUNK, "hash": 1}],
                                    "count": 1}])
def test_no_evaluation_falls_back_to_the_coping_traits_unverified(reply):
    traits = [{"id": 1, "name": "drunkard", "category": "coping"}, {"id": 2, "name": "brave",
                                                                    "category": "personality"}]
    sd = _health(StressGw(decisions=reply, traits=traits))["stress_decisions"]
    assert sd["unevaluated"]
    assert [r["decision"] for r in sd["shown"]] == [DRUNK]
    assert sd["shown"][0]["unverified_eligibility"] is True


def test_another_characters_health_reads_no_decisions():
    gw = StressGw(decisions=_reply([]))
    res = _health(gw, character_id=RAIDER)
    assert isinstance(res["stress_decisions"], str)
    assert not [a for a, _ in gw.reads if a == "list_decisions_annotated"]


def test_tool_text_names_stress():
    assert "stress" in TT.INSPECT[TT.INSPECT.index("health:"):TT.INSPECT.index("war_stance:")]


def test_the_stress_decisions_and_their_traits_are_the_games():
    src = game_file("common/decisions/90_minor_decisions.txt")
    found = {}
    for m in re.finditer(r"^(stress_loss_[a-z_]+_decision) = \{", src, re.M):
        block = src[m.end():src.index("\n}", m.end())]
        shown = block[block.index("is_shown"):]
        found[m.group(1)] = re.search(r"has_trait = ([a-z_]+)", shown).group(1)
        assert f"cooldown = {{ days = {RH.STRESS_DECISION_COOLDOWN_DAYS} }}" in block
    assert found == RH.STRESS_DECISIONS


def test_the_bridge_name_table_knows_each_decision():
    from pathlib import Path
    import game_facts
    src = (Path(__file__).resolve().parents[2] / f"bridge/include/game_names_{game_facts.FACTS_FOR.replace('.', '_')}.inc").read_text()
    for name in RH.STRESS_DECISIONS:
        assert f'"{name}"' in src
