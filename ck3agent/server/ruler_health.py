"""inspect(subject="health"): a character's health, health traits, and the health lever the toolkit can write.

What the game offers a ruler for health (game files):
  * learning_medicine_focus (common/focuses/00_lifestyle_focuses.txt): modifier learning +1, health 0.25 (a "Small Boost" in its window),
    shown and valid for every government but the landless adventurer. The toolkit writes it with the
    existing lifestyle write (do(intent="lifestyle"), the bridge's set_lifestyle_focus), which reads the
    active focus back: applied only when the game holds it.
  * the court physician (common/court_positions/types/00_court_positions.txt
    court_physician_court_position). What it gives his employer is resistance to epidemics, by the
    physician's aptitude (scaling_employer_modifiers), and the treatment events; the court without the
    ruler gets health by the same aptitude, and `modifier` health +0.1 is the physician's own. It is
    filled by the game's recruit_court_position_decision (common/decisions/90_minor_decisions.txt), widget
    option hire_physician_decision, which fires health.3001 (events/health_events.txt: pay gold for a
    skilled or a cheap physician), or by appointing a courtier in the court-position window. NOT WRITABLE
    here: the bridge's decision take has no widget-option argument (the option would be the AI's pick),
    no bridge write appoints a court position, and no bridge read lists who holds one. The native AI's
    court-position subsystem (AI toggle CourtPositions) may still hire one for the ruler.
  * no character interaction treats illness (common/character_interactions: none named for physician,
    treatment or health); treatment comes through the physician's events.

Stress (what the character window shows): query_character's `stress` (the read observe uses) and the level
the game derives from it (common/defines STRESS_PER_LEVEL 100, MAX_STRESS_LEVEL 3; each new level 1-3
brings a mental break). The stress-relief decisions of the decisions tab are the 14 stress_loss_*_decision
of common/decisions/90_minor_decisions.txt, each shown only with its coping trait (is_shown) and on a
1095-day cooldown. Whether one is shown and takeable is the game's own verdict, through the bridge's
existing list_decisions_annotated read (the one do(action_class="decisions") uses); when that read gives
no evaluation, the decisions keyed to the ruler's coping traits are listed as `unverified_eligibility`.
"""
from __future__ import annotations

from typing import Any, Optional

import ai_terms
import parity_reads as _pr

MEDICINE_FOCUS = "learning_medicine_focus"
#: the focus's modifier (common/focuses/00_lifestyle_focuses.txt learning_medicine_focus)
MEDICINE_HEALTH = 0.25
#: the court physician's gift to his employer: resistance to epidemics by his aptitude, terrible to excellent
#: (court_physician_court_position scaling_employer_modifiers)
PHYSICIAN_EPIDEMIC_RESISTANCE = (1, 3, 5, 7, 10)
#: the traits of the game's health category (common/traits/00_traits.txt `category = health`)
HEALTH_TRAITS = frozenset((
    "pregnant depressed_1 depressed_genetic lunatic_1 lunatic_genetic possessed_1 possessed_genetic ill "
    "pneumonic great_pox early_great_pox lovers_pox leper wounded_1 wounded_2 wounded_3 maimed one_eyed "
    "one_legged disfigured infirm incapable gout_ridden consumption cancer typhus bubonic_plague smallpox "
    "measles dysentery ergotism sickly scarred eunuch_1 beardless_eunuch blind "
    "withering_mind clouded_eyes fragile_bones faltering_heart").split())

#: common/defines STRESS_PER_LEVEL and MAX_STRESS_LEVEL
STRESS_PER_LEVEL = 100
MAX_STRESS_LEVEL = 3
#: the stress-relief decisions and the coping trait each is shown with (90_minor_decisions.txt is_shown;
#: hashishiyah also shows with ach_secret_stash_modifier, flagellant with a self-mutilation faith;
#: bridge/include/game_names_*.inc names the same 14)
STRESS_DECISIONS = {
    "stress_loss_drunkard_decision": "drunkard",
    "stress_loss_hashishiyah_decision": "hashishiyah",
    "stress_loss_rakish_decision": "rakish",
    "stress_loss_reclusive_decision": "reclusive",
    "stress_loss_irritable_decision": "irritable",
    "stress_loss_flagellant_decision": "flagellant",
    "stress_loss_profligate_decision": "profligate",
    "stress_loss_improvident_decision": "improvident",
    "stress_loss_contrite_decision": "contrite",
    "stress_loss_comfort_eater_decision": "comfort_eater",
    "stress_loss_inappetetic_decision": "inappetetic",
    "stress_loss_journaller_decision": "journaller",
    "stress_loss_confider_decision": "confider",
    "stress_loss_athletic_decision": "athletic",
}
#: each one's `cooldown = { days = 1095 }`
STRESS_DECISION_COOLDOWN_DAYS = 1095
STRESS_DECISIONS_SOURCE = ("the decision's window (each is shown with its coping trait; the flagellant's also to a ruler "
                           "whose faith holds with self-mutilation, the hashishiyah's also while he keeps a secret stash)")

PHYSICIAN = {
    "writable": False,
    "held": "not read (no bridge read lists who holds a court position)",
    "effect": ("epidemic resistance of your ruler +" + " / ".join(str(n) for n in PHYSICIAN_EPIDEMIC_RESISTANCE)
               + " by the physician's aptitude (terrible, poor, average, good, excellent), and treatment when he is ill"),
    "game_route": ("a player recruits one by decision for gold, or appoints a courtier; neither way is open to you here"),
    "why_not_here": ("the bridge's decision take cannot choose the decision's option, no bridge write appoints "
                     "a court position; the native AI's court-position subsystem may hire one for your ruler"),
    "source": "the court position's window",
}


def _d(x) -> dict:
    return x if isinstance(x, dict) and not x.get("error") else {}


def _num(v) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def medicine_lever(current_focus: Any, focus_read: bool, is_actor: bool) -> dict:
    """The medicine-focus lever: its do call, and whether it is already the focus (None: not read)."""
    out: dict = {"focus": MEDICINE_FOCUS, "effect": f"health: {_pr.health_change_words(MEDICINE_HEALTH)}, learning +1 while it is the focus",
                 "do_call": {"intent": "lifestyle", "args": {"focus": MEDICINE_FOCUS}},
                 "game_check": "valid for every government but the landless adventurer",
                 "read_back": "applied only when the game's active focus reads learning_medicine_focus",
                 "replaces": current_focus if focus_read else "not read",
                 "source": "the focus as its window shows it"}
    out["already_set"] = (current_focus == MEDICINE_FOCUS) if focus_read else None
    if not is_actor:
        out["for"] = "the ruler you control only: the lifestyle write acts on your ruler"
    return out


def stress_reading(stress: Any) -> Any:
    """{value, level, next_level_at, breaks} from query_character's stress; "not read" when it is absent."""
    v = _num(stress)
    if v is None:
        return "not read"
    level = max(0, min(MAX_STRESS_LEVEL, int(v) // STRESS_PER_LEVEL))
    out: dict = {"value": int(v), "level": level,
                 "breaks": "each new stress level (1-3) brings a mental break event"}
    if level < MAX_STRESS_LEVEL:
        out["next_level_at"] = (level + 1) * STRESS_PER_LEVEL
    return out


def _coping_rows(trait_names: set) -> list:
    return [{"decision": d, "coping_trait": t, "unverified_eligibility": True,
             "do_call": {"intent": "take_decision", "args": {"decision": d}}}
            for d, t in STRESS_DECISIONS.items() if t in trait_names and not ai_terms.closed_decision(d)]


async def stress_decisions(gw, cid: int, trait_names: Optional[set]) -> dict:
    """The stress_loss_* decisions the game shows the ruler, each with the game's verdict and its do call."""
    import redesign as _r  # noqa: PLC0415 - the one reading of a decision evaluation; redesign imports us lazily
    names = list(STRESS_DECISIONS)
    res = await gw.read("list_decisions_annotated", {"character_id": cid, "decisions": names})
    rows, refused = _r.decision_eval_rows(res, names)
    out: dict = {"cooldown_days": STRESS_DECISION_COOLDOWN_DAYS, "source": STRESS_DECISIONS_SOURCE}
    if refused is not None:
        out["unevaluated"] = refused.get("gate") or "not_evaluated"
        out["shown"] = (_coping_rows(trait_names) if isinstance(trait_names, set)
                        else "not read (no evaluation and no trait read)")
        return out
    shown, hidden, seen = [], 0, set()
    for d in rows:
        name = str(d.get("name") or d.get("id") or "")
        seen.add(name)
        if d.get("shown") is False:
            hidden += 1
            continue
        row = _r._decision_row(d)
        shown.append({"decision": name, "coping_trait": STRESS_DECISIONS.get(name),
                      "available": None if "not_checked" in row else row.get("blocked") is None, "blocked": row.get("blocked"),
                      **({"not_checked": row["not_checked"]} if "not_checked" in row else {}),
                      "do_call": row["do_call"]})
    out["shown"] = shown
    out["not_shown"] = hidden
    missing = [n for n in names if n not in seen]
    if missing:
        out["not_reached"] = missing
    return out


async def read(gw, cid: Any, actor_id: Any = None) -> dict:
    """The health result (no envelope) of character `cid` (your ruler by default)."""
    cid = int(cid or 0)
    ch = _d(await gw.read("query_character", {"character_id": cid}))
    out: dict[str, Any] = {"character_id": cid}
    if not ch:
        out["unread"] = "query_character did not answer"
    else:
        out["name"] = ch.get("name")
        out["age"] = ch.get("age")
        out["health_in_words"] = _pr.health_shown(ch) or "not read"
        if ch.get("alive") is False:
            out["alive"] = False
        traits = ch.get("traits")
        if isinstance(traits, list):
            out["health_traits"] = sorted({str(t.get("name")) for t in traits
                                           if isinstance(t, dict) and t.get("name") in HEALTH_TRAITS})
        else:
            out["health_traits"] = "not read"
        out["stress"] = stress_reading(ch.get("stress"))
    ls = _d(await gw.read("query_lifestyle", {"character_id": cid}))
    focus_read = "current_focus" in ls
    out["lifestyle_focus"] = ls.get("current_focus") if focus_read else "not read"
    is_actor = not actor_id or int(actor_id or 0) == cid
    lever = medicine_lever(ls.get("current_focus"), focus_read, is_actor)
    if is_actor and lever["already_set"] is not True:
        import redesign as _r  # noqa: PLC0415 - redesign imports us lazily
        lever["blocked"] = await _r._focus_guard(gw, cid, MEDICINE_FOCUS)   # his age and the wait since the last, as a send asks
    out["levers"] = {"medicine_focus": lever, "court_physician": PHYSICIAN}
    if is_actor:
        traits = ch.get("traits") if ch else None
        tnames = ({str(t.get("name")) for t in traits if isinstance(t, dict)} if isinstance(traits, list)
                  else None)
        out["stress_decisions"] = await stress_decisions(gw, cid, tnames)
    else:
        out["stress_decisions"] = "your ruler's only: the decision take acts on your ruler"
    return out
