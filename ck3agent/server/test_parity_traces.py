"""What docs/parity-traces.md found a player does not see leaves the bridge door; what he sees stays. No game."""
import asyncio
import json

import pytest

import mcp_server as M
import parity_reads as P
import redesign as R

ME, HIM, OTHER = 39445, 38660, 36529
OP = {"actor_id": HIM, "target_id": OTHER, "opinion": -9, "reverse_opinion": 4, "total_opinion": -9,
      "active_modifiers": [{"modifier": "angry_opinion", "value": -20}], "modifier_count": 1}


@pytest.mark.parametrize("action", ["query_opinion", "query_opinion_breakdown"])
@pytest.mark.parametrize("a, b, seen", [(HIM, OTHER, False), (str(HIM), f"+{OTHER}", False), (HIM, ME, True),
                                        (ME, HIM, True), (0, HIM, True), (HIM, 0, True)])
def test_an_opinion_between_two_others_is_not_shown(action, a, b, seen):
    r = P.received(action, {"actor_id": a, "target_id": b}, dict(OP), [ME])
    of = "opinion" if action == "query_opinion" else "active_modifiers"
    assert (of in r) is seen and (of in r.get("hidden_from_player", ())) is not seen
    assert seen or not {"-9", "-20"} & set(json.dumps(r).replace(",", " ").split())


def test_range_between_two_others_is_not_shown():
    r = {"in_range": True, "distance": 3.0, "threshold": 9}
    assert "in_range" not in P.received("query_diplomatic_range", {"character_id_a": HIM, "character_id_b": OTHER}, dict(r), [ME])
    assert P.received("query_diplomatic_range", {"character_id_a": 0, "character_id_b": OTHER}, dict(r), [ME]) == {"in_range": True}


def test_a_map_distance_stands_in_no_read():
    import reply_fields as RF
    for action, key, row in (("query_marriage_candidates", "candidates", {"id": 4, "age": 20, "distance": 77}),
                             ("query_hireable_mercenaries", "companies", {"company_id": 4, "in_range": True, "distance_px": 77}),
                             ("query_province_adjacency", "province_adjacencies", {"to_province_id": 4, "distance": 77}),
                             ("get_ai_evaluations", "nearby_rulers", {"id": 4, "capital_distance": 77})):
        r = P.received(action, {"character_id": ME}, {key: [row]}, [ME])
        assert "77" not in json.dumps(r) and '"4"' in json.dumps(r).replace(": 4", ': "4"'), r
    assert not [(a, f) for a in RF.TABLE for f in RF.allowed(a) if "distance" in f or f.endswith("_px") or f == "dist_units"]
    text = ("# CK3MAP scope=explicit hops=1 dist=px\n# NODES\n@c_a +d_x/k_y/e_z dev3 ctl100\n@c_b\n"
            "# EDGES\n@c_a > c_b:41:s c_c:9\n@c_b > c_a:41:s\n")
    r = P.received("query_map_graph", {"character_id": ME}, {"text": text, "dist_units": "px"}, [ME])
    assert "41" not in r["text"] and "px" not in json.dumps(r) and "c_b:s c_c" in r["text"] and "ctl100" in r["text"]
    import map_view
    assert map_view.parse_graph(r["text"])["c_a"]["edges"] == {"c_b": "sea", "c_c": "land"} == map_view.parse_graph(text)["c_a"]["edges"]


def test_the_ally_estimate_never_carries_his_opinion_of_the_defender(monkeypatch):
    """cbs defender_allies. Two opinions, the same words."""
    def ask(opinion):
        async def raw(state, action, params, timeout=0):
            if action == "get_bridge_state":
                return {"sessions": [{"session_id": "s", "primary_character_id": ME, "claimed_character_ids": [ME]}]}
            if action == "query_opinion":
                return {"actor_id": params["actor_id"], "target_id": params["target_id"], "opinion": opinion, "reverse_opinion": 1}
            if action == "query_alliances":
                return {"own_military_strength": 600, "total_callable_strength": 1400,
                        "alliances": [{"ally_id": OTHER, "military_strength": 800}] if params["character_id"] == HIM else []}
            return {"id": params.get("character_id"), "is_ai": True, "ruler_tier": 2}
        monkeypatch.setattr(M, "_send_raw", raw)
        st = M.BridgeState()
        st.connected, st._client = True, type("C", (), {"session_id": "s"})()
        monkeypatch.setattr(M, "_get_state", lambda: st)

        class Gw:
            async def read(self, a, p):
                return await M._send_and_wait(st, a, p)
        return asyncio.run(R.defender_allies(Gw(), HIM, attacker_id=ME))
    low, high = ask(-9), ask(77)
    assert low == high and low["allies"] == [{"id": OTHER, "strength": 800}] and "opinion" not in str(low)


LAWS = {"active_laws": [{"name": "crown_authority_1", "group_name": "crown_authority", "level": 1},
                        {"name": "male_preference_law", "group_name": "succession_gender_laws"}], "law_count": 2}


def test_another_rulers_crown_authority_is_not_shown():
    him = P.received("query_realm_laws", {"character_id": HIM}, dict(LAWS), [ME])
    assert [r["name"] for r in him["active_laws"]] == ["male_preference_law"] and him["law_count"] == 1
    assert P.received("query_realm_laws", {"character_id": ME}, dict(LAWS), [ME]) == LAWS


def test_the_small_ones():
    c = {"character_id": HIM, "gold": 5.0, "legitimacy": 253.0, "counties": [{"holdings": [{"construction": {"building": "x", "ordered_by": 7}}]}]}
    him = P.received("query_county_details", {"character_id": HIM}, c, [ME])
    assert him["gold"] == 5.0 and "legitimacy" not in him and him["counties"][0]["holdings"][0]["construction"] == {"building": "x"}
    assert P.received("query_county_details", {"character_id": 0}, {**c, "character_id": ME}, [ME])["legitimacy"] == 253.0
    w = P.received("query_war_declarations", {}, {"active_war_count": 90, "known_wars": 200, "declarations": []}, [ME])
    assert w == {"declarations": []}
    d = {"dynasty_id": 9, "head_character_id": HIM, "renown": 40.0, "renown_accumulated": 900.0}
    assert P.received("query_dynasty", {"dynasty_id": 9, "character_id": 0}, dict(d), [ME])["renown"] == 40      # his window shows it
    assert P.received("query_dynasty", {"character_id": HIM}, dict(d), [ME])["renown"] == 40
    assert P.received("query_dynasty", {"character_id": 0}, dict(d), [ME]) == d


@pytest.mark.parametrize("action", ["query_opinion", "query_opinion_breakdown"])
def test_his_opinion_of_his_own_liege_is_shown_and_his_lieges_of_him_is_not(action):
    ask = {"actor_id": HIM, "target_id": OTHER}
    assert P.whose_liege(action, ask, [ME]) == [HIM] and P.whose_liege(action, {**ask, "target_id": ME}, [ME]) == []
    r = P.received(action, ask, dict(OP), [ME], {HIM: OTHER})
    of = "opinion" if action == "query_opinion" else "total_opinion"
    assert r[of] == -9 and "reverse_opinion" not in r and (action == "query_opinion" or r["active_modifiers"])
    assert set(r.get("hidden_from_player", ())) - {"base_value", "start_date"} == ({"reverse_opinion"} if action == "query_opinion" else set())
    for lieges in ({HIM: 77}, {HIM: 0}, {OTHER: HIM}, {}, None):       # another liege, none, the wrong way round, unread
        assert of not in P.received(action, ask, dict(OP), [ME], lieges)


def test_the_seats_own_lieges_crown_authority_is_shown_and_his_other_laws_are_not():
    assert P.whose_liege("query_realm_laws", {"character_id": HIM}, [ME]) == [ME]
    assert P.whose_liege("query_realm_laws", {"character_id": 0}, [ME]) == []
    more = {**LAWS, "active_laws": LAWS["active_laws"] + [{"name": "x", "group_name": "treasury_budget_laws"}], "law_count": 3}
    r = P.received("query_realm_laws", {"character_id": HIM}, more, [ME], {ME: HIM})
    assert r["active_laws"] == LAWS["active_laws"] and r["law_count"] == 2
    for lieges in ({ME: OTHER}, {ME: 0}, {HIM: ME}, None):
        assert P.received("query_realm_laws", {"character_id": HIM}, dict(LAWS), [ME], lieges)["law_count"] == 1


@pytest.mark.parametrize("liege, seen", [(OTHER, True), (77, False), (None, False)])
def test_the_door_reads_whose_liege_he_is(monkeypatch, liege, seen):
    asked = []

    async def raw(state, action, params, timeout=0):
        asked.append((action, params))
        if action == "get_bridge_state":
            return {"sessions": [{"session_id": "s", "primary_character_id": ME, "claimed_character_ids": [ME]}]}
        if action == "query_character":
            return {"id": params["character_id"], "liege_id": liege} if liege else {"error": "timeout"}
        return dict(OP)
    monkeypatch.setattr(M, "_send_raw", raw)
    st = M.BridgeState()
    st.connected, st._client = True, type("C", (), {"session_id": "s"})()
    r = asyncio.run(M._send_and_wait(st, "query_opinion", {"actor_id": HIM, "target_id": OTHER}))
    assert ("query_character", {"character_id": HIM}) in asked and ("opinion" in r) is seen
