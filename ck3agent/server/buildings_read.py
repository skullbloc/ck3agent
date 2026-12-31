"""query(domain="buildings") answers a holding's slots and what can be built there, not the
building database.

In one test run `query(domain="buildings", title_id=463)` returned the whole building
database, 125,588 characters, whatever the title (the domain passed no parameter to the bridge); the CLI
would not hand it to the seat, so the read was lost. Now:

  no title_id   the building types by name only (filtered by `filter`, a name fragment), at most
                BUILDING_NAMES_SHOWN, with `truncated` naming the rest
  title_id      a county or barony of your own domain (query_county_details lists only yours): each
                holding of the county with its slots, the buildings in them and the empty ones; then, at
                the barony named (or the county's first holding, as the bridge reads a county's barony),
                what can be built there: the level-1 buildings not built there and the next level of each
                built one, each with the game's own verdict and price (construction_check, one call for
                the list) and the ready do(intent="build") call; the refused ones counted by the game's
                reason. At most BUILDABLE_SHOWN rows (max_results raises it), `truncated` the rest.

Every row the reply leaves out is counted; nothing is dropped silently.
"""
from __future__ import annotations

import re
from typing import Any, Optional

BUILDING_NAMES_SHOWN = 60
BUILDABLE_SHOWN = 20
REFUSAL_KINDS_SHOWN = 6
_LEVEL = re.compile(r"^(.*)_(\d\d)$")
#: a refusal whose only words are the gold missing (the game's construction validity, as _reason renders it)
#: The game's reasons of a build that fails for the gold and for the place too: a rule of its own that carries no words (a
#: terrain, a culture, a coast: can_construct_potential) leaves only the gold standing there. 190 rows of one reading of the
#: whole list were such (elephant_pens_01 in Ireland), and read as "only the gold is missing".
GOLD_SO_FAR = " (it may refuse for more)"
WITH_GOLD_NOTE = ("gold is all the game names; it does not say when the place itself (terrain, culture, coast) rules a building "
                  "out, so ask again with the gold in hand before you save for one")
_GOLD_ONLY = re.compile(r"^the game refuses: Missing gold (\d+)" + re.escape(GOLD_SO_FAR) + "$")
#: The scenery the game draws round a holding (is_graphical_background = yes, common/buildings/99_background_graphics_
#: buildings.txt). Its building window lists none, and its construction check allows them, for nothing.
BACKDROPS = frozenset(("walls_00", "walls_01_tribal", "walls_01", "walls_02", "walls_03", "walls_04"))
BACKDROP_NOTE = "this is scenery the game draws round a holding, not a building a player can order. Nothing was sent"
#: What this read asks the game about, said where it asked about none
NOTHING_ASKED = ("the game was asked about no building: this read asks about first levels of lines not built here and the next "
                 "level of those built, by their names; another building can be asked with do(intent='build') by name")
NO_REASON = "the game's construction validity refuses, with no reason text"
#: From CK3 1.21 a holding's buildings stand in districts. An order that has no place to go to is not put to the game.
NO_PLACE = {
    "no_free_district_place": "every district place of the holding is taken, and this toolkit does not replace a standing district",
    "district_place_taken": "a district stands in that place, or is being built there",
    "no_such_district_place": "the holding has no district place of that number",
    "no_district_here_takes_it": "no district standing in this holding takes this building",
    "previous_level_not_built_here": "its previous level does not stand in this holding",
    "no_free_building_place_in_its_district": "the district that takes it has no free building place",
}
DISTRICTS_NOTE = ("a building goes into a district that takes it; founds_district=true founds one in a free district place "
                  "with this building as its first")


def _i(v) -> Optional[int]:
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, str) and v.strip().isdigit():
        return int(v.strip())
    return None


def _names(types_reply: Any) -> Optional[list]:
    if not isinstance(types_reply, dict) or types_reply.get("error"):
        return None
    rows = types_reply.get("building_types") or []
    if not isinstance(rows, list):
        return None
    return [str(b["name"]) for b in rows if isinstance(b, dict) and b.get("name") and b["name"] not in BACKDROPS]


def holding_row(h: dict) -> dict:
    """One holding: its barony, type, slots, the buildings in them and how many are empty (the slots
    less the buildings: a library before listed an empty slot as a building without a type, and counted it as used)."""
    slots = [s for s in h.get("buildings") or [] if isinstance(s, dict)]
    built = [f"{s['type']}" for s in slots if s.get("type")]
    if isinstance(h.get("districts"), list):
        places, taken = _i(h.get("district_places")) or 0, _i(h.get("district_places_taken")) or 0
        stand = [d for d in h["districts"] if isinstance(d, dict)]
        return {"barony_title_id": h.get("barony_title_id"), "holding_type": h.get("holding_type"), "built": built,
                "district_places": places, "districts": stand, "empty_slots": max(places - taken, 0),
                "empty_building_places": sum(max((_i(d.get("building_places")) or 0) - (_i(d.get("building_places_taken")) or 0), 0)
                                             for d in stand)}
    total = h.get("building_slots_total", len(slots))
    return {"barony_title_id": h.get("barony_title_id"), "holding_type": h.get("holding_type"),
            "slots": total, "built": built,
            "empty_slots": max(total - len(built), 0) if isinstance(total, int) else sum(1 for s in slots if not s.get("type"))}


def find_county(details: Any, title_id: int) -> tuple[Optional[dict], Optional[dict]]:
    """(county, holding) for a county id or one of its baronies' ids in query_county_details."""
    for c in (details or {}).get("counties") or [] if isinstance(details, dict) else []:
        if not isinstance(c, dict):
            continue
        if _i(c.get("title_id")) == title_id:
            return c, None
        for h in c.get("holdings") or []:
            if isinstance(h, dict) and _i(h.get("barony_title_id")) == title_id:
                return c, h
    return None, None


#: A building whose name ends in no level (a university, a palace, a wonder of one place) is no line of a holding's
SPECIAL_NOT_ASKED = ("special buildings whose names carry no level are not put to the game here; do(intent=build) with the name asks "
                     "of one")


def candidates(all_names: list, built: list) -> list:
    """The level-1 buildings whose line is not built here, and the next level of each built one."""
    have = {}
    for b in built:
        m = _LEVEL.match(b)
        if m:
            have[m.group(1)] = int(m.group(2))
    known = set(all_names)
    out = []
    for n in all_names:
        m = _LEVEL.match(n)
        if not m:
            continue
        line, lvl = m.group(1), int(m.group(2))
        if (line not in have and lvl == 1) or (line in have and lvl == have[line] + 1):
            out.append(n)
    return [n for n in out if n in known]


def _reason(chk: dict) -> str:
    import redesign as R  # noqa: PLC0415
    if chk.get("success") is not True:
        why = str(chk.get("reason") or chk.get("error") or "not checked")
        return NO_PLACE.get(why, why)
    return R._build_refusal_summary(chk) or NO_REASON


def where(v: dict) -> dict:
    """The district an order goes to, on a build with districts."""
    if not v.get("district"):
        return {}
    return {"district": v["district"], **({"founds_district": True} if v.get("founds_district") else {})}


async def buildings_reply(gw, me: int, title_id: int = 0, name_filter: str = "",
                          max_results: int = 0) -> tuple[Optional[dict], list]:
    """(data, errors) for query(domain="buildings")."""
    errors: list = []
    names = _names(await gw.read("query_building_types", {}))
    if names is None:
        return None, [{"code": "read_timeout", "detail": "query_building_types did not answer"}]
    frag = (name_filter or "").strip().lower()
    if frag:
        names_f = [n for n in names if frag in n.lower()]
    else:
        names_f = names
    if not title_id:
        shown = names_f[:BUILDING_NAMES_SHOWN]
        out = {"building_types": len(names), "names": shown,
               "how": ("pass title_id (a county or barony of yours) for its holdings' slots and what can be "
                       "built there with the price; filter narrows the names")}
        if frag:
            out["filter"] = frag
            out["matching"] = len(names_f)
        if len(names_f) > len(shown):
            out["truncated"] = len(names_f) - len(shown)
        return out, errors
    details = await gw.read("query_county_details", {"character_id": me})
    if not isinstance(details, dict) or details.get("error"):
        return None, [{"code": "read_timeout", "detail": "query_county_details did not answer"}]
    county, holding = find_county(details, title_id)
    if county is None:
        return {"title_id": title_id, "holdings": None,
                "why": ("not a county or barony of your own domain: query_county_details lists only the "
                        "counties you hold yourself")}, errors
    rows = [holding_row(h) for h in county.get("holdings") or [] if isinstance(h, dict)]
    target = holding_row(holding) if holding is not None else (rows[0] if rows else None)
    out: dict = {"county": {"title_id": county.get("title_id"), "key": county.get("key"),
                            "name": county.get("name")},
                 "holdings": rows,
                 "empty_slots": sum(r["empty_slots"] for r in rows)}
    if target is None:
        out["can_build"] = None
        out["why"] = "the county read lists no holding"
        return out, errors
    loc = _i(target.get("barony_title_id"))
    # With districts the holding itself says what could be ordered there: the bridge lists it and asks the game about each
    by_district = "districts" in target
    chk = None
    if by_district and loc:
        chk = await gw.read("construction_check", {"actor_id": me, "location_id": loc, "all": True})
        chk = chk if isinstance(chk, dict) else {}
        cand = [v["building"] for v in chk.get("rows") or [] if isinstance(v, dict) and v.get("building")]
        out["districts_note"] = DISTRICTS_NOTE
        if chk.get("success") is not True:
            errors.append({"code": "engine_unreachable",
                           "detail": f"construction_check did not answer: {chk.get('reason') or 'no reply'}"})
            out["can_build"] = None
            out["why"] = "the game did not answer what can be built here"
            return out, errors
    else:
        cand = candidates(names, target["built"])
    if frag:
        cand = [n for n in cand if frag in n.lower()]
    at = {"barony_title_id": loc, "holding_type": target.get("holding_type"),
          "empty_slots": target["empty_slots"],
          **({"chosen": "the county's first holding (its capital barony, as the bridge reads a county)"}
             if holding is None else {})}
    out["at"] = at
    special = [n for n in names if not _LEVEL.match(n) and n not in (target["built"] or []) and frag in n.lower() and n not in cand]
    if special:
        out["not_asked"] = {"names": len(special), "e.g.": special[:3], "why": SPECIAL_NOT_ASKED}
    if not cand or not loc:
        out["can_build"] = []
        out["checked"] = 0
        out["why"] = NOTHING_ASKED if loc else "the holding's barony did not read, so the game was asked about no building"
        return out, errors
    if chk is None:
        chk = await gw.read("construction_check", {"actor_id": me, "location_id": loc, "buildings": cand})
        chk = chk if isinstance(chk, dict) else {}
    verdicts = {v["building"]: v for v in chk.get("rows") or [] if isinstance(v, dict) and v.get("building")}
    ok_rows, gold_rows, refused = [], [], {}
    for n in cand:
        v = verdicts.get(n) or chk
        call = {"tool": "do", "args": {"intent": "build", "args": {"building": n, "location_id": loc}}}
        if v.get("success") is True and v.get("buildable"):
            ok_rows.append({"building": n, "price": v.get("price"), **where(v), "do_call": call})
            continue
        r = _reason(v)
        m = _GOLD_ONLY.match(r)
        if m:
            # a live test run: farm_estates_01 "Missing gold 66", hill_farms_01 "Missing gold 16" each made a
            # refusal kind of its own and fell past the kinds shown; the gold is their only gate
            gold_rows.append({"building": n, "price": v.get("price"), "gold_missing": int(m.group(1)), **where(v),
                              "do_call": call})
            continue
        refused.setdefault(r, []).append(n)

    def gold(r):
        p = r.get("price") if isinstance(r.get("price"), dict) else {}
        g = p.get("gold")
        return g if isinstance(g, (int, float)) else 1e9
    ok_rows.sort(key=gold)
    cap = max_results if isinstance(max_results, int) and max_results > 0 else BUILDABLE_SHOWN
    out["can_build"] = ok_rows[:cap]
    gold_rows.sort(key=lambda r: r["gold_missing"])
    out["can_build_with_gold"] = gold_rows[:cap]
    if gold_rows:
        out["can_build_with_gold_note"] = WITH_GOLD_NOTE
    if len(ok_rows) > cap or len(gold_rows) > cap:
        out["truncated"] = max(len(ok_rows) - cap, 0) + max(len(gold_rows) - cap, 0)
    kinds = sorted(refused.items(), key=lambda kv: -len(kv[1]))
    out["refused"] = [{"reason": k, "count": len(v), "e.g.": v[:3]} for k, v in kinds[:REFUSAL_KINDS_SHOWN]]
    if len(kinds) > REFUSAL_KINDS_SHOWN:
        out["refused_kinds_not_shown"] = len(kinds) - REFUSAL_KINDS_SHOWN
    out["checked"] = len(cand)
    if chk.get("success") is not True:
        errors.append({"code": "engine_unreachable",
                       "detail": f"construction_check did not answer: {chk.get('reason') or 'no reply'}"})
    return out, errors
