"""Suite-wide fixtures for the ck3agent server unit tests.

THE DRAIN SCHEDULE IS ZERO IN TESTS. redesign.DRAIN_SCHEDULE_S is the one
definition of stage 1's waits (the bridge runs a queued write
on its next pass; the server re-reads the verdict on this schedule, ~2.75 s in
all). Every write that goes through confirm_write / await_drain against a fake
that never answers a verdict would sleep the whole schedule for real: ~650 s
across the suite. Here the schedule keeps its LENGTH (so a row
can count `1 + len(DRAIN_SCHEDULE_S)` reads) and every wait is 0.

Stage 2's world-poll interval (redesign.WORLD_POLL_INTERVAL_S, 2.5 s, the
default of both gateways' confirmed_write) is zeroed the same way, so a fake
that reports the game running pays nothing per world poll; a row that passes
its own poll_interval_s keeps it.

A test that needs the real waits says so with
`@pytest.mark.real_drain_schedule` (both are left real).
"""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

# No test dials a running game. On Windows a client with nothing said takes the endpoint.json of whatever game is up
# there; the suite names one that does not exist, for itself and for the servers it starts.
if os.name == "nt":
    os.environ["CK3_BRIDGE_ENDPOINT"] = str(Path(__file__).resolve().parent / "no-game-in-tests" / "endpoint.json")

# The tests that hold the tables against the game's files read the files of the version the tables are for, or skip.
import game_facts  # noqa: E402
os.environ["CK3_GAME_DIR"] = game_facts.files_for_tests(
    os.environ.get("CK3_GAME_DIR"), Path.home() / ".local/share/Steam/steamapps/common/Crusader Kings III/game")


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "real_war_answers: the gateway itself answers whether the game passes a war (redesign.war_answers)")
    config.addinivalue_line(
        "markers", "real_drain_schedule: run with the real DRAIN_SCHEDULE_S and WORLD_POLL_INTERVAL_S")


@pytest.fixture(autouse=True)
def _zero_drain_schedule(request, monkeypatch):
    if request.node.get_closest_marker("real_drain_schedule"):
        yield
        return
    try:
        import redesign
    except Exception:                       # noqa: BLE001  (a module that cannot import is its own red)
        yield
        return
    monkeypatch.setattr(redesign, "DRAIN_SCHEDULE_S",
                        tuple(0.0 for _ in redesign.DRAIN_SCHEDULE_S))
    monkeypatch.setattr(redesign, "WORLD_POLL_INTERVAL_S", 0.0)
    yield


@pytest.fixture(autouse=True)
def _fresh_succession_line():
    """Each test starts with no earlier observe's succession line to read a trend against."""
    try:
        import law_line_reads
    except Exception:                       # noqa: BLE001
        yield
        return
    law_line_reads.PREV_LINE.clear()
    yield
    law_line_reads.PREV_LINE.clear()


@pytest.fixture(autouse=True)
def _the_game_passes_a_war(request, monkeypatch):
    """Most fakes script the casus-belli reads and no script channel: there the game's own check of a war (war_answers)
    passes every one put to it. A test about that check says `@pytest.mark.real_war_answers`."""
    if request.node.get_closest_marker("real_war_answers"):
        return
    try:
        import redesign
    except Exception:                       # noqa: BLE001
        return

    async def yes(_gw, _actor, _target, wars):
        return [True] * len(wars)
    monkeypatch.setattr(redesign, "war_answers", yes)


@pytest.fixture(autouse=True)
def _no_failed_read_left_over():
    """A server gives every tool call a fresh list of the reads that failed (call_tool). A test that calls a tool's body
    skips that door and would write into the shared default, and later tests would then remember no refusal."""
    server = sys.modules.get("mcp_server")
    if server is not None:
        server._FAILED.set([])
    yield


@pytest.fixture(autouse=True)
def _a_rule_is_written_before_its_reply(monkeypatch):
    """The server answers an event rule after a fixed time and writes the bridge's table beside it (event_policy.put): a test
    waits for the writing instead, and starts with no rule and no event of another's."""
    try:
        import event_policy
        import shown
    except Exception:                       # noqa: BLE001
        yield
        return
    monkeypatch.setattr(event_policy, "REPLY_AFTER", None)
    shown.reset()
    yield
    shown.reset()
