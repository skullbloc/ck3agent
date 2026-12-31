"""What a reply may say of an event, its options or a decision: what the game's own window shows a player, and nothing
the game's files hold beside it.

The game's files are read by this server for its own work (which option takes gold, which letter is a faction's). What
is read there does not go to the seat as it stands. Everything a reply says of an event or a decision comes from the
functions here:

* an event that has not come to the seat is not described at all, whichever event it is and whether or not the files hold
  it: a rule on it is in general words, and the reply repeats them (`say`, event_policy);
* of an event he has met, the options the window always offers, the one that was taken, and what each does by its
  tooltip (`option_shown`): no condition, no chance, no weight, nothing of a hidden block, no amount that the game
  works out at the moment;
* of a decision, its price and the effects its window names (`decision_shown`);
* the rules the seat holds, in the words it set them in (`rules`).

What else is read from the files (a law's price, a war's ending, a letter's charge) is cut to its own allow-list where it is
read (event_prices.SERVED). A sentence here that says something is left out stands in every reply of its kind or depends on
what the window shows, never on whether the files hide something.

`clean` is the last door and the backstop alone: every reply of the server passes it (mcp_server), and it takes out the
keys that are never served, script text it knows by its shape, and the name of any event the seat neither met nor named
itself. Nothing should be left for it to take: each removal is counted (`taken`) and written to the server's own log,
never to the reply.
"""
from __future__ import annotations

import logging
import re
from collections import Counter
from typing import Any, Iterable, Optional

import game_text as _GT
import program_text

#: The two forms of the chaplain's claim letter. Neither is named to a seat before it comes: PLAIN_NAMES is
CLAIM_LETTERS = ("court_chaplain_task.0301", "court_chaplain_task.0302")
#: The names in plain words an event_rule takes for the few events the notes and the levers speak of before they come
PLAIN_NAMES = {"claim_letter": CLAIM_LETTERS[0], "stress_events": "stress_threshold.*"}
PLAIN_NAMES_SAID = "claim_letter (the chaplain's claim letter, both its forms) and stress_events"
#: What each rule in general words does, wherever it can be kept; said of every name alike
POLICY_DOES = {
    "decline": ("of the options the window offers, the first that takes no gold is taken, at every firing until the rule is "
                "cleared; when the game does not offer it then, the next such option. Where the rule has no such option, the "
                "game's AI answers, and may pay"),
    "pay_up_to": ("the first option whose price is known beforehand, is the amount or less, and leaves the purse with what "
                  "you keep is paid; short of that, the first option that takes no gold is taken, and the next such option "
                  "when the game does not offer it. A price the game works out at the moment is not known beforehand and is "
                  "not paid (the chaplain's claim letter excepted: the most it can ask is known here). Where the rule has no "
                  "such option, the game's AI answers, and may pay"),
}
POLICY_TOLD = ("your rule stands in your list as you gave it. Nothing is said of an event before it comes: not whether the "
               "name is one of the game's, what its options are, or whether this rule can be kept on it. When it comes, news "
               "events_answered says whether your rule was used. The game holds a limited number of answers; where your "
               "rules need more, some events go without, those of families first")
RULE_APPLIES = ("every time the game fires this event for your ruler, from now on until changed. When the rule's option "
                "is not offered then{els}, the game's AI answers, and news names the answer the AI's")
#: Said of every rule on the chaplain's claim letter that can pay
CLAIM_RULE = ("the letter comes in two forms, and the rule is set on both: on the other form by the option that does "
              "the same, or, where none does, the game's AI answers that form. A rule that pays pays only while your "
              "gold covers the letter, and your amount when you gave one. The else of a paying rule on this letter is "
              "always the option that costs nothing, whichever is named. args.debt=true with answer=option pays at any gold, into debt. The letter's price is shown "
              "when it comes")
CLAIM_PRICE_UNREAD = ("what the letter will ask could not be read now: until it is, this rule pays from the amount you "
                      "gave alone, which may be less than the letter asks and leave you in debt")
OPTIONS_NOTE = ("options: those the event's window always offers, and the one taken; others may have been offered under "
                "a condition of the moment and are not told")
EFFECTS_NOTE = ("what each option's tooltip names whatever the moment; an effect that depends on the moment, and an "
                "amount the game works out then, are in the event's window when it comes and are not read here")
DECISION_NOTE = "what its window names as price and effect; what may follow from it is not told here"
NO_PRICE = "its window names no price"
SHOWN_THEN = "an amount worked out at the time, not read here"
NOT_MET = "your ruler has not met this event: nothing is said of it until it comes"
#: Said in every list, whether or not there are any
EARLIER_NOTE = ("only the rules set since this server started are listed, in the words you gave them; one set before that "
                "still answers, and op=clear with its name clears it")

#: Keys no reply carries: how the game's AI decides, and script text
CLOSED_KEYS = frozenset({
    "ai_would_pick", "ai_would_have", "ai_pick", "ai_score", "ai_chance", "ai_will_do", "ai_potential",
    "ai_conditions", "ai_weight", "ai_base", "option_offered", "offered_when", "offered_rule", "named_offered",
    "prestige_if_its_conditions_held", "gold_if_its_conditions_held", "would_join", "likely_strength",
    "he_accepts_when", "fires"}) | program_text.CLOSED
#: What may be an event's id (a namespace and a number), with the option's ending when it has one. A save's name, a version or
#: "x1.25" is written like it: only a namespace of the game's events makes it one (`_namespaces`)
EVENT_ID = re.compile(r"(?<![\w./-])([a-z][a-z0-9_]*\.\d{1,6})(?!\w)((?:\.[a-z_]\w*)*)")
UNNAMED = "an event not met yet"
#: Script text by its shape: a file of the game's script, a scope, a condition of a name and a yes, a no or a block
SCRIPT_TEXT = re.compile(r"(?:common|events)/[\w/.-]+|\b\d\d_\w+\.txt\b|\bscope:\w+|\b[a-z]+(?:_[a-z]+)+ (?:=|<=?|>=?|\?=) "
                         r"(?:yes\b|no\b|\{|[a-z]+:\w+)")
SCRIPT_LEFT_OUT = "(not told)"
#: The tools whose replies are the seat's own words: their text is not read for script
OWN_WORDS = frozenset({"note_read", "note_write"})
_LOG = logging.getLogger("ck3-mcp")
_TAKEN: Counter = Counter()     # (reply, what was taken out) -> times

_MET: dict = {}         # ruler -> {event: {options taken}}: the events that came and were told
_TOLD: dict = {}        # (ruler, event) -> the options told of it, in the window's order
_ASKED: dict = {}       # (ruler, event or family) -> the rule as the seat gave it
_SAID: dict = {}        # (ruler, event or family) -> the plain name the seat set its rule by
_TWINS_MET: dict = {}   # ruler -> the events he met that share their words with another, by the name both are told as
_PASSED: set = set()    # (old ruler, new ruler) whose rules were passed on
_NAMED: set = set()     # every event id the seat wrote in a call, or that names an option told to it


def reset() -> None:
    """Forget every ruler's events and rules (a new session, the tests)."""
    import event_policy as _pol  # noqa: PLC0415
    for kept in (_MET, _TOLD, _ASKED, _SAID, _TWINS_MET, _PASSED, _NAMED, _TAKEN):
        kept.clear()
    _pol.reset()


# ── what the seat has met and what it asked ──────────────────────────────────
def note_picks(raw: Any) -> None:
    """The events of these records are told to the seat now: they have come."""
    import event_twins as _tw  # noqa: PLC0415
    for p in (raw.get("picks") if isinstance(raw, dict) else None) or []:
        if not isinstance(p, dict) or not isinstance(p.get("event"), str):
            continue
        if _tw.is_twin(p["event"]):
            _TWINS_MET.setdefault(p.get("character_id"), set()).add(_tw.TOLD_AS[p["event"]])
        else:
            row = _MET.setdefault(p.get("character_id"), {}).setdefault(p["event"], set())
            a = p.get("applied")
            k = a.get("key") if isinstance(a, dict) else None
            if k:
                row.add(k)


def met(me: Any, event: Any) -> bool:
    return isinstance(event, str) and event in (_MET.get(me) or {})


def twin_met(me: Any, event: Any) -> bool:
    """Whether `event` is the name he was told for an event the game words as another: which of them it was is not told, and
    the other's name is answered as every event's that has not come."""
    import event_twins as _tw  # noqa: PLC0415
    return isinstance(event, str) and _tw.TOLD_AS.get(event) == event and event in (_TWINS_MET.get(me) or ())


def tell(me: Any, event: Any, recorded: Iterable, applied: Any = None) -> list:
    """The options of an answered event as they are told (`options`), kept as what the seat has been shown of it."""
    recorded = list(recorded or [])
    now = options(event, recorded, applied, me)
    had = _TOLD.get((me, event)) or []
    _TOLD[(me, event)] = [k for k in recorded if k in now or k in had] + [k for k in had if k not in recorded]
    return now


def seen(me: Any, event: str) -> list:
    """The options of an event that came, as the seat was shown them: the only ones a rule may name."""
    return list(_TOLD.get((me, event)) or options(event, [k for k, _b in _option_bodies(event) or []], None, me))


def named(given: Any) -> tuple:
    """(the event's key or family, the plain name it was given by or None) of what a call names."""
    word = re.sub(r"[\s-]+", "_", str(given or "").strip().lower())
    return (PLAIN_NAMES[word], word) if word in PLAIN_NAMES else (str(given or ""), None)


def note_asked(me: Any, event: str, rule: dict, plain: Optional[str] = None) -> None:
    _ASKED[(me, event)] = dict(rule)
    if plain:
        _SAID[(me, event)] = plain
    else:
        _SAID.pop((me, event), None)


def word(me: Any, event: Any) -> Any:
    """The name a rule of the seat's is told by: the one it was set by."""
    return _SAID.get((me, event), event)


def asked(me: Any, event: Any) -> bool:
    return (me, event) in _ASKED


def forget_asked(me: Any, event: str) -> bool:
    """Whether the seat held a rule by that name."""
    _SAID.pop((me, event), None)
    return _ASKED.pop((me, event), None) is not None


def own_rules_of(me: Any) -> dict:
    """{event or family: the rule as the seat gave it}, in the order they were first set."""
    return {ev: r for (who, ev), r in _ASKED.items() if who == me}


def rule_on(me: Any, event: Any) -> Optional[tuple]:
    """(the name it was set on, the rule) that the seat holds on `event`: its own, the claim letter's other form's, or its
    family's; None when it holds none."""
    if not isinstance(event, str):
        return None
    for name in (event,) + (CLAIM_LETTERS if event in CLAIM_LETTERS else ()) + (event.split(".", 1)[0] + ".*",):
        if (me, name) in _ASKED:
            return name, _ASKED[(me, name)]
    return None


def say(name: str, rule: dict) -> str:
    """A rule in words, from what the seat gave alone."""
    ans = rule["answer"]
    if ans == "decline":
        what = "take no option that takes gold"
    elif ans == "pay_up_to":
        what = f"pay up to {rule['amount']} gold and keep {rule.get('keep') or 0} in the purse, else take no option that takes gold"
    elif ans == "pay_if":
        what = f"take {rule['option']} while you hold {rule['amount']} {rule.get('currency') or 'gold'} or more" + (
            f", else {rule['else']}" if rule.get("else") else ", else the other option")
    else:
        what = f"take {rule['option']}" + (f", else {rule['else']}" if rule.get("else") else "")
    return f"{name}: {what}"


def inherit(old: Any, new: Any) -> None:
    """The seat goes on with its next ruler: with its rules, and with what it was shown."""
    import event_policy as _pol  # noqa: PLC0415
    if old == new or (old, new) in _PASSED:
        return                                   # once: a rule the seat cleared since does not come back
    _PASSED.add((old, new))
    for (who, event), rule in list(_ASKED.items()):
        if who == old:
            if (new, event) not in _ASKED:
                note_asked(new, event, rule, _SAID.get((old, event)))
    for event, taken_ in list((_MET.get(old) or {}).items()):
        _MET.setdefault(new, {}).setdefault(event, set()).update(taken_)
    for (who, event), told in list(_TOLD.items()):
        if who == old:
            _TOLD.setdefault((new, event), list(told))
    if _TWINS_MET.get(old):
        _TWINS_MET.setdefault(new, set()).update(_TWINS_MET[old])
    _pol.inherit(old, new)


def note_arguments(args: Any) -> None:
    """The event ids the seat wrote itself: naming one back to it tells it nothing."""
    if isinstance(args, dict):
        for v in args.values():
            note_arguments(v)
    elif isinstance(args, (list, tuple)):
        for v in args:
            note_arguments(v)
    elif isinstance(args, str) and len(args) < 4000:
        _NAMED.update(m[0] for m in EVENT_ID.findall(args))


def _may_name(event: str) -> bool:
    import event_twins as _tw  # noqa: PLC0415
    told = _tw.TOLD_AS.get(event)
    if told is not None and any(told in m for m in _TWINS_MET.values()):
        return True                                  # one of them came; both go by the one name (event_twins)
    return event in _NAMED or any(event in m for m in _MET.values()) or \
        any(ev == event for _me, ev in _ASKED)


# ── an event he has met ──────────────────────────────────────────────────────
def _option_bodies(event: str) -> Optional[list]:
    """[(key, body)] of the event's options in the files; None when they do not say."""
    import event_prices as _ep  # noqa: PLC0415
    import faction_letters as _fl  # noqa: PLC0415
    import seat_events as _se  # noqa: PLC0415
    found, where = _se.event_in_files(event)
    root = _se.game_dir()
    if not found or root is None:
        return None
    try:
        tree = _fl._parsed(root / where)
    except OSError:
        return None
    body = next((v for k, v in tree if k == event and isinstance(v, list)), None)
    return [(_ep.option_key(v), v) for k, v in body or [] if k == "option" and isinstance(v, list)]


def named_by_outcome(event: Any, option: Any) -> bool:
    """Whether the files give this option more than one name (`name = {trigger text}` blocks): the record holds the first."""
    bodies = _option_bodies(event) if isinstance(event, str) else None
    return any(k == option and sum(kk == "name" for kk, _v in body) > 1 for k, body in bodies or [])


def options(event: Any, recorded: Iterable, applied: Any = None, me: Any = None) -> list:
    """Of the option keys the bridge recorded for an answered event: those the window offers whatever the moment (no
    `trigger` in the file) and those seen taken. The record holds every option of the event, offered or not."""
    keys = [k for k in recorded or [] if isinstance(k, str) and k]
    taken = {applied} | ((_MET.get(me) or {}).get(event) or set())
    bodies = _option_bodies(event) if isinstance(event, str) else None
    always = {k for k, b in bodies or [] if not any(s in ("trigger", "show_as_unavailable") for s, _v in b)}
    out = [k for k in keys if k in taken or k in always]
    # some events name an option after a sister event: the key is what a rule needs, so it leaves as it is
    _NAMED.update(m[0] for k in out for m in EVENT_ID.findall(k))
    return out


#: The parts of an effect row a window shows whatever the moment
_ROW_KEEPS = ("amount", "modifier", "for", "modifier_does")


def effect_rows(rows: Iterable, traits: bool = False) -> list:
    """read_effects' rows cut to what a tooltip shows whatever the moment; `traits`: with the name of a trait it gives or
    takes, as the window of an event that came prints it."""
    out: list = []
    for r in rows or []:
        if r.get("_hidden") or r.get("conditional") or r.get("effect") == "trigger_event" or r.get("_branch"):
            continue
        where = str(r.get("where") or "")
        if re.search(r"(^|> )\d+$", where):          # a branch taken by chance
            continue
        x: dict = {"effect": r["effect"], "on": "you" if where == "you" else "another the window names"}
        for k in _ROW_KEEPS:
            if k in r and not (k == "modifier_does" and not (isinstance(r[k], dict) and r[k])):
                x[k] = r[k]
        if "amount" in x and "value" in r and not re.fullmatch(r"[a-z_]+", str(r["value"])):
            x.pop("amount")                          # an expression the game works out at the moment
        if "amount" not in x and r.get("moves"):
            x["amount"] = SHOWN_THEN
        if traits and r["effect"] in ("add_trait", "remove_trait") and re.fullmatch(r"[a-z]\w*", str(r.get("value") or "")):
            x["trait"] = r["value"]
        if x not in out:
            out.append(x)
    return out


def option_shown(event: Any, option: Any) -> list:
    """What `option` of an event that came does by its tooltip, whatever the moment; [] when the files name nothing sure."""
    import event_prices as _ep  # noqa: PLC0415
    got = _ep.option_effects_read(event, option)
    return effect_rows(got["rows"], traits=True)[:_ep.OPTION_EFFECT_ROWS] if got else []


def option_moves(event: Any, option: Any, effect: str) -> Optional[float]:
    """The sum `option` of `event` moves by `effect` (add_prestige) for the ruler by its tooltip whatever the moment; None
    when the tooltip names none, or an amount shown only then."""
    ns = [e.get("amount") for e in option_shown(event, option) if e["effect"] == effect and e["on"] == "you"]
    return round(sum(ns), 2) if ns and all(isinstance(n, (int, float)) for n in ns) else None


def event_shown(me: Any, event: str, recorded: Iterable = ()) -> Optional[dict]:
    """The event as its window showed it, for a ruler who has met it; None for any other event."""
    if not met(me, event):
        return None
    keys = options(event, recorded, None, me) if recorded else seen(me, event)
    return {"event": event, "options": {k: option_shown(event, k) for k in keys}, "options_note": OPTIONS_NOTE,
            "effects_note": EFFECTS_NOTE}


# ── a decision ───────────────────────────────────────────────────────────────
def decision_shown(key: Any) -> list:
    """The effects the window of decision `key` names whatever the moment (its `effect` block)."""
    import event_prices as _ep  # noqa: PLC0415
    import faction_letters as _fl  # noqa: PLC0415
    f = _ep.decision_file(key)
    if f is None:
        return []
    try:
        body = next((v for k, v in _fl._parsed(f) if k == key and isinstance(v, list)), None)
    except OSError:
        return []
    eff = next((v for k, v in body or [] if k == "effect" and isinstance(v, list)), None)
    if not eff or _ep.no_player_sees(body):
        return []
    # what the block runs, and what it only shows (show_as_tooltip: the window names it as the decision's effect)
    told = [v for k, v in eff if k == "show_as_tooltip" and isinstance(v, list)]
    return effect_rows([r for b in [eff] + told for r in _ep.read_effects(b)["rows"]])


# ── the rules the seat holds ─────────────────────────────────────────────────
def rules(me: Any) -> list:
    """The rules the seat holds, in the words it set them in and the order it first set them: nothing of what the bridge
    holds for them."""
    return [{"event": word(me, ev), **r} for ev, r in own_rules_of(me).items()]


def rule_reply(me: Any, event: str, else_: Any = None) -> dict:
    """What the reply to a rule on an event that came says of it."""
    out: dict = {"applies_to": RULE_APPLIES.format(els=" and neither is your else" if else_ not in (None, "", "ai")
                                                   else ""), "event_shown": event_shown(me, event)}
    if event in CLAIM_LETTERS:
        out["claim_letter"] = CLAIM_RULE
    return out


# ── the last door ────────────────────────────────────────────────────────────
_NAMESPACES: dict = {}
_GONE = object()


def _namespaces() -> Optional[frozenset]:
    """The namespaces of the game's events (`namespace = x` in events/); None when the files do not read."""
    import seat_events as _se  # noqa: PLC0415
    root = _se.game_dir()
    if root is None:
        return None
    if root not in _NAMESPACES:
        try:
            _NAMESPACES[root] = frozenset(
                n for f in (root / "events").rglob("*.txt")
                for n in re.findall(r"^\s*namespace\s*=\s*\"?(\w+)", _GT.read(f), re.M))
        except OSError:
            return None
    return _NAMESPACES[root]


def _is_event(event: str) -> bool:
    """Whether `event` is written as one of the game's events. Without the files a name of three digits or more is taken
    for one, unless it reads as a factor or a version (x1.250, v2.100)."""
    ns, number = event.rsplit(".", 1)
    known = _namespaces()
    if known:
        return ns in known
    return len(number) >= 3 and not re.fullmatch(r"[a-z]?\d+|[a-z]", ns)


def taken() -> dict:
    """{(reply, key or id): times} of all `clean` took out: empty when every source serves what it may."""
    return dict(_TAKEN)


# The game's own words for a condition it has no wording for in the voice it was asked in: it takes another voice's, whose names
# are then not the ones meant, and notes that behind them. The note goes; the one sentence known to name the wrong person is said
# as its trigger means it (I_AM_ALREADY_SCHEMING_AGAINST_THIS_CHARACTER: of this one character, whatever the scheme).
SCHEMING_ALREADY = "You are already scheming against this character"
WRONG_VOICE = ((re.compile(r"You are already scheming against [^().;:\n]{1,80}?\s*\(BUG: can_target_character_with_scheme[^()]*\)", re.I),
                SCHEMING_ALREADY),
               (re.compile(r"\s*\(BUG: \w+ missing perspective\)"), ""))


def clean(v: Any, reply: str = "") -> Any:
    """`v` without the keys no reply carries, script text, and the event ids the seat neither met nor named. What holds
    nothing else than closed keys goes whole: an empty row would tell that there was something. What was taken out of which
    reply goes to the server's log."""
    gone: Counter = Counter()
    import faction_letters as _fl  # noqa: PLC0415
    lost = frozenset(_fl.IF_WAR_LOST.values())

    def ahead(k: Any, y: Any, row: dict) -> bool:
        """What a faction's war takes, on a row of no war that is fought; what granting its demand takes, anywhere."""
        return k == "if_accepted" or row.get("at_war") is not True and (
            k in ("if_war_lost", "if_its_war_is_lost", "its_war_if_lost") or isinstance(y, str) and y in lost)

    def text(s: str) -> str:
        def name(m: "re.Match") -> str:
            if _may_name(m.group(1)) or not _is_event(m.group(1)):
                return m.group(0)
            gone[m.group(1)] += 1
            return UNNAMED

        def script(m: "re.Match") -> str:
            gone[m.group(0)] += 1
            return SCRIPT_LEFT_OUT
        s = EVENT_ID.sub(name, s) if "." in s else s
        if "(BUG: " in s:
            for a, b in WRONG_VOICE:
                s = a.sub(b, s)
        return s if reply in OWN_WORDS else SCRIPT_TEXT.sub(script, s)

    def walk(x: Any) -> Any:
        if isinstance(x, dict):
            out = {}
            for k, y in x.items():
                if ahead(k, y, x):
                    gone[k] += 1
                elif k in CLOSED_KEYS or (k in program_text.LOG_LINES and isinstance(y, list) and "guard" in x):
                    gone[k] += 1
                elif (z := walk(y)) is not _GONE:
                    out[text(k) if isinstance(k, str) else k] = z
            return out if out or not x else _GONE
        if isinstance(x, (list, tuple)):
            rows = [z for y in x if (z := walk(y)) is not _GONE]
            return rows if rows or not x else _GONE
        return text(x) if isinstance(x, str) else x
    out = walk(v)
    for what, n in gone.items():
        _TAKEN[(reply, what)] += n
        _LOG.warning("left out of the reply %s: %s (%d)", reply or "(unnamed)", what, n)
    return type(v)() if out is _GONE else out
