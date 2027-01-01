"""Where an act of the seat's asks whether a ruler is one the game's AI runs, and when.

The bridge can have the game take the seat's ruler for a played one while it checks and carries out one act of his, and
while an event that act put off for later fires. What the act sets off beyond that is
judged with the ruler an AI's again. This follows the game's own script from an act and says which of the three it is:

  NOW    read in the same moment: the act's effect, the scripts it names, the events and on_actions it fires undelayed
  CHAIN  read when an event fires that the act (or an event of its chain) put off by some days
  LOST   read where the bridge does not follow: an on_action put off, what a journey sets off when it arrives, a story, a
         scheme, a war, an activity, an interaction, a contract taken on.
         An effect that moves the person at the screen to another ruler counts here too: the seat's ruler has no such person
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import game_text as _GT

NOW, CHAIN, LOST = "now", "chain", "lost"

#: Read, and not followed: the letter a refused peasant revolt sends to the ruler's vassals asks who runs each of them.
OF_OTHERS = frozenset(("faction_demand.0099",))
#: What a block says or shows, or how the game's own AI picks: no effect of an act.
SAID = frozenset(("ai_chance", "ai_will_do", "ai_check_interval", "ai_potential", "desc", "title", "theme", "left_portrait",
                  "right_portrait", "center_portrait", "lower_left_portrait", "lower_right_portrait", "lower_center_portrait",
                  "override_background", "widget", "picture", "weight_multiplier"))
#: The effects that start something whose own script runs on later, by the keys that name it when they are a block. What is
#: started is the name `start:<name>`, so a word that merely tests for it does not count as starting it.
STARTS = {"create_story": ("type", "story_type"), "start_scheme": ("type",), "begin_scheme": ("type",),
          "start_war": ("casus_belli", "cb"), "run_interaction": ("interaction",), "open_interaction_window": ("interaction",),
          "create_activity": ("type", "activity_type"), "ai_attempt_to_host_activity": ("type",),
          "create_task_contract": ("task_contract_type", "type", "type_name"), "start_situation": ("type",),
          "create_faction": ("type",), "create_confederation": ("type",)}
#: Not here, though they have scripts that run later: an inspiration (read: its events ask for a sponsor who is no AI's, and give
#: such a one more), a regency (it asks only in the weighing of the regent's loyalty), a task of the council (set by his own
#: court as well, and judged where this toolkit sets one), a trade task (a modifier and no script).
STARTED = ("common/story_cycles", "common/schemes/scheme_types", "common/casus_belli_types", "common/character_interactions",
           "common/activities/activity_types", "common/task_contracts", "common/situation/situations", "common/factions",
           "common/confederation_types")
#: What a journey sets off on its way or at its end: the engine keeps those names in the plan of the journey, not in the queue
#: of events put off, and the bridge's mark is on an entry of that queue only.
JOURNEY = "start_travel_plan"
#: Started things whose later script was read and gives an AI ruler nothing a player has not: a quirk of looks a player's gets.
_READ = frozenset(("story_peasant_affair",))
_FOLLOWED = ("common/scripted_effects", "common/scripted_triggers", "common/script_values", "common/on_action", "events")
_WAIT = ("days", "weeks", "months", "years")


def _names(word: str) -> tuple:
    return (word, word.rsplit(".", 1)[1]) if "." in word else (word,)


def _split(node: Any, out: dict, how: str, in_list: bool = False) -> None:
    """Every name used under `node` into out[how]; what a wait or a started thing stands between goes into its own class."""
    if not isinstance(node, list):
        return
    late = False
    for k, v in node:
        if k in SAID:
            continue
        if k == "is_ai":
            out["asks"] = True
        if k == "set_player_character":
            out["moves"] = True
        if in_list and k == "delay":
            late = True                                    # `delay = { days = n }` holds for what the list names after it
            continue
        if k == "trigger_event" and isinstance(v, list):
            # an event put off by some days fires in the queue; an on_action put off is opened by other threads
            waits = any(x in _WAIT for x, _y in v) or ("delayed", "yes") in v
            for x, y in v:
                if isinstance(y, str) and x in ("id", "on_action", ""):
                    out[(LOST if x == "on_action" else CHAIN) if waits else how].update(_names(y))
            continue
        if k in STARTS:
            named = [v] if isinstance(v, str) else [y for x, y in v if x in STARTS[k] and isinstance(y, str)]
            out[LOST].update(f"start:{n}" for n in named if n not in _READ)
        if k.isupper() and isinstance(v, str) and v not in _READ:
            out[LOST].add(f"start:{v}")       # an argument: a scheme begun by begin_scheme_with_agents_effect = { SCHEME_TYPE = x }
        if k == JOURNEY and isinstance(v, list):
            for x, y in v:
                _split([(x, y)], out, LOST if x.startswith("on_") else how)
            continue
        here = how
        if in_list and late:
            here = LOST if in_list == "on_actions" else CHAIN
        out[here].update(_names(k))
        if isinstance(v, str):
            out[here].update(_names(v))
        else:
            _split(v, out, here, k if k in ("events", "on_actions", "random_events", "random_on_actions", "first_valid",
                                            "first_valid_on_action") else False)


def uses(node: Any) -> dict:
    out: dict = {NOW: set(), CHAIN: set(), LOST: set(), "asks": False, "moves": False}
    _split(node if isinstance(node, list) else [("", node)], out, NOW)
    return out


class Reach:
    """The game's script as names and what each uses, and from it the three classes of an act (when())."""

    def __init__(self, root: Path, parse) -> None:
        body: dict = {}
        for d in (*_FOLLOWED, *STARTED):
            for p in sorted((root / d).rglob("*.txt")):
                for k, v in parse(_GT.read(p)):
                    if isinstance(v, (list, str)) and k != "namespace" and k not in OF_OTHERS:
                        body.setdefault(f"start:{k}" if d in STARTED else k, []).append(("", v))
        self.of = {k: uses(v) for k, v in body.items()}
        # Anything at all that asks, however late it does.
        self.any = self._close({k for k, u in self.of.items() if u["asks"]}, (NOW, CHAIN, LOST))
        self.lost = self._close({k for k, u in self.of.items() if self._loses(u)}, (NOW, CHAIN))
        self.now = self._close({k for k, u in self.of.items() if u["asks"]}, (NOW,))
        fires = self._close(set(self.now), (NOW, CHAIN))
        self.fires = fires
        self.chain = self._close({k for k, u in self.of.items() if not fires.isdisjoint(u[CHAIN])}, (NOW, CHAIN))

    def _loses(self, u: dict) -> bool:
        return u["moves"] or not self.any.isdisjoint(u[LOST])

    def _close(self, found: set, kinds: tuple) -> frozenset:
        users: dict = {}
        for k, u in self.of.items():
            for kind in kinds:
                for x in u[kind]:
                    if x in self.of:
                        users.setdefault(x, []).append(k)
        found, new = set(found), list(found)
        while new:
            for k in users.get(new.pop(), ()):
                if k not in found:
                    found.add(k)
                    new.append(k)
        return frozenset(found)

    def when(self, node: Any) -> frozenset:
        """Which of NOW, CHAIN and LOST the script `node` asks in."""
        u, out = uses(node), set()
        if u["asks"] or not self.now.isdisjoint(u[NOW]):
            out.add(NOW)
        if not self.chain.isdisjoint(u[NOW] | u[CHAIN]) or not self.fires.isdisjoint(u[CHAIN]):
            out.add(CHAIN)
        if self._loses(u) or not self.lost.isdisjoint(u[NOW] | u[CHAIN]):
            out.add(LOST)
        return frozenset(out)


def branch(effect: Any, value: str) -> list:
    """What a decision's effect does for the one option `value` of its list: the blocks not limited to another option
    (`limit = { scope:<value> = yes }`), as the window's list saves its pick."""
    out = []
    for k, v in effect:
        if k in ("if", "else_if") and isinstance(v, list):
            limit = next((x for kk, x in v if kk == "limit"), [])
            picks = [kk[6:] for kk, x in limit if kk.startswith("scope:") and x == "yes"]
            if picks and value not in picks:
                continue
        out.append((k, branch(v, value) if isinstance(v, list) else v))
    return out
