"""What a reply says of a thing is what was read of it: a flag means what its name says, a hidden decision tells only that,
a sum is read by its interaction's own rule, a change of culture names who made it only where a record does, a cancelled
scheme names its wait and an army's way its fee."""
from __future__ import annotations

import asyncio
import re

import pytest

import army_orders as A
import news
import program_text as T
import redesign as R
import seat_events as SE
import test_army_orders as TA
import test_plan_war_precheck as PW
import test_scheme_routes as TS


def run(c):
    return asyncio.run(c)


# ── a war's row and the allies of its target ─────────────────────────────────

def _war(alliances, **kw):
    theirs = {"own_military_strength": 900, "total_callable_strength": 900 + 400 * len(alliances or []),
              **({"alliances": alliances} if alliances is not None else {})}
    mine = {"own_military_strength": 1700, "total_callable_strength": 1700, "alliances": []}
    gw = PW._base(query_character=PW._people(PW.DUKE, {PW.DUKE: (PW.KING, PW.KING)}),
                  query_conquest_targets=PW._conquest_county(PW.TARGET),
                  query_cb_validity_strict=PW._strict(PW._strict_row("make_tributary_cb", True)),
                  query_cbs_for_target=PW._cbs(PW._cbs_row("make_tributary_cb", True)),
                  query_alliances=lambda p: mine if p.get("character_id") == PW.DUKE else theirs)
    return run(R.plan_war_impl(gw, character_id=0, **kw))["result"]


ALLY = {"ally_id": 555, "military_strength": 400}


def test_ally_free_is_said_of_the_target_s_own_allies():
    (free,), (allied,), (unread,) = (_war(x)["targets"] for x in ([], [ALLY], None))
    assert free["ally_free"] is True and "his_allies" not in free
    assert allied["ally_free"] is False and allied["his_allies"] == {"count": 1, "rows": [{"id": 555, "strength": 400}]}
    assert unread["ally_free"] is None


def test_the_argument_leaves_out_who_has_allies_and_counts_him():
    got = _war([ALLY], ally_free_only=True)
    assert got["targets"] == [] and got["left_out_for_allies"]["count"] == 1
    assert got["empty_reason"]["fix"]["retry_with"] == {"ally_free_only": False}
    # CONTROL: it leaves nobody else out, and by default nobody
    assert len(_war([], ally_free_only=True)["targets"]) == 1 and "left_out_for_allies" not in _war([ALLY])


# ── a decision the game does not show ────────────────────────────────────────

HIDDEN = {"name": "visit_local_shrine_decision", "hash": 7, "shown": False, "valid": True, "available": False, "can_afford": False,
          "cost": {"gold": 350.0}, "failures": [{"key": "x"}]}


def test_a_decision_not_shown_says_only_that():
    assert R.hidden_decision(HIDDEN) == {"name": HIDDEN["name"], "hash": 7, "shown": False, "available": False}
    blocked = R._decision_row(dict(HIDDEN))["blocked"]
    assert "does not show it" in str(blocked) and "350" not in str(blocked) and "afford" not in str(blocked)


# ── what a sum means hangs on the interaction ────────────────────────────────

@pytest.mark.parametrize("name,total,says,never", [
    ("gift_interaction", "-25.00", "above 0 is a yes", "chance"),
    ("revoke_title_interaction", "-25.00", "chance in 100", "above 0"),
    (None, "-25.00", "sum is -25", ("chance", "above 0")),
    ("gift_interaction", "12.00", "sum is 12", ("chance", "above 0")),          # a refusal the rule does not explain
])
def test_a_refusal_s_sum_is_read_by_its_own_rule(name, total, says, never):
    row = {"status": "rejected", "detail": f"ai_accept {total}: Will refuse", **({"action_name": name} if name else {})}
    said = T.at_the_door("query_intent_results", {"results": [row]})["results"][0]["detail"]
    assert says in said and all(x not in said for x in ([never] if isinstance(never, str) else never)), said


# ── who changed the culture ──────────────────────────────────────────────────

CONVERT = "convert_to_local_culture_decision"


def _culture(acted=None, own=False):
    news.reset()
    prev, snap = ({"actor_id": 9, "date": f"1070.0{m}.01", "culture": c} for m, c in ((1, "norse"), (3, "irish")))
    if own:
        news.note_act(9, "1070.02.01", f"take_decision {CONVERT}", cost_known=True, prestige=-300.0)
    (row,) = [x for x in news._prestige_causes(prev, snap, {"ai_acted": acted or []}) if "culture changed" in x["what"]]
    news.reset()
    return row


def test_a_culture_s_change_is_laid_to_who_made_it():
    his = {"what": "decision", "key": CONVERT, "date": "1070.02.02"}
    assert "you took" in _culture(own=True)["what"] and _culture(own=True)["counted_in"] == "your_acts"
    assert "the game's AI took" in _culture([his])["what"] and "expected" not in _culture([{**his, "price": {"prestige": 300}}])
    nobody = _culture([{**his, "key": "pet_dog_decision"}])
    assert "not read" in nobody["what"] and "AI" not in nobody["what"] and "expected" not in nobody


def test_an_own_decision_is_noted_by_its_name():
    class Gw:
        def game(self):
            return {"date": "1070.02.01"}

        async def read(self, action, params=None):
            return {"id": 9, "gold": 10.0, "prestige": 50.0, "piety": 0.0}
    news.reset()
    run(R._note_own_spend(Gw(), "take_decision", {"decision": CONVERT}, {"id": 9, "gold": 10.0, "prestige": 350.0, "piety": 0.0}, {}))
    assert news._ACTS[9][-1]["what"] == f"take_decision {CONVERT}"
    news.reset()


# ── a mistyped decision's name ───────────────────────────────────────────────

def test_the_nearest_name_is_one_the_seat_was_told(monkeypatch):
    monkeypatch.setattr(SE, "_ep_decision_keys", lambda: frozenset({CONVERT, "secret_rite_decision"}))
    monkeypatch.setattr(SE, "DECISIONS_NAMED", {CONVERT})

    async def nothing(*a, **k):
        return {}
    gw = type("Gw", (), {"health": "ok", "game": lambda s: {}, "read": nothing, "write": nothing})()

    def near(key):
        return run(SE.do_ai_veto(gw, {"op": "set", "what": "decision", "keys": [key]}, 9, {"id": 9}))["result"]["nearest"][key]
    assert near("secret_rite_decisio") is None and near(CONVERT[:-9]) == CONVERT
    SE.DECISIONS_NAMED.add("secret_rite_decision")
    assert near("secret_rite_decisio") == "secret_rite_decision"


# ── a scheme's wait, an army's fee ───────────────────────────────────────────

def test_a_cancel_names_the_wait_before_and_after():
    mine = {"schemes": [TS.MINE]}
    gw = TS._Gateway(TS.DONE, {"schemes": []}, schemes_before=mine)
    env = TS._do(gw, action="cancel", scheme_id=152, check=True)
    assert gw.writes == [] and env["result"]["sent"] is False and "2 months" in env["result"]["wait"]
    env = TS._do(TS._Gateway(TS.DONE, {"schemes": []}, schemes_before=mine), action="cancel", scheme_id=152)
    assert env["verdict"] == "applied" and "2 months" in env["result"]["wait"]
    assert "10 years" in R.scheme_wait({"type": "murder"}) and "no wait" in R.scheme_wait({"type": "sway"})
    assert "not read" in R.scheme_wait({"type": "another"})


def test_check_on_a_start_sends_nothing():
    gw = TS._Gateway(TS.DONE)
    env = TS._do(gw, action="start", scheme="murder", target_id=TS.TARGET, check=True)
    assert gw.writes == [] and env["blocked"]["fix"]["rejected_fields"] == ["check"]


@pytest.mark.parametrize("check", [True, False])
def test_a_move_says_what_the_sea_costs_and_that_the_way_is_not_read(check):
    class Gw:
        health = "ok"

        def game(self):
            return {}

        async def write(self, action, params):
            return {"success": True, "check": params["check"]}
    env = run(A.do_army(Gw(), {"action": "move", "army_id": 7, "province_id": 1830, "check": check}, TA.ME, TA.actor(), environ=TA.ON))
    said = env["result"]["embarking"]
    assert "1 for every 100 men" in said and "25% dearer" in said and "is not read" in said


def test_the_ways_of_the_files_are_the_ones_said():
    root = SE.game_dir()
    if root is None:
        pytest.skip("the game's files are not on this host")
    for t, wait in R.SCHEME_COOLDOWNS.items():
        text = (root / f"common/schemes/scheme_types/{t}_scheme.txt").read_text(encoding="utf-8-sig")
        got = re.search(r"^\tcooldown = \{ (\w+) = (\d+) \}", text, re.M)
        assert (f"{got.group(2)} {got.group(1)}" if got else None) == wait, t
    fleet = (root / "common/defines/00_defines.txt").read_text(encoding="utf-8-sig")
    assert re.search(r"EMBARK_GOLD_COST_PER_HUNDRED = 1\b", fleet) and "GOLD_COST_MAINTENANCE_MULT = 0.25" in fleet \
        and "ATTRITION_AFTER_DAYS = 30" in fleet
    files = "".join(p.read_text(encoding="utf-8-sig") for p in sorted((root / "common/character_interactions").glob("*.txt")))
    maybe = {m.group(1) for m in re.finditer(r"^(\w+) = \{(.*?)^\}", files, re.M | re.S)
             if re.search(r"^\s*ai_maybe = yes", m.group(2), re.M)}
    import parity_reads as P
    assert T.AI_MAYBE == maybe & P.OPEN_INTERACTIONS


# ── the game's rules, with their other branches ──────────────────────────────

def test_a_grant_to_who_may_head_the_faith_is_left_to_the_game():
    def guard(**him):
        class Gw:
            async def read(self, action, params=None):
                return {"id": 9, "liege_id": 0, "top_liege_id": 9, "faith": "catholic"} if params["character_id"] == 9 else \
                    {"id": 50, "has_realm": True, "liege_id": 50, "top_liege_id": 50, "faith": "catholic", **him}
        return run(R._grant_guard(Gw(), 9, 50))
    assert guard() is None
    for other in ({"faith": "insular_celtic"}, {"liege_id": 60, "top_liege_id": 60}):          # CONTROL
        assert guard(**other)["raw_reason"] == "grant_recipient_not_in_realm"
    assert any("stands to inherit" in x for x in R.GRANT_NOT_CHECKED)


def test_no_text_sends_the_seat_to_a_closed_act():
    import ai_terms
    import ruler_health
    assert "embrace_english" not in str(R.PARITY_RETIRED_INTENTS)
    named = {w for t in R.PARITY_RETIRED_INTENTS.values() for w in re.findall(r"\w+_decision\b", t)} - {"take_decision"}
    assert "convert_to_local_culture_decision" in named and not [d for d in named if ai_terms.closed_decision(d)]
    assert "this toolkit does not send" in R.ALLY_HOUSE_NOTE and "flagellant" in ruler_health.STRESS_DECISIONS_SOURCE


@pytest.mark.parametrize("shown,gate", [(False, "decision_not_shown"), (True, "cannot_afford")])
def test_a_refused_take_of_a_hidden_decision_says_only_that(monkeypatch, shown, gate):
    async def refused(gw, **kw):
        return {"ok": False, "verdict": "rejected", "actor": {"id": 9}, "result": {"raw": {"reason": "cannot afford decision"}},
                "blocked": R.why_blocked("cannot_afford", summary="x")}

    class Gw(TS._Gateway):
        async def read(self, action, params=None):
            return {"valid_only": False, "considered": 1, "decisions": [dict(HIDDEN, shown=shown)]} \
                if action == "list_decisions_annotated" else {}
    monkeypatch.setattr(R, "_do_impl", refused)
    env = run(R.do_impl(Gw(), intent="take_decision", args={"decision": "visit_local_shrine_decision"}))
    assert env["blocked"]["gate"] == gate
    if not shown:
        assert "afford" not in str(env) and "350" not in str(env)
