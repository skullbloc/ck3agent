"""docs/parity-fields-c.md: what `inspect` says of another ruler. Two worlds that differ only in what a player does not
see must give one reply, through the tool as a seat calls it (mcp_server.call_tool). No game."""
import asyncio
import json

import pytest

import opinion_text  # noqa: E402
import mcp_server as M
import parity_reads as P

ME, HIM, OTHER = 39445, 38660, 36529


@pytest.fixture
def ask(monkeypatch):
    """ask(replies, **inspect arguments): the reply's JSON when the bridge answers `replies` ({action: reply or f(params)})."""
    monkeypatch.setattr(M.mcp, "_bench_read", lambda: False)

    def run(replies, **args):
        async def raw(state, action, params, timeout=0):
            if action == "get_bridge_state":
                return {"sessions": [{"session_id": "s", "primary_character_id": ME, "claimed_character_ids": [ME]}]}
            r = replies.get(action, {"id": ME, "age": 40, "alive": True} if action == "query_character" else {})
            return json.loads(json.dumps(r(params) if callable(r) else r))
        monkeypatch.setattr(M, "_send_raw", raw)
        st = M.BridgeState()
        st.connected, st._client = True, type("C", (), {"session_id": "s"})()
        monkeypatch.setattr(M, "_get_state", lambda: st)
        got = asyncio.run(M.mcp.call_tool("inspect", args))
        env = json.loads((got[0][0] if isinstance(got, tuple) else got[0]).text)
        assert env["ok"] is True, env                    # two refusals are equal too, and prove nothing
        return env
    return run


def scheme(n, **k):
    return {"scheme_id": n, "type": "murder", "category": "hostile", "is_secret": True, "exposed": True, "dangerous": True,
            "success_chance": 40, "secrecy": 60, **k}


def plots(*rows):
    return {"query_incoming_schemes": {"character_id": ME, "incoming_schemes": list(rows), "count": len(rows),
                                       "dangerous_count": sum(1 for r in rows if r["dangerous"])}}


def test_a_found_out_plot_does_not_say_who_runs_it(ask):
    """The discovery event: "While we do not yet know who, someone is plotting to kill" (hostile_scheme_discovery.2001)."""
    a, b = (ask(plots(scheme(1, schemer_id=w, schemer_name=n, start_date=d)), subject="incoming_schemes")
            for w, n, d in ((HIM, "Harald", "1067.1.1"), (OTHER, "Sweyn", "1066.12.1")))
    assert a == b and len(a["result"]["incoming_schemes"]) == 1 and "who is behind" in a["result"]["parity_note"]


def test_an_open_scheme_against_the_seat_is_on_no_screen(ask):
    sway = scheme(2, type="sway", is_secret=False, exposed=False, dangerous=False, schemer_id=HIM)
    assert ask(plots(sway), subject="incoming_schemes") == ask(plots(), subject="incoming_schemes")


def test_another_rulers_schemes_are_not_shown_even_one_against_the_seat(ask):
    """His list with a plot on it would name who is behind the plot the seat's own list leaves nameless."""
    def his(*rows):
        return ask({"query_schemes": {"character_id": HIM, "schemes": list(rows), "count": len(rows)}},
                   subject="schemes", character_id=HIM)
    none = his()
    assert his(scheme(1, owner_id=HIM, target_id=ME)) == none
    assert his(scheme(1, owner_id=HIM, target_id=OTHER)) == none
    assert his(scheme(1, type="sway", is_secret=False, exposed=False, owner_id=HIM, target_id=OTHER)) == none
    assert "not shown" in none["result"]["parity_note"]


def test_the_schemes_against_another_are_the_seats_own_only(ask):
    def on_him(*rows):
        return ask({"query_incoming_schemes": {"character_id": HIM, "incoming_schemes": list(rows), "count": len(rows)}},
                   subject="incoming_schemes", character_id=HIM)["result"]["incoming_schemes"]
    mine = scheme(1, schemer_id=ME)
    assert on_him(scheme(2, schemer_id=OTHER), mine) == [mine] and on_him(scheme(2, schemer_id=OTHER)) == []


def faction(chance, discontent=100.0, power=95.0, **more):
    """The bridge's rows of one faction: its `ultimatum` is ai_may_press only while the leader's chance is over 0."""
    may = chance > 0 and discontent >= 100
    st = {"ultimatum": "ai_may_press" if may else "none", **({"ai_press_chance_pct": chance} if may else {}), **more}
    thr = {"faction_id": 7, "type": "independence_faction", "leader_id": HIM, "discontent": discontent, "power_ratio": power,
           "power_pct_of_liege": power, "at_war": False, **st, "cooldown_active": "demand_cooldown_until" in more,
           "ultimatum_progress_pct": chance, "ultimatum_active": may, "can_fire_ultimatum": may,
           "threat_level": "critical" if may else "high"}
    row = {"faction_id": 7, "type": "independence_faction", "leader_character_id": HIM, "members": [HIM], "member_count": 1,
           "member_rows": [{"id": HIM, "name": "H", "military_strength": 900}], "discontent_pct": discontent, "power_ratio": power,
           "at_war": False, **st}
    return {"query_factions": {"character_id": ME, "discontent_threshold_pct": 100.0, "factions": [row], "faction_count": 1},
            "query_faction_threat": {"character_id": ME, "discontent_threshold_pct": 100.0, "factions": [thr], "faction_count": 1,
                                     "critical_threats": int(may), "high_threats": int(not may)},
            "query_character": lambda p: {"id": p.get("character_id") or ME, "age": 40, "gold": 10.0, "alive": True}}


def test_a_factions_demand_does_not_say_whether_its_leader_would_press(ask):
    never, soon = ask(faction(0.0), subject="factions", character_id=ME), ask(faction(62.0), subject="factions", character_id=ME)
    assert never == soon
    row = never["result"]["factions"][0]
    assert row["ultimatum"] == "ai_may_press" and "threat_level" not in row          # what the full bar says
    assert ask(faction(0.0, discontent=40.0), subject="factions", character_id=ME)["result"]["factions"][0]["ultimatum"] == "none"


def test_the_wait_after_a_demand_is_the_leaders_alone_to_know():
    """The game writes the date as the demand is pressed, five days before its letter reaches the liege."""
    row = faction(0.0, demand_cooldown_until="1068.1.1")["query_factions"]
    own = P.received("query_factions", {"character_id": ME}, row, [ME])["factions"][0]
    assert own == P.received("query_factions", {"character_id": ME}, faction(0.0)["query_factions"], [ME])["factions"][0]
    assert own["ultimatum"] == "ai_may_press"
    threat = P.received("query_faction_threat", {"character_id": ME}, {"factions": [{"faction_id": 7, "discontent": 100.0,
                        "ultimatum": "none", "demand_cooldown_until": "1068.1.1"}]}, [ME])["factions"][0]
    assert threat["ultimatum"] == "ai_may_press" and "demand_cooldown_until" not in threat
    his = P.received("query_factions", {"character_id": OTHER}, row, [ME])["factions"][0]
    assert "demand_cooldown_until" not in his and his["ultimatum"] == "ai_may_press"

    def joinable(lead):
        rows = [{"faction_id": 7, "is_leader": lead, "demand": {"discontent": 50.0, "ultimatum": "none",
                                                               "demand_cooldown_until": "1068.1.1"}}]
        return P.received("query_joinable_factions", {"actor_id": ME}, {"factions": rows}, [ME])["factions"][0]["demand"]
    assert "demand_cooldown_until" in joinable(True) and "demand_cooldown_until" not in joinable(False)


def test_another_rulers_laws_say_not_shown_never_none(ask):
    def laws(ca):
        rows = [{"name": "male_preference_law", "group_name": "succession_gender_laws"},
                {"name": "partition_succession_law", "group_name": "succession_order_laws"}]
        rows += [{"name": f"crown_authority_{ca}", "group_name": "crown_authority", "level": ca, "max_level": 3}] if ca is not None else []
        return ask({"query_realm_laws": {"character_id": HIM, "active_laws": rows, "law_count": len(rows)},
                    "query_character": lambda p: {"id": p.get("character_id"), "age": 40, "children": [], "liege_id": 0,
                                                  "primary_title_id": 55},
                    "query_title_succession": {"title_id": 55, "title_laws": []}}, subject="laws", character_id=HIM)
    a = laws(3)
    assert a == laws(0) == laws(None)
    now = a["result"]["succession_and_crown"]
    assert "not shown" in now["realm"]["crown_authority"] and "not shown" in now["realm"]["other_laws"]
    assert "not shown" in now["changes"] and now["primary_title"]["title_id"] == 55


def test_the_vassal_limit_is_on_a_players_own_realm_screen_only(ask):
    def realm(n):
        return ask({"query_realm": {"character_id": HIM, "domain_limit": 6, "vassal_count": 9, "vassal_limit": n}},
                   subject="realm", character_id=HIM)
    a = realm(20)
    assert a == realm(60) and "vassal_limit" in a["result"]["hidden_from_player"] and a["result"]["domain_limit"] == 6


def test_how_another_rulers_sieges_stand_is_not_said(ask):
    def his(*sieges):
        return ask({"query_wars": {"character_id": HIM, "wars": [{"war_id": 3, "primary_attacker": HIM, "primary_defender": OTHER, "war_score": 12.0, "sieges": list(sieges)}], "war_count": 1}},
                   subject="wars", character_id=HIM)
    a = his({"siege_id": 1, "progress_pct": 80, "besieger_id": HIM})
    assert a == his() and "sieges" in a["result"]["wars"][0]["hidden_from_player"] and a["result"]["wars"][0]["war_score"] == 12.0


def test_the_engines_own_prestige_tail_is_on_no_screen(ask):
    def him(n):
        return ask({"query_character": {"id": HIM, "alive": True, "monthly_change": {"prestige": 1.5, "piety": 2.0, "prestige_tail": n}}},
                   subject="character", character_id=HIM)
    assert him(0.0) == him(3.0) and him(0.0)["result"]["monthly_change"] == {"prestige": 1.5, "piety": 2.0}


def test_a_refused_claim_and_an_open_one_read_the_same(ask):
    """CONTROL (green before the rule too). The words for what is held back are the same whether the bridge gave a reason (it does on a refusal only)."""
    def claims(**k):
        return ask({"query_claims": {"character_id": HIM, "claims": [{"title_id": 5, "holder_id": OTHER, **k}], "claim_count": 1}},
                   subject="claims", character_id=HIM)
    assert claims(declarable=True) == claims(declarable=False, block_reason="truce")


@pytest.mark.parametrize("a, b, liege", [(HIM, ME, 0), (HIM, OTHER, OTHER)])
def test_the_reasons_for_his_opinion_carry_no_start_and_no_secret_affair(ask, a, b, liege):
    def why(**k):
        extra = k.pop("affair", [])
        return ask({"query_opinion_breakdown": {"actor_id": a, "target_id": b, "total_opinion": 40, "active_modifiers": [
            {"modifier": "gift_opinion", "value": 20, **k}, *extra], "modifier_count": 1 + len(extra)},
            "query_character": {"id": HIM, "liege_id": liege}}, subject="opinion_breakdown", character_id=a, target_id=b)
    x = why(base_value=30, start_date="1066.1.1", end_date="1069.1.1")
    assert x == why(base_value=20, start_date="1067.5.1", end_date="1069.1.1")
    assert x["result"]["active_modifiers"] == [{"modifier": opinion_text.words("gift_opinion"), "value": 20, "end_date": "1069.1.1"}]
    if b != ME:
        assert why(affair=[{"modifier": "lover", "value": 60}]) == why()


def test_the_map_lists_other_armies_in_sight_only(monkeypatch):
    """docs: whether the game draws an army in the fog of war is not settled; one there is left out in the same words."""
    import map_view as V
    import title_table as T
    rows = [{"title_id": n, "key": k, "holder_id": h, "realm_ruler_id": h, "you_control": h == ME, "duchy": "d_x"}
            for n, k, h in ((1, "c_mine", ME), (2, "c_next", HIM), (3, "c_far", HIM))]
    graph = {"c_mine": {"edges": {"c_next": "land"}}, "c_next": {"edges": {"c_mine": "land", "c_far": "land"}},
             "c_far": {"edges": {"c_next": "land"}}}

    async def table(*a, **k):
        return {"title_key": "k_x", "counties": rows, "realms": []}, [], None
    monkeypatch.setattr(T, "title_table", table)
    monkeypatch.setattr(V, "parse_graph", lambda t: {})
    monkeypatch.setattr(V, "merge_graphs", lambda g: graph)

    def look(where):
        class Gw:
            health = "ok"

            def game(self):
                return {}

            async def read(self, action, p):
                ids = (p.get("others_in_counties") or "").split(",")
                if action == "query_armies":
                    there = [{"army_id": 9, "men": 700, "owner_id": HIM, "county_id": where}] if str(where) in ids else []
                    return {"armies": [], "others": there, "others_total": len(there)}
                return {"text": "x"} if action == "query_map_graph" else {"wars": []} if action == "query_wars" else {}

            async def read_many(self, reqs):
                return [await self.read(a, p) for a, p in reqs]
        res, _, blk = asyncio.run(V.digest(Gw(), me=ME, title_key="k_x", layers="mil"))
        assert blk is None
        return res
    assert "other 9:700" in look(2)["text"] and "other 9" not in look(3)["text"]
    assert look(3) == look(0) and "elsewhere" in look(3)["unread"]["other_armies_out_of_sight"]


@pytest.mark.parametrize("holder, seen", [(HIM, 5), (ME, 7)])
def test_the_line_to_anothers_title_is_five_long(ask, holder, seen):
    def line(n):
        return ask({"query_title_succession": {"title_id": 55, "current_holder_id": holder, "primary_heir_id": 1, "heir_count": n,
                                               "heirs": [{"position": i, "character_id": i} for i in range(1, n + 1)]}},
                   subject="title_succession", title_id="55", character_id=ME)["result"]
    assert len(line(7)["heirs"]) == seen and (line(7) == line(6)) is (seen == 5)
    assert len(line(3)["heirs"]) == 3
    raw = {"character_id": HIM, "titles": [{"title_id": 5, "heir_count": 9, "heirs": [{"id": i} for i in range(9)]}]}
    t = P.received("query_succession", {"character_id": HIM}, raw, [ME])["titles"][0]
    assert len(t["heirs"]) == 5 and "heir_count" not in t and "not said" in t["line_note"]


def realm_rows(income):
    """query_realm(character_ids)'s rows: each is a whole query_realm reply (query_handlers.cpp realm_reply), which
    test_reply_key_census does not follow into the batch: hence the assignments."""
    row = {"character_id": HIM}
    row["military_strength"], row["income"] = 900, income
    return [row]


COMPOSED = ("character", "realm", "title", "map", "threats", "truces", "guardian_candidates", "heir_plan", "factions",
            "succession", "claims", "diplomacy", "marriage", "council", "vassals", "relations")


@pytest.mark.parametrize("subject", COMPOSED)
def test_no_composed_subject_turns_on_a_hidden_value(ask, subject):
    """Followed outward from the input: every read of another person carries these hidden values, and only they differ.
    Whatever a composer reckons from one, under whatever name, would show here."""
    def world(boldness, health, stress, opinion, income, chance):
        def person(p):
            i = int(p.get("character_id") or ME)
            r = {"id": i, "name": f"N{i}", "alive": True, "age": 12 if i == 501 else 40, "is_ai": i != ME, "gold": 50.0,
                 "ruler_tier": 3, "military_strength": 900, "culture_id": 7, "dynasty_id": 3, "top_liege_id": i, "liege_id": 0,
                 "children": [501] if i == ME else [], "primary_title_id": 55, "skills": {"martial": 9, "learning": 12}, "traits": []}
            return r if i == ME else {**r, "personality": {"honor": boldness, "boldness": boldness},
                                      "health": health, "stress": stress, "income_breakdown": {"total_monthly": income},
                                      "designated_heir_id": int(income)}
        ally = [{"ally_id": OTHER, "military_strength": 800}, {"ally_id": HIM, "military_strength": 700}]
        def county(n, k, h):
            return {"county_id": n, "title_id": n, "key": k, "name": k, "holder_id": h, "top_liege_id": h, "you_control": h == ME,
                    "tier": 2}
        land = [county(1, "c_a", ME), county(2, "c_b", HIM)]
        return {**faction(chance), "query_character": person,
                "query_opinion": lambda p: {"actor_id": p.get("actor_id"), "target_id": p.get("target_id"), "opinion":
                                            5 if ME in (int(p.get("actor_id") or 0), int(p.get("target_id") or 0)) else opinion},
                "query_alliances": {"own_military_strength": 900, "total_callable_strength": 2400, "alliances": ally},
                "query_realm": lambda p: {"character_id": int(p.get("character_id") or ME), "military_strength": 900, "realm_size": 9,
                                          "primary_title_key": "k_x", "income": income,
                                          "realms": realm_rows(income)},
                "query_dejure_progress": {"title_key": "k_x", "title_id": 55, "held": 1, "total": 2, "counties": land},
                "query_de_jure": lambda p: {"title": {"title_id": 55, "key": "k_x", "tier": 4}, "de_jure_children": land},
                "query_title_hierarchy": {"held_titles": [land[0]], "held_title_count": 1},
                "query_map_graph": {"text": "nodes 2\nc_a c_b\n"}, "search_characters": {"characters": [person({"character_id": OTHER})]},
                "query_council": {"council": [{"position_key": "councillor_marshal", "holder_id": HIM, "skills": {"martial": 9}}]},
                "query_vassal_loyalty": {"vassals": [{"id": HIM, "opinion_of_me": 12, "in_faction": True}]},
                "query_claims": {"claims": [{"title_id": 1, "holder_id": ME, "pressed": True}]},
                "query_marriage_candidates": {"candidates": [{"id": OTHER, "age": 20, "is_female": True}]},
                "query_relations": {"truces": [], "truces_on_him": [], "alliances": []},
                "query_succession": {"primary_heir_id": 501, "titles": []}, "query_wars": {"wars": []}, "get_active_wars": {"wars": []}}
    title = {"title_key": "k_x"} if subject in ("title", "map") else {}
    who = HIM if subject in ("character", "realm") else ME
    a = ask(world(-90, 0.6, 10, -80, 1.0, 0.0), subject=subject, character_id=who, **title)
    b = ask(world(90, 0.9, 90, 80, 40.0, 70.0), subject=subject, character_id=who, **title)
    # the game's own words for a character are shown: his personality's differ here, his health's do not
    drop = lambda v: ({k: drop(x) for k, x in v.items() if k != "personality_in_words"} if isinstance(v, dict)  # noqa: E731
                      else [drop(x) for x in v] if isinstance(v, list) else v)
    assert drop(a) == drop(b) and len(json.dumps(a["result"])) > 60, a


def test_a_real_father_is_never_said():
    assert P.without_wire_only({"me": {"father_id": 3, "real_father_id": 9}}) == {"me": {"father_id": 3}}


def test_a_weak_heir_is_told_by_the_word_on_his_window():
    import succession_reads as S
    weak = S.heir_facts({"id": 5, "age": 30, "health_in_words": "Poor"})
    assert weak["weak"] is True and weak["health_in_words"] == "Poor"
    assert S.heir_facts({"id": 5, "age": 30, "health_in_words": "Fine"})["weak"] is False
