"""An id written with a high byte is the same ruler; an empty gift is none; what no call here starts or takes is not ready."""
import pytest

import mcp_server as M
import test_ai_terms as T

ME, HIM, HOUSELESS = T.ME, T.HIM, T.FOURTH
HIGH = 0x1000000            # the bridge masks a character id to 24 bits, so ME | HIGH is ME to the game
REGENCY = "liege_dismiss_entrenched_regency_interaction"


@pytest.fixture
def rig(monkeypatch):
    r = T.Rig(monkeypatch)
    base = M._send_raw

    async def raw(state, action, params, timeout=0):
        p = params or {}
        said = await base(state, action, params, timeout)
        if action == "get_controlled_roster":
            return {"success": True, "roster": [ME]}
        if action == "query_character" and int(p.get("character_id") or 0) & 0xFFFFFF == HOUSELESS:
            return {**said, "house_id": 0, "dynasty_id": 0}
        if action == "query_interaction_check":
            return {"success": True, "result": {"results": [
                {"target_id": p.get("target_id") or (p.get("candidates") or [HIM])[0], "sendable": True, "answer": "yes",
                 "accept_score": 100}]}}
        if action in ("list_valid_decisions", "list_decisions_annotated"):
            return {"success": True, "considered": 1, "decisions": [{"name": d, "available": True, "shown": True} for d in p.get("decisions") or []]}
        if action == "scheme_action":
            return {"success": True, "action": "check", "result": {"scheme": p.get("scheme"), "valid": True, "target_id": HIM}}
        return said
    monkeypatch.setattr(M, "_send_raw", raw)
    return r


@pytest.mark.parametrize("mine", [ME, ME | HIGH, str(ME | HIGH), ME | 2 * HIGH])
@pytest.mark.parametrize("mine_first", [True, False])
def test_the_ruler_does_not_marry_one_of_no_house_however_his_id_is_written(rig, mine, mine_first):
    one, two = (mine, HOUSELESS) if mine_first else (HOUSELESS, mine)
    said = rig.do("interact", {"interaction": "arrange_marriage_interaction", "target_id": HIM,
                               "secondary_actor_id": one, "secondary_recipient_id": two})
    assert "send_interaction" not in rig.writes(), said


@pytest.mark.parametrize("options", [[], [""], [" "], {"": 1}, ["stiffed"]])
def test_an_entrenched_regency_is_not_ended_with_no_gift_named(rig, options):
    said = rig.do("interact", {"interaction": REGENCY, "target_id": HIM, "send_options": options})
    assert "send_interaction" not in rig.writes(), said


def test_control_a_named_gift_is_sent(rig):
    rig.do("interact", {"interaction": REGENCY, "target_id": HIM, "send_options": ["diarchy_ending_gift_stiffed"]})
    assert "send_interaction" in rig.writes()


@pytest.mark.parametrize("what", ["valid_decisions", "decisions_annotated"])
def test_a_closed_decision_is_not_called_available(rig, what):
    said = rig.call("discover", {"what": what, "character_id": ME, "decisions": ["elevate_mann_and_the_isles_decision"]})
    rows = [x for x in (said["result"].get("decisions") or []) if isinstance(x, dict)]
    assert rows and not any(x.get("available") is True for x in rows), rows


def test_the_check_of_a_regency_s_end_says_a_gift_must_be_named(rig):
    said = rig.call("discover", {"what": "acceptance", "interaction_type": REGENCY, "target_id": HIM, "character_id": ME})
    res = said["result"]
    call = res.get("do_call") or {}
    assert res.get("sendable") is not True or res.get("not_checked") or (call.get("args") or {}).get("send_options"), res


def test_a_scheme_that_cannot_be_started_here_is_not_called_valid(rig):
    sent = rig.do("scheme", {"scheme": "seize_realm", "target_id": HIM})
    assert sent["blocked"]["raw_reason"] == "scheme_start_closed"
    said = rig.call("discover", {"what": "scheme_targets", "scheme": "seize_realm", "target_id": HIM, "character_id": ME})
    assert (said.get("result") or {}).get("valid") is not True, said
