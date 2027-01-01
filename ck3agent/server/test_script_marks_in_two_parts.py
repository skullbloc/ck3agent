"""A script's marks that arrive in two parts: the late, whole reading counts, and a part of one is no reading."""
import asyncio

import pytest

import activities
import redesign as R

ME = 39445
WHOLE = ["COUNT_TIER", "FEAST_CAN_HOST", "FEAST_COOLDOWN", "HUNT_CAN_HOST", "HUNT_COOLDOWN", "PILGRIMAGE_CAN_HOST",
         "PILGRIMAGE_COOLDOWN"]


class Bridge:
    def __init__(self, first, guard):
        self.first, self.guard = first, guard

    async def write(self, action, params):
        assert action == "script_action"
        return {"success": True, "token": "SACT_1", "guard": self.guard, "marks": self.first, "errors": [],
                "debug_log_offset": 1, "error_log_offset": 1, "script_log_channel": {"state": "open"}}

    async def read(self, action, params=None):
        assert action == "query_script_log"
        return {"success": True, "token": "SACT_1", "guard": "ran", "marks": WHOLE, "errors": [],
                "script_log_channel": {"state": "open"}}


@pytest.mark.parametrize("first,guard", [
    (WHOLE, "ran"),                               # control: all of it at once
    ([], "unseen"),                               # control: nothing yet, then all of it
    (["COUNT_TIER", "FEAST_CAN_HOST"], "unseen"),  # a part of it, then all of it
], ids=["whole", "late", "partial"])
def test_a_condition_the_late_read_found_failing_is_not_lost(monkeypatch, first, guard):
    async def no_wait(*_):
        return None
    monkeypatch.setattr(R, "_SLEEP", no_wait)
    sent = asyncio.run(R._script_write(Bridge(first, guard), "activity", {"actor_id": ME}))
    assert sent["guard"] == "ran"
    available, _, unchecked = activities._rows(sent["marks"], {"short_term": 500.0}, "county")
    assert [r["activity"] for r in available + unchecked] == []


def test_a_reading_whose_last_line_never_came_is_none(monkeypatch):
    async def no_wait(*_):
        return None
    monkeypatch.setattr(R, "_SLEEP", no_wait)
    b = Bridge(["COUNT_TIER", "FEAST_CAN_HOST"], "unseen")

    async def never(action, params=None):
        return {"success": True, "guard": "unseen", "marks": ["COUNT_TIER", "FEAST_CAN_HOST"], "script_log_channel": {"state": "open"}}
    b.read = never
    sent = asyncio.run(R._script_write(b, "activity", {"actor_id": ME}))
    assert sent["guard"] == "unseen" and sent["marks"] == []
