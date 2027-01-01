"""The AI personality axes: THE Python table, and the range the bridge accepts.

Bridge order (the engine's byte order at personality_ptr). It mirrors the
engine-backed part of bridge/include/personality_locks.h
(PERSONALITY_AXIS_NAMES[:PERSONALITY_ENGINE_AXES], PERSONALITY_AXIS_MIN/MAX);
test_steer_tool.py reads that header and checks this table. Every Python reader
imports it from here (steer's validation, through redesign).

The bridge's table has a tenth name, dominance, with no engine byte and no
getter hook (personality.cpp): the game's AI never reads it. It is not an axis
here, so no tool accepts or writes it.
"""

AXES = (
    "honor", "greed", "rationality", "energy", "boldness",
    "zeal", "vengefulness", "compassion", "sociability",
)
AXIS_MIN = -100
AXIS_MAX = 100
#: Not only weights. `gift_value` and `bribe_value` (common/script_values/00_scheme_values.txt) pay a receiver more the
#: greedier he is above 0. And every five years a ruler the AI plays, with greed and boldness both at 0 or above, may be made
#: a conqueror (ai_chance_to_become_conqueror_effect, common/scripted_effects/00_ai_value_effects.txt): 500 gold, 800
#: prestige, titles at a quarter of the price. So greed is never written above this, and every write of other weights holds
#: it here or lower (redesign.steer_impl).
GREED_MAX = -1


#: Names a call may still use for a set of weights this server no longer has
POSTURE_NAMES = ("phase", "posture", "expansion", "rebuild", "succession_trough", "stalled_siege", "fragile_minority",
                 "consolidate")


def personality_refusal(values: dict) -> str | None:
    """Why a dict of axis writes cannot be written, or None when it can.

    THE check for every caller that writes axes (steer's `personality`,
    set_phase's `overrides`): a key that is not an axis, or a value that is not
    an integer from AXIS_MIN to AXIS_MAX, or a greed above GREED_MAX. The bridge ignores an unknown key and
    reports success, so a refusal here is the only place the caller hears of it.
    """
    unknown = sorted(str(k) for k in values if k not in AXES)
    if set(unknown) & set(POSTURE_NAMES):
        return (f"there are no named postures: name each axis and give it a value of your own, from {AXIS_MIN} to "
                f"{AXIS_MAX}; the axes are {', '.join(AXES)}. Nothing was written.")
    if unknown:
        return (f"not a personality axis: {', '.join(unknown)}; the axes are "
                f"{', '.join(AXES)}. Nothing was written.")
    bad = sorted(k for k, v in values.items()
                 if isinstance(v, bool) or not isinstance(v, int)
                 or not AXIS_MIN <= v <= AXIS_MAX)
    if bad:
        return ("axis values are integers from "
                f"{AXIS_MIN} to {AXIS_MAX}; got "
                + ", ".join(f"{k}={values[k]!r}" for k in bad)
                + ". Nothing was written.")
    if values.get("greed", GREED_MAX) > GREED_MAX:
        return (f"greed is written at {GREED_MAX} or below: from 0 up the game gives an AI ruler what a player does not get by "
                "choice. Nothing was written.")
    return None
