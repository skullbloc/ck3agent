"""The activities a seat's ruler may host (feast, hunt, pilgrimage), put to the game's own AI.

How the game hosts an activity for a ruler it runs: a monthly AI pass
(AI.ToggleHostActivities; image 0x04da9f40) scores every activity type the ruler may host (the type's
is_shown / can_start, then its ai_will_do of at least ACTIVITY_SCORE_THRESHOLD 20), takes the best, and
hosts it with a chance of that score in 100; the AI then picks the options, the place and the guests,
and pays the price. The game's own effect `ai_attempt_to_host_activity = <type>` puts one type into
the ruler's forced set, so the next pass weighs it whatever its check interval and cooldown
(image 0x04ec0960; it refuses a character the game's AI does not run). That is the path here: the
bridge's `activity` template (bridge/include/script_templates.h kActivity) runs, in the ruler's own
scope, each AI condition of the three activity files (word for word) and the game's own
`can_host_activity`, and, for a host call, the effect, guarded by can_host_activity. Nothing here
creates an activity: the game's AI does, or does not, at its next pass.
"""
from __future__ import annotations

from typing import Any, Optional

from order_effects import PLANNER

#: The seat's name -> the game's activity type (THE set: script_templates.h kActivityTypes).
ACTIVITIES = {"feast": "activity_feast", "hunt": "activity_hunt", "pilgrimage": "activity_pilgrimage"}
_WORD = {"feast": "FEAST", "hunt": "HUNT", "pilgrimage": "PILGRIMAGE"}
#: What each activity gives and costs as its file states it. Amounts named, never summed.
FACTS = {
    "feast": {"gives": PLANNER["feast"],
              "cooldown": "5 years between feasts (halved for a culture that feasts more often)"},
    "hunt": {"gives": PLANNER["hunt"],
             "cooldown": "2 years between hunts (halved for a culture that hunts more often)"},
    "pilgrimage": {"gives": PLANNER["pilgrimage"],
                   "cooldown": "each holy site waits 5 years after a pilgrimage to it"},
}
#: This call goes through his ruler's AI, which declines for causes of its own. The cause is told where he could know it of
#: himself (the date, his own steering, his AI's saving for a building); never a weight or a bound of that AI.
#: "another time" only for a cause that passes by itself
THROUGH_AI = "this call goes through your ruler's AI, and it will not host a {name} now: "
AI_EARLY = THROUGH_AI + "it hosts none in the first years after the start; later it may"
AI_SAVES = THROUGH_AI + "it saves its gold for a building in your capital; it may once that is built"
AI_TEMPER = (THROUGH_AI + "your ruler's temper, as steer sets it, speaks against it while his highest title is a county; waiting "
             "does not change that")
AI_UNTOLD = THROUGH_AI + "why is not told, and waiting may not change it"

#: Each mark of the template's listing: what the game's condition is (its file's words) and the lever.
GATES = {
    "NOT_AI": "your ruler is not run by the game's AI, and this call is put to it",
    "TIER_BARONY": "your highest title is a barony",
    "EARLY": AI_EARLY,
    "AT_WAR": "your ruler is at war",
    "BUILD_FOCUS": AI_SAVES,
    "CONQUEROR": AI_UNTOLD,
    "UNCROWNED": "your ruler is not crowned yet",
    "NOT_AVAILABLE_ADULT": "your ruler is not an available adult (a child, imprisoned, incapable or away)",
    "IN_ACTIVITY": "your ruler is in an activity now",
}
#: The gates a stated lever can clear this turn; the others wait for the game.
_LEVER_GATE = {"COOLDOWN": "cooldown_active", "AT_WAR": "not_at_peace"}


def _R():
    import redesign  # noqa: PLC0415 — redesign imports this module
    return redesign


#: the governments with the flag government_is_tribal (common/governments/00_government_types.txt)
TRIBAL = ("tribal_government", "wanua_government")


#: common/script_values/00_activity_values.txt standard_activity_base_gold_cost; activity_cost_scale_by_era of the first era
BASE_GOLD, FIRST_ERA = 20, 0.5


def base_price(tier: Any, government: Any = None) -> Optional[dict]:
    """The least the activity costs at this tier, before what the options picked add (script_values/00_activity_values.txt
    standard_activity_base_gold_cost: 20 a rank above the county, half of it for a tribal ruler; activity_cost_scale_by_era: half
    of that in the first era, up to one and a quarter times it in the last). With the government unread the least of all rulers of the tier, and said so."""
    if not isinstance(tier, int) or isinstance(tier, bool) or tier < 1:
        return None
    known = isinstance(government, str) and bool(government)
    ranks = BASE_GOLD * max(1, tier - 1)
    gold = round((ranks if known and government not in TRIBAL else ranks / 2) * FIRST_ERA)
    return {"gold": gold,
            "basis": ("what it costs at your tier before any discount" + ("" if known else " for a tribal ruler, who pays less than others "
                                                           "(your government did not read)")
                      + "; your culture's era raises it (one and a half times this in the early medieval, twice in the high, two and a half in "
                      "the late) and the options picked add to it"),
            "charged": "read in the purse once it starts"}


def _rows(marks: list, purse_budget: Optional[dict], tier: Any, government: Any = None) -> tuple[list, list, list]:
    """(available, unavailable, unchecked) rows from the template's marks."""
    R = _R()
    m = set(marks)
    price = base_price(tier, government)
    short = (purse_budget or {}).get("short_term")
    common = [w for w in GATES if w in m]
    available, unavailable, unchecked = [], [], []
    for name, typ in ACTIVITIES.items():
        W = _WORD[name]
        gates = []
        for w in common:
            if w == "BUILD_FOCUS" and name == "pilgrimage":
                continue
            if w == "CONQUEROR" and name != "pilgrimage":
                continue
            words = GATES[w]
            if f"{W}_CAN_HOST" in m and not words.startswith(THROUGH_AI):
                words = "the game says he can host it, but t" + THROUGH_AI[1:] + words      # the game's check passes: the bar is his AI's
            gates.append({"condition": "his_ai" if words.startswith(THROUGH_AI) else w.lower(), "code": w,
                          "game_says": words.format(name=name)})
        if f"{W}_COOLDOWN" in m:
            gates.append({"condition": "cooldown", "game_says": f"the game's cooldown on {typ} runs",
                          "cooldown": FACTS[name]["cooldown"]})
        if "COUNT_TIER" in m and f"{W}_AXIS_BELOW_100" in m:
            gates.append({"condition": "his_ai", "code": "AXIS", "game_says": AI_TEMPER.format(name=name)})
        gold = {**(price or {"price_unread": "your primary tier was not read"})}
        can = f"{W}_CAN_HOST" in m
        if price and isinstance(short, (int, float)) and short < price["gold"] and can:
            gold["estimate_below"] = ("your ruler's AI has less gold free than this, and the game says he can host it: the "
                                      "game's word stands")
        elif price and isinstance(short, (int, float)) and short < price["gold"]:
            gates.append({"condition": "gold", "game_says": (
                f"this toolkit hosts through your ruler's AI, which has less gold free for it than the least it costs, {price['gold']}"),
                **({"fix": {"tool": "do", "args": {"intent": "gold_reserve", "args": {"amount": 0}},
                            "what": "amount 0 lets go what gold_reserve holds"}} if (purse_budget or {}).get("reserved_max") else {})})
        row = {"activity": name, "type": typ, "game_can_host": can, "gold": gold,
               "gives": FACTS[name]["gives"], "cooldown": FACTS[name]["cooldown"],
               "do_call": {"intent": "host_activity", "args": {"activity": name}}}
        if can and not gates:
            if not (price and isinstance(short, (int, float))):
                row["not_checked"] = "whether his purse covers it (his spending money or its price did not read)"
            (available if "not_checked" not in row else unchecked).append(row)
            continue
        if gates:
            first = gates[0]
            gate = _LEVER_GATE.get(first.get("code") or first["condition"].upper(), "ai_potential_not_met")
            row["gates"] = [g for i, g in enumerate({k: x for k, x in g.items() if k != "code"} for g in gates)
                            if g not in [{k: x for k, x in h.items() if k != "code"} for h in gates[:i]]]
            if first["condition"] == "gold":
                gate = "insufficient_gold"
            row["blocked"] = R.why_blocked(gate, summary=first["game_says"], raw_reason="activity_gate",
                                           fix=first.get("fix"))
        else:
            row["blocked"] = R.why_blocked("engine_refused", raw_reason="can_host_activity_false",
                                           summary=(f"the game says your ruler cannot host a {name} now, for a "
                                                    "reason this does not read"))
        unavailable.append(row)
    return available, unavailable, unchecked


#: The bridge's kInvolvedActivityTypes (bridge/include/script_templates.h), in its order: the listing marks
#: IN_T_<index> for the type of the activity the ruler is in (test_defeat_prices checks the two lists agree).
INVOLVED_ACTIVITY_TYPES = (
    "activity_camp_party", "activity_chariot_race", "activity_coronation", "activity_debate", "activity_feast",
    "activity_festival", "activity_funeral", "activity_gruesome_festival", "activity_roaming", "activity_hunt",
    "activity_imperial_examination", "activity_survey", "activity_local_examination", "activity_journey",
    "activity_pilgrimage", "activity_playdate", "activity_tournament", "activity_tour", "activity_adult_education",
    "activity_wedding", "activity_witch_ritual", "activity_carnival", "activity_ecumenical_council",
    "activity_investiture_council")
IN_ACTIVITY_END_UNREAD = ("its end date is not read: no script trigger the bridge's console can log gives it; "
                          "do(action_class='activities') shows whether he is still in it")
#: Recorded games refused declarations for nine turns while the ruler was a guest at a coronation, and a
#: kingdom claim war until the ruler died. What the activity blocks (the game's files:
#: `is_in_activity = no` in allows_declaring_war_against_target_trigger, and common/character_interactions) and the way out
IN_ACTIVITY_BLOCKS = ("it blocks declaring war and some tributary and artifact interactions; not peace "
                      "offers, ally calls or other sends")
#: The game's AI answers an invitation for its ruler inside the activity's own
#: update (accept/decline lists applied by the activity, no command posted), so no ai_veto kind can drop it
INVITES_NO_VETO = ("the game's AI accepts invitations for your ruler inside the activity's own update, not by a "
                   "command: no ai_veto kind stops it")


def in_activity(marks: list) -> Optional[dict]:
    """The activity the ruler is in now, from the listing's marks (None: none)."""
    m = set(marks)
    if "IN_ACTIVITY" not in m:
        return None
    typ = next((ACTIVITIES[n] for n, W in _WORD.items() if f"IN_{W}" in m), None)
    if typ is None:
        typ = next((t for i, t in enumerate(INVOLVED_ACTIVITY_TYPES) if f"IN_T_{i}" in m),
                   "another activity type (an older bridge names only feast, hunt and pilgrimage)")
    out = {"type": typ, "you_host": "HOSTING" in m, "ends": IN_ACTIVITY_END_UNREAD, "blocks": IN_ACTIVITY_BLOCKS}
    return out


async def current(gw, me: int) -> tuple:
    """A recorded case (1075.03-10: two declarations refused involved_activity after the pre-send
    check passed; the AI had started a coronation journey): (the activity the ruler is in now or None,
    why it is unread or None), from the activity listing's marks."""
    sent = await _listing(gw, me)
    bad = _unread_listing(sent)
    if bad is not None:
        return None, bad
    return in_activity(sent["marks"]), None


#: The game has more of them (common/activities/activity_types: can_host_activity said yes to a funeral, a tour and a grand
#: tournament for rulers here). The bridge's template puts three to the ruler's AI; for the rest the seat is told so
OTHERS_NOT_HOSTED = ("the game lets a ruler host other activities too, among them a funeral, a tour, a grand tournament and a "
                     "grand wedding, each on terms of its own; this toolkit hosts only feast, hunt and pilgrimage")

EVENTS_NOTE = ("the activity's events are answered by the game's AI for your ruler, unless you set a standing "
               "answer with do(intent='event_rule')")


HOW = ("host_activity puts the activity to your ruler's own AI, which may host it when it next looks, a month at most; it "
       "picks the options, the place and the guests, and pays. It may not host it: the call can be sent again")


async def _listing(gw, me: int, host: Optional[str] = None) -> dict:
    R = _R()
    params = {"actor_id": me}
    if host:
        params.update(activity=ACTIVITIES[host], host=True)
    return await R._script_write(gw, "activity", params)


async def _purse_reads(gw, me: int) -> tuple:
    import seat_events  # noqa: PLC0415
    ch = await gw.read("query_character", {"character_id": me})
    ch = ch if isinstance(ch, dict) else {}
    bud = seat_events.free_gold(await gw.read("query_ai_budget", {"character_id": me}))
    return ch, bud


def _unread_listing(sent: dict) -> Optional[str]:
    raw = sent.get("raw") or {}
    if raw.get("success") is not True:
        return str(raw.get("reason") or raw.get("error") or "script_action_failed")
    if sent.get("guard") not in ("ran", "refused"):
        return f"the template's marker was not read ({sent.get('guard')})"
    return None


async def enumerate_activities(gw, me: int, actor) -> dict:
    """do(action_class='activities'): each activity with the game's verdict, the gates that fail, its price,
    cooldown and what it gives, and the do_call."""
    R = _R()
    sent = await _listing(gw, me)
    bad = _unread_listing(sent)
    if bad is not None:
        return R.envelope("do", ok=False, actor=actor, game=gw.game(), bridge_health=gw.health,
                          blocked=R.why_blocked("bridge_fault", raw_reason="activity_listing_unread",
                                                summary=f"the activity listing was not read: {bad}"))
    ch, bud = await _purse_reads(gw, me)
    available, unavailable, unchecked = _rows(sent["marks"], bud, ch.get("ruler_tier"), await R.government_read(gw, me))
    result = {"action_class": "activities", "available": available, "unavailable": unavailable,
              "how": HOW,
              "others": OTHERS_NOT_HOSTED,
              "events": EVENTS_NOTE}
    if unchecked:
        result["unchecked"] = unchecked
    now = in_activity(sent["marks"])
    if now:
        result["in_activity"] = now
    return R.envelope("do", result=result, actor=actor, game=gw.game(), bridge_health=gw.health)


async def do_host_activity(gw, a: dict, character_id: int, actor) -> dict:
    """do(intent='host_activity', args={activity: feast|hunt|pilgrimage})."""
    R = _R()
    import news as _news  # noqa: PLC0415
    me = R._as_int(character_id) or R._as_int((actor or {}).get("id"))
    name = str(a.get("activity") or "")
    if name not in ACTIVITIES:
        return R.envelope("do", ok=False, verdict="rejected", actor=actor, game=gw.game(), bridge_health=gw.health,
                          blocked=R.write_blocked(gate="invalid_argument", raw_reason="bad_activity",
                                                  summary=f"args.activity is one of {', '.join(ACTIVITIES)}: {OTHERS_NOT_HOSTED}",
                                                  fix={"rejected_fields": ["activity"],
                                                       "enumerate": {"tool": "do",
                                                                     "args": {"action_class": "activities"}}}))
    ch, bud = await _purse_reads(gw, me)
    sent = await _listing(gw, me, host=name)
    raw = sent.get("raw") or {}
    rows = _rows(sent.get("marks") or [], bud, ch.get("ruler_tier"), await R.government_read(gw, me))
    row = next(r for part in rows for r in part if r["activity"] == name)
    base = {"intent": "host_activity", "activity": name, "type": ACTIVITIES[name], "gives": row["gives"],
            "gold": row["gold"], "events": EVENTS_NOTE, "path": "script", "token": raw.get("token"),
            "guard": sent.get("guard")}
    bad = _unread_listing(sent)
    if bad is not None:
        return R.envelope("do", ok=False, verdict="rejected", actor=actor, game=gw.game(), bridge_health=gw.health,
                          result=base, blocked=R.write_blocked(gate="bridge_fault", raw_reason="activity_unread",
                                                               summary=f"the host call was not read: {bad}"))
    if sent.get("guard") == "refused" or row.get("blocked"):
        blk = row.get("blocked") or R.why_blocked("engine_refused", raw_reason="can_host_activity_false",
                                                  summary=f"the game says your ruler cannot host a {name} now")
        if sent.get("guard") == "ran":
            # the game put it to the AI; a condition read here says the AI will not host it
            base["sent_to_ai"] = True
        return R.envelope("do", ok=False, verdict="rejected", actor=actor, game=gw.game(), bridge_health=gw.health,
                          result=dict(base, gates=row.get("gates") or []), blocked=blk)
    _news.note_act(me, (gw.game() or {}).get("date"), f"host_activity {name} (put to your ruler's AI)",
                   cost_known=False, unpriced_kind="activity")
    spared = await _spare_under_veto(gw, me, ACTIVITIES[name])
    pend = R.write_pending("clock_advances", game_date_at_submit=(gw.game() or {}).get("date"),
                           expected_change=f"your ruler hosts {ACTIVITIES[name]} (in_activity in "
                                           "do(action_class='activities'))",
                           raw_reason="ai_decides_at_its_monthly_pass",
                           why_pending=HOW,
                           verify_with="do(action_class='activities') in_activity, after a month")
    return R.envelope("do", verdict="pending", actor=actor, game=gw.game(), bridge_health=gw.health,
                      result=dict(base, sent_to_ai=True,
                                  **({"activity_veto": spared} if spared else {})), pending=pend)


async def _spare_under_veto(gw, me: int, typ: str) -> Optional[dict]:
    """The game's AI hosts what host_activity puts to it through the same post the activity veto drops; while
    that veto is set, the type is spared (set_ai_veto spare_keys), and read back. None when no activity veto is set."""
    import seat_events as _se  # noqa: PLC0415
    R = _R()
    cur = _se._veto_ruler(_se._d(R._unwrap_reply(await gw.read("query_ai_veto", {"character_id": me}))), me) or {}
    if "activity" not in (cur.get("vetoes") or []):
        return None
    params = {"character_id": me, "op": "set", "what": "activity", **(await _se.activity_spare_params(gw, me, typ))}
    raw = _se._d(R._unwrap_reply(await gw.write("set_ai_veto", params)))
    back = _se._veto_ruler(_se._d(R._unwrap_reply(await gw.read("query_ai_veto", {"character_id": me}))), me) or {}
    keys = list(back.get("activity_spare_keys") or [])
    if raw.get("success") is not True or typ not in keys:
        return {"spared": keys, "not_spared": str(raw.get("reason") or "readback_disagrees"),
                "note": f"the activity veto drops {typ} when your ruler's AI starts it: do ai_veto op=clear what=activity"}
    return {"spared": keys, "note": _se.ACTIVITY_SPARED.format(key=typ)}
