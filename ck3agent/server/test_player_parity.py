"""Player parity: no information a player would not see, no granted resources or outcomes,
no console-like effects. Each refusal is enforced at the seat's entry point (the MCP tool's
implementation) and named here; native-AI steering is not touched.

Faith, culture and doctrine: the setters (set_character_faith, set_character_culture,
set_doctrine) had no cost and no gate. The intents are gone from the schema; a call by
name is refused, nothing sent, the game's own route named. convert_culture with no culture
is the costed decision convert_to_local_culture_decision through take_decision.
"""
import asyncio
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))

import redesign as R  # noqa: E402
import tools as T  # noqa: E402
from test_do_write_actor import Gw, ME  # noqa: E402


def run(c):
    return asyncio.run(c)


SETTERS = ("set_character_faith", "set_character_culture", "set_doctrine")


@pytest.mark.parametrize("intent,args", [
    ("convert_faith", {"faith": "catholic"}),
    ("convert_faith", {"faith_id": 3}),
    ("set_doctrine", {"doctrine": "doctrine_pluralism_righteous"}),
    ("convert_culture", {"culture": "english"}),
    ("convert_culture", {"culture_id": 12}),
])
def test_a_setter_intent_is_refused_and_nothing_is_sent(intent, args):
    gw = Gw()
    env = run(R.do_impl(gw, intent=intent, args=args))
    assert env["ok"] is False and env["blocked"]["gate"] == "not_a_player_action", env
    assert "Nothing was sent" in env["blocked"]["summary"]
    assert gw.writes == []


def test_the_refusals_name_the_games_own_route():
    assert "take_decision" in R.PARITY_RETIRED_INTENTS["convert_faith"]
    assert "faith view" in R.PARITY_RETIRED_INTENTS["set_doctrine"]
    assert R.CULTURE_DECISION in R.PARITY_RETIRED_INTENTS["convert_culture"]


def test_convert_culture_with_no_culture_is_the_costed_decision():
    gw = Gw()
    env = run(R.do_impl(gw, intent="convert_culture", args={}))
    sends = [w for w in gw.writes if w[0] not in ("script_action",)]
    assert sends and sends[0][0] == "send_decision", gw.writes
    assert R.CULTURE_DECISION in str(sends[0][1]), sends[0]
    assert env["routed"]["to"]["args"]["decision"] == R.CULTURE_DECISION
    assert not any(a in SETTERS for a, _ in gw.writes)


def test_the_setters_are_not_offered_and_resolve_to_nothing():
    for i in R.PARITY_RETIRED_INTENTS:
        assert i not in R.INTENTS and i not in R.INTENT_TO_ACT
    for p in ({"type": "faith", "faith": "catholic"}, {"type": "faith", "doctrine": "x"},
              {"type": "culture", "culture": "english"}):
        assert T.resolve_act(dict(p, actor_id=ME)) is None


def test_no_toolkit_module_names_a_setter_as_a_bridge_action():
    """Census of the toolkit's sources: no write of the three setters (fail open on a
    renamed send: a string anywhere other than a comment counts)."""
    import re
    here = os.path.dirname(__file__)
    hits = []
    for f in sorted(os.listdir(here)):
        if not f.endswith(".py") or f.startswith("test_"):
            continue
        src = open(os.path.join(here, f), encoding="utf-8").read()
        for n in SETTERS:
            for m in re.finditer(r'write\([^)]*"%s"' % n, src):
                hits.append((f, n, m.start()))
            if re.search(r'return\s+"%s"' % n, src):
                hits.append((f, n, "return"))
    assert hits == []


# ── session control / add: a session binds its ruler or the holder of his title ────────────

RULER, HEIR, OTHER, TITLE = 501, 502, 777, 9001


class SessGw:
    """A seat whose session is 'S1'; the bridge state names its primary; the ruler may be dead
    and his primary title held by the heir."""

    def __init__(self, held=RULER, ruler_alive=True, holder=HEIR):
        self.writes, self.reads = [], []
        self.health = {"ok": True}
        self.held, self.ruler_alive, self.holder = held, ruler_alive, holder
        self.state = type("S", (), {"_client": type("C", (), {"session_id": "S1"})()})()

    async def read(self, action, params=None):
        self.reads.append((action, dict(params or {})))
        if action == "get_bridge_state":
            return {"sessions": [{"session_id": "S1", "primary_character_id": self.held}]}
        if action == "query_character":
            cid = (params or {}).get("character_id")
            if cid == RULER:
                return {"id": RULER, "alive": self.ruler_alive, "primary_title_id": TITLE}
            return {"id": cid, "alive": True}
        if action == "query_title_hierarchy":
            return {"title": {"holder_id": self.holder}}
        return {}

    async def write(self, action, params=None):
        self.writes.append((action, dict(params or {})))
        return {"success": True, "controlled_primary": (params or {}).get("character_id"), "added": True,
                "claimed_character_ids": [(params or {}).get("character_id")]}

    def game(self):
        return {"tick": 1, "date": "1066.9.15"}


@pytest.fixture
def task_run(monkeypatch):
    monkeypatch.delenv(R.CAMPAIGN_MODE_ENV, raising=False)
    monkeypatch.delenv("CK3_AGENT_CHARACTER_ID", raising=False)


def _sess(gw, action, cid):
    return run(R.session_impl(gw, action=action, character_id=cid))


def test_a_task_run_refuses_add_and_sends_nothing(task_run):
    gw = SessGw()
    env = _sess(gw, "add", OTHER)
    assert env["blocked"]["gate"] == "not_a_player_action" and gw.writes == [], env
    assert R.CAMPAIGN_MODE_ENV in env["blocked"]["summary"]


def test_a_task_run_refuses_control_of_another_living_rulers_character(task_run):
    gw = SessGw()
    env = _sess(gw, "control", OTHER)
    assert env["blocked"]["gate"] == "not_a_player_action" and gw.writes == [], env
    assert env["blocked"]["measured"]["held"] == RULER


def test_a_task_run_rebinds_its_own_ruler(task_run):
    gw = SessGw()
    env = _sess(gw, "control", RULER)
    assert env.get("verdict") == "applied" and gw.writes[0][0] == "set_controlled_character", env


def test_after_a_succession_only_the_games_player_heir_is_bound(task_run):
    gw = SessGw(ruler_alive=False)
    env = _sess(gw, "control", OTHER)
    assert env["blocked"]["measured"]["player_heir"] == HEIR and gw.writes == [], env
    env = _sess(gw, "control", HEIR)
    assert env.get("verdict") == "applied" and gw.writes[0][1]["character_id"] == HEIR, env


def test_with_nothing_held_the_declared_ruler_and_his_heir_are_the_allowed(task_run, monkeypatch):
    monkeypatch.setenv("CK3_AGENT_CHARACTER_ID", str(RULER))
    gw = SessGw(held=0, ruler_alive=False)
    assert _sess(gw, "control", OTHER)["blocked"]["gate"] == "not_a_player_action"
    assert _sess(gw, "control", HEIR).get("verdict") == "applied"


def test_the_campaign_mode_is_explicit_and_keeps_add_and_control(monkeypatch):
    monkeypatch.setenv(R.CAMPAIGN_MODE_ENV, "1")
    gw = SessGw()
    assert _sess(gw, "add", OTHER).get("blocked") is None
    assert _sess(gw, "control", OTHER).get("blocked") is None
    assert [w[0] for w in gw.writes] == ["set_controlled_character"] * 2
    monkeypatch.setenv(R.CAMPAIGN_MODE_ENV, "yes")
    assert not R.campaign_mode(), "only 1 opts in; anything else is one ruler"


def test_a_first_pick_with_nothing_held_and_nothing_declared_is_the_players_choice(task_run):
    gw = SessGw(held=0)
    assert _sess(gw, "control", OTHER).get("verdict") == "applied"
    assert _sess(SessGw(held=0), "add", OTHER)["blocked"]["gate"] == "not_a_player_action"


# ── hidden reads: schemes, hooks, another's mind, threats, death band ──────────────────────────

import parity_reads as PR  # noqa: E402

SECRET = {"scheme_id": 1, "type": "murder", "is_secret": True, "exposed": False}
EXPOSED = {"scheme_id": 2, "type": "murder", "is_secret": True, "exposed": True}
OPEN = {"scheme_id": 3, "type": "sway", "is_secret": False, "exposed": False}


def test_incoming_schemes_show_only_the_discovered_ones():
    raw = {"character_id": RULER, "incoming_schemes": [SECRET, EXPOSED, OPEN], "count": 3,
           "dangerous_count": 2, "total_schemes": 3}
    out = PR.filter_reply("incoming_schemes", raw, 0, [RULER])
    assert [r["scheme_id"] for r in out["incoming_schemes"]] == [2] and out["count"] == 1
    assert "hidden_count" not in out and "total_schemes" not in out
    # nothing in the reply tells that a plot was left out: the same words when none was
    none = PR.filter_reply("incoming_schemes", {"character_id": RULER, "incoming_schemes": [EXPOSED], "count": 1,
                                                "dangerous_count": out["dangerous_count"]}, 0, [RULER])
    assert none == out


def test_own_schemes_whole_anothers_filtered():
    raw = {"character_id": RULER, "schemes": [SECRET, OPEN]}
    assert PR.filter_reply("schemes", raw, 0, [RULER]) is raw
    assert PR.filter_reply("schemes", raw, RULER, [RULER]) is raw
    rows = [SECRET, OPEN, dict(EXPOSED, target_id=9), dict(EXPOSED, scheme_id=4, target_id=RULER)]
    out = PR.filter_reply("schemes", {"character_id": OTHER, "schemes": rows}, OTHER, [RULER])
    assert out["schemes"] == [] and "not shown" in out["parity_note"]      # one against you would say who is behind it


def test_anothers_hooks_are_dropped_but_those_with_you():
    raw = {"character_id": OTHER, "hooks": [{"other_id": 9, "direction": "held_by_me"},
                                            {"other_id": RULER, "direction": "held_by_me"}]}
    out = PR.filter_reply("hooks", raw, OTHER, [RULER])
    assert out["hooks"] == [{"other_id": RULER, "direction": "held_by_me"}] and "parity_note" in out
    assert PR.filter_reply("hooks", raw, 0, [RULER]) is raw
    # rulers unread: any named character is another's (the restrictive side)
    assert PR.filter_reply("hooks", raw, OTHER, [])["hooks"] == []


class ReadGw(SessGw):
    def __init__(self, replies):
        super().__init__()
        self.replies = replies

    async def read(self, action, params=None):
        if action in self.replies:
            self.reads.append((action, dict(params or {})))
            return self.replies[action]
        return await super().read(action, params)

    async def actor_gate(self):
        return None


def test_inspect_incoming_schemes_enters_through_the_filter():
    gw = ReadGw({"query_incoming_schemes": {"character_id": RULER, "incoming_schemes": [SECRET, OPEN, EXPOSED]}})
    env = run(R.inspect_impl(gw, "incoming_schemes", character_id=RULER))
    assert [r["scheme_id"] for r in (env.get("result") or {}).get("incoming_schemes", [])] == [2], env


def test_steer_refuses_to_read_anothers_personality_and_reads_your_own():
    gw = ReadGw({"get_ai_personality": {"personality": {"boldness": 10}}})
    env = run(R.steer_impl(gw, character_id=OTHER))
    assert env["blocked"]["gate"] == "not_a_player_action", env
    assert not [a for a, _ in gw.reads if a == "get_ai_personality"]
    assert run(R.steer_impl(gw, character_id=RULER))["result"]["personality"]["personality"] == {"boldness": 10}


def test_a_seat_that_cannot_read_its_rulers_treats_a_named_id_as_foreign():
    class Blind(SessGw):
        async def read(self, action, params=None):
            return {}
    assert run(R.foreign_character(Blind(), OTHER)) is True
    assert run(R.foreign_character(Blind(), 0)) is False


def test_the_threats_module_never_asks_the_games_casus_belli_check():
    import inspect as _inspect
    import threats as T
    assert "query_cbs_for_target" not in _inspect.getsource(T)


def test_no_seat_reply_carries_the_fitted_death_band():
    import ruler_death as RD
    v = RD.health_view({"age": 61, "health": 2.4, "traits": [{"name": "ill"}, {"name": "brave"}]})
    assert v == {"age": 61, "health_traits": ["ill"], "health_in_words": "Poor"}
    assert RD.health_view({"age": 30, "health": 6.0})["health_in_words"] == "Good"
    assert RD.health_view({"age": 30}) == {"age": 30, "health_in_words": "not read"}
    import ruler_health as RH
    src = open(RH.__file__).read() + open(R.__file__).read()
    assert "_rd.estimate(" not in src and "_rd.eta_years(" not in src


def test_a_reply_that_still_carries_the_fitted_death_fields_loses_them_on_delivery():
    """An older server's (or a recorded) observe / succession_plan reply carried the fitted band, the ETA and its
    basis ("the year the game's monthly death check ... gives a 25 % chance of death"): none reaches the seat."""
    import reply_fit as F
    basis = "health: the year the game's monthly death check (health below 3) gives a 25 % chance of death"
    obs = {"ok": True, "tool": "observe", "result": {"standing": {
        "gold": 10, "health": 3.66, "succession_eta_years": 16, "succession_eta_basis": basis,
        "death_years_band": {"p25": 16.8}}, "news": {"idle": True}}}
    out = F.delivered(F.sent(obs, "observe", {}), "observe", {})
    assert out["result"]["standing"] == {"gold": 10, "health": 3.66} and out["result"]["news"] == {"idle": True}
    sp = {"ok": True, "tool": "succession_plan", "result": {"outcome": "intact", "succession_eta_years": 3,
                                                            "succession_eta_basis": basis, "death_estimate": {}}}
    assert F.delivered(F.sent(sp, "succession_plan", {}), "succession_plan", {})["result"] == {"outcome": "intact"}
    assert "succession_eta_basis" in obs["result"]["standing"]            # the producer's dict is not mutated
    # CONTROL: a reply without them is passed as it is, and another tool's fields of the same name are not touched
    clean = {"ok": True, "tool": "observe", "result": {"standing": {"gold": 10}}}
    assert F.drop_fitted_death(clean, "observe") is clean
    other = {"ok": True, "tool": "inspect", "result": {"succession_eta_years": 1}}
    assert F.drop_fitted_death(other, "inspect") is other


def test_a_title_another_ruler_holds_names_usurping_and_that_no_call_here_does_it():
    import re
    from pathlib import Path
    said = "Title already owned by Petty King Ruaidri of Connacht"
    (got, other) = R.with_usurp([said, "You need more gold"], 3)
    assert got.startswith(said) and "more than half of its de jure counties" in got and "no call for that" in got
    assert other == "You need more gold" and "80 %" in R.with_usurp([said], 5)[0]
    env = run(R.do_impl(Gw(), intent="usurp_title", args={"title_key": "d_ulster"}))
    assert env["verdict"] == "rejected" and "does not usurp" in env["blocked"]["summary"]
    # the control: the rule in the game's files
    import seat_events
    root = seat_events.game_dir()
    if root is None:
        pytest.skip("no game install")
    v = (Path(root) / "common/script_values/00_title_tiers_values.txt").read_text(encoding="utf-8-sig")
    b = v[v.index("usurp_title_counties_percentage = {"):]
    assert re.search(r"tier_duchy\s+tier = tier_kingdom\s+\}\s+\}\s+add = 0\.5", b)
    assert re.search(r"tier >= tier_empire\s+\}\s+add = 0\.8", b)
