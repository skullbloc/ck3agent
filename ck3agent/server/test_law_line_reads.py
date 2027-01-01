"""The succession law and crown authority read, and the heirs two deep (law_line_reads).

Fixture: fixtures/law_line_reads_replies.json, bridge replies as recorded (its `_provenance` names each one):
  * munster_1089: Murchad of the Dal gCais (62, d_munster, tier 3) and his five sons, query_character replies of
    one day, with that day's query_succession_simulation;
  * ui_cheinnselaig: a ruler, his son and the son's two sons (query_character, two dates: the shape of two
    generations);
  * realm_laws / law_rows: a query_realm_laws reply and the do(action_class="laws") rows of the same read;
    law_rows_priced: a recorded Munster crown authority row with its prestige_price.
The query_title_succession reply is built from the keys the bridge's handler emits (the row reads its text).

Controls: each row asserts something only the change produces (the forecast under the law in force, the heir's own
heir, the new observe and inspect blocks); without the module every row reds.
"""
import asyncio
import copy
import json
import re
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import law_line_reads as L  # noqa: E402
import partition_forecast as pf  # noqa: E402
import redesign as R  # noqa: E402
from test_partition_forecast import library  # noqa: E402
from succession_reads import VERDICT_RE, strings_of  # noqa: E402

FX = json.loads((HERE / "fixtures" / "law_line_reads_replies.json").read_text())
MUN = {int(k): v for k, v in FX["munster_1089"]["characters"].items()}
MUN_REPLIES = FX["munster_1089"]["replies"]     # recorded bridge replies by action
#: the recorded reply in the form the library answers in now (test_partition_forecast.library)
SIM = MUN_REPLIES["query_succession_simulation"] = library(MUN_REPLIES["query_succession_simulation"])
UIC = {int(k): v for k, v in FX["ui_cheinnselaig"]["characters"].items()}
MURCHAD, BRIAN = 31762, 36303
CONF = "confederate_partition_succession_law"


def run(coro):
    return asyncio.run(coro)


def title_reply(title_laws, heir=BRIAN):
    """query_title_succession of d_munster in the handler's keys (do_query_title_succession)."""
    return {"action": "query_title_succession", "title_id": SIM["primary_title_id"], "title_name": "Munster",
            "title_key": "d_munster", "tier": 3, "current_holder_id": MURCHAD, "succession_order": "inheritance",
            "title_laws": list(title_laws), "gender_law": "male_preference", "title_division": "partition",
            "is_elective": False, "status": "ok", "primary_heir_id": heir}


def munster_forecast(laws=None):
    return pf.forecast_from_reads(sim=SIM, law_names=laws or FX["munster_laws"], ruler_id=MURCHAD)


def no_verdicts(obj):
    bad = [s for s in strings_of(obj) if VERDICT_RE.search(s)]
    assert not bad, bad


def test_the_title_succession_handler_emits_the_keys_the_read_takes():
    src = (HERE.parents[1] / "bridge" / "src" / "query_handlers.cpp").read_text()
    seg = src[src.index('r.value_string("query_title_succession")'):][:4000]
    for k in ("title_laws", "succession_order", "gender_law", "title_division"):
        assert f'r.key("{k}")' in seg, k


# ── gap 1: the laws in force, the changes and their requirements, the next succession under each ──────────
def test_laws_now_reads_the_realm_and_the_primary_title():
    now = L.laws_now(FX["realm_laws"], title_reply([]))
    assert now["realm"]["succession_law"] == "partition_succession_law"
    assert now["realm"]["gender_law"] == "male_preference_law"
    assert now["realm"]["crown_authority"] == {"law": "crown_authority_0", "level": 0, "max_level": 3}
    assert "crowned_king" in now["realm"]["other_laws"]
    assert now["primary_title"]["title_key"] == "d_munster"
    assert now["primary_title"]["in_force"].startswith("the realm's laws")
    own = L.laws_now(FX["realm_laws"], title_reply(["single_heir_succession_law"]))
    assert own["primary_title"]["in_force"] == ["single_heir_succession_law"]
    # a title that did not answer is unread, never "no laws of its own"
    assert L.laws_now(FX["realm_laws"], {})["primary_title"].startswith("unread")
    assert L.laws_now({}, None)["realm"].startswith("unread")


def test_change_rows_keep_the_groups_and_the_requirement_each_row_carries():
    rows = L.change_rows(FX["law_rows"])
    assert {r["group"] for r in rows} == {"crown_authority", "succession_order_laws"}   # crowned_laws left out
    assert len(rows) == len(FX["law_rows"]) - 2
    assert all(r["requirement"].startswith("not checked here") for r in rows)       # these rows carry none
    priced = L.change_rows(FX["law_rows_priced"])
    assert priced[0]["prestige_price"] == 194.4 and priced[0]["to"] == "crown_authority_1"
    assert "requirement" not in priced[0]
    # a succession row with law_reach's conditions keeps them as given
    reached = copy.deepcopy(FX["law_rows"][5])
    reached.update(possible=False, missing=["crown_authority_1"])
    r = L.change_rows([reached])[0]
    assert (r["possible"], r["missing"], r["to"]) == (False, ["crown_authority_1"],
                                                      "confederate_partition_succession_law")


def test_the_next_succession_is_read_for_the_law_in_force_only():
    fc = munster_forecast()
    conf = "confederate_partition_succession_law"
    under = L.next_succession_under(fc, conf, [conf, "single_heir_succession_law", conf])
    assert under[conf]["partition"] is True and under[conf]["intact"] is False
    assert under[conf]["takers"] == fc["takers"] and under[conf]["younger_shares"][0]["takes"]
    assert under["single_heir_succession_law"] == {"unread": L.OTHER_LAW}
    assert L.next_succession_under({"refused": "x"}, conf, [conf])[conf] == {"unread": "x"}
    no_verdicts(under)


def test_law_read_lists_the_changes_or_says_where_they_are():
    fc, now = munster_forecast(), "partition_succession_law"      # the law in force in this reply
    full = L.law_read(FX["realm_laws"], title_reply=title_reply([]), available=FX["law_rows"], forecast=fc)
    succ_to = {r["to"] for r in full["changes"] if r["group"] == "succession_order_laws"}
    assert set(full["next_succession_under"]) == succ_to | {now}
    brief = L.law_read(FX["realm_laws"], forecast=fc)
    assert brief["changes"].endswith(L.CHANGES_WHERE)
    assert set(brief["next_succession_under"]) == {now}
    assert "younger_shares" in full["next_succession_under"][now]
    assert "younger_shares" not in brief["next_succession_under"][now]
    no_verdicts([full, brief])


# ── gap 2: the heir and his own heir ───────────────────────────────────────────────
def test_heirs_two_deep_reads_the_heirs_eldest_son_and_his_age_at_a_succession_today():
    ruler, heir = UIC[31506], pf.child_row(UIC[36124], 36124)
    kids = [pf.child_row(UIC[c], c) for c in UIC[36124]["children"]]
    out = L.heirs_two_deep(ruler=ruler, heir=heir, heir_children=kids, gender_law="male_preference_law")
    assert out["ruler_age"] == 57
    assert out["heir"] == {"id": 36124, "name": "Domnall", "age": 41, "dynasty_id": ruler["dynasty_id"],
                           "ruler_dynasty": True, "child": False}
    second = out["heir_of_heir"]
    assert (second["id"], second["age"]) == (42587, 6)                 # Corccan, the elder of the two
    assert second["child_if_heir_succeeded_today"] is True and second["years_to_adult"] == 10
    assert second["years_younger_than_heir"] == 35
    assert [s["id"] for s in out["heir_of_heir_siblings"]] == [47117]
    assert "shares_at_this_succession" not in out                      # no forecast passed
    no_verdicts(out)


def test_heirs_two_deep_says_none_unread_and_carries_the_partition_shares():
    fc = munster_forecast()
    heir = pf.child_row(MUN[BRIAN], BRIAN)
    out = L.heirs_two_deep(ruler=MUN[MURCHAD], heir=heir, heir_children=[], gender_law="male_preference_law",
                           forecast=fc)
    assert out["heir"]["age"] == 41 and out["heir_of_heir"].startswith("none")
    assert out["shares_at_this_succession"]["takers"] == fc["takers"]
    assert {s["id"] for s in out["shares_at_this_succession"]["younger_shares"]} == set(fc["takers"]) - {BRIAN}
    assert L.heirs_two_deep(ruler=MUN[MURCHAD], heir=heir, heir_children=None,
                            gender_law="male_preference_law")["heir_of_heir"].startswith("unread")
    # a child row whose sex was not read is refused, never guessed a son
    assert L.heirs_two_deep(ruler=MUN[MURCHAD], heir=heir, heir_children=[{"id": 1, "alive": True}],
                            gender_law="male_preference_law")["heir_of_heir"].startswith("unread")
    assert L.heirs_two_deep(ruler=MUN[MURCHAD], heir=None, heir_children=None, gender_law="")["heir"] \
        .startswith("unread")


# ── the surfaces: inspect(subject="laws") and observe's succession block ─────────────
class Gw:
    """Replies by bridge action; query_character from the fixture's characters."""

    def __init__(self, chars, replies):
        self.chars, self.replies, self.reads, self.health = chars, replies, [], "ok"

    async def actor_gate(self):
        return None

    async def read(self, action, params=None):
        params = dict(params or {})
        self.reads.append((action, params))
        if action == "query_character":
            c = self.chars.get(params.get("character_id") or MURCHAD)
            return dict(c, alive=True) if c else {}
        r = self.replies.get(action)
        return copy.deepcopy(r(params) if callable(r) else r) if r is not None else {}

    async def read_many(self, specs):
        return [await self.read(a, p) for a, p in specs]

    async def write(self, action, params=None):
        raise AssertionError(f"a read wrote {action}")

    async def delta_records_since_last(self):
        return []

    def game(self):
        return {"tick": 1, "date": "1089.01.16", "paused": True, "speed": 1}

    async def clock(self):
        return self.game()


def groups_of(rows):
    """query_available_law_changes' groups (do_query_available_law_changes: group_name, current_law, options)."""
    g: dict = {}
    for r in rows:
        x = g.setdefault(r["group"], {"group_name": r["group"], "current_law": r["current_law"], "options": []})
        x["options"].append({"name": L._law_of_call(r["do_call"])})
    return {"groups": list(g.values())}


def munster_gw():
    laws = {"character_id": MURCHAD, "active_laws": [
        {"name": "confederate_partition_succession_law", "group_name": "succession_order_laws", "level": 0},
        {"name": "male_preference_law", "group_name": "succession_gender_laws", "level": 1},
        {"name": "crown_authority_0", "group_name": "crown_authority", "level": 0, "max_level": 3}]}
    return Gw(MUN, {**MUN_REPLIES, "query_realm_laws": laws,
                    "query_title_succession": lambda p: title_reply([]),
                    "query_maa_types": {"government": "feudal_government"},
                    "query_available_law_changes": groups_of(FX["law_rows"])})


def test_inspect_laws_carries_the_read():
    gw = munster_gw()
    env = run(R.inspect_impl(gw, "laws", character_id=MURCHAD))
    assert env["ok"], env
    sc = env["result"]["succession_and_crown"]
    assert sc["realm"]["succession_law"] == "confederate_partition_succession_law"
    assert sc["primary_title"]["title_key"] == "d_munster"
    assert any(r["group"] == "succession_order_laws" for r in sc["changes"])
    assert sc["next_succession_under"]["high_partition_succession_law"] == {"unread": L.OTHER_LAW}
    assert sc["next_succession_under"]["confederate_partition_succession_law"]["intact"] is False
    assert sc["heirs_two_deep"]["heir"]["id"] == BRIAN
    assert sc["heirs_two_deep"]["heir_of_heir"].startswith("none")
    no_verdicts(sc)


def test_observe_succession_block_carries_the_laws_and_the_heirs_two_deep():
    gw = munster_gw()
    env = run(R.observe_impl(gw, character_id=MURCHAD))
    assert env["ok"], env
    sb = env["result"]["succession"]
    assert sb["laws"]["realm"]["crown_authority"]["law"] == "crown_authority_0"
    assert sb["laws"]["changes"].endswith(L.CHANGES_WHERE)
    assert "heirs_two_deep" in sb and sb["heirs_two_deep"]["ruler_age"] == 62
    no_verdicts([sb["laws"], sb["heirs_two_deep"]])
