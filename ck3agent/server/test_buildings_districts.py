"""query(domain="buildings") where a holding's buildings stand in districts (CK3 1.21): the holding says what could be ordered."""
import asyncio

import buildings_read as B
import redesign as R
import reply_fields as F

DISTRICTS = [{"slot": 0, "type": "castle_town", "kind": 0, "building_places": 3, "building_places_taken": 1},
             {"slot": -1, "type": "castle", "kind": 6, "building_places": 2, "building_places_taken": 2}]
HOLDING = {"barony_title_id": 463, "holding_type": "castle_holding", "district_places": 2, "district_places_taken": 1,
           "districts": DISTRICTS, "buildings": [{"slot": 0, "place": 0, "district": "castle_town", "type": "farms_01", "level": 1}]}
ROWS = [{"building": "farms_02", "success": True, "buildable": True, "price": {"gold": 150.0}, "district": "castle_town",
         "founds_district": False},
        {"building": "keep_primary", "success": True, "buildable": True, "price": {"gold": 90.0}, "district": "keep",
         "founds_district": True},
        {"building": "mill_01", "success": True, "buildable": False, "engine_reasons": ["Missing gold 12"],
         "price": {"gold": 80.0}, "district": "castle_town", "founds_district": False},
        {"building": "camp_01", "success": False, "reason": "no_free_building_place_in_its_district"}]


class Gate:
    def __init__(self, check=None):
        self.asked = []
        self.check = check or {"success": True, "rows": ROWS, "gold": 160.0}

    async def read(self, action, params):
        self.asked.append((action, params))
        return {"query_building_types": {"building_types": [{"name": n} for n in ("farms_01", "farms_02", "mill_01", "camp_01")]},
                "query_county_details": {"counties": [{"title_id": 9, "holdings": [HOLDING]}]},
                "construction_check": self.check}[action]


def ask(gw, **k):
    return asyncio.run(B.buildings_reply(gw, 7, title_id=463, **k))


def test_the_holding_says_what_could_be_ordered_and_the_names_do_not():
    gw = Gate()
    out, errors = ask(gw)
    assert not errors and gw.asked[-1] == ("construction_check", {"actor_id": 7, "location_id": 463, "all": True})
    assert [(r["building"], r["district"], r.get("founds_district")) for r in out["can_build"]] == [
        ("keep_primary", "keep", True), ("farms_02", "castle_town", None)]
    assert out["can_build_with_gold"][0]["gold_missing"] == 12
    assert out["refused"] == [{"reason": B.NO_PLACE["no_free_building_place_in_its_district"], "count": 1, "e.g.": ["camp_01"]}]
    assert out["checked"] == 4 and out["at"]["empty_slots"] == 1
    assert out["holdings"][0]["empty_building_places"] == 2


def test_the_filter_narrows_the_holdings_own_list():
    out, _ = ask(Gate(), name_filter="farm")
    assert [r["building"] for r in out["can_build"]] == ["farms_02"] and out["checked"] == 1


def test_no_answer_is_no_empty_list():
    out, errors = ask(Gate(check={"success": False, "reason": "check_crashed"}))
    assert out["can_build"] is None and errors[0]["code"] == "engine_unreachable"


def test_every_reason_without_a_place_has_words_and_a_gate():
    from pathlib import Path
    import re
    h = (Path(__file__).resolve().parents[2] / "bridge/include/holding_districts.h").read_text()
    given = set(re.findall(r'case Where::\w+: return "(\w+)"', h)) - {"ok"}
    assert given == set(B.NO_PLACE) and len(given) == 6
    assert all(R.RAW_REASON_TO_GATE[k] == "target_ineligible" for k in given)


def test_the_replies_pass_the_list_of_fields():
    import json
    for action, reply in (("query_county_details", {"counties": [{"holdings": [HOLDING]}]}),
                          ("construction_check", {"success": True, "rows": ROWS[:3]})):
        text = json.dumps(F.TABLE[action])
        keys = {k for h in ([HOLDING, *DISTRICTS, *HOLDING["buildings"]] if action != "construction_check" else ROWS[:3]) for k in h}
        assert not [k for k in keys - {"success"} if k not in text], action
