"""A check's no is said to be a no to the plain offer, and the options are the game's own."""
from __future__ import annotations

import asyncio
import re
from pathlib import Path

import pytest

import order_effects
import partition_forecast as P
import send_options as S

R = pytest.importorskip("redesign")
GAME = (Path(__import__("os").environ["CK3_GAME_DIR"]) / "common/character_interactions")
NO = {"target_id": 9, "sendable": False, "refused_by": "target_would_reject", "answer": "no", "accept_score": -12}


def _block(t: str, i: int) -> str:
    d = 0
    for j in range(i, len(t)):
        d += (t[j] == "{") - (t[j] == "}")
        if d == 0:
            return t[i + 1:j]
    raise AssertionError("a block that does not close")


def _options() -> dict:
    """{order open here: the flags of its send options}, off the game's files."""
    out: dict = {}
    for f in sorted(GAME.glob("*.txt")):
        t = re.sub(r"#.*", "", f.read_text(encoding="utf-8-sig"))
        for m in re.finditer(r"^(\w+)\s*=\s*\{", t, re.M):
            if order_effects.entry("interaction", m[1]) is None:
                continue
            b, flags = _block(t, m.end() - 1), []
            for s in re.finditer(r"\bsend_option\s*=\s*\{", b):
                x = _block(b, s.end() - 1)
                while re.search(r"\{[^{}]*\}", x):
                    x = re.sub(r"\{[^{}]*\}", "", x)
                flags += re.findall(r"\bflag\s*=\s*(\w+)", x)
            if flags:
                out[m[1]] = set(flags)
    return out


#: an order with options, none of which moves a no: why
NOT_MOVED = {"liege_dismiss_entrenched_regency_interaction": "told on its own (GIFT_NOT_CHECKED)",
             "release_from_prison_interaction": "each adds a demand", "execute_prisoner_interaction": "the way he dies",
             "fabricate_hook_interaction": "the scheme's focus", "start_murder_interaction": "the scheme's focus",
             "start_abduct": "the scheme's focus"}


@pytest.mark.skipif(not GAME.is_dir(), reason="no game install here")
def test_every_order_with_options_is_in_the_table_or_said_why_not():
    got = _options()
    assert set(got) == set(S.MOVES) | set(NOT_MOVED)
    left = {k: got[k] - set(v) for k, v in S.MOVES.items()}
    assert {k: v for k, v in left.items() if v} == {"arrange_marriage_interaction": {"grand_wedding_promise"},   # closed here
                                                  "ransom_interaction": {"invalid"},
                                                  "offer_vassalization_interaction": {"offer_nothing"}}   # the plain offer
    assert all(set(v) <= got[k] for k, v in S.MOVES.items())


def test_the_words_are_only_for_a_no_an_option_can_move():
    assert "hook" in S.plain_only("take_vows_interaction", NO)
    assert S.plain_only("take_vows_interaction", {"sendable": True, "answer": "no"})
    assert not S.plain_only("take_vows_interaction", {"sendable": True, "answer": "maybe"})
    assert not S.plain_only("take_vows_interaction", {"sendable": False, "refused_by": "interaction_not_valid_for_target"})
    assert not S.plain_only("disinherit_interaction", NO)


def test_each_reader_of_the_check_says_it():
    assert "claim_hook" in R._acceptance_fields(NO, "hof_ask_for_claim_interaction")["asked_plain"]
    assert "asked_plain" not in R._acceptance_fields({"sendable": True, "answer": "yes"}, "hof_ask_for_claim_interaction")
    assert "hook" in P._game_check(NO, {}, "take_vows_interaction")["refused"]["asked_plain"]

    class Gw:
        async def read(self, action, params):
            return {"result": {"results": [NO]}} if action == "query_interaction_check" else {}
    (row,) = asyncio.run(R.imprison_rows(Gw(), 1, [9]))
    assert row["blocked"] and "hook" in row["asked_plain"]
    assert "matrilineal" in R.MARRIAGE_CHECKED
