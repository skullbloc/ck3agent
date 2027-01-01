"""Rules in general words for events that have not come, and the bridge's table that holds them.

A seat may answer an event before it comes only by a policy that needs no knowledge of it: `decline` (take no option that
takes gold) or `pay_up_to` (pay up to N gold, only from a purse that keeps M after it). What the policy means on an event is
worked out here from the game's files, and nothing of it reaches a reply: the reply is written before the event is looked up
and leaves after the same time for every name (`put`). A policy that cannot be kept on an event, or that the bridge does not
take, stands in this server's log alone; the seat reads whether its rule was used when the event comes.

The seat's rules (shown.own_rules) are the one source. `plan` makes the bridge's table of them: the rules on single events
first, then the families in turn, up to the bridge's limit; `_apply` writes the difference. A rule the seat set on an event
that came (an option it was shown) is written by `send`, and room is made for it.
"""
from __future__ import annotations

import asyncio
import logging
import math
import re
from typing import Any, Optional

import reopened

_LOG = logging.getLogger("ck3-mcp")

POLICIES = ("decline", "pay_up_to")
#: whole gold, as the bridge takes it (event_rules.h kMaxAmount)
AMOUNT_MAX = 1000000
#: the bridge's table: rules a ruler, options an event, and an option's key as it takes one (kMaxRulesPerChar, kMaxOptions,
#: option_key_ok). An option whose key it does not take is named by its place.
TABLE_MAX = 128
OPTIONS_MAX = 32
OPTION_KEY = re.compile(r"[A-Za-z0-9_.-]{1,64}")

#: Seconds from the policy to its reply, for every name: the table is written meanwhile, and goes on being written after it
#: when that is not enough. The largest family took 3.7 s to work out on a busy core, most under one: a shorter wait would let
#: the seat's next call feel the work. None: the reply waits until the table is written (the tests).
REPLY_AFTER: Optional[float] = 4.0

_SENT: dict = {}         # ruler -> the events whose row in the bridge's table this server wrote
_EXPLICIT: dict = {}     # (ruler, event the seat named) -> {event: the row}, the event itself first
_TURN: dict = {}         # ruler -> how often his rules were changed: an older writing of the table stops
_DROP: dict = {}         # ruler -> names cleared by the seat, for rows of an earlier server's
_TASKS: set = set()


def reset() -> None:
    for kept in (_SENT, _EXPLICIT, _TURN, _DROP):
        kept.clear()


def _SE():
    import seat_events  # noqa: PLC0415 - it imports this module
    return seat_events


def _FL():
    import faction_letters  # noqa: PLC0415
    return faction_letters


# ── what an option takes, from the files ─────────────────────────────────────
_GOLD_EFFECTS: dict = {}
_WORD = re.compile(r"[\w.:-]+")


def gold_effects() -> frozenset:
    """The game's scripted effects that take gold from someone, themselves or through one they use."""
    import event_prices as _ep  # noqa: PLC0415
    root = _SE().game_dir()
    if root not in _GOLD_EFFECTS:
        text = {k: _FL()._flat(v) for k, v in (_ep._scripted_effects() or {}).items()}
        users: dict = {}
        for k, t in text.items():
            for w in set(_WORD.findall(t)) & text.keys():
                users.setdefault(w, []).append(k)
        found = {k for k, t in text.items() if _SE()._PAYS_GOLD.search(t)}
        new = list(found)
        while new:
            for k in users.get(new.pop(), ()):
                if k not in found:
                    found.add(k)
                    new.append(k)
        _GOLD_EFFECTS[root] = frozenset(found)
    return _GOLD_EFFECTS[root]


def _options(event: str) -> tuple:
    """([option block], the effects of the event's own file that take gold); ([], ()) when the files do not have it."""
    found, where = _SE().event_in_files(event)
    root = _SE().game_dir()
    if not found or root is None:
        return [], frozenset()
    try:
        tree = _FL()._parsed(root / where)
    except OSError:
        return [], frozenset()
    body = next((v for k, v in tree if k == event and isinstance(v, list)), [])
    local = {k: _FL()._flat(v) for k, v in tree if isinstance(k, str) and isinstance(v, list) and k and "." not in k}
    gold = {k for k, t in local.items() if _SE()._PAYS_GOLD.search(t) or not gold_effects().isdisjoint(_WORD.findall(t))}
    return [v for k, v in body if k == "option" and isinstance(v, list)], frozenset(gold)


def takes_gold(option: list, local: Any = ()) -> bool:
    """Whether the option's block takes gold from anyone anywhere in it, by itself or by a scripted effect it uses."""
    text = _FL()._flat(option)
    return bool(_SE()._PAYS_GOLD.search(text)) or not (gold_effects() | set(local)).isdisjoint(_WORD.findall(text))


def key_takes_gold(event: str, key: str) -> bool:
    """takes_gold of the option `key` of `event`."""
    import event_prices as _ep  # noqa: PLC0415
    opts, local = _options(event)
    return any(takes_gold(o, local) for o in opts if key == _ep.option_key(o) or key in _FL().option_names(o))


def price(event: str, i: int, option: list, local: Any, learning: Any = None) -> Optional[float]:
    """The gold the option takes from the ruler who answers, when it is one number whatever the moment; else None. The
    chaplain's claim letter: the most it can ask at the chaplain's learning."""
    import event_prices as _ep  # noqa: PLC0415
    import shown as _sh  # noqa: PLC0415
    if event in _sh.CLAIM_LETTERS:
        return _SE().letter_price_high(learning, _ep.option_key(option))
    text = _FL()._flat(option)
    if not (gold_effects() | set(local)).isdisjoint(_WORD.findall(text)):
        return None
    rows = [r for r in (_ep.option_effects_read(event, i) or {}).get("rows") or []
            if r.get("effect") in _ep.GOLD_TAKEN or r.get("effect") == "add_gold"]
    # every place of the block that takes gold must be one of these rows, and each a plain number the ruler pays
    if not rows or len(rows) != sum(1 for _ in _SE()._PAYS_GOLD.finditer(text)) \
            or any(r.get("conditional") or r.get("_hidden") or r.get("where") != "you" or "value" in r
                   or not isinstance(r.get("amount"), (int, float)) or r["amount"] >= 0 for r in rows):
        return None
    return -sum(r["amount"] for r in rows)


def ref(options: list, i: int) -> dict:
    """The option at place `i` as set_event_rule takes it: its key when it is one plain name of its own the bridge takes, else
    its place."""
    k = _own_key(options, i)
    return {"option": k} if k else {"option_index": i}


def _own_key(options: list, i: int) -> Optional[str]:
    names = [next((v for k, v in o if k == "name"), None) for o in options]
    k = names[i]
    return k if isinstance(k, str) and OPTION_KEY.fullmatch(k) and names.count(k) == 1 else None


def guards(event: str) -> bool:
    """Whether any option of the event takes gold."""
    opts, local = _options(event)
    return any(takes_gold(o, local) for o in opts)


def by_key(event: str, params: dict) -> Optional[dict]:
    """A rule that names its options by key, as the bridge takes it: an option by its place where its key is not one the
    bridge takes. None when it cannot be said to the bridge (an else has no other form than its key)."""
    out = {k: v for k, v in params.items() if k not in ("event", "option", "else")}
    opts, _local = _options(event)
    key, els = params.get("option"), params.get("else")
    if key is not None:
        at = next((i for i, o in enumerate(opts) if key in _FL().option_names(o)), None)
        if not OPTION_KEY.fullmatch(key) and at is None:
            return None
        out.update({"option": key} if OPTION_KEY.fullmatch(key) else {"option_index": at})
    if els is not None and OPTION_KEY.fullmatch(els):
        out["else"] = els
    elif els is not None and len(opts) != 2:
        if params["answer"] == "pay_if":
            return None
        _LOG.warning("event rules: an else on %s has a key the bridge does not take", event)
    return out


_CHOICES: dict = {}      # (the files' folder, event, policy, learning) -> the bridge's rule: a family is worked out once


def choice(event: str, rule: dict, learning: Any = None) -> Optional[dict]:
    """The bridge's rule that keeps the policy `rule` on `event` (_choice), kept: the game's files do not change under it."""
    key = (_SE().game_dir(), event, rule["answer"], rule.get("amount"), rule.get("keep"), learning)
    if key not in _CHOICES:
        if len(_CHOICES) > 50000:
            _CHOICES.clear()
        _CHOICES[key] = _choice(event, rule, learning)
    got = _CHOICES[key]
    return None if got is None else dict(got)


def _choice(event: str, rule: dict, learning: Any = None) -> Optional[dict]:
    """The bridge's rule that keeps the policy `rule` on `event`; None when there is nothing to keep (no option takes gold)
    or it cannot be kept (every option takes gold, or no option a player has is left). Never an option that takes gold,
    but the one a pay_up_to rule may pay, and that only from a purse that covers its price and what is kept."""
    import event_prices as _ep  # noqa: PLC0415
    fl = _FL()
    opts, local = _options(event)
    if not opts or len(opts) > OPTIONS_MAX or fl.window_shut(event):
        return None
    pays = [takes_gold(o, local) for o in opts]
    free = [i for i, p in enumerate(pays) if not p and fl.window_shut(event, i) is None]
    if not any(pays) or not free:
        return None
    if rule["answer"] == "pay_up_to":
        for i in (i for i, p in enumerate(pays) if p):
            cost = price(event, i, opts[i], local, learning)
            if cost is None or cost > rule["amount"] or fl.window_shut(event, i) is not None:
                continue
            need = math.ceil(cost) + (rule.get("keep") or 0)
            other = next((k for k in (_own_key(opts, j) for j in free) if k), None)
            if need <= AMOUNT_MAX and (other or len(opts) == 2):
                return {"answer": "pay_if", **ref(opts, i), "currency": "gold", "amount": need,
                        **({"else": other} if other else {})}
    # the second choice has no form but its key: of a name written in blocks its first text, and when the game shows the other
    # one the bridge finds no such option and the game's AI answers
    names = [(_ep.option_key(o), fl.option_names(o)) for o in opts]
    out = {"answer": "option", **ref(opts, free[0])}
    other = next((k for k in (names[j][0] for j in free[1:]) if k and OPTION_KEY.fullmatch(k)
                  and sum(k in every for _k, every in names) == 1), None)
    return dict(out, **{"else": other}) if other else out


# ── the bridge's table ───────────────────────────────────────────────────────
def explicit(me: int, event: str, rows: dict) -> None:
    _EXPLICIT[(me, event)] = {e: dict(r) for e, r in rows.items()}


def drop_explicit(me: int, event: str) -> None:
    _EXPLICIT.pop((me, event), None)


def raise_amount(me: int, event: str, amount: int) -> None:
    """A rule on the claim letter was set again at a higher price: the table made of the seat's rules keeps it."""
    for (who, _name), rows in _EXPLICIT.items():
        if who == me and event in rows and rows[event].get("answer") == "pay_if":
            rows[event]["amount"] = amount


def plan(me: int, learning: Any = None) -> tuple:
    """({event: row} of the seat's rules on single events, {event: row} of the rest in the order they get a place)."""
    import shown as _sh  # noqa: PLC0415
    se = _SE()
    own = _sh.own_rules_of(me)
    first, forms, families = {}, {}, []
    for name, rule in own.items():
        if name.endswith(".*"):
            continue
        rows = _EXPLICIT.get((me, name)) or {}
        if rule["answer"] in POLICIES:
            rows = {e: c for e in (name,) + se.variants_of(name) if (c := choice(e, rule, learning))}
        for e, r in rows.items():
            if e == name:
                first[e] = r
            elif e not in own:
                forms[e] = r
    for name, rule in own.items():
        if name.endswith(".*"):
            families.append([(e, c) for e in se.namespace_events(name[:-2]) or []
                             if e not in own and (c := choice(e, rule, learning))])
    rest = dict(forms)
    for n in range(max(map(len, families), default=0)):
        for fam in families:
            if n < len(fam):
                rest.setdefault(*fam[n])
    return first, {e: r for e, r in rest.items() if e not in first}


def _row(r: dict) -> dict:
    """A rule as set and as read back, in one form."""
    out = {k: r[k] for k in ("answer", "option") if r.get(k) is not None}
    if "option" not in out:
        out["option_index"] = r.get("option_index") or 0
    if r.get("answer") == "pay_if":
        out.update(currency=r.get("currency") or "gold", amount=r.get("amount"))
    if r.get("else") not in (None, "", "ai"):
        out["else"] = r["else"]
    return out


async def _table(gw, me: int) -> Optional[dict]:
    """{event: row} the bridge holds for the ruler; None unread."""
    se = _SE()
    raw = se._d(se._R()._unwrap_reply(await gw.read("query_event_rules", {"character_id": me})))
    if raw.get("success") is not True:
        return None
    return {str(r.get("event")): _row(r) for r in se._rules_of(raw, me) or []}


async def _write(gw, me: int, op: str, event: str, row: Optional[dict] = None) -> Optional[str]:
    """None when the bridge took it, else its reason."""
    se = _SE()
    send = {"character_id": me, "op": op, "event": event, **(row or {})}
    if op == "set" and reopened.on(reopened.ACTS) and se.shut_rule(send):   # adds what the write must say of its options
        return "not_for_a_player"
    raw = se._d(se._R()._unwrap_reply(await gw.write("set_event_rule", send)))
    if raw.get("success") is True:
        (_SENT.setdefault(me, set()).add if op == "set" else _SENT.setdefault(me, set()).discard)(event)
        return None
    return str(raw.get("reason") or "no_reply")


async def watch(gw, me: int) -> Optional[str]:
    """None when the bridge can hold rules for the ruler now, else why not: asked before any rule is looked at, so the
    answer is about the bridge and never about an event."""
    se = _SE()
    raw = se._d(se._R()._unwrap_reply(await gw.write("set_event_rule", {"character_id": me, "op": "watch"})))
    return None if raw.get("success") is True else str(raw.get("reason") or "no_reply")


def _named(event: str, names: Any) -> bool:
    return event in names or event.split(".", 1)[0] + ".*" in names


async def _learning(gw, me: int) -> Any:
    """The chaplain's learning, read only for a policy that can pay his letter."""
    import news as _n  # noqa: PLC0415
    import shown as _sh  # noqa: PLC0415
    if not any((_sh.rule_on(me, e) or (None, {}))[1].get("answer") == "pay_up_to" for e in _sh.CLAIM_LETTERS):
        return None
    return await _n.chaplain_learning(gw, await gw.read("query_council", {"character_id": me}))


async def _apply(gw, me: int, turn: int) -> None:
    import shown as _sh  # noqa: PLC0415
    learning = await _learning(gw, me)
    first, rest = await asyncio.to_thread(plan, me, learning)
    have = await _table(gw, me)
    if have is None or _TURN.get(me) != turn:
        if have is None:
            _LOG.warning("event rules of %s: the table did not read, nothing was written", me)
        return
    sent, dropped = _SENT.get(me, set()), _DROP.pop(me, set())
    # a row no rule of this server's stands for (set before it started) stays while there is room for it
    older = [e for e in have if e not in sent and e not in first and e not in rest and not _named(e, dropped)
             and not _named(e, _sh.own_rules_of(me))]
    older = older[:max(0, TABLE_MAX - len(first))]
    want = dict(list({**first, **rest}.items())[:TABLE_MAX - len(older)])
    left = len(first) + len(rest) - len(want)
    steps = [("clear", e, None) for e in have if e not in want and e not in older] + \
        [("set", e, r) for e, r in want.items() if have.get(e) != _row(r)]
    for op, e, r in steps:
        if _TURN.get(me) != turn:
            return
        why = await _write(gw, me, op, e, r)
        if why:
            _LOG.warning("event rules of %s: %s %s was not taken: %s", me, op, e, why)
    if left:
        _LOG.warning("event rules of %s: %d rows had no place in the bridge's table", me, left)


async def _guarded(gw, me: int, turn: int) -> None:
    try:
        await _apply(gw, me, turn)
    except Exception as e:  # noqa: BLE001 - a rule that was not written must not take the server or a reply with it
        _LOG.warning("event rules of %s: the table was not written: %s: %s", me, type(e).__name__, e)


async def put(gw, me: int, cleared: Optional[str] = None) -> None:
    """Bring the bridge's table to the seat's rules. It returns after REPLY_AFTER seconds whatever was to be done."""
    if cleared:
        _DROP.setdefault(me, set()).add(cleared)
    _TURN[me] = _TURN.get(me, 0) + 1
    task = asyncio.ensure_future(_guarded(gw, me, _TURN[me]))
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)
    await (task if REPLY_AFTER is None else asyncio.sleep(REPLY_AFTER))


async def send(gw, me: int, event: str, row: dict) -> Optional[str]:
    """Write one rule of the seat's on an event that came; None when it stands, else the bridge's reason. When the table is
    full, a row that is not one of the seat's single rules makes room."""
    import shown as _sh  # noqa: PLC0415
    _TURN[me] = _TURN.get(me, 0) + 1
    why = await _write(gw, me, "set", event, row)
    if why == "too_many_rules":
        own = _sh.own_rules_of(me)
        have = [e for e in await _table(gw, me) or {} if e not in own]
        have.sort(key=lambda e: e not in _SENT.get(me, set()))
        if have and await _write(gw, me, "clear", have[0]) is None:
            why = await _write(gw, me, "set", event, row)
    return why


def inherit(old: int, new: int) -> None:
    """The seat's rules pass to its next ruler, and the bridge has carried its own table to him."""
    for (who, name), rows in list(_EXPLICIT.items()):
        if who == old:
            _EXPLICIT.setdefault((new, name), {e: dict(r) for e, r in rows.items()})
    _SENT.setdefault(new, set()).update(_SENT.get(old) or ())


# ── the files, read once ─────────────────────────────────────────────────────
_READ: set = set()


def warm() -> None:
    """Read what every rule is judged by (which file holds which event, which effects take gold or ask for the game's AI):
    once, at the first rule and whatever it names, so that no later reply is slower for a name the files hold."""
    se = _SE()
    root = se.game_dir()
    if root is None or root in _READ:
        return
    se.index_events(root)
    gold_effects()
    _FL().ai_effects(root)
    _READ.add(root)
