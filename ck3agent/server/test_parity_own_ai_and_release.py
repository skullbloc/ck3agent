"""What a check of the ruler's own AI, a scheme's start condition and a release may not tell. Two worlds that differ only in
what no screen shows, through the real tools with a fake bridge."""
import asyncio
import json

import pytest

import mcp_server as M
import parity_reads as P

ME, HIM = 39445, 38660


def person(i):
    return {"action": "query_character", "id": i, "name": "Me" if i == ME else "Him", "alive": True, "age": 40, "is_ai": i != ME,
            "gold": 300.0, "stress": 11 if i == ME else 222, "health": 5.5, "has_realm": True, "ruler_tier": 4, "primary_title_id": 55,
            "traits": [], "is_imprisoned": False, "top_liege_id": i, "liege_id": 0,
            "income_breakdown": {"total_monthly": 5.0 if i == ME else 77.25}}


class Bridge:
    def __init__(self, **hidden):
        self.h, self.held, self.asked = hidden, ME, []

    def answer(self, a, p):
        self.asked.append((a, p))
        if a == "get_bridge_state":
            return {"sessions": [{"session_id": "s", "primary_character_id": self.held,
                                  "claimed_character_ids": [self.held] if self.held else []}], "agent_mode": True}
        if a == "get_controlled_roster":
            return {"primary_character_id": self.held, "roster": []}
        if a == "get_tick_info":
            return {"tick_id": 9, "game_date": "1080.6.1", "paused": True}
        if a == "query_character":
            return person((int(p.get("character_id") or 0) & 0xFFFFFF) or self.held or ME)
        if a == "release_character":
            self.held = 0
            return {"success": True}
        if a == "set_controlled_character":
            self.held = int(p["character_id"])
            return {"success": True, "controlled_primary": self.held}
        if a == "scheme_action":
            # scheme_engine.cpp: CanStartScheme's answer and the texts of its failed triggers
            return {"action": a, "success": True, "result": {"scheme": p.get("scheme"), "owner_id": ME, "target_id": HIM, "valid": True}}
        if a == "query_interaction_check":
            # the bridge's words for an interaction that is not on its direct list
            return {"action": a, "status": "error", "error": "interaction_not_checkable", "success": False}
        if a == "query_interaction_acceptance":
            # AI_INTERACTION_DECISION: the script's ai_will_do, here 0 when the recipient's health is poor
            return {"action": a, "interaction_type": p.get("interaction_type"), "actor_id": ME, "target_id": HIM, "valid": True,
                    "would_accept": self.h.get("health", 5) > 3, "status": "ok", "deferred": True}
        return {"action": a, "success": True, "status": "ok"}


def ask(bridge, *calls, monkeypatch):
    st = M.BridgeState()
    st.connected, st._client, st.game_date, st.tick_id = True, type("C", (), {"session_id": "s"})(), "1080.6.1", 9

    async def raw(state, action, params, timeout=0):
        return json.loads(json.dumps(bridge.answer(action, dict(params or {}))))
    monkeypatch.setattr(M, "_send_raw", raw)
    monkeypatch.setattr(M, "_get_state", lambda: st)
    monkeypatch.setattr(M.mcp, "_bench_read", lambda: False)

    async def go():
        out = []
        for tool, args in calls:
            got = await M.mcp.call_tool(tool, args)
            out.append((got[0][0] if isinstance(got, tuple) else got[0]).text)
        return out
    return asyncio.run(go())


def accept(health, kind, mp):
    return json.loads(ask(Bridge(health=health), ("discover", {"what": "acceptance", "interaction_type": kind, "target_id": HIM}),
                          monkeypatch=mp)[0])


def sent(env):
    s = json.dumps(env)
    return "true" if '"your_ai_would_send": true' in s else "false" if '"your_ai_would_send": false' in s else "absent"


def test_the_own_ais_wish_to_send_is_never_told(monkeypatch):
    # 03_fp2_interactions.txt purchase_truce_interaction ai_will_do: factor = 0 when scope:recipient health <= poor_health
    for kind in ("purchase_truce_interaction", sorted(P.AI_ONLY_INTERACTIONS)[0]):
        well, ill = accept(5, kind, monkeypatch), accept(2, kind, monkeypatch)
        assert well == ill and sent(well) == "absent" and "would_accept" not in json.dumps(well)


CLOSED = ("befriend", "seduce", "courting")
ACTS = ("scheme_action", "execute_interaction", "query_interaction_check", "query_interaction_acceptance", "query_trigger_result",
        "script_action")


def ways(k):
    """Every way a seat can ask about, or start, a scheme of this kind."""
    i = f"{k}_interaction" if k != "courting" else "court_interaction"
    d = [{"what": "scheme_targets", "scheme": k, "target_id": HIM}, {"what": "scheme_targets", "scheme": k, "candidates": [HIM, 7]},
         {"what": "scheme_targets", "scheme": k}, {"what": "interaction_validity", "interaction": i, "target_id": HIM},
         {"what": "trigger_result", "interaction_type": i, "target_id": HIM},
         {"what": "acceptance", "interaction_type": i, "target_id": HIM}]
    a = [{"intent": "scheme", "args": {"action": "start", "scheme": k, "target_id": HIM}},
         {"intent": "scheme", "args": {"action": "start", "scheme": f" {k.upper()}_scheme ", "target_id": HIM}},
         {"intent": "interact", "args": {"interaction": i, "target_id": HIM}}]
    return [("discover", x) for x in d] + [("do", x) for x in a]


@pytest.mark.parametrize("k", CLOSED)
def test_a_scheme_whose_start_reads_a_secret_is_neither_checked_nor_started(monkeypatch, k):
    # `allow`, is_ai = yes (the seat's ruler is): befriend_scheme.txt any_targeting_scheme, seduce_scheme.txt num_of_relation_lover
    # (00_relation_triggers.txt; secret lovers counted), court_scheme.txt courting_cooldown
    for call in ways(k):
        b = Bridge()
        out = ask(b, call, monkeypatch=monkeypatch)[0]
        assert not [x for x in b.asked if x[0] in ACTS], (call, b.asked)
        assert "are closed to you" in out, (call, out)


def test_an_open_scheme_is_asked_by_the_same_calls(monkeypatch):
    for call in ways("sway"):
        b = Bridge()
        out = ask(b, call, monkeypatch=monkeypatch)[0]
        assert [x for x in b.asked if x[0] in ACTS] and "are closed to you" not in out, (call, out)


@pytest.mark.parametrize("action,key", [("scheme_action", "scheme"), ("scheme_action", "scheme_type"), ("execute_interaction", "interaction_type"),
                                        ("query_interaction_check", "interaction_type"), ("script_action", "template"), ("anything", "interaction_name")])
def test_the_door_keeps_it_whatever_tool_asks(monkeypatch, action, key):
    st, sent = M.BridgeState(), []
    st.mock_mode = False

    async def raw(state, a, params, timeout=0):
        sent.append(a)
        return {"success": True}
    monkeypatch.setattr(M, "_send_raw", raw)
    M._WHOLE_READ.set(False)
    for name in ("seduce", "befriend_interaction", "Courting_scheme", "court_interaction"):
        got = asyncio.run(M._send_and_wait(st, action, {key: name, "target_id": HIM, "actor_id": ME}))
        assert got["success"] is False and got["reason"] == "not_visible_to_player" and not sent
    assert not P.closed_scheme({"action": "cancel", "scheme": "befriend", "scheme_id": 5}) and not P.closed_scheme({key: "sway"})


def switch(monkeypatch, declared):
    monkeypatch.delenv("CK3_CAMPAIGN_MULTI_REALM", raising=False)
    monkeypatch.delenv("CK3_AGENT_CHARACTER_ID", raising=False)
    if declared:
        monkeypatch.setenv("CK3_AGENT_CHARACTER_ID", str(ME))
    b = Bridge()
    out = ask(b, ("session", {"action": "control", "character_id": HIM}), ("session", {"action": "release", "character_id": ME}),
              ("session", {"action": "control", "character_id": HIM}), ("inspect", {"subject": "character", "character_id": HIM}),
              ("session", {"action": "control", "character_id": ME}), monkeypatch=monkeypatch)
    return b, out


def test_a_release_is_no_way_to_another_ruler(monkeypatch):
    for declared in (False, True):
        b, out = switch(monkeypatch, declared)
        assert "not_a_player_action" in out[0] and "not_a_player_action" in out[2] and "222" not in out[3]
        assert b.held == ME          # his own again


def test_a_check_only_the_ai_has_is_closed_wherever_the_bridge_nests_it():
    kind = sorted(P.AI_ONLY_INTERACTIONS)[0]
    row = {"target_id": HIM, "sendable": True, "answer": "no", "accept_score": -20}
    p = {"interaction_type": kind, "actor_id": ME, "target_ids": str(HIM)}
    for reply in ({"results": [dict(row)]}, {"result": {"interaction_type": kind, "results": [dict(row)]}}):
        assert "-20" not in json.dumps(P.received("query_interaction_check", p, reply, (ME,)))


def test_effects_the_tooltip_replaces_by_a_text_are_not_told():
    import event_prices as E
    got = E.read_effects([("custom_tooltip", [("text", "x"), ("add_gold", "-50")]), ("add_prestige", "10")], "you", False)
    assert {r["effect"]: bool(r.get("_hidden")) for r in got["rows"]} == {"add_gold": True, "add_prestige": False}
