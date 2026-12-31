"""The bridge reads no text argument past 255 bytes; what is longer is not sent, and wars are asked in lists that fit."""
import asyncio
import json
import re

import pytest

import ai_terms as A
import redesign as R
import test_unread_and_pairs as T
from test_ai_terms import Rig

CUT = 255          # bridge json_get_string: 256-byte buffer
#: 255 letters whose number (murmur3, seed 0, as ai_terms.name_hash) is the closed decision's
MADE = {"create_holy_order_decision": "a" * 248 + "q89pvhy", "hold_court_decision": "a" * 248 + "igs2uyn"}


@pytest.mark.parametrize("closed", MADE)
def test_control_the_made_name_is_the_closed_decision_once_the_bridge_has_cut_it(closed):
    name = MADE[closed]
    assert closed in A.CLOSED_DECISIONS and len(name) == CUT
    assert A.name_hash(name) == A.name_hash(closed) and A.closed_decision(name)


@pytest.mark.parametrize("closed", MADE)
def test_a_name_the_bridge_cuts_down_to_a_closed_decision_is_not_sent(monkeypatch, closed):
    rig = Rig(monkeypatch)
    rig.do("take_decision", {"decision": MADE[closed] + "x"})
    got = [p["decision_type"][:CUT] for a, p in rig.sent if a == "send_decision"]
    assert not [n for n in got if A.name_hash(n) == A.name_hash(closed)]


class _Bridge:
    """war_check as the bridge does it: the list cut at 255 bytes, one malformed entry refuses the whole call."""
    health = "ok"

    async def write(self, action, params, **_):
        marks = []
        for j, one in enumerate(params["wars"][:CUT].split(",")):
            if not re.fullmatch(r"[a-z0-9_]{1,95}:\d+:\d+", one):
                return {"success": False, "reason": "bad_war"}
            marks.append(f"W{j}_YES")
        return {"success": True, "guard": "ran", "marks": marks}


def _asked(n):
    wars = [{"cb": "individual_county_de_jure_cb", "cb_title_id": 12340 + i, "claimant_id": 0} for i in range(n)]
    return asyncio.run(R.war_answers(_Bridge(), 39445, 38660, wars))


@pytest.mark.real_war_answers
def test_control_six_wars_are_answered():
    assert _asked(6) == [True] * 6


@pytest.mark.real_war_answers
def test_seven_wars_on_one_ruler_are_answered():
    assert _asked(7) == [True] * 7


def test_an_unread_court_is_not_an_empty_court(monkeypatch):
    text, sent = T.ask(monkeypatch, {"search_characters": T.FAULT}, "inspect",
                       {"subject": "guardian_candidates", "character_id": T.ME})
    assert "search_characters" in [a for a, _ in sent]
    assert json.loads(text)["warnings"]


def test_a_ruler_without_titles_is_not_told_that_a_read_failed(monkeypatch):
    whole = {"error": "character is unlanded"}
    text, sent = T.ask(monkeypatch, {"query_succession_simulation": whole}, "succession_plan", {"character_id": T.ME})
    assert "query_succession_simulation" in [a for a, _ in sent]
    assert "own_reads_unanswered" not in text
