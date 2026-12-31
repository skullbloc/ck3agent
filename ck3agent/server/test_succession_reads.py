"""The three succession reads (succession_reads.py): inputs where the seat can still act, never a verdict.

  R1  price_in_hand: the game's price beside the land, the gold, the income and the months to the price
  R2  heir_and_factions: a child or weak heir, or a growing faction, beside the purse and the levers with calls
  R3  demand_inputs: a faction demand's terms, its power against ours, our strength, mercenaries against the gold

Each read: one test on a fixture shaped like the play it is for, a control where it must stay silent, and the
replay of a run that created its target title (fixtures/creation_reads_replay.json, taken
from that run's trajectory): every read produced carries no verdict word, and
none says anything the winning play contradicts (the step it created the title reads the price in hand).
"""
from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import factions as FX  # noqa: E402
import notes as N  # noqa: E402
import redesign as R  # noqa: E402
import reply_fit as F  # noqa: E402
import succession_reads as SR  # noqa: E402
import test_mint_price as TM  # noqa: E402

REPLAY = json.loads((HERE / "fixtures" / "creation_reads_replay.json").read_text())["steps"]


def run(c):
    return asyncio.run(c)


def _clean(read):
    assert SR.verdict_words(read) == [], SR.verdict_words(read)


def test_the_verdict_check_reds_on_advice():
    """CONTROL: the check the reads are graded with finds advice when it is there."""
    assert SR.verdict_words({"x": "you should refuse"}) and SR.verdict_words(["we recommend accepting"])
    assert SR.verdict_words({"note": "it must be paid"}) and not SR.verdict_words({"x": "refusing starts a war"})


# ── R1 ──────────────────────────────────────────────────────────────────────────────────────────────────
def test_r1_land_met_and_gold_short_reads_the_price_not_in_hand():
    """The loss shape: the land the title needs held, the price never in hand (debt from wars)."""
    r = SR.price_in_hand(held=8, need=8, cost=425.0, currency="gold", have=-60.0, monthly_income=4.0)
    assert r["in_hand"] is False and r["land"] == "8/8"
    assert r["short"] == 485.0 and r["months_to_price"] == 122 and "arithmetic" in r["basis"]
    assert r["state"].startswith("price not in hand") and "land met" in r["state"]
    _clean(r)


def test_r1_far_land_is_said_and_an_unread_price_is_no_read():
    r = SR.price_in_hand(held=3, need=8, cost=325.0, currency="gold", have=400.0, monthly_income=2.0)
    assert "land 5 counties short" in r["state"] and r["in_hand"] is True and r["months_to_price"] == 0
    assert SR.price_in_hand(held=8, need=8, cost=None, currency="gold", have=1.0) is None


class _Gw(TM.Gateway):
    """The mint test's gateway with an income read."""

    async def read(self, action, params=None):
        if action == "query_character":
            self.reads.append((action, dict(params or {})))
            return {"id": TM.MURCHAD, "alive": True, "gold": -60.0, "income_breakdown": {"total_monthly": 4.0}}
        return await super().read(action, params)


def test_r1_every_title_requirements_row_carries_it_and_observe_keeps_it_on_page_one():
    gw = _Gw(TM.price_reply(cost=425.0, have=-60.0, engine_valid=False, reasons=["does not have gold 425"]))
    row, blk = run(R.title_requirements(gw, TM.MURCHAD, TM.KEY))
    pih = row["price_in_hand"]
    assert blk is not None and pih["in_hand"] is False and pih["land"] == "8/8"
    assert pih["monthly_income"] == 4.0 and pih["cost"] == 425.0
    # observe's de_jure.next_title carries it when the land is close, and the observe fit keeps that path
    realm = {"primary_title_key": "d_munster"}
    hier = {"held_titles": [{"key": "d_munster", "de_jure_parent_key": TM.KEY}]}
    nt = run(R.next_title_block(gw, TM.MURCHAD, realm, hier))
    assert nt["title"] == TM.KEY and nt["price_in_hand"] == pih
    assert "de_jure.next_title.price_in_hand" in F.SPECS["observe"]["keep"]
    res = {"de_jure": {"next_title": nt}}
    assert "de_jure.next_title.price_in_hand" in F.keep_paths_of(F.SPECS["observe"], res, "observe")


def test_r1_far_land_shows_the_price_too():
    gw = _Gw(TM.price_reply(cost=425.0, have=-60.0, engine_valid=False),
             dejure=dict(TM.DEJURE, held=3))
    nt = run(R.next_title_block(gw, TM.MURCHAD, {"primary_title_key": "d_munster"},
                                {"held_titles": [{"key": "d_munster", "de_jure_parent_key": TM.KEY}]}))
    assert "land 5 counties short" in nt["price_in_hand"]["state"]


# ── R2 ──────────────────────────────────────────────────────────────────────────────────────────────────
LOSS2 = dict(heir={"id": 7, "age": 6, "health": 6.0},
             factions=[{"faction_id": 1, "type": "claimant_faction", "leader_id": 9, "power_ratio": 137.0,
                        "discontent": 40.0, "power_threshold": 80}],
             prev_power={1: 67.0}, gold=-80.0, monthly_income=3.0,
             mercs=[{"company_id": 5, "troops": 900, "price_estimate": 140.0}], offensive_wars=[11])


def test_r2_child_heir_and_a_claimant_faction_at_137_reads_side_by_side():
    r = SR.heir_and_factions(**LOSS2)
    assert r["heir"]["child"] is True and r["heir"]["years_to_adult"] == 10 and "regency" in r["heir"]
    f = r["factions"][0]
    assert f["power_pct"] == 137.0 and f["power_change"] == 70.0 and f["power_threshold"] == 80
    assert f["demand_in"].startswith("about ") and "if_its_war_is_lost" not in f
    assert "if_its_war_is_lost" in SR.faction_rows([{**LOSS2["factions"][0], "at_war": True}])[0]
    assert r["offensive_wars_open"] == [11] and r["purse"]["gold"] == -80.0
    levers = {x["lever"]: x for x in r["levers"]}
    assert set(levers) == {"gift to a member", "imprison the leader", "alliance by marriage", "call an ally",
                           "hire mercenaries"}
    assert all("call" in x for x in levers.values())
    assert levers["hire mercenaries"]["gold_after"] == -220.0
    assert levers["imprison the leader"]["call"]["args"]["candidates"] == [9]
    _clean(r)


def test_r2_every_faction_is_listed_and_none_is_silent():
    assert SR.heir_and_factions(heir={"id": 7, "age": 38}, gold=10, monthly_income=2,
                                factions=[{"faction_id": 1, "type": "claimant_faction", "power_ratio": 7.4}])["factions"][0]["power_pct"] == 7.4
    assert SR.heir_and_factions(heir={"id": 7, "age": 3}, factions=[], gold=10, monthly_income=2) is None


class _FacGw:
    health = "ok"

    def __init__(self, power=224.0, gold=-50.0):
        self.power, self.gold, self.reads, self.writes = power, gold, [], []

    def game(self):
        return {"date": "1080.01.01", "tick": 1}

    async def read(self, action, params=None):
        self.reads.append(action)
        if action == "query_faction_threat":
            return {"factions": [{"faction_id": 3, "type": "claimant_faction", "leader_id": 9,
                                  "power_ratio": self.power, "discontent": 100.0}]}
        if action == "query_factions":
            return {"demand_response": "refuse", "factions": [{"faction_id": 3, "type": "claimant_faction"}]}
        if action == "query_character":
            return {"id": 1, "gold": self.gold, "income_breakdown": {"total_monthly": 2.5}, "age": 20}
        if action == "query_alliances":
            return {"own_military_strength": 400, "total_callable_strength": 400, "alliances": []}
        if action == "query_succession":
            return {"primary_heir_id": 7}
        return {}

    async def write(self, action, params=None):
        self.writes.append(action)
        return {"success": True}


def test_r2_inspect_factions_carries_it():
    env = run(FX.inspect_factions(_FacGw(power=137.0), 1))
    assert "heir_and_factions" in env["result"]
    _clean(env["result"]["heir_and_factions"])


# ── R3 ──────────────────────────────────────────────────────────────────────────────────────────────────
def test_r3_a_demand_at_224_with_no_gold_and_no_allies_reads_its_inputs():
    r = SR.demand_inputs(faction={"faction_id": 3, "type": "claimant_faction", "power_ratio": 224.0,
                                  "discontent": 100.0},
                         strength={"own": 400, "with_allies": 400, "allies": []}, gold=-50.0, monthly_income=2.5,
                         mercs=[{"company_id": 5, "troops": 900, "price_estimate": 140.0}])
    assert r["faction"]["power_pct"] == 224.0 and r["strength"]["allies"] == []
    assert r["strength"]["faction_vs_yours_pct"] == 224.0 and r["purse"]["gold"] == -50.0
    assert "accepting" in r["terms"] and "its_war_if_lost" not in r["terms"]
    assert {x["lever"] for x in r["war_levers"]} == {"call an ally", "hire mercenaries"}
    _clean(r)


def test_r3_respond_demand_reply_carries_it():
    env = run(FX._respond_demand(_FacGw(), {"response": "refuse"}, 1, {"id": 1}))
    di = env["result"]["demand_inputs"]
    assert di[0]["faction"]["power_pct"] == 224.0 and di[0]["strength"]["yours"] == 400
    _clean(di)


# ── the replay of a run that created its target title ───────────────────────────────────────────────────
def _r1(s):
    return SR.price_in_hand(held=s["held"], need=s["need"], cost=s["cost"], currency="gold", have=s["gold"],
                            monthly_income=s["monthly_income"])


def test_replay_r1_reads_every_step_and_the_creation_step_has_the_price_in_hand():
    made = [s for s in REPLAY if s.get("created")]
    assert len(made) == 1 and made[0] is REPLAY[-1]
    read = [(s, _r1(s)) for s in REPLAY if s["cost"] is not None and s["gold"] is not None]
    assert len(read) >= len(REPLAY) - 3
    for s, r in read:
        _clean(r)
        # the read never says the price is in hand while the seat could not pay, and says it at the creation
        assert r["in_hand"] is bool(s.get("created")), s["date"]
    last = _r1(made[0])
    assert last["state"].startswith("price in hand") and "land met" in last["state"]
    # its waiting steps: land met, the price read short, the seat saved (gold rose step on step)
    waiting = [s for s in REPLAY if s["held"] == s["need"] and s["cost"] == made[0]["cost"] and not s.get("created")]
    assert waiting and all("land met" in _r1(s)["state"] for s in waiting)
    golds = [s["gold"] for s in waiting]
    assert golds == sorted(golds)


def test_replay_r2_and_r3_carry_no_verdict_and_list_every_faction():
    for s in REPLAY:
        for f in s.get("factions") or []:
            fac = dict(f, faction_id=1)
            r2 = SR.heir_and_factions(heir=None, factions=[fac], gold=s["gold"], monthly_income=s["monthly_income"])
            _clean(r2)
            assert r2["factions"][0]["power_pct"] == f["power_ratio"], s["date"]
            if s.get("demands_answered"):
                r3 = SR.demand_inputs(faction=fac, gold=s["gold"], monthly_income=s["monthly_income"])
                assert r3["faction"]["power_pct"] == f["power_ratio"]
                _clean(r3)


# ── the notes ────────────────────────────────────────────────────────────────────────────────────────────
TITLE_INSTRUCTION = re.compile(r"\b(do|mint_title|title_key|create|form)\b[^.;]*\b[kdeh]_[a-z_]+")
DOCTRINE = ("title-price-beside-land", "weak-heir-vs-faction", "demand-terms-vs-war")


def test_no_note_of_the_once_set_names_a_title_key_as_an_instruction():
    d = N.derive(N.load(), "munster1066once")
    bad = [n["id"] for n in d["notes"] if TITLE_INSTRUCTION.search(n["text"])]
    assert bad == []
    # CONTROL: the removed line reds
    assert TITLE_INSTRUCTION.search("At 8 counties, 2 duchies, gold: do mint_title title_key=k_ireland.")


def test_the_doctrine_notes_are_general_and_served():
    doc = N.load()
    by = {n["id"]: n for n in doc["notes"]}
    for i in DOCTRINE:
        n = by[i]
        assert not re.search(r"\b[kdeh]_[a-z]", n["text"]) and n["scope"] == "CK3 1.18; any start"
    for s in (None, "munster1066once", "munster1066asked"):
        own = {"demand-two-sides" if s == "munster1066asked" and i == "demand-terms-vs-war" else i for i in DOCTRINE}
        assert own <= {n["id"] for n in N.derive(doc, s)["notes"]}


def test_every_lever_rows_find_call_names_a_value_its_tool_accepts():
    """A `find` pointer names a call the seat can make: query's domain in QUERY_DOMAINS, discover's what in
    DISCOVER_WHATS (the marriage listing is query(domain="marriage_candidates"); discover has no such value)."""
    import tools as T
    rows = SR.lever_rows(leader_ids=[7], gold=1000, mercs=[], imprison=None)
    finds = [r["find"] for r in rows if isinstance(r, dict) and "find" in r]
    assert finds
    for f in finds:
        if f["tool"] == "query":
            assert f["args"]["domain"] in T.QUERY_DOMAINS, f
        elif f["tool"] == "discover":
            assert f["args"]["what"] in T.DISCOVER_WHATS, f
        else:
            assert f["tool"] in ("do", "inspect", "observe"), f
