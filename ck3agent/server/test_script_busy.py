"""A script call the busy game never ran is asked again a few times before a seat hears of it; no other refusal is."""
import asyncio

import pytest
import redesign as R

BUSY = {"success": False, "reason": "game_state_busy", "detail": "nothing was called"}
RAN = {"success": True, "guard": "ran", "token": "t1"}


def _write(monkeypatch, replies):
    sent, slept = [], []

    class Gw:
        async def write(self, action, params):
            sent.append((action, dict(params)))
            return dict(replies[min(len(sent), len(replies)) - 1])

    async def sleep(s):
        slept.append(s)

    monkeypatch.setattr(R, "_SLEEP", sleep)
    return asyncio.run(R._script_write(Gw(), "gift", {"actor_id": 1})), sent, slept


def test_a_busy_game_is_asked_the_same_call_again(monkeypatch):
    out, sent, slept = _write(monkeypatch, [BUSY, RAN])
    assert out["guard"] == "ran" and len(sent) == 2 and sent[0] == sent[1] and slept == [R.SCRIPT_BUSY_S]


def test_a_game_busy_throughout_is_told_as_busy(monkeypatch):
    out, sent, slept = _write(monkeypatch, [BUSY])
    assert out["raw"]["reason"] == "game_state_busy" and out["guard"] == "unseen"
    assert len(sent) == R.SCRIPT_BUSY_TRIES and len(slept) == R.SCRIPT_BUSY_TRIES - 1


@pytest.mark.parametrize("reply", [RAN, {"success": False, "reason": "crash_caught"}, {"success": False, "guard": "refused"},
                                   {"success": False, "reason": "timeout"}, {}])
def test_nothing_else_is_sent_twice(monkeypatch, reply):
    assert len(_write(monkeypatch, [reply])[1]) == 1
