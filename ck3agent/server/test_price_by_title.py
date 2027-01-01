"""The price of a war fought for a title the casus belli's own row does not name (price_titles)."""
import asyncio

import redesign as R

ME, HIM = 29767, 29852
CB = "individual_duchy_de_jure_cb"


def _price(monkeypatch, by_title, purse):
    asked = []

    async def prices(gw, me, him, rows):
        asked.extend(r["cb_title_id"] for r in rows)
        return {(r["cb"], r["cb_title_id"]): {"prestige": by_title[r["cb_title_id"]], "piety": 0.0, "source": "the game"}
                for r in rows if r["cb_title_id"] in by_title}

    async def held(gw, me):
        return purse
    monkeypatch.setattr(R, "cb_game_prices", prices)
    monkeypatch.setattr(R, "ruler_purse", held)
    return asked


def _opt(*titles, **kw):
    return {"cb": CB, "valid": True, "dispatch_supported": True, "cb_title_id": 0, "needs_cb_title_id": True, "target_mode": 1,
            "titles_passed": list(titles), "cost_prestige": None, "cost_piety": None, "affordable": None, **kw}


def _run(opts):
    asyncio.run(R.price_titles(object(), ME, HIM, opts))
    return opts[0]


def test_the_price_of_the_title_found_after_the_row_was_shaped(monkeypatch):
    """A recorded declaration: the row said `unread`, the game took 150."""
    asked = _price(monkeypatch, {11142: 150.0}, {"gold": 10.0, "prestige": 400.0, "piety": 5.0})
    o = _run([_opt(11142)])
    assert asked == [11142] and (o["cost_prestige"], o["cost_piety"], o["affordable"]) == (150.0, 0.0, True)
    assert o["prestige_if"]["declare"] == -150.0 and "cost_by_title" not in o and "blocked_by" not in o


def test_titles_of_two_prices_are_told_apart_and_the_rest_named(monkeypatch):
    _price(monkeypatch, {1: 150.0, 2: 75.0}, {"gold": 10.0, "prestige": 100.0, "piety": 5.0})
    o = _run([_opt(1, 2, 3)])
    assert [r["cost_prestige"] for r in o["cost_by_title"]] == [150.0, 75.0] and o["cost_not_read_for"] == [3]
    assert o["affordable"] is False and "blocked_by" not in o          # the second title's price he holds


def test_a_price_he_does_not_hold_blocks_the_row(monkeypatch):
    _price(monkeypatch, {1: 150.0}, {"gold": 10.0, "prestige": 100.0, "piety": 5.0})
    o = _run([_opt(1)])
    assert o["blocked_by"][0]["condition"] == "prestige" and not R.cb_option_declarable(o)


def test_no_price_read_leaves_the_row_unread_and_a_named_title_is_not_asked_again(monkeypatch):
    asked = _price(monkeypatch, {}, {"prestige": 100.0})
    assert _run([_opt(1)])["cost_prestige"] is None and asked == [1]
    asked.clear()
    _run([_opt(1, cb_title_id=1)])
    assert asked == []


def test_a_refused_order_names_the_wait_its_window_lists():
    w = R.wait_words("take_decision", {"decision": "scrape_the_barrel_decision"})
    assert "2 years" in w and "is not read" in w
    assert "15 years with the same person" in R.wait_words("interact", {"interaction": "demand_conversion_interaction"})
    assert "1825 days" in R.wait_words("take_decision", {"decision": "sale_of_titles_decision"})
    assert R.wait_words("interact", {"interaction": "gift_interaction"}) == "" == R.wait_words("interact", {})


def test_a_call_to_an_ally_tells_its_price_before_the_send(monkeypatch):
    """A recorded call: the check's cost was empty, the ally's joining took 75."""
    async def wars(gw):
        return [{"war_id": 2, "name": "w", "attacker_id": ME, "defender_id": 9},
                {"war_id": 3, "name": "v", "attacker_id": 9, "defender_id": ME}]

    class Gw:
        health = "ok"

        def game(self):
            return {"date": "1066.11.18"}

        async def read(self, action, params):
            if action == "query_character":
                return {"id": HIM, "ruler_tier": 3}
            return {"result": {"results": [{"target_id": HIM, "sendable": True, "answer": "yes", "accept_score": 102.0,
                                            "engine_cost": {}}]}}
    monkeypatch.setattr(R, "_all_wars", wars)
    got = asyncio.run(R._war_acceptance(Gw(), "call_ally_interaction", HIM, ME, {}))["result"]["by_war"]
    assert [r["price"]["prestige"] for r in got] == [R.call_ally_cost(3, "attacker"), 0] and got[0]["price"]["prestige"] < 0
    assert not any("price_not_read" in r for r in got)


def test_what_the_bridge_read_beside_a_refused_cause_is_told_as_a_read_and_a_guess_is_not():
    import re
    from pathlib import Path
    src = (Path(__file__).resolve().parents[2] / "bridge/src/query_handlers.cpp").read_text(encoding="utf-8")
    assert set(re.findall(r'return "(maybe_\w+)"', src)) == set(R.CB_GUESS)
    for code, words in R.CB_GUESS.items():
        b = R.write_blocked(code)
        assert b["summary"] == words and b["raw_reason"] == code and b["gate"] == "cb_invalid_for_target" and "names no condition" in words
        assert "suggests" not in words and "faith" not in words


def test_a_price_not_known_is_said_and_neither_an_error_nor_a_figure(monkeypatch):
    """The player's files have another price block (the bridge's UNKNOWN mark), through the real decoder."""
    R._CB_PRICES.clear()
    R.CB_COST_SEEN.clear()

    class Gw:
        def write(self):
            raise AssertionError

        def game(self):
            return {"date": "1066.09.15"}

    async def script(gw, template, params):
        return {"guard": "ran", "marks": ["READ"] + (["C0_UNKNOWN"] if params["cb_title_id"] == 1 else
                                                     ["C0P_SET", "C0P_I6", "C0Q_SET", "C0Q_OVER"] if params["cb_title_id"] == 2 else
                                                     ["C0P_SET", "C0P_I6", "C0Q_SET"])}

    async def held(gw, me):
        return {"gold": 10.0, "prestige": 400.0, "piety": 5.0}
    monkeypatch.setattr(R, "_script_write", script)
    monkeypatch.setattr(R, "ruler_purse", held)
    for first in (1, 2):                             # another block; a half above what the marks carry
        opts = [_opt(first, 3)]
        asyncio.run(R.price_titles(Gw(), ME, HIM, opts))
        o = opts[0]
        assert (o["cost_prestige"], o["cost_piety"], o["affordable"], o["cost_source"]) == (None, None, None, R._dg.PRICE_UNKNOWN)
        assert not R.CB_COST_SEEN
        a = R._affordability(o)
        assert a["estimate"] is False and a["cost_source"] == R._dg.PRICE_UNKNOWN and a["hint"] is None
    opts = [_opt(3, 1)]                              # the first is known, the other is named as not read
    asyncio.run(R.price_titles(Gw(), ME, HIM, opts))
    assert opts[0]["cost_prestige"] == 64.0 and opts[0]["cost_not_read_for"] == [1]
    assert [k[2] for k in R.CB_COST_SEEN] == [3]
    R._CB_PRICES.clear()
    R.CB_COST_SEEN.clear()
