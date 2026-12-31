"""What the bridge would read as another name than the lists here read is never sent: it takes a text up to the first NUL."""
import asyncio
import json

import pytest

import mcp_server as M
import parity_reads as P
from test_bridge_door import HIM, ME, ask, bridge  # noqa: F401  (a fixture)

READS = ("query", "get_", "list_")


@pytest.mark.parametrize("args", [
    {"intent": "change_law", "args": {"law": "male_only_law\0succession"}},
    {"intent": "scheme", "args": {"action": "start", "scheme": "befriend\0x", "target_id": HIM}},
    {"intent": "interact", "args": {"interaction": "befriend\0_interaction", "target_id": HIM}},
    {"intent": "take_decision", "args": {"decision_type": "x\x01"}},
    {"intent": "lifestyle", "args": {"focus": "x", "a\0b": 1}}])
def test_a_control_character_stops_the_call(bridge, args):  # noqa: F811
    _, sent = bridge
    out = asyncio.run(M.mcp.call_tool("do", args))
    assert [a for a, _ in sent if not a.startswith(READS)] == [] and "control character" in str(out)


@pytest.mark.parametrize("v, bad", [("a\0", True), ({"k\0": 1}, True), ([{"k": ["\x1b"]}], True), ("a\nb\tc", False),
                                    ({"k": 1, "l": None}, False), ("Þórr", False)])
def test_what_counts_as_one(v, bad):
    assert P.unprintable(v) is bad


def test_the_bridge_door_itself_stops_one(bridge):  # noqa: F811
    st, sent = bridge
    r = ask(st, "change_realm_law", {"actor_id": ME, "law_name": "male_only_law\0succession"})
    assert r["success"] is False and r["reason"] == "invalid_argument" and sent == []


@pytest.mark.parametrize("action", ["query_marriage_candidates", "search_characters"])
def test_the_worlds_number_of_characters_is_not_told(action):
    out = P.received(action, {"actor_id": ME}, {"action": action, "scanned": 23456, "matched": 3697, "returned": 0}, [ME])
    assert "23456" not in json.dumps(out) and "3697" not in json.dumps(out)
