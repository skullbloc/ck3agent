"""Which of the acts closed to the seat come back, by switch. Every one is off unless its variable is exactly "1".

The ruler the seat plays is one the game's AI runs, so a condition of the game's script that asks `is_ai` answers yes of him and
reads what no player is shown. The bridge can have the game take him for a played ruler for one check and one send
(bridge/include/asked_as_played.h); these switches say for which acts. The bridge and this server read the same variables, each its
own process's: where the two differ the act is refused. With all of them off every reply is what it was without this module.

  CK3_BRIDGE_PLAYED_BEFRIEND  befriend_interaction
  CK3_BRIDGE_PLAYED_COURT     court_interaction
  CK3_BRIDGE_PLAYED_SEDUCE    seduce_interaction. Not yet proven in a game: leave it off but for the test that proves it
  CK3_BRIDGE_PLAYED_ACTS      the other interactions, the decisions, wars, orders and answers to events that ask who runs him,
                              and task_find_secrets on a named ruler's court
"""
from __future__ import annotations

import os
from typing import Mapping, Optional

BEFRIEND, COURT, SEDUCE, ACTS = "befriend", "court", "seduce", "acts"
ENV = {BEFRIEND: "CK3_BRIDGE_PLAYED_BEFRIEND", COURT: "CK3_BRIDGE_PLAYED_COURT", SEDUCE: "CK3_BRIDGE_PLAYED_SEDUCE",
       ACTS: "CK3_BRIDGE_PLAYED_ACTS"}
#: The three schemes' menu entries, by the switch each has to itself.
SCHEMES = {"befriend_interaction": BEFRIEND, "court_interaction": COURT, "seduce_interaction": SEDUCE}


def on(word: str, environ: Optional[Mapping[str, str]] = None) -> bool:
    return (os.environ if environ is None else environ).get(ENV[word]) == "1"


def schemes() -> tuple:
    """The menu entries of the three schemes that are open, in the table's order."""
    return tuple(n for n, w in SCHEMES.items() if on(w))


def interaction_on(name: str) -> bool:
    """Is this interaction open here? One of the three by its own switch, any other the bridge asks about by `acts`."""
    return on(SCHEMES.get(name, ACTS))


def any_on() -> bool:
    return any(on(w) for w in ENV)
