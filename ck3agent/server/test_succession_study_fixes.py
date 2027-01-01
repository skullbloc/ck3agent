"""The succession study's fixes wired into the tools.

Recorded replies: fixtures/succession_study_replies.json.gz (built by a
research-tree script from the calls files of three seated 1066 Ireland games). What each fixture holds and what is inferred:

* game A (1071): the seat's observe at 1071.12.22 named the breaker 15819 (a granddaughter) taking Athlone;
  Murchad's own character read (1071.08.14: children [36124, 37111, 37528], tier 2, health 4.35). The
  game gave the son 37528 two counties at the 1082 death. INFERRED (not in any read): 36124 and 37111
  dead by 1071 (the primary heir 66780 is not a child, and the 1082 split gave 37111 nothing).
* game B (1071.09.16): breaker 32805, Murchad's brother; children [36124, 37111, 37528] read the same day.
  INFERRED: all three alive then (Donnchad 37528 became primary only in 1076).
* game C (1072.06.14): breaker 32805 again; at the 1078 death the son 37111 took his share.
  INFERRED: 37528 not alive then (the verdict counted 3 heirs: 36124, 32805, 37111).

Each recorded case drives succession_plan through the real code with the bridge's OLD simulation reply
(the line's split, exactly the breaker the seat was shown) and asserts the reply names the game's
heirs: red without the rule (the reply repeats the recorded breaker), green with it.
"""
import asyncio
import gzip
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import partition_forecast as PF  # noqa: E402
from test_partition_forecast import library  # noqa: E402
import redesign as R  # noqa: E402

REC = json.load(gzip.open(os.path.join(HERE, "fixtures", "succession_study_replies.json.gz")))
CONF, MALE_PREF = "confederate_partition_succession_law", "male_preference_law"
LAWS = [{"name": CONF, "group_name": "succession_order_laws"},
        {"name": MALE_PREF, "group_name": "succession_gender_laws"}]


def run(c):
    return asyncio.run(c)


def recorded_succession(key):
    return REC[key]["result"]["succession"]


def old_sim(succ, primary_titles, extra_heirs=()):
    """The bridge's superseded simulation reply as the seat's verdict read it: the player heir with his
    titles, the breaker with the titles the record says he takes, and the rest of the line's split."""
    p, b = succ["primary_heir"], succ["breaker"]
    heirs = [{"character_id": p["id"], "name": p["name"], "is_player_heir": True,
              "titles": primary_titles},
             {"character_id": b["id"], "name": b["name"], "is_player_heir": False, "titles": b["takes"]}]
    for h in extra_heirs:
        heirs.append({"character_id": h, "name": None, "is_player_heir": False, "titles": []})
    return {"primary_title_id": 463, "heirs": heirs}


def county(tid, key):
    return {"title_id": tid, "tier": 2, "key": key, "name": key[2:].title(), "succession_type": "partition"}


def tmap(sim):
    """query_title_succession_map as the bridge sends it under partition: every title's cached line head
    is the primary heir, splits_away false (a recorded run, 1088: three titles, all false)."""
    ph = sim["heirs"][0]["character_id"]
    rows = [dict(t, title_key=t["key"], title_name=t["name"], succession_law="partition",
                 title_division="partition", projected_heir_id=ph, projected_heir_name="x", splits_away=False)
            for h in sim["heirs"] for t in h["titles"]]
    return {"primary_title_id": 463, "primary_heir_id": ph, "titles": rows, "any_splits": False, "status": "ok"}


class Gw:
    health = "ok"

    def __init__(self, ruler, kids, sim, laws=LAWS, dynasty=None, extra=None):
        self.ruler = ruler
        self.kids = kids
        self.sim = sim
        self.laws = laws
        self.dynasty = dynasty if dynasty is not None else {"head_character_id": ruler["id"], "prestige": 420.0}
        self.extra = dict(extra or {})
        self.reads = []

    async def actor_gate(self):
        return None

    async def read(self, action, params=None):
        p = dict(params or {})
        self.reads.append((action, p))
        if action in self.extra:
            r = self.extra[action]
            return r(p) if callable(r) else r
        if action == "query_character":
            cid = int(p.get("character_id") or self.ruler["id"])
            return self.ruler if cid == self.ruler["id"] else self.kids.get(cid, {})
        if action == "query_succession_simulation":
            return self.sim
        if action == "query_title_succession_map":
            return tmap(self.sim)
        if action == "query_realm_laws":
            return {"active_laws": self.laws}
        if action == "query_dynasty":
            return dict(self.dynasty, dynasty_id=p.get("dynasty_id"))
        return {}

    async def read_many(self, reqs):
        return [await self.read(a, p) for a, p in reqs]

    def game(self):
        return {"tick": 1, "date": "1071.12.22", "paused": True}


def kid(cid, name, alive=True, female=False, age=20, traits=(), **kw):
    return {"id": cid, "name": name, "alive": alive, "is_female": female, "age": age,
            "traits": [{"name": t} for t in traits], "ruler_tier": 0, "faith_id": 23, "dynasty_id": 1838, **kw}


#: the recorded character reads' fields the code reads, as literals (the census of test doubles checks their keys
#: against the bridge's emitter); test_A0 checks each value against the recorded reply
RULER_A = {"id": 31506, "name": "Murchad", "alive": True, "is_female": False, "age": 46, "health": 4.35,
           "children": [36124, 37111, 37528], "ruler_tier": 2, "dynasty_id": 1838, "faith_id": 23,
           "piety": 588.8, "prestige": -39.71}
RULER_B = {"id": 31506, "name": "Murchad", "alive": True, "is_female": False, "age": 46, "health": 4.22,
           "children": [36124, 37111, 37528], "ruler_tier": 2, "dynasty_id": 1838, "faith_id": 23,
           "piety": 599.7, "prestige": 148.9}


def ruler_a():
    return dict(RULER_A)


def test_A0_the_ruler_doubles_are_the_recorded_reads():
    for lit, key in ((RULER_A, "a_character_1071_08_14"), (RULER_B, "b_character_1071_09_16")):
        rec = REC[key]["result"]
        assert {k: rec[k] for k in lit} == lit, key


def plan(gw):
    env = run(R.succession_plan_impl(gw, character_id=gw.ruler["id"]))
    assert env["ok"], env
    return env["result"]


# ── the partition forecast: the recorded cases ───────────────────────────────────────────────

def split_a():
    """The library's reply for the recorded realm of run a: the grandson first, the living younger son's share beside."""
    return library({"primary_title_id": 463, "heirs": [
        {"character_id": 66780, "name": "Culdub", "is_player_heir": True,
         "titles": [county(463, "c_dublin"), county(513, "c_ossory"), county(501, "c_breifne")]},
        {"character_id": 37528, "name": "Donnchad", "is_player_heir": False,
         "titles": [county(469, "c_athlone"), county(508, "c_leinster")]}]}, line_not_partition_heirs=[15819])


def test_A1_run_a_names_the_son_who_takes_land_and_his_titles():
    kids = {37528: kid(37528, "Donnchad", age=16)}
    gw = Gw(ruler_a(), kids, split_a())
    out = plan(gw)
    assert out["outcome"] == "splits" and out["eligible_heir_count"] == 2
    assert out["breaker"] == {"id": 37528, "name": "Donnchad", "fate": "leaves_realm",
                              "takes": ["c_athlone", "c_leinster"], "source": "partition_forecast"}
    assert out["partition_verdict"]["bottom_line"] == ("If you died today, as the toolkit works out the split: Donnchad gets c_athlone, c_leinster and leaves the "
                                                       "realm. Culdub gets the rest.")
    assert [h["id"] for h in out["levers"]["heirs"]] == [66780, 37528]
    rows = {t["key"]: t for t in out["per_title_map"]["titles"]}
    assert rows["c_athlone"]["splits_away"] is True and rows["c_leinster"]["heir_id"] == 37528
    assert rows["c_dublin"]["splits_away"] is False and rows["c_ossory"]["splits_away"] is False


def test_A5_an_older_librarys_reply_is_undetermined_not_split():
    succ = recorded_succession("b_observe_1071_09_16")
    assert succ["breaker"]["id"] == 32805                    # the record: a brother, who takes no share
    out = plan(Gw(dict(RULER_B), {}, old_sim(succ, [county(463, "c_dublin")])))
    assert out["outcome"] == "undetermined" and out["passes_intact"] is None and out["breaker"] is None
    assert "older form" in out["partition_forecast"]["refused"] and "older form" in out["undetermined_reason"]
    assert out["partition_forecast"]["retry"] == PF.RETRY_CLOSED and "partition_verdict" not in out


# ── the levers ───────────────────────────────────────────────────────

def lever_sim():
    return split_a()


def lever_kids():
    return {36124: kid(36124, "Domnall", alive=False), 37111: kid(37111, "Enna", alive=False),
            37528: kid(37528, "Donnchad")}


def test_B1_vows_and_disinherit_are_priced():
    ruler = dict(RULER_A)          # piety 588.8 (recorded), prestige -39.71 (recorded)
    kids = lever_kids()
    sim = lever_sim()
    # query_dynasty's `prestige` is the ACCUMULATED renown; `renown` is what a price is paid from
    out = plan(Gw(ruler, kids, sim, dynasty={"head_character_id": 31506, "prestige": 1470.0, "renown": 420.0}))
    t = out["levers"]["take_out_of_split"]
    v, = t["vows"]
    assert v["son_id"] == 37528 and v["price"] == {"piety": 350} and v["you_hold"]["piety"] == 588.8
    assert v["allowed_now"] is None and v["why_not"] is None          # nothing read refuses; his answer unread
    assert v["call"]["args"]["args"] == {"interaction": "take_vows_interaction", "target_id": 37528}
    assert t["after"] == PF.AFTER_LEVER and "after" not in v      # no split is worked out here for a changed family
    d, = t["disinherit"]
    # A younger share under partition is heir of the titles he takes (any_heir_title): +150 prestige,
    # +75 x era renown (live: the game priced each son 300 / 300). A test run's 150 was a son
    # who was heir of nothing (one county, no split)
    assert d["price"]["prestige"] == 300 and d["price"]["renown"] == 300
    assert d["allowed_now"] is None and any("prestige -39, the price estimated 300" in w for w in d["why_not"])
    assert out["levers"]["disinherit"]["dynasty_renown"] == 420.0


def test_B2_disinherit_needs_the_dynasty_head_and_renown():
    ruler = dict(RULER_A, prestige=500.0)
    kids = lever_kids()
    sim = lever_sim()
    out = plan(Gw(ruler, kids, sim, dynasty={"head_character_id": 999, "prestige": 1400.0, "renown": 100.0}))
    d, = out["levers"]["take_out_of_split"]["disinherit"]
    assert d["allowed_now"] is False
    assert any("not your dynasty's head" in w for w in d["why_not"])
    assert any("renown 100, the price estimated 300" in w for w in d["why_not"])
    ok = plan(Gw(ruler, kids, sim, dynasty={"head_character_id": 31506, "prestige": 1400.0, "renown": 400.0}))
    assert ok["levers"]["take_out_of_split"]["disinherit"][0]["allowed_now"] is None     # the game's own check was not read


def test_B3_vows_refused_for_a_landed_or_poor_ruler():
    ruler = dict(RULER_A, piety=100.0)
    kids = lever_kids()
    sim = lever_sim()
    kids[37528] = kid(37528, "Donnchad", ruler_tier=2)
    out = plan(Gw(ruler, kids, sim))
    v, = out["levers"]["take_out_of_split"]["vows"]
    assert v["allowed_now"] is False
    assert any("holds land" in w for w in v["why_not"]) and any("piety 100 < 350" in w for w in v["why_not"])
    d, = out["levers"]["take_out_of_split"]["disinherit"]
    assert d["price"] == {"prestige": 900, "renown": 450, "era_factor": d["price"]["era_factor"]}   # landed


def test_B4_no_lever_rows_when_nothing_splits():
    ruler = dict(ruler_a(), children=[37528])
    sim = library({"primary_title_id": 463, "heirs": [{"character_id": 37528, "is_player_heir": True,
                                                       "titles": [county(463, "c_dublin")]}]})
    out = plan(Gw(ruler, {37528: kid(37528, "Donnchad")}, sim))
    assert out["outcome"] == "intact" and "take_out_of_split" not in out["levers"]


# ── the ruler's health and the news rows ────────────────────────────

def test_C3_succession_plan_carries_health_and_no_fitted_estimate():
    """Player parity: the health, the window's word for it and the age; no death band, no ETA, no advice."""
    ruler = dict(RULER_A, health=1.0, age=60)
    out = plan(Gw(ruler, lever_kids(), lever_sim()))
    for k in ("succession_eta_years", "succession_eta_basis", "death_estimate"):
        assert k not in out, k
    assert out["ruler_health"]["health_in_words"] == "Near death" and "health" not in out["ruler_health"] and out["ruler_health"]["age"] == 60
    assert "warning" not in out["ruler_health"]


def _snap(age, health, split, titles=None):
    import news as N
    return N.snapshot(actor_id=31506, date="1078.01.01", chr_sect={"age": age, "health": health},
                      wars={}, claims={}, council=None, heir=None, split=split,
                      held={"held_titles": titles or []})


def test_C4_split_ahead_fires_once_per_taker_set_at_any_age_and_health():
    import news as N
    split = {"takers": [66780, 37528], "intact": False, "leaves_realm": [37528]}
    old = _snap(30, 6.0, split)
    rows = N.split_rows(None, old, {})
    assert rows["heir_split_ahead"]["leaves_realm"] == [37528]
    assert rows["heir_split_ahead"]["next"]["tool"] == "succession_plan" and "why_now" not in rows["heir_split_ahead"]
    again = _snap(53, 3.7, split)
    assert N.split_rows(old, again, {}) == {}                   # once per taker set
    more = _snap(53, 3.7, dict(split, takers=[66780, 37528, 80000], leaves_realm=[37528, 80000]))
    assert "heir_split_ahead" in N.split_rows(again, more, {})


def test_C5_inheriting_a_county_turns_the_succession_split():
    import news as N
    before = _snap(42, 4.6, {"takers": [36124], "intact": True})
    after = _snap(42, 4.6, {"takers": [36124, 37111, 37528], "intact": False, "leaves_realm": [37111, 37528]})
    rows = N.split_rows(before, after, {"titles_gained": [{"title_id": 508, "key": "c_leinster"}]})
    assert rows["succession_turned_split"]["titles_gained_this_step"] == ["c_leinster"]
    assert rows["heir_split_ahead"]["leaves_realm"] == [37111, 37528]


# ── threats ──────────────────────────────────────────────────────────

GRAPH = """# NODES
@dublin +meath/ireland !31506
@athlone +meath/ireland !29585
@leinster +leinster/ireland !27052
# EDGES
@dublin > athlone leinster
"""


def _threat_gw(cbs_by_attacker, my_counties=1, tier=2, claims=None):
    """`cbs_by_attacker` answers query_cbs_for_target (which the parity read must not ask); `claims`
    {neighbour id: [query_claims rows]}."""
    me = {"id": 31506, "ruler_tier": tier, "military_strength": 500, "culture_id": 7}

    def char(p):
        cid = p.get("character_id")
        return {31506: me, 29585: {"id": 29585, "name": "Conchobar", "top_liege_id": 29585, "ruler_tier": 2,
                                   "military_strength": 571},
                27052: {"id": 27052, "name": "Diarmait", "top_liege_id": 27052, "ruler_tier": 2,
                        "culture_id": 7, "military_strength": 1400}}.get(cid, {})

    def realm(p):
        return {"military_strength": 500, "realm_total_counties": my_counties, "ruler_tier": tier}

    extra = {"query_title_hierarchy": {"held_titles": [{"key": "c_dublin", "tier": 2}]},
             "query_map_graph": {"text": GRAPH}, "query_character": char, "query_realm": realm,
             "get_active_wars": {"wars": []},
             "query_cbs_for_target": lambda p: {"status": "ok", "cbs": cbs_by_attacker.get(p["attacker_id"], [])},
             "query_innovation_progress": {"innovations": [{"name": "innovation_casus_belli", "is_known": True}]},
             "query_claims": lambda p: {"claims": (claims or {}).get(p.get("character_id"), [])}}
    return Gw(me, {}, {}, extra=extra)


def test_D1_threats_lists_what_a_player_sees_and_never_asks_his_casus_belli():
    """Player parity: no live casus-belli check with a neighbour as attacker; his claims on your titles,
    his strength, the vassalization rule for a higher tier."""
    import threats as T
    T.reset()
    gw = _threat_gw({27052: [{"cb_key": "claim_cb", "valid": True}]}, tier=1,
                    claims={27052: [{"title_id": 463, "holder_id": 31506}, {"title_id": 999, "holder_id": 5}]})
    res = run(T.read(gw, 31506))
    a = {r["id"]: r for r in res["attackers"]}
    assert [r["id"] for r in res["attackers"]] == [27052, 29585]            # strongest first
    assert a[27052]["claims_on_your_titles"] == [463] and a[27052]["x_yours"] == 2.8
    assert a[27052]["grounds"] == ["claim", "higher_rank"] and "can_declare" not in a[27052]
    assert "claims_on_your_titles" not in a[29585]
    assert a[27052]["vassalization"]["limit"] == 7 and "valid_now" not in a[27052]["vassalization"]
    assert "not known" in a[27052]["vassalization"]["forced"] and res["vassalization"]["limit_read"] == 7
    for part in ("perk", "struggle phase", "conqueror"):         # the condition that decides it is named and unread
        assert part in a[27052]["vassalization"]["forced"] and part in res["vassalization"]["rule"]
    assert not [x for x, _ in gw.reads if x == "query_cbs_for_target"]
    assert "farther than two map steps" in res["not_covered"]


def test_D2_a_crown_does_not_close_it_to_an_emperor_and_new_attackers_are_news():
    import threats as T
    T.reset()
    assert "crown" not in json.dumps(T.vassalization_summary(4, 3))
    run(T.read(_threat_gw({}), 31506))
    before = dict(T._LAST[31506])
    run(T.read(_threat_gw({}, claims={27052: [{"title_id": 463, "holder_id": 31506}]}), 31506))
    assert T.new_attackers(31506, before) == [{"id": 27052, "grounds": ["claim"]}]


def test_D2b_each_news_baseline_sees_a_new_attacker():
    # a live check 1067-1068: the environment's turn news read first; the seat's observe diffed against that
    # shared read and never said it
    import news as N
    import threats as T
    N.reset()
    snap = {"actor_id": 31506, "date": "1066.09.15"}
    run(N.threat_rows(_threat_gw({}), snap, "turn"))
    run(N.threat_rows(_threat_gw({}), snap, "observe"))
    later = {"actor_id": 31506, "date": "1067.03.14"}
    gw = _threat_gw({}, claims={27052: [{"title_id": 463, "holder_id": 31506}]})
    a = run(N.threat_rows(gw, later, "turn"))
    b = run(N.threat_rows(gw, later, "observe"))
    assert a["attackers"][0]["grounds"] == ["claim"] and b["attackers"][0]["grounds"] == ["claim"]
    again = run(N.threat_rows(gw, {"actor_id": 31506, "date": "1067.04.14"}, "observe"))   # within 90 days
    assert again["attackers"] == "not_read_again" and again["read"] == "1067.03.14"
    T.reset()


def test_D3_inspect_threats_is_a_subject():
    assert "threats" in R.INSPECT_SUBJECTS
