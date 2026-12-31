"""What the game's files say an answered event, or a decision the game's AI took,
cost the ruler in prestige or piety, so the purse names the cause with its amount instead of `partly unknown`.

a seated game's unexplained prestige, traced in the game's monthly telemetry
(the game's own telemetry log) and its files:
  * 1070.03-1070.11, Murchad, -300 in four lumps of 75: the events his AI answered on the road to
    and at a coronation (travel_danger_events.9010.b, .6000.c: add_prestige = minor_prestige_loss,
    -75 each; coronation_events.0205.d inside a condition).
  * 1087.10, Domnall, -1,000 at once: his culture went from irish to norse (the read of 1090.08.06),
    Dublin's county culture (history/provinces/k_ireland.txt: norse since 850):
    convert_to_local_culture_decision, convert_to_local_culture_base_cost 1000
    (00_basic_values.txt) times its multipliers, none of which applies between irish and norse
    (no shared ethos, heritage or language; the same martial custom): 1,000.
  * 1092.01.15, Domnall, -280 with a declaration on 14492 three days inside the truce of the white
    peace of 1087.01.19: breaking a truce, break_truce_prestige_loss -250 and a prestige level
    (00_war_effects.txt); the rest of the month's fall is the ally's -75 and the declaration.

This module reads the files only (CK3_GAME_DIR or the Steam default, seat_events.game_dir); an
amount it cannot read is said to be unread, never guessed.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Optional

import faction_letters as _FL
import event_twins as _twins
import game_text as _GT
import parity_reads as _pr
import seat_events as _SE

#: the blocks of an option whose effects act on the ruler himself; any other block (a scope change:
#: scope:x = {...}, every_vassal = {...}, ...) acts on someone else and is not read
_SELF = {"root", "this", "show_as_tooltip"}
_COND = {"if", "else_if", "else", "random", "random_list", "switch"}
_VALUES: dict = {}


def basic_values() -> dict:
    """{name: number} of the prestige and piety scales (00_basic_values.txt *_prestige_value / *_piety_value and
    their _gain / _loss)."""
    if _VALUES:
        return _VALUES
    root = _SE.game_dir()
    p = (root / "common" / "script_values" / "00_basic_values.txt") if root else None
    if p is None or not p.is_file():
        return _VALUES
    text = _GT.read(p)
    for name, num in re.findall(r"^([a-z_]+_(?:prestige|piety)_value)\s*=\s*(-?\d+)", text, re.M):
        base = name[: -len("_value")]
        _VALUES[name] = int(num)
        _VALUES[base + "_gain"] = int(num)
        _VALUES[base + "_loss"] = -int(num)
    for name, num in re.findall(r"^([a-z_]+)\s*=\s*(-?\d+)\s*$", text, re.M):
        if ("prestige" in name or "piety" in name) and name not in _VALUES:
            _VALUES[name] = int(num)
    return _VALUES


def _amount(v: Any) -> Optional[int]:
    if isinstance(v, str):
        if re.fullmatch(r"-?\d+", v):
            return int(v)
        return basic_values().get(v)
    return None


# ── Does an answered event's option move gold ────────────────────────────────────────
#: the effects that take or give gold (or a treasury's) in the game's script (events/)
GOLD_EFFECTS = frozenset({"add_gold", "remove_short_term_gold", "remove_long_term_gold", "pay_short_term_gold",
                          "pay_long_term_gold", "add_treasury", "remove_treasury", "add_treasury_or_gold",
                          "remove_treasury_or_gold", "pay_treasury_or_gold", "add_short_term_gold", "remove_short_term_treasury",
                          "pay_short_term_treasury", "pay_treasury_to_gold", "pay_gold_to_treasury"})
_SCRIPTED_EFFECTS: dict = {}


def _scripted_effects() -> Optional[dict]:
    """{name: body} of common/scripted_effects (parsed once); None when the files are not readable."""
    if _SCRIPTED_EFFECTS:
        return _SCRIPTED_EFFECTS
    root = _SE.game_dir()
    d = (root / "common" / "scripted_effects") if root else None
    if d is None or not d.is_dir():
        return None
    try:
        for f in sorted(d.glob("*.txt")):
            for k, v in _FL._parsed(f):
                if isinstance(k, str) and isinstance(v, list):
                    _SCRIPTED_EFFECTS[k] = v
    except OSError:
        return None
    return _SCRIPTED_EFFECTS


def _moves_gold(node: list, effects: dict, depth: int, seen: set) -> bool:
    for k, v in node:
        if k == "hidden_effect":
            continue                            # no window tells it: a row that hangs on it would
        if k in GOLD_EFFECTS:
            return True
        if k in effects and k not in seen and depth < 5:
            # a scripted effect called (`name = yes`, or with its parameters `name = { ... }`): its body counts
            if _moves_gold(effects[k], effects, depth + 1, seen | {k}):
                return True
        if isinstance(v, list) and _moves_gold(v, effects, depth, seen):
            return True
    return False


def option_gold(event: Any, option: Any) -> Optional[bool]:
    """Whether the window of `event` can name gold for the answered option (its body, any branch or scope, the scripted
    effects it calls, the event file's own included; nothing hidden); None when the files do not say (unreadable, the event
    or the option not found)."""
    if _twins.is_twin(event) or not isinstance(event, str) or not isinstance(option, str):
        return None
    found, where = _SE.event_in_files(event)
    root = _SE.game_dir()
    eff = _scripted_effects()
    if not found or root is None or eff is None:
        return None
    try:
        tree = _FL._parsed(root / where)
    except OSError:
        return None
    body = next((v for k, v in tree if k == event and isinstance(v, list)), None)
    if body is None:
        return None
    # By either reading of its name: `name = KEY`, a dynamic name's fallback, or (a name given as blocks, one per
    # variant: every stress event's options) the first block's text, as the bridge's pick records read it
    opt = next((v for k, v in body if k == "option" and isinstance(v, list)
                and option in (_FL._name_key(v), option_key(v))), None)
    if opt is None:
        return None
    # the scripted effects the event's own file defines (`scripted_effect name = {...}` at its top level)
    local = {k: v for k, v in tree if isinstance(k, str) and isinstance(v, list) and k and "." not in k}
    eff = {**eff, **local} if local else eff
    return _moves_gold(opt, eff, 0, set())


# ── convert_to_local_culture_decision ──────────────────────────────────────────────────────
CONVERT_DECISION = "convert_to_local_culture_decision"
CONVERT_BASE = 1000
CONVERT_SOURCE = "an estimate of the price the decision's window shows"
_PILLARS: dict = {}


#: THE allow-list of what this module says of the game's files to a reply, by kind: what the thing's own window shows. What a
#: reader finds beside it (file names, conditions, hidden blocks, how an amount is worked out) is not among them, and no
#: reply says that it was there: words about it could only stand where it does. An event's option and a decision's
#: effects have their own (shown.effect_rows).
SERVED = {
    "convert": ("prestige", "basis"),
    "option_gold": ("gold", "unknown", "conditional"),
    "letter": ("interaction", "block", "amount", "senders"),
    "law": ("none", "prestige", "piety", "gold", "influence", "unknown"),
    "war_end": ("prestige", "rule"),
    "decision": ("free", "gold", "prestige", "piety", "treasury", "treasury_or_gold", "influence", "herd", "basis", "unread"),
}


def served(kind: str, row: dict) -> dict:
    return {k: row[k] for k in SERVED[kind] if k in row}


def culture_pillars(key: Any) -> Optional[dict]:
    """{ethos, heritage, language, martial_custom} of a culture in common/culture/cultures, or None
    (a culture made in play, a hybrid or divergence, is in no file)."""
    if not isinstance(key, str) or not key:
        return None
    if key in _PILLARS:
        return _PILLARS[key]
    root = _SE.game_dir()
    d = root / "common" / "culture" / "cultures" if root else None
    found = None
    if d is not None and d.is_dir():
        pat = re.compile(r"^" + re.escape(key) + r"\s*=\s*\{", re.M)
        for f in sorted(d.glob("*.txt")):
            text = _GT.read(f)
            if pat.search(text):
                for k, v in _FL._parsed(f):
                    if k == key and isinstance(v, list):
                        found = {p: next((x for kk, x in v if kk == p and isinstance(x, str)), None)
                                 for p in ("ethos", "heritage", "language", "martial_custom")}
                        found["parents"] = [x for kk, x in _FL._walk(v) if kk == "parents"]
                break
    _PILLARS[key] = found
    return found


def convert_price(old: Any, new: Any) -> dict:
    """The prestige convert_to_local_culture_decision costs going from culture `old` to `new` (the
    capital's), from the decision's cost block and the two cultures' pillars in the files."""
    a, b = culture_pillars(old), culture_pillars(new)
    if a is None or b is None:
        return {"prestige": "unknown: one of the cultures did not read",
                "basis": CONVERT_SOURCE}
    x = 1.0
    for p, f in (("ethos", 0.75), ("heritage", 0.75), ("language", 0.5)):
        if a.get(p) and a.get(p) == b.get(p):
            x *= f
    if a.get("martial_custom") and b.get("martial_custom") and a["martial_custom"] != b["martial_custom"]:
        x *= 1.25
    return served("convert", {"prestige": -max(25, round(CONVERT_BASE * x)), "basis": CONVERT_SOURCE})


# ── A decision's price from its cost block ─────────────────────────────────────────
#: the currencies a decision's cost block names that the seat reads in its purse
DECISION_CURRENCIES = ("gold", "prestige", "piety")
_DECISION_FILE: dict = {}
#: the seat's ruler id -> his capital county's culture, as news.culture_conversion_ahead read it (the
#: map graph): prices a convert_to_local_culture_decision row the veto records
CAPITAL_CULTURE: dict = {}
_SCRIPT_VALUES: dict = {}


def decision_file(key: Any) -> Optional[Path]:
    """The common/decisions file that defines `key = {`, or None (not found or unreadable)."""
    if not isinstance(key, str) or not re.fullmatch(r"[a-z0-9_]+", key):
        return None
    if key in _DECISION_FILE:
        return _DECISION_FILE[key]
    root = _SE.game_dir()
    d = root / "common" / "decisions" if root else None
    found = None
    if d is not None and d.is_dir():
        pat = re.compile(r"^" + re.escape(key) + r"\s*=\s*\{", re.M)
        for f in sorted(d.rglob("*.txt")):
            if pat.search(_GT.read(f)):
                found = f
                break
    _DECISION_FILE[key] = found
    return found


_DECISION_KEYS: list = []


def decision_keys() -> Optional[frozenset]:
    """Every decision key the game's common/decisions files define (a top-level `key = {`), or None when
    the files are not found (the caller then cannot check a key and says so)."""
    if _DECISION_KEYS:
        return _DECISION_KEYS[0]
    root = _SE.game_dir()
    d = root / "common" / "decisions" if root else None
    if d is None or not d.is_dir():
        return None
    pat = re.compile(r"^([a-z0-9_]+)\s*=\s*\{", re.M)
    keys = frozenset(m.group(1) for f in sorted(d.rglob("*.txt"))
                     for m in pat.finditer(_GT.read(f)))
    if not keys:
        return None
    _DECISION_KEYS.append(keys)
    return keys


def script_value(name: str) -> Optional[float]:
    """A script value defined as a plain number in common/script_values (`name = 100`), else None."""
    if not _SCRIPT_VALUES:
        root = _SE.game_dir()
        d = root / "common" / "script_values" if root else None
        if d is not None and d.is_dir():
            for f in sorted(d.glob("*.txt")):
                for n, v in re.findall(r"^([a-z0-9_]+)\s*=\s*(-?\d+(?:\.\d+)?)\s*(?:#.*)?$",
                                       _GT.read(f), re.M):
                    _SCRIPT_VALUES.setdefault(n, float(v))
        _SCRIPT_VALUES.setdefault("__read__", 0.0)
    return _SCRIPT_VALUES.get(name)


def _plain(v: Any) -> tuple[Optional[float], str]:
    """(amount, how) for one currency's value: a number, a script value that is a number, or a block
    holding only `value = <number or such a name>`; (None, why) for anything computed."""
    if isinstance(v, str):
        if re.fullmatch(r"-?\d+(?:\.\d+)?", v):
            return float(v), "a number"
        x = script_value(v)
        return (x, f"the script value {v}") if x is not None else (None, f"{v}: a script value computed in play")
    if isinstance(v, list) and len(v) == 1 and v[0][0] == "value" and isinstance(v[0][1], str):
        return _plain(v[0][1])
    return None, "a value computed in play (conditions or multipliers in its cost block)"


_ON_ACTIONS: dict = {}


def on_action_events(name: Any) -> Optional[list]:
    """The events an on_action of common/on_action lists (its `events`, `random_events` and `first_valid`
    blocks), in file order; None when the files are not readable or no file defines it."""
    if not isinstance(name, str) or not name:
        return None
    if not _ON_ACTIONS:
        root = _SE.game_dir()
        d = (root / "common" / "on_action") if root else None
        if d is None or not d.is_dir():
            return None
        try:
            for f in sorted(d.rglob("*.txt")):
                for k, v in _FL._parsed(f):
                    if isinstance(k, str) and isinstance(v, list):
                        _ON_ACTIONS.setdefault(k, []).append(v)
        except OSError:
            _ON_ACTIONS.clear()
            return None
        _ON_ACTIONS.setdefault("__read__", [])
    blocks = _ON_ACTIONS.get(name)
    if blocks is None:
        return None
    out: list = []
    for b in blocks:
        for k, v in b:
            if k in ("events", "random_events", "first_valid") and isinstance(v, list):
                for _w, ev in v:
                    if isinstance(ev, str) and "." in ev and ev not in out:
                        out.append(ev)
    return out


# ── An option's gold, by the script value it names ────────────────────────────────────────
#: The gold scale of the game's events (01_dynamic_values.txt): `<tier>_gold_value` is the ruler's monthly income
#: times <tier>_income_multiplier_value, at least <tier>_gold_min_value, at most its maximum, rounded up to 5
GOLD_TIERS = ("tiny", "minor", "medium", "major", "massive", "monumental")
_GOLD_VALUE_RE = re.compile(r"^(" + "|".join(GOLD_TIERS) + r")_gold_value(?:_static_max)?$")
GOLD_VALUE_UNREAD = ("a vassal with a treasury (an administrative realm, not the top liege) pays a quarter; the era "
                     "multiplies the maximum (x0.75 to x3): neither is read")


def gold_value(name: Any, monthly_income: Any) -> Optional[dict]:
    """{gold, basis} for a gold script value at a monthly income: `<tier>_gold_value` by its formula, a plain
    number (`major_gold_value_check = 300`) as it is; {unknown: why} when the formula's maximum may bind (the era's
    multiplier is not read) or the income is unread; None for a name that is not a gold value the files define."""
    if not isinstance(name, str):
        return None
    plain = script_value(name)
    if plain is not None:
        return {"gold": plain, "basis": f"the script value {name} = {plain:g}"}
    m = _GOLD_VALUE_RE.match(name)
    if not m:
        return None
    t = m.group(1)
    mult, lo, hi = (script_value(f"{t}_income_multiplier_value"), script_value(f"{t}_gold_min_value"),
                    script_value(f"{t}_gold_max_value_static"))
    if mult is None or lo is None or hi is None:
        return None
    rule = (f"{name}: {mult:g} months of income, at least {lo:g}, at most {hi:g} (the early era's maximum), "
            "rounded up to 5 (01_dynamic_values.txt)")
    if not isinstance(monthly_income, (int, float)) or isinstance(monthly_income, bool):
        return {"unknown": "your monthly income was not read", "rule": rule}
    raw = monthly_income * mult
    if raw > 0.75 * hi:
        return {"unknown": f"{mult:g} months of income is {raw:.0f}, near the maximum the era sets (not read)",
                "rule": rule}
    gold = float(-(-max(lo, raw) // 5) * 5)
    return {"gold": gold, "basis": f"{rule}; at income {monthly_income:g} a month: {gold:g}",
            "not_read": GOLD_VALUE_UNREAD}


#: the effects that take gold from the ruler, and how their amount reads
_TAKES_GOLD = ("remove_short_term_gold", "remove_long_term_gold", "pay_short_term_gold", "pay_long_term_gold")


def option_gold_taken(event: Any, option: Any, monthly_income: Any = None) -> Optional[dict]:
    """The gold `option` of `event` takes unconditionally from the ruler, by the script value it names
    ({gold: -n, basis} or {unknown, rule}); {conditional: true, ...} when it takes it only inside a condition; None
    when the files do not say or the option takes no gold by these effects."""
    if _twins.is_twin(event) or not isinstance(event, str) or not isinstance(option, (str, int)):
        return None
    found, where = _SE.event_in_files(event)
    root = _SE.game_dir()
    if not found or root is None:
        return None
    try:
        tree = _FL._parsed(root / where)
    except OSError:
        return None
    body = next((v for k, v in tree if k == event and isinstance(v, list)), None)
    opts = [v for k, v in body or [] if k == "option" and isinstance(v, list)]
    if isinstance(option, int):
        opt = opts[option] if 0 <= option < len(opts) else None
    else:
        opt = next((o for o in opts if option_key(o) == option or _FL._name_key(o) == option), None)
    if opt is None:
        return None
    hits: list = []

    def walk(node: list, cond: bool) -> None:
        for k, v in node:
            if k in ("trigger", "ai_chance", "name", "limit"):
                continue
            if k in _TAKES_GOLD and isinstance(v, str):
                hits.append((v, cond))
            elif isinstance(v, list):
                walk(v, cond or k in _COND)
    walk(opt, False)
    if not hits:
        return None
    value, cond = hits[0]
    gv = gold_value(value, monthly_income)
    if gv is None:
        return {"unknown": f"{value}: a value computed in play", **({"conditional": True} if cond else {})}
    out = dict(gv)
    if "gold" in out:
        out["gold"] = -abs(out["gold"])
    if cond:
        out["conditional"] = True
    return out


#: the effects that give the ruler gold, and the script values a ruler without a treasury (feudal, clan, tribal) is
#: paid by: `<tier>_treasury_or_gold_value` is `<tier>_gold_value` for him (01_dynamic_values.txt: has_treasury = no)
_GIVES_GOLD = ("add_gold", "add_treasury_or_gold")
def option_gold_given(event: Any, option: Any, monthly_income: Any = None) -> Optional[dict]:
    """The gold `option` of `event` gives the ruler unconditionally, by the script value it names ({gold: n, basis}
    or {unknown, rule}); {conditional: true, ...} when it gives it only inside a condition; None when the files do not
    say or the option gives no gold by these effects."""
    if _twins.is_twin(event) or not isinstance(event, str) or not isinstance(option, (str, int)) or isinstance(option, bool):
        return None
    found, where = _SE.event_in_files(event)
    root = _SE.game_dir()
    if not found or root is None:
        return None
    try:
        tree = _FL._parsed(root / where)
    except OSError:
        return None
    body = next((v for k, v in tree if k == event and isinstance(v, list)), None)
    opts = [v for k, v in body or [] if k == "option" and isinstance(v, list)]
    if isinstance(option, int):
        opt = opts[option] if 0 <= option < len(opts) else None
    else:
        opt = next((o for o in opts if option_key(o) == option or _FL._name_key(o) == option), None)
    if opt is None:
        return None
    hits: list = []

    def walk(node: list, cond: bool) -> None:
        for k, v in node:
            if k in ("trigger", "ai_chance", "name", "limit", "show_as_tooltip", "hidden_effect"):
                continue
            if k in _GIVES_GOLD and isinstance(v, str):
                hits.append((v, cond))
            elif isinstance(v, list) and (k in _SELF or k in _COND or k in EFFECT_COND):
                walk(v, cond or k in _COND or k in EFFECT_COND)
    walk(opt, False)
    if not hits:
        return None
    value, cond = hits[0]
    if cond:
        return {"conditional": True}
    n = float(value) if re.fullmatch(r"-?\d+(?:\.\d+)?", value) else \
        (gold_value(value.replace("_treasury_or_gold_value", "_gold_value"), monthly_income) or {}).get("gold")
    return served("option_gold", {"gold": n} if n is not None else {"unknown": True})


def option_key(opt: list) -> Optional[str]:
    """An option's key as the bridge's pick records read it: `name = KEY`; for a name given as blocks
    (`name = { trigger = {...} text = KEY }`, one per variant), the first block's text; else the dynamic name's
    fallback (faction_letters._name_key)."""
    for k, v in opt:
        if k == "name":
            if isinstance(v, str):
                return v
            text = next((x for kk, x in v if kk == "text" and isinstance(x, str)), None) if isinstance(v, list) \
                else None
            return text if text else _FL._name_key(opt)
    return None


def no_player_sees(body: Any) -> bool:
    """A decision (its parsed body) the game shows to its own AI alone: nothing of it is told."""
    top = {k: v for k, v in body or [] if isinstance(k, str)}
    return any(("is_ai", "yes") in v for k, v in top.items() if k == "is_shown" and isinstance(v, list)) or (
        top.get("is_invisible") == "yes" and isinstance(top.get("is_valid"), list)
        and any(p in top["is_valid"] for p in (("is_ai", "yes"), ("is_available_ai_adult", "yes"))))


def decision_unasked(key: Any) -> str:
    """What the bridge's verdict on decision `key` leaves out, in words, "" when nothing: it compares the purse with a price
    given in plain numbers of gold, prestige and piety only, and does not ask whether the wait since the last use has passed.
    Its own reply cannot say so: a price given by a formula or a named value reads there as no price."""
    f = decision_file(key)
    try:
        body = next((v for k, v in _FL._parsed(f) if k == key and isinstance(v, list)), None) if f is not None else None
    except OSError:
        body = None
    if body is None:
        return "its price and any wait since its last use: the game's file for it was not read here"
    if no_player_sees(body):
        return ""
    out = []
    for k, v in body:
        if k in ("cost", "minimum_cost") and not (isinstance(v, list) and all(
                c in DECISION_CURRENCIES and isinstance(n, str) and re.fullmatch(r"\d+(\.\d+)?", n) for c, n in v)):
            out.append("whether you can pay it (its price is worked out in play or in another coin, and was not read)")
        elif k == "cooldown":
            out.append("whether the wait since its last use has passed")
    return "; ".join(dict.fromkeys(out))


DECISION_UNREAD = "not read here: its window shows it"
DECISION_NO_WINDOW = "no window shows this decision to a player, so nothing of it is told"


def decision_price(key: Any, culture: Any = None, capital_culture: Any = None, monthly_income: Any = None) -> dict:
    """What the decision `key` costs as its window shows it, from its cost block in common/decisions: {"prestige": -n, ...}
    for each currency the file states as a number or a plain script value, "unknown: why" for one it
    computes in play, {"free": true} when it has no cost block; convert_to_local_culture_decision from both
    cultures' pillars when they are known. {"unread": why} when the file is not found."""
    if key == CONVERT_DECISION and culture and capital_culture:
        p = convert_price(culture, capital_culture)
        return {"prestige": p["prestige"], "basis": "an estimate of the decision's price for your culture and your capital's: what else the game multiplies it by is not read"}
    f = decision_file(key)
    if f is None:
        return {"unread": DECISION_UNREAD}
    try:
        body = next((v for k, v in _FL._parsed(f) if k == key and isinstance(v, list)), None)
    except OSError as e:
        return {"unread": DECISION_UNREAD}
    if no_player_sees(body):
        return {"unread": DECISION_NO_WINDOW}
    cost = next((v for k, v in body or [] if k == "cost" and isinstance(v, list)), None)
    if not cost:
        return served("decision", {"free": True})
    out: dict = {}
    # a file's own constants (`@name = 250` at its top: a test run's sale_of_titles_decision)
    consts = dict(re.findall(r"^(@[a-z0-9_]+)\s*=\s*(-?\d+(?:\.\d+)?)", _GT.read(f), re.M))
    for cur, v in cost:
        if isinstance(v, str) and v in consts:
            v = consts[v]
        if cur not in DECISION_CURRENCIES and cur not in ("treasury", "treasury_or_gold", "influence", "herd"):
            continue
        amount, _how = _plain(v)
        out[cur] = -round(amount, 2) if amount is not None else "unknown: worked out in play, and not read here"
    return served("decision", out)


# ── A title's creation price and where its discount comes from ─────────────────────────────
#: k_ireland read 325 gold under Murchad and 425 under his son Brian. Those were at a base of 500; 1.21.2 has 300. The game's files: the base is
#: 00_defines.txt CREATE_TITLE_GOLD_COST by tier; the discount is the sum of the creator's
#: title_creation_cost_mult modifiers. Murchad: ethos_courtly (irish culture, -0.15) and ducal_conquest_perk (-0.20,
#: 00_diplomacy_1_foreign_affairs_tree_perks.txt, for a government without its own perks) = 500 x 0.65 = 325;
#: Brian (the final save's perk list has no ducal_conquest_perk): 500 x 0.85 = 425.
CREATION_MULT = "title_creation_cost_mult"
_TITLE_COST_BASE: dict = {}
_MULT_BY_KEY: dict = {}


def title_cost_base() -> Optional[dict]:
    """{tier: gold} from 00_defines.txt CREATE_TITLE_GOLD_COST (tiers 0..6), and the floor factor; None unread."""
    if _TITLE_COST_BASE:
        return _TITLE_COST_BASE
    root = _SE.game_dir()
    p = root / "common" / "defines" / "00_defines.txt" if root else None
    if p is None or not p.is_file():
        return None
    text = _GT.read(p)
    m = re.search(r"CREATE_TITLE_GOLD_COST\s*=\s*\{([^}]*)\}", text)
    f = re.search(r"CREATE_TITLE_MIN_COST_FACTOR\s*=\s*([\d.]+)", text)
    if not m:
        return None
    vals = [float(x) for x in m.group(1).split()]
    _TITLE_COST_BASE.update({"by_tier": dict(enumerate(vals)), "min_factor": float(f.group(1)) if f else None})
    return _TITLE_COST_BASE


_OR_TIER: dict = {}
_OR_TIER_KEYS = {3: "DUCHY", 4: "KINGDOM", 5: "EMPIRE", 6: "HEGEMONY"}


def title_or_tier() -> Optional[dict]:
    """{target tier: [titles of each tier 0..6 that suffice, -1 none]} from 00_defines.txt
    CREATE_TITLE_OR_TIER_<TIER> (kingdom {-1 -1 -1 2 1 1 1}, empire {-1 -1 -1 -1 2 1 1}); None unread.
    The game's rule for creating a title of that tier: hold that many titles of any one tier."""
    if _OR_TIER:
        return _OR_TIER
    root = _SE.game_dir()
    p = root / "common" / "defines" / "00_defines.txt" if root else None
    if p is None or not p.is_file():
        return None
    text = _GT.read(p)
    for tier, word in _OR_TIER_KEYS.items():
        m = re.search(rf"CREATE_TITLE_OR_TIER_{word}\s*=\s*\{{([^}}]*)\}}", text)
        if m:
            _OR_TIER[tier] = [int(x) for x in m.group(1).split()]
    return _OR_TIER or None


def _mults_in(sub: str, field: str = CREATION_MULT) -> dict:
    """{block key: its `field` (title_creation_cost_mult by default)} over the top-level blocks of every file in
    common/<sub>."""
    root = _SE.game_dir()
    ck = sub if field == CREATION_MULT else (sub, field, str(root))
    if ck in _MULT_BY_KEY:
        return _MULT_BY_KEY[ck]
    out: dict = {}
    d = root / "common" / sub if root else None
    if d is not None and d.is_dir():
        for f in sorted(d.glob("*.txt")):
            if field not in _GT.read(f):
                continue
            for k, v in _FL._parsed(f):
                if not isinstance(v, list):
                    continue
                got = [x for kk, x in _FL._walk(v) if kk == field]
                nums = [float(x) for x in got if isinstance(x, str) and re.fullmatch(r"-?\d+(\.\d+)?", x)]
                if nums:
                    out[k] = sum(nums)
    _MULT_BY_KEY[ck] = out
    return out


#: The modifier that scales a mercenary company's hire price for its hirer (00_basic_modifiers.txt: the rank's)
MERC_HIRE_MULT = "mercenary_hire_cost_mult"


def personal_merc_mults(perks: Any, traits: Any) -> list:
    """The hirer's own mercenary price modifiers: [{source, key, mult}] for his lifestyle perks and traits with a
    mercenary_hire_cost_mult in the game's files (soldiers_of_lesser_fortune_perk -0.3 for a landed ruler)."""
    out = []
    pm, tm = _mults_in("lifestyle_perks", MERC_HIRE_MULT), _mults_in("traits", MERC_HIRE_MULT)
    for k in perks if isinstance(perks, list) else []:
        if k in pm:
            out.append({"source": "perk", "key": k, "mult": pm[k]})
    for k in traits if isinstance(traits, list) else []:
        if k in tm:
            out.append({"source": "trait", "key": k, "mult": tm[k]})
    return out


def personal_creation_mults(perks: Any, traits: Any) -> list:
    """The creator's own discounts: [{source, key, mult}] for his lifestyle perks and traits with a
    title_creation_cost_mult in the game's files (they pass to nobody at his death)."""
    out = []
    pm, tm = _mults_in("lifestyle_perks"), _mults_in("traits")
    for k in perks if isinstance(perks, list) else []:
        if k in pm:
            out.append({"source": "perk", "key": k, "mult": pm[k]})
    for k in traits if isinstance(traits, list) else []:
        if k in tm:
            out.append({"source": "trait", "key": k, "mult": tm[k]})
    return out


def culture_creation_mult(culture: Any) -> Optional[dict]:
    """The creator's culture's ethos discount {source, key, mult} (common/culture/pillars), None when the culture
    or its ethos has none or is not in the files."""
    p = culture_pillars(culture)
    eth = (p or {}).get("ethos")
    m = _mults_in("culture/pillars").get(eth) if eth else None
    return {"source": "culture ethos", "key": f"{eth} ({culture})", "mult": m} if m else None


# ── The prestige price of raising crown authority ─────────────────────────────────────────────
#: a pre-flight run: with no veto the AI passed crown_authority_1 for 143 prestige at Munster 1066 and for 792 at West
#: Francia 867 (prestige 906 -> -375). The game's files: each crown_authority_N's pass_cost is
#: common/script_values/00_law_values.txt increase_crown_authority_prestige_cost: increase_crown_authority_prestige_base
#: (100) plus subrealm_size_modifier (10 a county of the ruler's realm, vassals' too, at most 900), that sum times
#: (1 + (8 - learning) / 50, at least 0.5). Both live prices: (100 + 30) x 1.10 = 143 (3 counties, learning 3) and
#: (100 + 890) x 0.80 = 792 (89 counties, learning 18). test_empire_land_rule checks the numbers against the install's file.
CROWN_AUTHORITY_BASE = 100
CROWN_AUTHORITY_PER_COUNTY = 10
CROWN_AUTHORITY_REALM_MAX = 900
LAW_LEARNING_PIVOT = 8
LAW_LEARNING_DIV = 50
LAW_LEARNING_FLOOR = -0.5
CROWN_AUTHORITY_NOT_READ = "your culture, faith, contracts and modifiers can move it, and are not read here"


def crown_authority_price(realm_counties: Any, learning: Any) -> Optional[dict]:
    """The prestige a crown-authority raise costs this ruler by the game's rule (above), with what is not read; None
    when the realm's counties or his learning is not a number."""
    ok = all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (realm_counties, learning))
    if not ok:
        return None
    realm = min(CROWN_AUTHORITY_PER_COUNTY * int(realm_counties), CROWN_AUTHORITY_REALM_MAX)
    mod = max((LAW_LEARNING_PIVOT - learning) / LAW_LEARNING_DIV, LAW_LEARNING_FLOOR)
    return {"prestige": round((CROWN_AUTHORITY_BASE + realm) * (1 + mod), 2), "not_read": CROWN_AUTHORITY_NOT_READ,
            "basis": "the law's price as its window shows it, worked out from your realm and your learning"}


# ── What a block of script does: the effects a reply can name ────────────────────────────────────────
#: The effects read and what each moves. A value is a number, a named script value, or a block
#: {value = X multiply = -1}; anything else is "a value computed in play".
EFFECT_CURRENCY = {"add_gold": "gold", "add_treasury_or_gold": "gold", "remove_treasury_or_gold": "gold",
                   "remove_short_term_gold": "gold", "remove_long_term_gold": "gold",
                   "pay_short_term_gold": "gold", "pay_long_term_gold": "gold", "pay_treasury_or_gold": "gold", "add_short_term_gold": "gold", "add_prestige": "prestige",
                   "add_piety": "piety", "add_legitimacy": "legitimacy", "change_county_control": "county control",
                   "add_prestige_experience": "prestige experience", "add_piety_experience": "piety experience",
                   "add_prestige_level": "prestige level", "add_piety_level": "piety level",
                   "add_dynasty_prestige": "renown", "add_stress": "stress", "change_prosperity_progress":
                   "prosperity progress", "change_prosperity_progress_with_overflow": "prosperity progress",
                   "change_prosperity_level": "prosperity level", "add_popular_opinion": "popular opinion",
                   "change_spiritual_fulfillment": "spiritual fulfillment", "add_dread": "dread", "add_tyranny": "tyranny"}
#: The effects that take gold from the scope they run in (their value is the gold taken, a positive number)
GOLD_TAKEN = frozenset({"remove_short_term_gold", "remove_long_term_gold", "pay_short_term_gold",
                        "pay_long_term_gold", "remove_treasury_or_gold", "pay_treasury_or_gold"})
#: The effects that add a modifier for a time ({modifier, years | months | days})
MODIFIER_EFFECTS = frozenset({"add_county_modifier", "add_character_modifier", "add_realm_modifier",
                              "add_dynasty_modifier", "add_house_modifier", "add_province_modifier"})
#: The effects that move titles or trait, named as they stand
NAMED_EFFECTS = frozenset({"add_trait", "remove_trait", "destroy_title", "change_title_holder",
                           "change_title_holder_include_vassals", "create_title_and_vassal_change",
                           "resolve_title_and_vassal_change", "becomes_independent", "change_liege",
                           "remove_claim", "add_unpressed_claim", "add_pressed_claim", "add_realm_law",
                           "add_realm_law_skip_effects", "imprison", "release_from_prison", "death",
                           "set_character_faith", "set_character_rite", "set_county_rite", "set_character_faith_with_conversion", "excommunicate_character",
                           "faction_start_war", "destroy_faction", "start_war", "end_war", "use_hook", "add_hook",
                           "stress_impact", "stress_and_fulfillment_impact", "add_opinion", "reverse_add_opinion"})
#: Blocks that run their effects where they stand (not a scope change); `show_as_tooltip` only shows them
EFFECT_SAME_SCOPE = frozenset({"hidden_effect", "hidden_effect_new_object", "custom_tooltip", "custom_description",
                               "custom_description_no_bullet", "custom_label"})
#: Blocks read as conditions or text, never as effects
EFFECT_SKIP = frozenset({"limit", "trigger", "ai_chance", "name", "show_as_tooltip", "alternative_limit",
                         "desc", "text", "flavor", "is_valid", "is_shown", "weight", "modifier", "set_variable",
                         "change_variable", "remove_variable", "clamp_variable", "add_to_list", "remove_from_list",
                         "add_to_variable_list", "remove_list_variable", "add_character_flag", "remove_character_flag",
                         "debug_log", "debug_log_scopes", "play_music_cue", "send_interface_toast"})
#: Blocks whose effects run only when a condition holds (or by chance)
EFFECT_COND = frozenset({"if", "else_if", "else", "random", "random_list", "switch", "trigger_if",
                         "trigger_else_if", "trigger_else", "while"})
#: The scope words that are the block's own subject
SELF_SCOPES = frozenset({"this", "root"})
EFFECTS_MAX_ROWS = 24
EFFECTS_MAX_DEPTH = 6
_MODIFIERS: dict = {}


def modifier_does(name: Any) -> Optional[dict]:
    """{field: value} of a modifier's block in common/modifiers (its numbers as they stand), None unread. What it does to
    how the game's AI decides (ai_war_chance) is not among them, and a change of health is in the words the game prints for it
    (parity_reads.HEALTH_CHANGE_WORDS); {} for one the game marks to hide what it does (hide_effects)."""
    if not isinstance(name, str) or not name:
        return None
    if not _MODIFIERS:
        root = _SE.game_dir()
        d = (root / "common" / "modifiers") if root else None
        if d is None or not d.is_dir():
            return None
        try:
            for f in sorted(d.rglob("*.txt")):
                for k, v in _FL._parsed(f):
                    if isinstance(k, str) and isinstance(v, list):
                        _MODIFIERS.setdefault(k, v)
        except OSError:
            _MODIFIERS.clear()
            return None
        _MODIFIERS.setdefault("__read__", [])
    body = _MODIFIERS.get(name)
    if body is None:
        return None
    if ("hide_effects", "yes") in body:
        return {}
    return {k: health_change(v) if k in _pr.HEALTH_MODIFIERS else v for k, v in body
            if isinstance(v, str) and k not in ("icon", "stacking", "scale") and not k.startswith("ai_")}


def health_change(v: Any) -> str:
    """A modifier's health as its tooltip prints it: one of the game's words, never the number or the script's name for it."""
    n = effect_value(v)[0]
    return _pr.health_change_words(n) if n is not None else "a change of health its window words, not read here"


def effect_value(v: Any) -> tuple:
    """(number or None, the value as written) of an effect's value: a number, a named script value (the prestige
    and piety scales, then common/script_values), or {value = X} with multiply / subtract / add of numbers. A value
    the files give as an expression of names (`{ value = scope:cost multiply = -1 }`) is written out as it stands."""
    if isinstance(v, str):
        if re.fullmatch(r"-?\d+(?:\.\d+)?", v):
            return float(v), v
        a = basic_values().get(v)
        if a is None:
            a = script_value(v)
        return (float(a) if a is not None else None), v
    if isinstance(v, list):
        base = next((x for k, x in v if k == "value"), None)
        if base == "scope:cb_prestige_factor":
            # The engine's own factor for the war (no file gives it): its multiple, in words
            m = next((x for k, x in v if k == "multiply" and isinstance(x, str)), None)
            mn = effect_value(m)[0] if m is not None else 1.0
            return None, (f"{mn:g} x the war's prestige factor" if mn is not None else "the war's prestige factor")
        n, text = effect_value(base) if base is not None else (None, "a computed value")
        branch = False
        words = [str(base)] if isinstance(base, str) else []
        for k, x in v:
            if k in ("value", "desc", "max", "min"):
                continue
            if k in ("if", "else_if", "else"):
                branch = True                 # a step taken only when a condition holds: the plain value stands
                continue
            if isinstance(x, str) and k in _VALUE_OPS:
                words.append(f"{_VALUE_OPS[k]} {x}")
            else:
                words = []                    # a block inside: not written out
            if n is None:
                continue
            m, _t = effect_value(x) if isinstance(x, str) else (None, "")
            if m is None:
                n = None
                continue
            if k == "multiply":
                n *= m
            elif k == "subtract":
                n -= m
            elif k == "add":
                n += m
            elif k == "divide" and m:
                n /= m
            else:
                n = None
        if n is not None and branch:
            return n, f"{text} (more or less where a condition in its value holds)"
        if n is not None:
            return n, text
        if words and isinstance(base, str):
            return None, " ".join(words) + (" (more or less where a condition in its value holds)" if branch else "")
        return None, "a value computed in play"
    return None, "a value computed in play"


#: The steps of a value block, as its expression is written out
_VALUE_OPS = {"multiply": "x", "add": "+", "subtract": "-", "divide": "/"}


def _subst(node: Any, params: dict) -> Any:
    """A scripted effect's body with its $PARAMETERS$ given."""
    if not params:
        return node
    if isinstance(node, str):
        for p, x in params.items():
            node = node.replace(f"${p}$", x)
        return node
    if isinstance(node, list):
        return [(_subst(k, params), _subst(v, params)) for k, v in node]
    return node


#: The most characters a branch's condition is written in (cut at a word, never inside one)
COND_WORDS_MAX = 240


def _cond_words(lim: list) -> str:
    """A condition block as script text, its comparison signs whole (the tokenizer splits `!=`), each condition of
    the block (all of which must hold) joined by AND; cut at a word, with "...", past COND_WORDS_MAX."""
    groups: list = []
    for k, v in lim:
        # the tokenizer reads `a != b` as ('', a), ('!', b): the sign's pair joins the one before it
        if k in ("!", "?", ">", "<") and groups:
            groups[-1].append((k, v))
        else:
            groups.append([(k, v)])
    parts = []
    for g in groups:
        t = _FL._flat(g)
        for a, b in (("! =", "!="), ("? =", "?="), ("> =", ">="), ("< =", "<=")):
            t = t.replace(a, b)
        parts.append(t)
    t = " AND ".join(parts)
    if len(t) <= COND_WORDS_MAX:
        return t
    cut = t[:COND_WORDS_MAX].rsplit(" ", 1)[0]
    return cut + " ..."


#: The effects that set a truce, and what they name
TRUCE_EFFECTS = frozenset({"add_truce_both_ways", "add_truce_one_way"})
#: The rows an effects read names when an on_action lists nothing the files hold (the engine handles it)
ON_ACTION_ENGINE = "lists no event or effect in common/on_action: the engine's own handling of it"
_CHAIN_IDS = [0]


def _new_chain() -> int:
    _CHAIN_IDS[0] += 1
    return _CHAIN_IDS[0]


def read_effects(node: list, where: str = "you", conditional: bool = False, ran: Optional[set] = None,
                 _out: Optional[dict] = None, _depth: int = 0, _via: Optional[str] = None,
                 _cond_text: Optional[str] = None, effects: Optional[dict] = None, _path: tuple = (),
                 _tooltip: bool = False, _hidden: bool = False) -> dict:
    """What a block of effects does, read from the script itself: {"rows": [{effect, where, amount | value,
    conditional, when?, via?, modifier?, for?, modifier_does?}], "not_read": [effects it could not read]}.
    `where` is the subject the block runs on ("you" for an event's option); a scope change (scope:x = {...},
    every_x = {...}) is named in the rows it holds. The scripted effects a block calls (`name = yes`, or with
    parameters) are read as part of it. `ran` holds the ids of the conditional blocks known to have run (a letter
    the block sent was received), whose rows are therefore not conditional. Each conditional row carries `_branch`:
    the chains of if / else_if / else (one of them runs) and other conditional blocks it sits in, as (chain, branch)
    pairs, and `_chains` the chains that end in an `else` (branch_totals reads them). An event or an on_action the
    block fires is a row (trigger_event); what the option's tooltip shows done another way (a faction's war, a title
    changed) is a row with `shown_in_tooltip`. A row in a hidden_effect block, which the game leaves out of its own
    tooltip, carries `_hidden`."""
    out = _out if _out is not None else {"rows": [], "not_read": [], "_chains": set()}
    out.setdefault("_chains", set())
    eff = effects if effects is not None else (_scripted_effects() or {})
    prev_limit: Optional[str] = None
    chain: Optional[list] = None                 # [chain id, branch index] of the if / else_if chain being read

    def add(row: dict) -> None:
        if conditional and _cond_text:
            row["when"] = _cond_text
        if _via:
            row["via"] = _via
        if _path:
            row["_branch"] = _path
        if _tooltip:
            row["shown_in_tooltip"] = True
        if _hidden:
            row["_hidden"] = True
        out["rows"].append(row)

    for k, v in node:
        if sum(not (r.get("_hidden") or r.get("conditional") or r["effect"] == "trigger_event")
               for r in out["rows"]) >= EFFECTS_MAX_ROWS:
            break                                    # a row that is not told takes no room: what is told does not depend on it
        if not isinstance(k, str) or k in EFFECT_SKIP and k != "show_as_tooltip":
            if k not in ("else_if", "else"):
                chain = None if k not in ("limit", "trigger") else chain
            continue
        if k not in ("else_if", "else"):
            chain_here = chain
            chain = None
        else:
            chain_here = chain
        if k in EFFECT_CURRENCY and not _tooltip:
            n, text = effect_value(v if not isinstance(v, list) or k not in GOLD_TAKEN
                                   else next((x for kk, x in v if kk in ("gold", "value")), v))
            if k in GOLD_TAKEN and n is not None:
                n = -abs(n)
            row = {"effect": k, "moves": EFFECT_CURRENCY[k], "where": where,
                   **({"amount": round(n, 2)} if n is not None else {}),
                   **({"value": text} if n is None or not re.fullmatch(r"-?\d+(?:\.\d+)?", str(text)) else {}),
                   "conditional": conditional}
            if k in GOLD_TAKEN and isinstance(v, list):
                tgt = next((x for kk, x in v if kk == "target" and isinstance(x, str)), None)
                if tgt:
                    row["paid_to"] = tgt
            add(row)
        elif k in MODIFIER_EFFECTS and not _tooltip:
            name = v if isinstance(v, str) else next((x for kk, x in v if kk == "modifier"), None) \
                if isinstance(v, list) else None
            span = next((f"{x} {kk}" for kk, x in (v if isinstance(v, list) else [])
                         if kk in ("years", "months", "days") and isinstance(x, str)), None)
            row = {"effect": k, "where": where, "modifier": name, "for": span or "until removed",
                   "conditional": conditional}
            does = modifier_does(name)
            if does is not None:
                row["modifier_does"] = does
            elif isinstance(name, str):
                row["modifier_does"] = "unread: not found in common/modifiers"
            add(row)
        elif k in TRUCE_EFFECTS:
            blk = {kk: x for kk, x in v if isinstance(kk, str) and isinstance(x, str)} if isinstance(v, list) else {}
            span = next((f"{blk[u]} {u}" for u in ("years", "months", "days") if u in blk), None)
            add({"effect": k, "where": where, "conditional": conditional,
                 **({"with": blk["character"]} if "character" in blk else {}),
                 "for": span or "unread: no years, months or days in the block"})
        elif k in NAMED_EFFECTS:
            add({"effect": k, "where": where, "conditional": conditional,
                 **({"value": v} if isinstance(v, str) else {})})
        elif k == "show_as_tooltip" and isinstance(v, list):
            # The tooltip names what the game does another way (its on_action, the engine): named, never priced
            read_effects(v, where, conditional, ran, out, _depth, _via, _cond_text, eff, _path, True, _hidden)
        elif k in EFFECT_SAME_SCOPE and isinstance(v, list):
            # The game's tooltip gives a custom block's text in place of the effects in it
            read_effects(v, where, conditional, ran, out, _depth, _via, _cond_text, eff, _path, _tooltip, True)
        elif k in EFFECT_COND and isinstance(v, list):
            lim = next((x for kk, x in v if kk == "limit" and isinstance(x, list)), None)
            if k == "else":
                text = f"otherwise (not: {prev_limit})" if prev_limit else "otherwise"
            else:
                text = _cond_words(lim) if lim is not None else k
            sure = ran is not None and id(v) in ran
            if k in ("else_if", "else") and chain_here is not None:
                chain_here[1] += 1
                link = chain_here
            else:
                link = [_new_chain(), 0]
            if k == "else":
                out["_chains"].add(link[0])
            read_effects(v, where, conditional or not sure, ran, out, _depth, _via,
                         _cond_text if sure else text, eff, _path if sure else _path + ((link[0], link[1]),),
                         _tooltip, _hidden)
            prev_limit = text if k in ("if", "else_if") else None
            chain = link if k in ("if", "else_if") else None
            continue
        elif k == "trigger_event":
            ev = v if isinstance(v, str) else next((x for kk, x in v if kk == "id" and isinstance(x, str)), None) \
                if isinstance(v, list) else None
            oa = next((x for kk, x in v if kk == "on_action" and isinstance(x, str)), None) \
                if isinstance(v, list) else None
            if ev or oa:
                row = {"effect": "trigger_event", "where": where, "conditional": conditional,
                       "value": ev if ev else f"on_action {oa}"}
                if oa and not ev:
                    listed = on_action_events(oa)
                    if listed == [] and not _on_action_effect(oa):
                        row["on_action"] = f"{oa} {ON_ACTION_ENGINE}"
                    elif listed:
                        row["on_action_events"] = listed[:6]
                add(row)
        elif k == "send_interface_message" or k.startswith("save_"):
            if k == "send_interface_message" and isinstance(v, list):
                read_effects(v, where, conditional, ran, out, _depth, _via, _cond_text, eff, _path, _tooltip, _hidden)
        elif k in eff and _depth < EFFECTS_MAX_DEPTH and (v == "yes" or isinstance(v, list)):
            params = {kk: x for kk, x in v if isinstance(kk, str) and isinstance(x, str)} \
                if isinstance(v, list) else {}
            read_effects(_subst(eff[k], params), where, conditional, ran, out, _depth + 1, _via or k, _cond_text,
                         eff, _path, _tooltip, _hidden)
        elif isinstance(v, list):
            # A scope change: the block's effects run on another subject
            sub = (where if k in SELF_SCOPES else k if where == "you" or k.startswith("scope:")
                   else f"{where} > {k}")
            read_effects(v, sub, conditional, ran, out, _depth, _via, _cond_text, eff, _path, _tooltip, _hidden)
        elif isinstance(v, str) and v == "yes" and _depth < EFFECTS_MAX_DEPTH and len(out["not_read"]) < 12 \
                and k not in out["not_read"] and not _tooltip and not _hidden:
            out["not_read"].append(k)
        prev_limit = None
    return out


def _on_action_effect(name: str) -> bool:
    """An on_action of common/on_action has an `effect` block (it does something itself)."""
    on_action_events(name)
    return any(k == "effect" for b in _ON_ACTIONS.get(name) or [] for k, _v in b)


#: The most totals a set of branches is listed by; past it only the range is given
BRANCH_TOTALS_MAX = 16


def branch_totals(rows: list, chains: Any) -> Optional[list]:
    """The totals the conditional rows can come to, read as the script runs them: of an if / else_if / else chain
    one branch runs (none, when it has no `else`), and separate conditional blocks may each run or not. A sorted
    list of the possible sums of the rows' `amount`s (0 among them when nothing may run); None past
    BRANCH_TOTALS_MAX (branch_range gives the range)."""
    ends = set(chains or ())
    nums = [r for r in rows if isinstance(r.get("amount"), (int, float))]

    def at(rs: list, depth: int) -> Optional[set]:
        plain = round(sum(r["amount"] for r in rs if len(r.get("_branch") or ()) == depth), 2)
        groups: dict = {}
        for r in rs:
            p = r.get("_branch") or ()
            if len(p) > depth:
                groups.setdefault(p[depth][0], {}).setdefault(p[depth][1], []).append(r)
        acc = {plain}
        for cid, branches in groups.items():
            opts: set = set() if cid in ends else {0.0}
            for brs in branches.values():
                got = at(brs, depth + 1)
                if got is None:
                    return None
                opts |= got
            acc = {round(a + b, 2) for a in acc for b in opts}
            if len(acc) > BRANCH_TOTALS_MAX:
                return None
        return acc
    got = at(nums, 0)
    return sorted(got) if got is not None else None


def branch_range(rows: list, chains: Any) -> tuple:
    """(least, most) of the totals branch_totals reads, also past its cap (each chain's branch bounds summed)."""
    ends = set(chains or ())
    nums = [r for r in rows if isinstance(r.get("amount"), (int, float))]

    def at(rs: list, depth: int) -> tuple:
        lo = hi = round(sum(r["amount"] for r in rs if len(r.get("_branch") or ()) == depth), 2)
        groups: dict = {}
        for r in rs:
            p = r.get("_branch") or ()
            if len(p) > depth:
                groups.setdefault(p[depth][0], {}).setdefault(p[depth][1], []).append(r)
        for cid, branches in groups.items():
            got = [at(brs, depth + 1) for brs in branches.values()]
            los = [g[0] for g in got] + ([] if cid in ends else [0.0])
            his = [g[1] for g in got] + ([] if cid in ends else [0.0])
            lo, hi = round(lo + min(los), 2), round(hi + max(his), 2)
        return lo, hi
    return at(nums, 0)


def conditional_price(rows: list, chains: Any) -> dict:
    """The conditional rows' price for a reply: {"if_its_conditions_held": the largest charge (or grant) the branches
    can come to} and, when the rows are exclusive branches whose plain sum no run can reach, {"one_of": the possible
    totals} (or {"range": [least, most]} past BRANCH_TOTALS_MAX)."""
    nums = [r for r in rows if isinstance(r.get("amount"), (int, float))]
    if not nums:
        return {}
    naive = round(sum(r["amount"] for r in nums), 2)
    tot = branch_totals(nums, chains)
    if tot is not None and naive in tot:
        return {"if_its_conditions_held": naive}
    lo, hi = branch_range(nums, chains)
    big = lo if abs(lo) >= abs(hi) else hi
    out: dict = {"if_its_conditions_held": big}
    if tot is not None:
        out["one_of"] = tot
    else:
        out["range"] = [lo, hi]
    return out


def option_effects_read(event: Any, option: Any) -> Optional[dict]:
    """What `option` of `event` does to the ruler who answers it and to whom else, from the event's file and the
    scripted effects it calls (read_effects); None when the files do not say (the event or the option not found)."""
    if _twins.is_twin(event) or not isinstance(event, str) or not isinstance(option, (str, int)) or isinstance(option, bool):
        return None
    found, where = _SE.event_in_files(event)
    root = _SE.game_dir()
    if not found or root is None:
        return None
    try:
        tree = _FL._parsed(root / where)
    except OSError:
        return None
    body = next((v for k, v in tree if k == event and isinstance(v, list)), None)
    opts = [v for k, v in body or [] if k == "option" and isinstance(v, list)]
    opt = (opts[option] if isinstance(option, int) and 0 <= option < len(opts) else
           next((o for o in opts if option in (option_key(o), _FL._name_key(o))), None)
           if not isinstance(option, int) else None)
    if opt is None:
        return None
    # the scripted effects the event's own file defines (`scripted_effect name = {...}` at its top level)
    local = {k: v for k, v in tree if isinstance(k, str) and isinstance(v, list) and k and "." not in k}
    eff = _scripted_effects() or {}
    got = read_effects(opt, effects={**eff, **local} if local else eff)
    return {"file": where, **got}


# ── The letter an interaction sends: which interaction ran, and what it charged ─────────────────────────────
#: The blocks of an interaction that send a letter when they run
INTERACTION_BLOCKS = ("on_accept", "on_decline", "on_send", "on_auto_accept")
_LETTERS: dict = {}
#: game folder -> {event: [the files outside common/character_interactions whose script fires it]}
_FIRED_ELSEWHERE: dict = {}


def _path_to(node: list, event: str, path: list, effects: Optional[dict] = None, depth: int = 0) -> Optional[list]:
    """The blocks from `node` down to the one holding `trigger_event = event` (or `= { id = event }`), with the
    key each was entered by, through the scripted effects the block calls (`name = yes`); None when the block does
    not send it."""
    for k, v in node:
        if k == "trigger_event":
            ev = v if isinstance(v, str) else next((x for kk, x in v if kk == "id" and isinstance(x, str)), None) \
                if isinstance(v, list) else None
            if ev == event:
                return path
        elif isinstance(v, list) and k not in EFFECT_SKIP:
            got = _path_to(v, event, path + [(k, v)], effects, depth)
            if got is not None:
                return got
        elif v == "yes" and effects and k in effects and depth < EFFECTS_MAX_DEPTH:
            got = _path_to(effects[k], event, path + [(k, effects[k])], effects, depth + 1)
            if got is not None:
                return got
    return None


def _fired_elsewhere(event: str) -> list:
    """The files outside common/character_interactions whose script fires `event` (`trigger_event = event`, or
    `= { id = event }`), each relative to the game folder; the scripted effects an interaction calls to send it
    are among them (letter_senders sets those apart)."""
    root = _SE.game_dir()
    if root is None:
        return []
    idx = _FIRED_ELSEWHERE.get(str(root))
    if idx is None:
        idx = {}
        pat = re.compile(r"trigger_event\s*=\s*(?:\{[^{}]*?\bid\s*=\s*)?([A-Za-z0-9_]+\.[0-9]+)\b")
        for sub in ("events", "common"):
            d = root / sub
            if not d.is_dir():
                continue
            for f in sorted(d.rglob("*.txt")):
                rel = f.relative_to(root).as_posix()
                if rel.startswith("common/character_interactions"):
                    continue
                try:
                    text = _GT.read(f)
                except OSError:
                    continue
                for m in pat.finditer(text):
                    idx.setdefault(m.group(1), [])
                    if rel not in idx[m.group(1)]:
                        idx[m.group(1)].append(rel)
        _FIRED_ELSEWHERE[str(root)] = idx
    return list(idx.get(event) or [])


def letter_senders(event: Any) -> Optional[dict]:
    """Every interaction block that sends `event` ({interaction, block, to, file, _body, _ran, _via}), directly or
    through the scripted effects it calls, and the other places the game's script fires it from
    ({"senders": [...], "elsewhere": [files]}); None when the files are not readable."""
    if not isinstance(event, str) or not event:
        return None
    root = _SE.game_dir()
    d = (root / "common" / "character_interactions") if root else None
    if d is None or not d.is_dir():
        return None
    eff = _scripted_effects() or {}
    firing = _effects_firing(event, eff)
    senders: list = []
    via: set = set()
    try:
        for f in sorted(d.glob("*.txt")):
            text = _GT.read(f)
            if event not in text and not any(n in text for n in firing):
                continue
            for name, body in _FL._parsed(f):
                if not isinstance(body, list):
                    continue
                for blk, v in body:
                    if blk not in INTERACTION_BLOCKS or not isinstance(v, list):
                        continue
                    path = _path_to(v, event, [], eff)
                    if path is None:
                        continue
                    scopes = [k for k, _b in path if k.startswith("scope:")]
                    to = scopes[-1] if scopes else None
                    if to is None:
                        continue
                    through = [k for k, b in path if k in eff and b is eff.get(k)]
                    via.update(through)
                    senders.append({"interaction": name, "block": blk, "to": to, "file": f.relative_to(root).as_posix(),
                                    "_body": v, "_ran": {id(b) for _k, b in path},
                                    **({"_via": through[0]} if through else {})})
    except OSError:
        return None
    elsewhere = _fired_elsewhere(event)
    if via:
        # the scripted effect an interaction sends it through is that interaction's, not another place
        homes = set()
        for f in sorted((root / "common" / "scripted_effects").glob("*.txt")):
            if any(k in via for k, _v in _FL._parsed(f)):
                homes.add(f.relative_to(root).as_posix())
        elsewhere = [e for e in elsewhere if e not in homes]
    return {"senders": senders, "elsewhere": elsewhere}


#: game folder -> {scripted effect: its body as text}, for the effects that may fire a letter
_EFFECT_TEXT: dict = {}


def _effects_firing(event: str, eff: dict) -> set:
    """The scripted effects whose body fires `event`, and those that call one of them (to EFFECTS_MAX_DEPTH)."""
    root = _SE.game_dir()
    texts = _EFFECT_TEXT.get(str(root))
    if texts is None:
        texts = _EFFECT_TEXT[str(root)] = {n: _FL._flat(b) for n, b in eff.items()}
    found = {n for n, t in texts.items() if event in t}
    for _ in range(EFFECTS_MAX_DEPTH):
        more = {n for n, t in texts.items() if n not in found and any(x in t for x in found)}
        if not more:
            break
        found |= more
    return found


def interaction_letter(event: Any) -> Optional[dict]:
    """The interaction whose `on_accept` / `on_decline` (INTERACTION_BLOCKS) sends `event` to a character in it,
    and what that block does to him, from common/character_interactions and the scripted effects it calls:
    {interaction, block, to (the scope the letter goes to), file, rows (read_effects rows for that character; a
    branch the letter's own branch holds counts as run), not_read}; when more than one interaction block sends it,
    or the game's script fires it from other places too (an illness event, an effect), `one_of` names them all and
    `elsewhere` the other files: the letter then does not show which ran. None when no interaction sends it or the
    files are not readable. The receipt of the letter is the record that the interaction ran (when only one sends
    it): the letter goes out in the same block as its charges."""
    if _twins.is_twin(event) or not isinstance(event, str) or not event:
        return None
    if event in _LETTERS:
        return _LETTERS[event]
    got_s = letter_senders(event)
    if got_s is None:
        return None
    if not got_s["senders"]:
        _LETTERS[event] = None
        return None
    rows_by: list = []
    for snd in got_s["senders"]:
        got = read_effects(snd["_body"], where="the interaction", ran=snd["_ran"])
        rows_by.append({"interaction": snd["interaction"], "block": snd["block"], "to": snd["to"],
                        "file": snd["file"], **({"via": snd["_via"]} if snd.get("_via") else {}),
                        "rows": [r for r in got["rows"] if r.get("where") == snd["to"]],
                        "_chains": got["_chains"], "not_read": got["not_read"]})
    found = dict(rows_by[0])
    if len(rows_by) > 1 or got_s["elsewhere"]:
        found["one_of"] = [f"{x['interaction']} {x['block']}" for x in rows_by]
        if got_s["elsewhere"]:
            found["elsewhere"] = got_s["elsewhere"][:6]
            found["elsewhere_count"] = len(got_s["elsewhere"])
        found["senders"] = rows_by
    _LETTERS[event] = found
    return found


def _charge_of(li: dict, currency: str, event: str) -> Optional[dict]:
    """What the act that sent the letter charges at every use, as its own window names it: nothing of a hidden block, and
    no amount of a branch."""
    rows = [r for r in li["rows"] if r.get("moves") == currency and not r.get("_hidden")]
    if not rows:
        return None
    sure = [r["amount"] for r in rows if not r["conditional"] and isinstance(r.get("amount"), (int, float))]
    return served("letter", {"interaction": li["interaction"], "block": li["block"],
                             **({"amount": round(sum(sure), 2)} if sure else {})})


def letter_charge(event: Any, currency: str, interaction: Optional[str] = None) -> Optional[dict]:
    """{interaction, block, amount} of `currency` the letter's interaction charged the character it was sent to (the rows
    its window names whatever the moment); None when no interaction sends the letter or its block moves none of that currency
    on him. {interaction, block, senders: true} and no amount when several places send the letter and the caller does not
    name the one that ran (an act of the seat's)."""
    li = interaction_letter(event)
    if not li:
        return None
    if li.get("one_of"):
        pick = next((x for x in li.get("senders") or [] if interaction and x["interaction"] == interaction), None)
        if pick is not None:
            return _charge_of(pick, currency, event)
        charges = [c for c in (_charge_of(x, currency, event) for x in li.get("senders") or []) if c]
        if not charges:
            return None
        return served("letter", {"interaction": charges[0]["interaction"], "block": charges[0]["block"], "senders": True})
    return _charge_of(li, currency, event)


# ── A realm law's pass cost ─────────────────────────────────────────────────────────────────────
_LAWS: dict = {}


def law_pass_cost(law: Any) -> Optional[dict]:
    """What passing realm law `law` costs, from its block in common/laws: {"prestige": -n (and other currencies)
    for amounts the file states, "unknown": true for a computed one}; {"none": true}
    when the law has no pass_cost block (it costs nothing to pass: the game also switches some laws itself, by their
    can_keep / should_start_with). None when no file defines it or the files are not readable."""
    if not isinstance(law, str) or not law:
        return None
    root = _SE.game_dir()
    d = (root / "common" / "laws") if root else None
    if d is None or not d.is_dir():
        return None
    idx = _LAWS.get(str(root))
    if idx is None:
        idx = {}
        try:
            for f in sorted(d.glob("*.txt")):
                for lk, lv in _FL._parsed(f):
                    # the laws stand side by side, each naming its group (the groups are in common/law_groups)
                    if isinstance(lk, str) and isinstance(lv, list) and any(k == "law_group_type" for k, _v in lv):
                        idx.setdefault(lk, lv)
        except OSError:
            return None
        _LAWS[str(root)] = idx
    body = idx.get(law)
    if body is None:
        return None
    pc = next((v for k, v in body if k == "pass_cost" and isinstance(v, list)), None)
    if pc is None:
        return served("law", {"none": True})
    out: dict = {}
    for cur, v in pc:
        if cur not in ("prestige", "piety", "gold", "influence"):
            continue
        blk = v
        if isinstance(v, list) and not any(k == "value" for k, _x in v):
            # `prestige = { add = X }`: its steps from 0
            adds = [x for k, x in v if k == "add" and isinstance(x, str)]
            blk = adds[0] if len(adds) == 1 and len(v) == 1 else v
        n, _text = effect_value(blk)
        if n is not None:
            if n:
                out[cur] = -round(abs(n), 2)
        else:
            out["unknown"] = True               # worked out in play: the law's window shows it
    return served("law", out)


# ── A war's end in prestige, by its casus belli's file ───────────────────────────────────────────
#: The block of a casus belli that runs at each ending
CB_END_BLOCK = {"attacker_victory": "on_victory", "defender_victory": "on_defeat", "white_peace": "on_white_peace"}
#: The scripted effects that move the two leaders' prestige or piety by a base and a scale (00_casus_belli_effects.txt):
#: the loser loses base x LOSER_FAME_SCALE (at least -1000); a winning defender gains base x WINNER_FAME_SCALE (at most
#: 1000); a winning attacker gains it as prestige EXPERIENCE only, not prestige to spend
CB_FAME_EFFECTS = ("modify_all_participants_fame_values", "modify_all_participants_fame_values_crusading_claim")
CB_FAME_LIMIT = 1000
#: The base some casus belli take from the engine (setup_claim_cb, setup_de_jure_cb), which no file gives
CB_ENGINE_FACTOR = "scope:cb_prestige_factor"
_CB_BODIES: dict = {}


def cb_body(cb: Any) -> Optional[tuple]:
    """(body, file) of a casus belli in common/casus_belli_types; None when not found or not readable."""
    if not isinstance(cb, str) or not cb:
        return None
    if not _CB_BODIES:
        root = _SE.game_dir()
        d = (root / "common" / "casus_belli_types") if root else None
        if d is None or not d.is_dir():
            return None
        try:
            for f in sorted(d.glob("*.txt")):
                for k, v in _FL._parsed(f):
                    if isinstance(k, str) and isinstance(v, list):
                        _CB_BODIES.setdefault(k, (v, f.relative_to(root).as_posix()))
        except OSError:
            _CB_BODIES.clear()
            return None
        _CB_BODIES.setdefault("__read__", ([], ""))
    return _CB_BODIES.get(cb)


def cb_end_prestige(cb: Any, outcome: Any, side: Any) -> Optional[dict]:
    """What a war of casus belli `cb` ending in `outcome` (attacker_victory | defender_victory | white_peace) does to
    the prestige of its leader on `side` (attacker | defender), as the war's window names it: {"prestige": the sum when every
    part is a number}, {"rule": true} when a part is worked out for each war, {} when neither can be said. A winning
    attacker's share of the fame effects is prestige experience and counts 0. None when the file or the block is not found."""
    got = cb_body(cb)
    blk_name = CB_END_BLOCK.get(str(outcome or ""))
    if got is None or blk_name is None or side not in ("attacker", "defender"):
        return None
    blk = next((v for k, v in got[0] if k == blk_name and isinstance(v, list)), None)
    if blk is None:
        return None
    me = f"scope:{side}"
    sure: list = []
    for k, v in blk:
        if k not in CB_FAME_EFFECTS or not isinstance(v, list):
            continue
        p = {kk: x for kk, x in v if isinstance(kk, str) and isinstance(x, str)}
        if p.get("IS_RELIGIOUS_WAR") == "yes":
            continue                                    # piety
        if p.get("LOSER") == me:
            scale, sign = p.get("LOSER_FAME_SCALE"), -1
        elif p.get("WINNER") == me and side == "defender":
            scale, sign = p.get("WINNER_FAME_SCALE"), 1
        else:
            continue
        if p.get("FAME_BASE") == CB_ENGINE_FACTOR:
            return served("war_end", {"rule": True})
        sn, bn = effect_value(scale)[0], effect_value(p.get("FAME_BASE"))[0]
        if bn is None or sn is None:
            return {}
        sure.append(max(bn * sn, -CB_FAME_LIMIT) if sign < 0 else min(bn * sn, CB_FAME_LIMIT))
    rest = [(k, v) for k, v in blk if k not in CB_FAME_EFFECTS and not str(k).startswith("modify_allies")]
    for r in read_effects(rest, where="the war")["rows"]:
        if r.get("where") == me and r.get("moves") == "prestige" and not r["conditional"] and not r.get("_hidden"):
            if not isinstance(r.get("amount"), (int, float)):
                return served("war_end", {"rule": True} if "prestige factor" in str(r.get("value")) else {})
            sure.append(r["amount"])
    return served("war_end", {"prestige": round(sum(sure), 2) if sure else 0})


#: The rows an option's effects block names in a reply, at most
OPTION_EFFECT_ROWS = 10
