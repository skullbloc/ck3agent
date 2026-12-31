"""plan_war's empty_reason names what actually excluded the rows.

The evaluator's two empty plans (eval_b_play, both clock modes) answered
`empty_reason.gate: "target_allied"`, "allied/truced ... re-check next reign",
while the excluded rows said otherwise. The fixtures are those rows verbatim
(gate, raw_reason, summary), built through the same mappers plan_war uses.
"""
import redesign as R


def _row(name, blocked):
    return {"target_name": name, "blocked": blocked}


# 12037: holder_not_independent (unmapped then) + claim_not_pressed
EXCLUDED_12037 = [
    _row("Ælfgar", R.map_raw_reason("holder_not_independent", summary="holder_not_independent")),
    _row("Comgal", R.map_raw_reason("claim_not_pressed", summary="claim_not_pressed")),
]

def test_holder_not_independent_is_a_typed_gate_with_words():
    b = R.map_raw_reason("holder_not_independent")
    assert b["gate"] == "target_not_independent", b
    assert "vassal" in b["why"], b


def test_12037_names_claim_not_pressed_and_every_gate_with_its_count():
    e = R.plan_war_empty_reason(EXCLUDED_12037)
    assert e["gate"] == "claim_not_pressed", e
    assert e["measured"]["by_gate"] == {"target_not_independent": 1, "claim_not_pressed": 1}, e
    assert e["measured"]["excluded"] == 2
    assert "1 of 2" in e["summary"] and "target_not_independent x1" in e["summary"], e["summary"]
    assert "allied/truced" not in e["summary"]
    assert "fix" not in e                     # no plan_war parameter admits these rows


def test_the_commonest_gate_wins_and_rows_left_out_name_the_argument():
    rows = [_row("a", R.why_blocked("target_allied", summary="he is your ally")),
            _row("b", R.why_blocked("target_allied", summary="he is your ally")),
            _row("c", R.map_raw_reason("claim_not_pressed"))]
    e = R.plan_war_empty_reason(rows)
    assert e["gate"] == "target_allied" and "2 of 3" in e["summary"], e
    assert "ally_free_only" not in str(e)             # your own allies: no argument lists a war on them
    e = R.plan_war_empty_reason(rows, left_out=2)
    assert e["gate"] == "no_valid_targets" and "2 row(s) left out" in e["summary"], e
    assert e["fix"] == {"retry_with": {"ally_free_only": False}}


def test_nothing_enumerated_is_still_no_valid_targets():
    assert R.plan_war_empty_reason([])["gate"] == "no_valid_targets"


def test_plan_war_impl_uses_it():
    """The one place: plan_war_impl builds empty_reason by this function."""
    import inspect
    src = inspect.getsource(R.plan_war_impl)
    assert "plan_war_empty_reason(excluded" in src
    assert "allied/truced/non-declarable" not in inspect.getsource(R)
