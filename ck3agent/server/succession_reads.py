"""Three reads a seat gets where it can still act: inputs with their sources, never a verdict.

* `price_in_hand` (a creatable title it is close to): the game's price beside the land the title needs,
  the gold held, the monthly income read and the months to the price at that income (arithmetic, said so).
  Carried by every title_requirements row (formable_titles, inspect title, observe's de_jure.next_title).
* `heir_and_factions` (a child or weak heir, or a faction against the ruler growing): each faction's power
  against the ruler's, its discontent against the demand threshold, the heir's age and the regency facts, the
  purse, and the levers the toolkit has a call for, each with its call and its price where one is read.
  Carried by observe's succession block and inspect(subject="factions").
* `demand_inputs` (the choice on a faction's demand: do faction respond_demand, an event_rule for a
  faction_demand.* event): what accepting grants and what the faction's war does if lost, the faction's power
  against the ruler's, the ruler's strength with his allies', the strength already committed to his open wars,
  the cheapest mercenaries' price against the gold, the purse.

SHOW INPUTS, NOT VERDICTS. Nothing here says what to do: no "should", no answer to a demand is named as the
better one. `VERDICT_RE` is the check the tests run on every string these builders produce.

The builders are pure (dicts in, dict out); the `gather_*` functions make the reads and call them.
"""
from __future__ import annotations

import math
import re
from typing import Any, Optional

#: Words that turn an input into advice. Every string a builder here produces is checked against it.
VERDICT_RE = re.compile(r"\b(you should|should|recommend\w*|advis\w*|ought|must|better to|best to|we suggest|"
                        r"do not refuse|don't refuse|do not accept|don't accept|accept it|refuse it)\b", re.I)

#: The game's age of majority (common/defines: a character under 16 is a child)
ADULT_AGE = 16
#: The window's words of a character in poor health
WEAK_WORDS = ("Dying", "Near death", "Poor")      # the character window's words up to 3.0 (parity_reads.HEALTH_WORDS)

PIH_BASIS = ("cost and gold: the game's; months: arithmetic, short / income read "
             "(expenses left out), not a forecast")
REGENCY_FACT = ("the game starts a regency while the ruler is a child (under 16): the regent is the one the ruler "
                "designated before, else the candidate with the highest regent succession score; no call here designates one")


def _num(v: Any) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _int(v: Any) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


# ── R1: the creation price in hand ─────────────────────────────────────────────
def price_in_hand(*, held: Any, need: Any, cost: Any, currency: Any, have: Any,
                  monthly_income: Any = None) -> Optional[dict]:
    """The price beside the land: {state, land, cost, currency, <currency>_now, short, monthly_income,
    months_to_price, in_hand, basis}. None when the price did not read."""
    c, h = _num(cost), _num(have)
    if c is None or h is None:
        return None
    hd, nd = _num(held), _num(need)
    land_short = int(max(0.0, nd - hd)) if hd is not None and nd is not None else None
    short = round(max(0.0, c - h), 2)
    inc = _num(monthly_income)
    cur = str(currency or "gold")
    land_words = ("land met" if land_short == 0 else
                  f"land {land_short} count{'y' if land_short == 1 else 'ies'} short" if land_short is not None
                  else "land unread")
    out: dict = {
        "state": (f"price in hand ({round(h, 2)} of {round(c, 2)} {cur}); {land_words}" if h >= c else
                  f"price not in hand: {short} {cur} short of {round(c, 2)}; {land_words}"),
        "land": f"{int(hd)}/{int(nd)}" if land_short is not None else "unread",
        "cost": round(c, 2), "currency": cur, f"{cur}_now": round(h, 2), "short": short,
        "in_hand": h >= c,
    }
    if cur == "gold":
        out["monthly_income"] = round(inc, 2) if inc is not None else "unread"
        out["months_to_price"] = (0 if short <= 0 else math.ceil(short / inc) if inc is not None and inc > 0
                                  else None)
    out["basis"] = PIH_BASIS
    return out


def price_in_hand_of_row(row: dict, monthly_income: Any = None) -> Optional[dict]:
    """price_in_hand from a title_requirements row (its de_jure_counties and price requirements)."""
    reqs = {q.get("requirement"): q for q in row.get("requirements") or [] if isinstance(q, dict)}
    pr, dj = reqs.get("price") or {}, reqs.get("de_jure_counties") or {}
    m = row.get("measured") or {}
    return price_in_hand(held=dj.get("have", m.get("held")), need=dj.get("need", m.get("need")),
                         cost=pr.get("cost"), currency=pr.get("currency"), have=pr.get("have"),
                         monthly_income=monthly_income)


# ── R2: the heir against a claimant faction ───────────────────────────────────────
def heir_facts(heir: Optional[dict]) -> dict:
    """The heir's age, whether he would rule as a child, his health; the regency fact when he would."""
    if not isinstance(heir, dict) or not heir.get("id"):
        return {"unread": "no primary heir read"}
    age = _num(heir.get("age"))
    out: dict = {"id": heir.get("id"), "age": int(age) if age is not None else "unread"}
    if heir.get("name"):
        out["name"] = heir["name"]
    if age is not None:
        out["child"] = age < ADULT_AGE
        if age < ADULT_AGE:
            out["years_to_adult"] = int(ADULT_AGE - age)
            out["regency"] = REGENCY_FACT
    import parity_reads as _pr  # noqa: PLC0415 - the window's words, one table
    word = _pr.health_shown(heir)                             # the number is not shown to a player; his window's word is
    if word:
        out["health_in_words"] = word
        out["weak"] = word in WEAK_WORDS
    if heir.get("relation"):
        out["relation"] = heir["relation"]
    return out


def _threshold_basis() -> str:
    import faction_threshold as _ft  # noqa: PLC0415
    return _ft.THRESHOLD_BASIS


def faction_rows(factions: Any, prev: Optional[dict] = None) -> list:
    """Each faction's power against the ruler (x100: 100 = as strong as the ruler without them), its
    discontent against the demand threshold, and its change since the last read when one is passed
    (`prev`: {faction_id: power})."""
    import faction_letters as _fl  # noqa: PLC0415 - the one faction power and demand clock
    import faction_threshold as _ft  # noqa: PLC0415
    rows = []
    for f in factions or []:
        if not isinstance(f, dict):
            continue
        p = _fl.faction_power(f)
        d = _num(f.get("discontent"))
        lo, hi = _ft.threshold(f)
        row = {"faction_id": f.get("faction_id"), "type": f.get("type"), "leader_id": f.get("leader_id"),
               "power_pct": p, "power_threshold": hi if lo == hi > 0 else _ft.needs_word(f),
               "discontent": d, "discontent_threshold": _fl.DISCONTENT_THRESHOLD}
        was = (prev or {}).get(f.get("faction_id"))
        if p is not None and _num(was) is not None:
            row["power_change"] = round(p - float(was), 2)
        if not f.get("at_war"):
            row["demand_in"] = _fl.demand_when(f)
        if f.get("at_war"):
            row["at_war"] = True
        if (lost := _fl.war_lost(f)):
            row["if_its_war_is_lost"] = lost
        rows.append(row)
    return rows


def lever_rows(*, leader_ids: list, gold: Any, mercs: Optional[list] = None, imprison: Optional[dict] = None,
               at_war_defending: Optional[list] = None) -> list:
    """The levers the toolkit has a call for against a faction, each with its call and its price where a read
    gives one; a price no read gives is said unread."""
    out = []
    lead = leader_ids[0] if leader_ids else "<leader id>"
    out.append({"lever": "gift to a member", "call": {"tool": "do", "args": {"intent": "interact", "args": {
        "interaction": "gift_interaction", "target_id": lead}}},
        "price": "the game's gift amount, not read before the send (the reply reads back what left your purse)"})
    jail = (imprison or {}).get(lead) if isinstance(imprison, dict) else None
    out.append({"lever": "imprison the leader", "call": {"tool": "do", "args": {
        "action_class": "imprison_targets", "candidates": [lead]}},
        "price": "no gold; the game's own send check and the leader's answer are in that row"
                 + (f" (read now: {jail.get('answer')})" if isinstance(jail, dict) and jail.get("answer") else "")})
    out.append({"lever": "alliance by marriage", "call": {"tool": "do", "args": {"intent": "interact", "args": {
        "interaction": "arrange_marriage_interaction", "target_id": "<their ruler>",
        "secondary_actor_id": "<your relative>", "secondary_recipient_id": "<their relative>"}}},
        "price": "no gold read; a marriage makes two rulers allies when both who marry are near enough kin to them: marriage_candidates says it of each row",
        "find": {"tool": "query", "args": {"domain": "marriage_candidates"}}})
    out.append({"lever": "call an ally", "call": {"tool": "do", "args": {"intent": "call_ally", "args": {
        "war_id": "<the faction's war>", "ally_id": "<ally>"}}},
        "price": "nothing on the defending side (a faction's war is fought on yours)"
                 + (f"; wars you defend now: {at_war_defending}" if at_war_defending else "")})
    g = _num(gold)
    cheap = [m for m in mercs or [] if isinstance(m, dict) and _num(m.get("price_estimate")) is not None]
    merc: dict = {"lever": "hire mercenaries", "call": {"tool": "do", "args": {"action_class": "mercenaries"}}}
    if cheap:
        m = min(cheap, key=lambda r: r["price_estimate"])
        merc["cheapest"] = {"company_id": m.get("company_id"), "troops": m.get("troops"),
                            "price_estimate": m["price_estimate"]}
        merc["gold_now"] = g if g is not None else "unread"
        if g is not None:
            merc["gold_after"] = round(g - float(m["price_estimate"]), 2)
    else:
        merc["price"] = "read by that call (each company priced against your gold)"
    out.append(merc)
    return out


def heir_and_factions(*, heir: Optional[dict], factions: Any, gold: Any, monthly_income: Any,
                      prev_power: Optional[dict] = None, allies: Any = None, offensive_wars: Any = None,
                      mercs: Optional[list] = None, imprison: Optional[dict] = None,
                      ruler: Optional[dict] = None) -> Optional[dict]:
    """The read when a faction stands against the ruler, every one listed with its power and its change since the
    last read, and the heir's age and health beside them; None when there is no faction."""
    hf = heir_facts(heir)
    rows = faction_rows(factions, prev_power)
    if not rows:
        return None
    shown = [r for r in rows if not r.get("at_war")] or rows
    out: dict = {
        "shown_because": ", ".join(x for x in (
            "the heir would rule as a child" if hf.get("child") else "",
            "the heir's health is weak" if hf.get("weak") else "",
            "a faction stands against your ruler") if x),
        "heir": hf,
        "factions": shown,
        "purse": {"gold": _num(gold) if _num(gold) is not None else "unread",
                  "monthly_income": _num(monthly_income) if _num(monthly_income) is not None else "unread"},
    }
    if isinstance(ruler, dict):
        out["ruler"] = {k: ruler[k] for k in ("age", "health_in_words") if k in ruler}
    if allies is not None:
        out["allies"] = allies
    if offensive_wars:
        out["offensive_wars_open"] = offensive_wars
    out["levers"] = lever_rows(leader_ids=[r["leader_id"] for r in shown if r.get("leader_id")], gold=gold,
                               mercs=mercs, imprison=imprison)
    out["basis"] = ("faction power: the faction's soldiers against your ruler's without them, x100 (the game's "
                    "number against its power_threshold); " + _threshold_basis() + "; discontent at 100 lets it "
                    "send its demand")
    return out


# ── R3: a faction's demand at the choice ───────────────────────────────────────────
def demand_inputs(*, faction: dict, strength: Optional[dict] = None,
                  committed: Optional[dict] = None, gold: Any = None, monthly_income: Any = None,
                  mercs: Optional[list] = None) -> dict:
    """The inputs at a faction's demand: its terms, its power against the ruler's, the ruler's strength with his
    allies', what his open wars already hold, the cheapest mercenaries against the gold. No answer is named."""
    import faction_letters as _fl  # noqa: PLC0415
    row = (faction_rows([faction]) or [{}])[0]
    out: dict = {
        "faction": {k: row.get(k) for k in ("faction_id", "type", "leader_id", "power_pct", "power_threshold", "demand_in",
                                            "discontent", "discontent_threshold")},
        "terms": {"accepting": "grants its demand; " + _fl.DEMAND_WHEN_IT_COMES,
                  "declining": _fl.REFUSE_MEANS.split(";")[0]},
    }
    st = strength or {}
    out["strength"] = {"yours": st.get("own", "unread"), "with_allies": st.get("with_allies", "unread"),
                       "allies": st.get("allies", "unread"),
                       "faction_vs_yours_pct": row.get("power_pct"),
                       "source": "query_alliances (own_military_strength, total_callable_strength), the read plan_war "
                                 "and cbs compare; faction power from query_faction_threat"}
    if isinstance(committed, dict):
        out["strength"]["committed_to_open_wars"] = committed.get("committed")
        out["strength"]["left"] = committed.get("left")
    out["purse"] = {"gold": _num(gold) if _num(gold) is not None else "unread",
                    "monthly_income": _num(monthly_income) if _num(monthly_income) is not None else "unread"}
    mrows = [m for m in lever_rows(leader_ids=[row.get("leader_id")] if row.get("leader_id") else [], gold=gold,
                                   mercs=mercs) if m["lever"] in ("hire mercenaries", "call an ally")]
    out["war_levers"] = mrows
    out["reads_more"] = {"tool": "inspect", "args": {"subject": "factions"}}
    return out


def strings_of(obj: Any):
    """Every string in a read (keys and values), for the verdict check."""
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield str(k)
            yield from strings_of(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            yield from strings_of(v)


def verdict_words(obj: Any) -> list:
    """The verdict words in a read ([] when none)."""
    return [m.group(0) for s in strings_of(obj) for m in [VERDICT_RE.search(s)] if m]


# ── the reads ─────────────────────────────────────────────────────────────────────
def _R():
    import redesign  # noqa: PLC0415 - redesign imports this module
    return redesign


async def strength_of(gw, me: int) -> dict:
    """{own, with_allies, allies: [ids]} from query_alliances (the read plan_war's strength comes from)."""
    R = _R()
    al = await gw.read("query_alliances", {"character_id": me})
    al = al if isinstance(al, dict) else {}
    if not isinstance(al.get("own_military_strength"), (int, float)):       # unread is not a ruler without soldiers
        return {}
    ids = [R._as_int(a.get("ally_id") or a.get("character_id"))
           for a in al.get("alliances") or [] if isinstance(a, dict)]
    return {"own": R._as_int(al.get("own_military_strength")),
            "with_allies": R._as_int(al.get("total_callable_strength") or al.get("own_military_strength")),
            "allies": [i for i in ids if i]}


async def _cheap_mercs(gw, me: int) -> list:
    try:
        rows, _out, _note = await _R().mercenary_rows(gw, me, cap=3)
    except Exception:  # noqa: BLE001 - a listing that faults is no row, never a failed reply
        return []
    return rows or []


#: The faction powers at the last read, per ruler id ({faction_id: power}), for the rise between two reads
PREV_POWER: dict = {}


def note_power(me: int, threat: Any) -> None:
    """Keep this read's faction powers for the next read's rise."""
    import faction_letters as _fl  # noqa: PLC0415
    if me and isinstance(threat, dict) and isinstance(threat.get("factions"), list):
        PREV_POWER[me] = {f.get("faction_id"): _fl.faction_power(f) for f in threat["factions"] if isinstance(f, dict)}


async def gather_heir_and_factions(gw, me: int, heir_id: Any, threat: Any = None, purse: Optional[dict] = None,
                                   prev_power: Optional[dict] = None,
                                   offensive_wars: Optional[list] = None) -> Optional[dict]:
    """heir_and_factions from the reads: the heir's character, the faction threat, the purse; the levers'
    mercenaries and allies only when the read is shown."""
    R = _R()
    if not isinstance(threat, dict):
        threat = await gw.read("query_faction_threat", {"character_id": me})
    facs = [f for f in (threat or {}).get("factions") or [] if isinstance(f, dict)] if isinstance(threat, dict) else []
    heir = None
    if _int(heir_id):
        hc = R._char_section(await gw.read("query_character", {"character_id": _int(heir_id)}))
        heir = {"id": _int(heir_id), "name": hc.get("name"), "age": hc.get("age"), "health": hc.get("health"),
                "health_in_words": hc.get("health_in_words")}
    if purse is None:
        import declare_gates as _dg  # noqa: PLC0415
        purse = _dg.purse_of(R._char_section(await gw.read("query_character", {"character_id": me}))) or {}
    kw = dict(heir=heir, factions=facs, gold=purse.get("gold"), monthly_income=purse.get("monthly_income"),
              prev_power=prev_power, offensive_wars=offensive_wars)
    if heir_and_factions(**kw) is None:
        return None
    st = await strength_of(gw, me)
    return heir_and_factions(**kw, allies=st or "unread", mercs=await _cheap_mercs(gw, me))


async def gather_demand_inputs(gw, me: int, faction_types: Optional[set] = None) -> list:
    """demand_inputs for each faction against the ruler (those of `faction_types` when given) over the demand
    threshold or at war, else every one; [] when none is read."""
    import declare_gates as _dg  # noqa: PLC0415
    R = _R()
    threat = await gw.read("query_faction_threat", {"character_id": me})
    facs = [f for f in (threat or {}).get("factions") or [] if isinstance(f, dict)] if isinstance(threat, dict) else []
    if faction_types:
        facs = [f for f in facs if f.get("type") in faction_types]
    if not facs:
        return []
    purse = _dg.purse_of(R._char_section(await gw.read("query_character", {"character_id": me}))) or {}
    st = await strength_of(gw, me)
    try:
        cs = await R.committed_strength(gw, me)
    except Exception:  # noqa: BLE001
        cs = None
    mercs = await _cheap_mercs(gw, me)
    out = []
    for f in facs:
        out.append(demand_inputs(faction=f, strength=st, committed=cs, gold=purse.get("gold"),
                                 monthly_income=purse.get("monthly_income"), mercs=mercs))
    return out
