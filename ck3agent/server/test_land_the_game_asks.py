"""The land a creation needs is what the game asks of this ruler (query_create_title_cost `land`), not the base share."""
import asyncio

import pytest

import redesign as R
import title_table as TT
from test_mint_price import DEJURE, MURCHAD, Gateway, _mint, price_reply

NOT_KNOWN = {"known": False, "held": 5, "total": 14, "reason": "land_check_not_certain"}
SHORT_LINE = "You only have 5 of 8 required Counties"


def land(need, pct, held=5, total=14, base=50.0, **kw):
    return {"known": True, "held": held, "total": total, "need": need, "percent": pct, "base_percent": base, **kw}


def reply(ld, *, valid=True, reasons=(), **kw):
    r = price_reply(cost=10.0, have=400.0, engine_valid=valid, reasons=reasons, **kw)
    return r if ld is None else {**r, "land": ld}


def held(n=5, total=14):
    return dict(DEJURE, held=n, total=total, fraction=round(n / total, 3))


def need_row(gw, key="k_ireland"):
    row, blk = asyncio.run(R.title_requirements(gw, MURCHAD, key))
    return next(q for q in row["requirements"] if q["requirement"] == "de_jure_counties"), row, blk


def test_five_of_fourteen_is_sent_at_high_legitimacy():
    """k_ireland, 14 counties: more than 35% is 5. The base share would ask 8."""
    gw = Gateway(reply(land(5, 35.0)), dejure=held(), held_after=True)
    dj, row, blk = need_row(gw)
    assert (dj["need"], dj["met"], blk) == (5, True, None) and row["measured"]["need"] == 5
    assert dj["basis"] == "more than 35% for your ruler, 50% before his legitimacy"
    assert _mint(gw)["verdict"] == "applied" and [a for a, _ in gw.writes] == ["create_title"]


def test_CONTROL_the_same_counties_with_no_land_read_are_refused_and_the_reply_says_why():
    """No number from the game: the base share stands, whatever the check's yes is worth, and the words say so."""
    for ld in (None, NOT_KNOWN):
        gw = Gateway(reply(ld), dejure=held())
        dj, _, blk = need_row(gw)
        assert (dj["need"], dj["met"]) == (8, False) and dj["basis"] == R.LAND_BASE_ONLY
        assert blk["gate"] == "de_jure_control" and "may ask your ruler for less" in str(blk)
        assert _mint(gw)["blocked"]["gate"] == "de_jure_control" and not gw.writes


def test_the_games_number_never_lets_through_what_it_refuses():
    gw = Gateway(reply(land(8, 50.0), valid=False, reasons=[SHORT_LINE]), dejure=held())
    dj, _, blk = need_row(gw)
    assert dj["met"] is False and dj["need"] == 8 and "basis" not in dj and blk["gate"] == "de_jure_control"
    # its no without a line about the land: the counties decide
    gw = Gateway(reply(land(6, 40.0), valid=False), dejure=held())
    dj, _, blk = need_row(gw)
    assert dj["met"] is False and blk["measured"]["need"] == 6, blk
    assert _mint(gw)["verdict"] == "rejected" and not gw.writes
    # enough land, and a no for another reason: refused, by that reason
    gw = Gateway(reply(land(5, 35.0), valid=False, reasons=["You are at war"]), dejure=held())
    dj, _, blk = need_row(gw)
    assert dj["met"] is True and blk is not None and blk["gate"] != "de_jure_control"


def test_the_games_own_line_is_the_count():
    gw = Gateway(reply(land(8, 50.0), valid=False, reasons=["You only have 6 of 8 required Counties"]), dejure=held(5))
    dj, _, _ = need_row(gw)
    assert (dj["have"], dj["need"], dj["met"], dj["source"]) == (6, 8, False, R.GAME_COUNTIES_SOURCE)


def test_tributaries_the_bridge_does_not_count_are_no_refusal_of_ours():
    trib = land(8, 50.0, tributaries_count=True)
    dj, _, blk = need_row(Gateway(reply(trib), dejure=held()))
    assert dj["met"] is True and "tributaries' counties too" in dj["basis"] and blk is None
    dj, _, blk = need_row(Gateway(reply(trib, valid=False, reasons=["You are at war"]), dejure=held()))
    assert dj["met"] is None and dj["unread"] and blk["gate"] != "de_jure_control"
    # the game's line settles it
    dj, _, blk = need_row(Gateway(reply(trib, valid=False, reasons=["You only have 6 of 8 required Counties"]), dejure=held()))
    assert dj["met"] is False and "unread" not in dj and blk["gate"] == "de_jure_control" and blk["measured"]["held"] == 6


@pytest.mark.parametrize("bad", [{"known": True}, {"known": True, "need": 0, "total": 14}, {"known": True, "need": 5, "total": 0},
                                 {"known": True, "need": True, "total": 14}, {"known": "yes", "need": 5, "total": 14}, [], "x"])
def test_a_land_that_did_not_read_is_none(bad):
    assert R.game_land({"success": True, "land": bad}) is None
    assert R.game_land({"success": False, "land": land(5, 35.0)}) is None


def test_the_title_reads_need_is_the_games_number():
    async def go():
        class G(Gateway):
            async def read_many(self, calls):
                return [await self.read(*c) for c in calls]
        return await TT._creation(G(reply(land(5, 35.0)), dejure=held()), MURCHAD, "k_ireland", held(), [], [])
    c = asyncio.run(go())["counties"]
    assert c["need"] == 5 and c["met"] is True and "35%" in c["basis"]
