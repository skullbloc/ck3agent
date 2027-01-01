"""Three acts a player's windows do not offer: a marriage under an id with a high byte, a law no title's window shows, and a
war for a title nobody claims or for a stranger (the bridge refuses that one; the page then says so)."""
import asyncio
import gzip
import json
from pathlib import Path

import pytest

import mcp_server as M

ME, HIM, STRANGER, LOWBORN = 39445, 38660, 70001, 70002
HIGH = 0x1000000        # the bridge masks a character id to 24 bits (ai_eval_hook.cpp living_full_char_id)
CBS = json.loads(gzip.open(Path(__file__).parent / "fixtures/declare_war_gate_replies.json.gz", "rt").read())["cbs_32287_1069_04_22"]
CLAIMED = next(c["cb_title_id"] for c in CBS["cbs"] if c["cb_key"] == "claim_cb")
UNCLAIMED = 9999


@pytest.fixture
def world(monkeypatch):
    sent = []

    def answer(action, p):
        who = int(p.get("character_id") or ME) & 0xFFFFFF
        housed = 0 if who == LOWBORN else 7
        return {
            "get_bridge_state": {"success": True, "sessions": [{"session_id": "s", "primary_character_id": ME,
                                                               "claimed_character_ids": [ME]}]},
            "query_character": {"success": True, "id": who, "alive": True, "name": f"N{who}", "gold": 500.0, "house_id": housed,
                                "dynasty_id": housed, "has_realm": True, "age": 30, "liege_id": 0, "top_liege_id": who},
            "get_active_wars": {"success": True, "wars": []},
            "query_cbs_for_targets": {"error": "unknown_action"},
            "query_cbs_for_target": dict(CBS, target_id=HIM),
            "query_cb_validity_strict": {"success": True, "results": [
                {"cb_name": c["cb_key"], "declarable": True, "target_mode": "claim" if "claim" in c["cb_key"] else "title"}
                for c in CBS["cbs"]]},
        }.get(action, {"success": True})

    async def raw(_state, action, params, timeout=0):
        sent.append((action, dict(params or {})))
        return answer(action, dict(params or {}))

    st = M.BridgeState()
    st.connected = True
    st._client = type("C", (), {"session_id": "s"})()
    monkeypatch.setattr(M, "_send_raw", raw)
    monkeypatch.setattr(M, "_get_state", lambda: st)

    def call(tool, args):
        asyncio.run(M.mcp.call_tool(tool, args))
        return [(a, p) for a, p in sent if a in ("send_interaction", "set_title_law", "change_law")
                or (a == "script_action" and p.get("template") == "declare_war")]
    return call


def _marry(world, him):
    return world("do", {"intent": "interact", "character_id": ME, "args": {
        "interaction": "arrange_marriage_interaction", "target_id": HIM, "secondary_actor_id": him,
        "secondary_recipient_id": LOWBORN}})


def _title_law(world, law):
    return world("do", {"intent": "change_law", "character_id": ME, "args": {"law": law, "scope": "title", "title_id": 445}})


def test_control_the_ruler_himself_does_not_marry_one_of_no_house(world):
    assert not _marry(world, ME)


@pytest.mark.parametrize("him", [ME + HIGH, ME + 2 * HIGH, str(ME + HIGH)])
def test_nor_under_an_id_with_a_high_byte(world, him):
    assert not _marry(world, him)


def test_control_a_gender_law_is_refused_for_the_realm(world):
    assert not world("do", {"intent": "change_law", "character_id": ME, "args": {"law": "male_only_law"}})


@pytest.mark.parametrize("law", ["male_only_law", "male_preference_law", "equal_law", "female_preference_law", "female_only_law",
                                 "confederation_elective_succession_law", "temporal_head_of_faith_succession_law",
                                 "law_of_the_land_succession_law", "noble_family_succession_law"])
def test_a_law_no_title_window_shows_is_not_set_on_a_title(world, law):
    assert not _title_law(world, law)


def test_an_elective_law_a_title_s_window_offers_is_sent(world):
    assert _title_law(world, "gaelic_elective_succession_law")


@pytest.mark.parametrize("reason,gate", [("war_not_offered", "cb_invalid_for_target"),
                                         ("war_offers_unread", "gate_introspection_unavailable")])
def test_a_war_the_bridge_does_not_find_on_the_game_s_list_is_a_refusal(reason, gate):
    import redesign as R
    assert R.RAW_REASON_TO_GATE[reason] == gate
    assert _war_reply(reason)["verdict"] == "rejected"


def _war_reply(reason):
    import redesign as R

    class G:
        health = {}

        @staticmethod
        def game():
            return {}

        @staticmethod
        async def read(*_a, **_k):
            return {}

        @staticmethod
        async def write(*_a, **_k):
            return {"success": False, "reason": reason}

    async def ask():
        sent = await R._script_write(G, "declare_war", {"actor_id": ME, "target_id": HIM})
        assert not R.script_unaddressable(sent)
        return await R.script_verdict(G, sent, landed=None, before=None, what="a war", guard_gate="cb_invalid_for_target",
                                      guard_reason="can_declare_war_false", error_gate="engine_refused")
    return asyncio.run(ask())
