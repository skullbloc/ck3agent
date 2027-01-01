"""Two reads for a seat planning a succession across rulers: inputs with their sources, never a verdict.

* `law_read` (the succession law and the crown authority): the realm's laws in force (query_realm_laws), the primary
  title's own laws (query_title_succession title_laws), the laws the seat could change to with the requirement each
  row of do(action_class="laws") carries, and the next succession under the law in force (the partition forecast); under
  another law it is not worked out.
* `heirs_two_deep` (the primary heir and his own heir): each one's age and dynasty, whether the second would be a
  child if the first succeeded today and the years until he is not, and under partition the share each of the
  ruler's eligible children takes as the partition forecast gives it.

SHOW INPUTS, NOT VERDICTS. Nothing here names a law or an heir as the better one, and no death is forecast: the
ages are the ages read today. succession_reads.VERDICT_RE is the check the tests run on every string.

Carried by observe's succession block (`laws`, `heirs_two_deep`) and inspect(subject="laws").
The builders are pure (dicts in, dict out); `gather_*` make the reads and call them.
"""
from __future__ import annotations

from typing import Any, Iterable, Optional

import ai_terms
import partition_forecast as _pf
import seat_events

#: The game's age of majority (succession_reads.ADULT_AGE: a character under 16 is a child)
ADULT_AGE = 16
#: The law groups this read lists the changes of
SUCC_GROUP, GENDER_GROUP, CROWN_GROUP = "succession_order_laws", "succession_gender_laws", "crown_authority"
LAW_GROUPS = (SUCC_GROUP, GENDER_GROUP, CROWN_GROUP)
#: The requirement fields a do(action_class="laws") row carries (law_reach's conditions, the crown authority price)
ROW_REQUIREMENT_KEYS = ("possible", "missing", "not_checked", "not_read", "prestige_price", "blocked")

OTHER_LAW = "not read: the library works out the split under the law in force only"
FORECAST_SOURCE = "the split under the law in force as read today (succession_plan's partition_forecast)"
TWO_DEEP_BASIS = ("ages as read today (query_character), no death forecast; the heir's heir is his eldest living "
                  "child the realm's gender law and his traits admit, the game's order under "
                  "partition and primogeniture; the heir holds no land of his own, so no heir read of the game's names "
                  "him")
CHANGES_WHERE = "inspect(subject='laws')"
SHARES_SOURCE = "the partition forecast of this succession (observe's partition_forecast, succession_plan)"


def _int(v: Any) -> Optional[int]:
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def realm_law_rows(laws_reply: Any) -> list:
    """query_realm_laws' active_laws as [{group, law, level, max_level}]."""
    rows = (laws_reply or {}).get("active_laws") if isinstance(laws_reply, dict) else None
    out = []
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, dict) and r.get("name"):
            out.append({"group": r.get("group_name"), "law": r["name"],
                        **{k: r[k] for k in ("level", "max_level") if isinstance(r.get(k), int)}})
    return out


#: Another ruler's law the door kept back: not "none in force", which would be a fact about him.
NOT_SHOWN = "not shown to a player (of others he sees only his own liege's crown authority)"
CHANGES_ANOTHERS = "another ruler's to make: which he could enact is not shown to a player"


def laws_now(laws_reply: Any, title_reply: Any = None) -> dict:
    """The realm's succession, gender and crown authority laws, and the primary title's own laws."""
    rows = realm_law_rows(laws_reply)
    unnamed = [r["law"] for r in rows if not r.get("group")]
    none = (f"unread: the group of {', '.join(map(str, unnamed))} did not read, so it may be one of these" if unnamed else "none in force")
    by = {r["group"]: r for r in rows if r.get("group")}
    hidden = (laws_reply.get("hidden_from_player") or ()) if isinstance(laws_reply, dict) else ()   # parity_reads._shown_laws
    out: dict = {"realm": {} if rows else "unread: query_realm_laws returned no active_laws"}
    if rows:
        for key, group in (("succession_law", SUCC_GROUP), ("gender_law", GENDER_GROUP)):
            out["realm"][key] = by[group]["law"] if group in by else none
        ca = by.get(CROWN_GROUP)
        out["realm"]["crown_authority"] = ({k: ca[k] for k in ("law", "level", "max_level") if k in ca} if ca
                                           else NOT_SHOWN if "crown_authority" in hidden
                                           else none if unnamed else "none in force (another government's authority group, or none)")
        out["realm"]["other_laws"] = [r["law"] for r in rows if r.get("group") not in LAW_GROUPS]
        if "other_laws" in hidden:
            out["realm"]["other_laws"] = out["realm"]["other_laws"] or NOT_SHOWN
    t = title_reply if isinstance(title_reply, dict) else {}
    if isinstance(t.get("title_laws"), list):
        own = [str(x) for x in t["title_laws"] if x]
        out["primary_title"] = {
            **{k: t[k] for k in ("title_id", "title_key", "succession_order", "gender_law", "title_division")
               if k in t},
            "title_laws": own,
            "in_force": own if own else "the realm's laws (the title has none of its own)"}
    else:
        out["primary_title"] = "unread: query_title_succession of the primary title did not answer"
    return out


def _law_of_call(call: Any) -> Optional[str]:
    """The law a row's do_call names: {intent, args: {law}} or the tool form {tool, args: {intent, args: {law}}}."""
    a = (call or {}).get("args") if isinstance(call, dict) else None
    a = a if isinstance(a, dict) else {}
    inner = a.get("args") if isinstance(a.get("args"), dict) else a
    law = inner.get("law")
    return str(law) if law else None


def change_rows(available: Any) -> list:
    """The succession, gender and crown authority rows of do(action_class="laws"), each with its call and the
    requirement the row carries (law_reach: possible / missing / not_checked; crown authority: prestige_price)."""
    out = []
    for r in available if isinstance(available, list) else []:
        if not isinstance(r, dict) or r.get("group") not in LAW_GROUPS:
            continue
        law = _law_of_call(r.get("do_call"))
        if not law:
            continue
        row = {"group": r["group"], "from": r.get("current_law"), "to": law, "call": r.get("do_call")}
        row.update({k: r[k] for k in ROW_REQUIREMENT_KEYS if k in r})
        if not any(k in r for k in ("possible", "missing", "not_checked", "prestige_price")):
            row["requirement"] = "not checked here: the game checks it when change_law runs"
        out.append(row)
    return out


def outcome(fc: Any) -> dict:
    """A forecast's takers, whether the realm passes intact, and each younger taker's fate and titles."""
    if not isinstance(fc, dict):
        return {"unread": "no forecast"}
    if fc.get("refused"):
        return {"unread": fc["refused"]}
    out: dict = {"partition": bool(fc.get("partition")), "takers": fc.get("takers"),
                 "intact": fc.get("intact")}
    shares = [{"id": s.get("id"), **({"name": s["name"]} if s.get("name") else {}), "fate": s.get("fate"),
               **({"takes": _pf.gets(s)} if _pf.gets(s) else {})}
              for s in fc.get("younger_shares") or [] if isinstance(s, dict)]
    if shares:
        out["younger_shares"] = shares
    if fc.get("undecided"):
        out["undecided"] = fc["undecided"]
    return out


def next_succession_under(fc: Any, in_force: Any, laws: Iterable[str]) -> dict:
    """{law: outcome}: the forecast for the law in force; every other law says it is not worked out."""
    return {law: outcome(fc) if law == in_force else {"unread": OTHER_LAW} for law in dict.fromkeys(laws) if law}


def law_read(laws_reply: Any, *, title_reply: Any = None, available: Any = None, forecast: Any = None,
             changes_where: Optional[str] = None) -> dict:
    """The succession law and crown authority read: the laws in force, the changes with their requirements (or
    where they are listed), and the next succession under the law in force and each succession law listed."""
    now = laws_now(laws_reply, title_reply)
    out: dict = {**now}
    succ = now["realm"].get("succession_law") if isinstance(now["realm"], dict) else None
    laws = [succ] if succ and succ != "none in force" and not str(succ).startswith("unread") else []
    if available is not None:
        rows = change_rows(available)
        out["changes"] = rows
        laws += [r["to"] for r in rows if r["group"] == SUCC_GROUP]
    else:
        anothers = isinstance(laws_reply, dict) and "other_laws" in (laws_reply.get("hidden_from_player") or ())
        out["changes"] = (CHANGES_ANOTHERS if anothers
                          else "listed with each one's requirement in " + (changes_where or CHANGES_WHERE))
    under = next_succession_under(forecast, succ, laws)
    if available is None:
        # observe's form: each law's takers and whether the realm passes intact; the younger sons' fates under the
        # law in force are observe's partition_forecast, under each law inspect(subject="laws")'s
        under = {k: {x: y for x, y in v.items() if x != "younger_shares"} for k, v in under.items()}
    out["next_succession_under"] = under
    out["source"] = FORECAST_SOURCE
    return out


#: Traits with an inheritance_blocker (common/traits/00_traits.txt): `all` keeps the holder out of every line, `secular`
#: (devoted) out of a secular ruler's, `dynasty` (disinherited, adopted_no_inheritance) out of his dynasty's.
INHERITANCE_BLOCKING_TRAITS = frozenset({"devoted", "order_member", "bastard", "bastard_founder",
                                         "disinherited", "gallivanter", "eunuch_1", "beardless_eunuch",
                                         "adopted_no_inheritance"})


def _trait_names(traits: Any) -> set:
    out = set()
    for t in traits or []:
        if isinstance(t, dict):
            name = t.get("name")
        else:
            name = t
        if isinstance(name, str) and name:
            out.add(name)
    return out


def _gender_filter(children: list, gender_law: str) -> list:
    sons = [c for c in children if c.get("is_female") is False]
    daughters = [c for c in children if c.get("is_female") is True]
    if gender_law == "male_only_law":
        return sons
    if gender_law == "female_only_law":
        return daughters
    if gender_law == "male_preference_law":
        return sons or daughters
    if gender_law == "female_preference_law":
        return daughters or sons
    return sons + daughters          # equal_law


def eligible_children(children: Iterable[dict], gender_law: str) -> dict[str, Any]:
    """A man's children who can be his heir: {eligible: [...], excluded: [{id, why}]}.

    Each child row is query_character's shape: id, alive, is_female, traits. A row without
    `alive` or `is_female` is refused (_pf.ForecastInputError): an unread sex or life is not a son."""
    if gender_law not in _pf.GENDER_LAWS:
        raise _pf.ForecastInputError(f"gender law {gender_law!r} is not one of {sorted(_pf.GENDER_LAWS)}")
    living, excluded = [], []
    for c in children:
        if not isinstance(c, dict) or not isinstance(c.get("id"), int):
            raise _pf.ForecastInputError(f"child row without an integer id: {c!r}")
        if not isinstance(c.get("alive"), bool) or not isinstance(c.get("is_female"), bool):
            raise _pf.ForecastInputError(f"child {c['id']}: alive and is_female must both be read")
        if not c["alive"]:
            excluded.append({"id": c["id"], "why": "dead"})
            continue
        bars = sorted(_trait_names(c.get("traits")) & INHERITANCE_BLOCKING_TRAITS)
        if bars:
            excluded.append({"id": c["id"], "why": f"trait {', '.join(bars)} blocks inheritance"})
            continue
        living.append(c)
    kept = _gender_filter(living, gender_law)
    kept_ids = {c["id"] for c in kept}
    for c in living:
        if c["id"] not in kept_ids:
            excluded.append({"id": c["id"], "why": f"{gender_law}: a {'daughter' if c['is_female'] else 'son'} "
                                                   + ("does not inherit under it" if gender_law.endswith("_only_law") else
                                                      "inherits only when no eligible child of the other sex lives")})
    return {"eligible": kept, "excluded": excluded}


def _person(row: dict, ruler: dict) -> dict:
    age = _int(row.get("age"))
    out: dict = {"id": row.get("id"), **({"name": row["name"]} if row.get("name") else {}),
                 "age": age if age is not None else "unread"}
    dyn, rdyn = _int(row.get("dynasty_id")), _int((ruler or {}).get("dynasty_id"))
    out["dynasty_id"] = dyn if dyn is not None else "unread"
    if dyn is not None and rdyn is not None:
        out["ruler_dynasty"] = dyn == rdyn
    if row.get("dynasty_name"):
        out["dynasty_name"] = row["dynasty_name"]
    if age is not None:
        out["child"] = age < ADULT_AGE
    if (rule := ai_terms.creation_rule(seat_events.goal_title(), row, "him")) is not None:
        out["goal_title_rule"] = rule       # what the goal's title asks of him when he creates it
    return out


def heirs_two_deep(*, ruler: dict, heir: Optional[dict], heir_children: Optional[list], gender_law: Any,
                   forecast: Any = None) -> dict:
    """The primary heir and his own heir, their ages and dynasties, whether the second would be a child if the
    first succeeded today; under partition, each eligible child's share of this succession."""
    r_age = _int((ruler or {}).get("age"))
    out: dict = {"ruler_age": r_age if r_age is not None else "unread"}
    if not isinstance(heir, dict) or not heir.get("id"):
        out["heir"] = "unread: no primary heir read"
        return out
    out["heir"] = _person(heir, ruler)
    if heir_children is None:
        out["heir_of_heir"] = "unread: the heir's children were not read"
    else:
        try:
            el = eligible_children(heir_children, str(gender_law or ""))
        except _pf.ForecastInputError as e:
            el = None
            out["heir_of_heir"] = "unread: the law's order of the heir's children could not be worked out"
        if el is not None:
            kids = sorted(el["eligible"], key=lambda c: -(_int(c.get("age")) if _int(c.get("age")) is not None
                                                          else -1))
            if not kids:
                out["heir_of_heir"] = ("none: the heir has no living child the realm's gender law admits"
                                       + (f" ({len(el['excluded'])} excluded)" if el["excluded"] else ""))
            else:
                second = _person(kids[0], ruler)
                a2, a1 = _int(kids[0].get("age")), _int(heir.get("age"))
                if a2 is not None:
                    second["child_if_heir_succeeded_today"] = a2 < ADULT_AGE
                    second["years_to_adult"] = max(0, ADULT_AGE - a2)
                if a2 is not None and a1 is not None:
                    second["years_younger_than_heir"] = a1 - a2
                out["heir_of_heir"] = second
                if len(kids) > 1:
                    out["heir_of_heir_siblings"] = [_person(k, ruler) for k in kids[1:]]
    oc = outcome(forecast) if forecast is not None else None
    if oc is not None and oc.get("partition"):
        out["shares_at_this_succession"] = oc
        out["shares_source"] = SHARES_SOURCE
    out["basis"] = TWO_DEEP_BASIS
    return out


# ── the reads ────────────────────────────────────────────────────────────────────────
def _R():
    import redesign  # noqa: PLC0415 - redesign imports this module
    return redesign


async def heir_row(gw, heir_id: Any) -> Optional[dict]:
    """The heir's row from his query_character read."""
    hid = _int(heir_id)
    if not hid:
        return None
    R = _R()
    return _pf.child_row(R._char_section(await gw.read("query_character", {"character_id": hid})), hid)


async def children_rows(gw, row: Optional[dict]) -> Optional[list]:
    """query_character child rows for each of `row`'s children; None when his children were not read."""
    if not isinstance(row, dict) or not isinstance(row.get("children"), list):
        return None
    ids = [c for c in row["children"] if isinstance(c, int) and c > 0]
    if not ids:
        return []
    R = _R()
    got = await gw.read_many([("query_character", {"character_id": c}) for c in ids])
    return [_pf.child_row(R._char_section(g), c) for c, g in zip(ids, got)]


async def gather(gw, ruler: dict, laws_reply: Any, fc: Any, heir_id: Any, primary_title_id: Any,
                 available: Any = None, title_reply: Any = None) -> dict:
    """{laws, heirs_two_deep} from the reads: the primary title's laws (title_reply when already read), the heir
    and his children."""
    tid = _int(primary_title_id)
    tr = title_reply if isinstance(title_reply, dict) else (
        await gw.read("query_title_succession", {"title_id": tid}) if tid else None)
    _succ, gender = _pf.laws_of([r["law"] for r in realm_law_rows(laws_reply)])
    heir = await heir_row(gw, heir_id)
    return {"laws": law_read(laws_reply, title_reply=tr, available=available, forecast=fc),
            "heirs_two_deep": heirs_two_deep(ruler=ruler, heir=heir, heir_children=await children_rows(gw, heir),
                                             gender_law=gender, forecast=fc)}


# ── observe's first-page line ────────────────────────────────────────────────────────
#: The call that gives the whole read the line summarizes
FULL_READ = 'inspect(subject="laws")'
#: {ruler id: what the last observe's line read (law, crown authority level, heir id and name, the date)}: the
#: previous value a line's trend is read against, kept per process as succession_reads.PREV_POWER keeps the
#: faction powers
PREV_LINE: dict = {}


def line_state(laws: Any, heirs: Any) -> dict:
    """The values a line compares across reads: the succession law, the crown authority level, the heir (None:
    unread)."""
    realm = (laws or {}).get("realm") if isinstance(laws, dict) else None
    realm = realm if isinstance(realm, dict) else {}
    law = realm.get("succession_law") if isinstance(realm.get("succession_law"), str) else None
    ca = realm.get("crown_authority")
    level = _int(ca.get("level")) if isinstance(ca, dict) else None
    heir = (heirs or {}).get("heir") if isinstance(heirs, dict) else None
    hid = _int(heir.get("id")) if isinstance(heir, dict) else None
    return {"law": law, "level": level, "heir_id": hid,
            "heir_name": heir.get("name") if isinstance(heir, dict) else None}


def _trend(now: dict, prev: Optional[dict]) -> str:
    if not isinstance(prev, dict):
        return "no earlier read to compare"
    parts = []
    for key, what in (("law", "law"), ("level", "authority level"), ("heir_id", "heir")):
        a, b = prev.get(key), now.get(key)
        if a is None or b is None:
            if a is not None or b is not None:
                parts.append(f"{what} not compared (unread)")
        elif a != b:
            if key == "level":
                parts.append(f"authority {'up' if b > a else 'down'} from {a}")
            elif key == "law":
                parts.append(f"law was {a}")
            else:
                parts.append(f"heir was {prev.get('heir_name') or a}")
    since = f"since {prev['date']}" if prev.get("date") else "since the last read"
    return f"{since}: " + ("; ".join(parts) if parts else "no change")


def first_page_line(laws: Any, heirs: Any, prev: Optional[dict] = None, date: Any = None) -> tuple:
    """(observe's first-page succession line, the state the next read compares to): the succession law and the
    crown authority level of its max, the heir's age and whether the heir's own heir would be a child if he succeeded
    today, under partition the takers, and what changed since the previous read; each unread value said so."""
    realm = (laws or {}).get("realm") if isinstance(laws, dict) else None
    out = []
    if not isinstance(realm, dict):
        out.append("law unread; crown authority unread")
    else:
        law = realm.get("succession_law")
        out.append(f"law {law}" if isinstance(law, str) else "law unread")
        ca = realm.get("crown_authority")
        if isinstance(ca, dict) and _int(ca.get("level")) is not None:
            mx = _int(ca.get("max_level"))
            out.append(f"crown authority {ca['level']} of {mx if mx is not None else 'max unread'}")
        elif isinstance(ca, str) and ca.startswith("none"):
            out.append("crown authority none in force")
        else:
            out.append("crown authority unread")
    hd = heirs if isinstance(heirs, dict) else {}
    heir = hd.get("heir")
    if isinstance(heir, dict):
        age = heir.get("age")
        out.append(f"heir {heir.get('name') or heir.get('id')} age {age}")
        hh = hd.get("heir_of_heir")
        if isinstance(hh, dict):
            c = hh.get("child_if_heir_succeeded_today")
            out.append("heir's heir unread" if c is None else
                       f"heir's heir age {hh.get('age')}, {'a child' if c else 'adult'} if the heir succeeded today")
        elif isinstance(hh, str) and hh.startswith("none"):
            out.append("heir's heir none read (no living child of his the law admits)")
        else:
            out.append("heir's heir unread")
    else:
        out.append("heir unread")
    law = realm.get("succession_law") if isinstance(realm, dict) else None
    if isinstance(law, str) and law in _pf.PARTITION_LAWS:
        oc = ((laws or {}).get("next_succession_under") or {}).get(law) if isinstance(laws, dict) else None
        tk = oc.get("takers") if isinstance(oc, dict) else None
        out.append(f"partition: {len(tk)} taker{'' if len(tk) == 1 else 's'}" if isinstance(tk, list) and tk else
                   "partition: takers unread")
    now = line_state(laws, heirs)
    tr = _trend(now, prev)
    line = "Succession: " + "; ".join(out) + ". " + tr[:1].upper() + tr[1:] + ". Full read: " + FULL_READ
    return line, {**now, "date": date if isinstance(date, str) and date else None}


def line_for(me: Any, laws: Any, heirs: Any, date: Any = None) -> str:
    """The line for ruler `me`, its trend against PREV_LINE[me], and PREV_LINE[me] kept for the next read."""
    key = _int(me)
    line, state = first_page_line(laws, heirs, PREV_LINE.get(key) if key else None, date)
    if key:
        PREV_LINE[key] = state
    return line
