#!/usr/bin/env python3
"""The lists of ck3agent/server/ai_terms.py that follow from the game's files, found in them.

    python3 scripts/gen_ai_term_lists.py --game <install>/game            print them, as Python and as C++
    python3 scripts/gen_ai_term_lists.py --game <install>/game --check    compare them with ai_terms.py and the bridge's headers

A decision or a casus belli that asks whether its ruler is one the game's AI runs, and that is on none of the lists read by
hand (OPEN_DECISIONS, OPEN_CBS, PLAYER_TERM_CBS, EASIER_CBS), comes out on a closed one. --check exits 1 on any difference.
"""
from __future__ import annotations

import argparse
import re
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ck3agent" / "server"))
import ai_terms as A  # noqa: E402
import faction_letters as F  # noqa: E402
import game_text  # noqa: E402
import played_reach as P  # noqa: E402

#: Read, and nothing easier for the ruler who declares: the hard-difficulty rules, and what the game asks of an AI attacker alone.
NEUTRAL_TERMS = frozenset("""
common_cb_cost_multiplier_core neighboring_county_or_viking_conquest_trigger can_use_viking_invasion_cbs_trigger
can_use_viking_invasion_cbs_dlc_trigger ai_aggressive_cb_constraints ai_land_expansion_cb_constraints
ai_naval_expansion_cb_constraints
""".split())
#: Read, what a war sets off at once and asks it in: messages to players, achievements, an AI's opinion of a rival, or a question
#: about someone other than the ruler who declares (a vassal, a house's head, the clergyman who called for the war).
NEUTRAL_EFFECTS = frozenset("""
add_truce_white_peace_effect change_house_relation_feud_score_effect house_feud_start_effect create_noble_family_effect
progress_towards_rival_effect add_achievement_flag_effect add_achievement_global_variable_effect
on_victory_claim_ceremonial_liege_effects gdp_merchant_ai_logic_valid_trigger pam_notify_holy_war_instigator_effect_win
pam_notify_claim_war_instigator_effect_win gg_invalidation_missing_leader_message_effect
add_hook_from_temp_de_jure_liege_to_attacker gdp_trade_league_enforce_monopoly_effect
pam_investiture_conflict_apply_forced_stance_effect tgp_join_house_bloc_effect special_invasion_cb_seize_land_trigger
launch_hungarian_migration_scripted_effect
""".split())
#: A decision that is several, by the choice made in its window: each choice is judged for itself.
BY_CHOICE = ("recruit_court_position_decision",)
TERMS = ("is_shown", "is_valid", "is_valid_showing_failures_only", "cost", "minimum_cost", "cooldown")


def _blocks(root: Path, folder: str) -> dict:
    return {k: v for p in sorted((root / "common" / folder).rglob("*.txt")) for k, v in F.parse(game_text.read(p))
            if isinstance(v, list)}


def _says(body: list, block: str, *rows: tuple) -> bool:
    return any(k == block and isinstance(v, list) and any(r in v for r in rows) for k, v in body)


def _kind(when: frozenset) -> str:
    return "STAY_CLOSED_DECISIONS" if P.LOST in when else "LATER_DECISIONS" if P.CHAIN in when else "PLAYED_DECISIONS"


def _choices(reach: P.Reach, body: list) -> tuple:
    """(its class with the choices that lead where the bridge does not follow left out, those choices)."""
    d = dict(body)
    items = [dict(v)["value"] for k, v in d["widget"] if k == "item"]
    when = {c: reach.when(P.branch(d["effect"], c)) for c in items}
    lost = frozenset(c for c, w in when.items() if P.LOST in w)
    rest = frozenset().union(*(w for c, w in when.items() if c not in lost), reach.when([r for r in body if r[0] in TERMS]))
    return _kind(rest), lost


def decisions(root: Path, reach: P.Reach) -> dict:
    out: dict = {k: set() for k in ("PLAYED_DECISIONS", "LATER_DECISIONS", "STAY_CLOSED_DECISIONS", "NEVER_DECISIONS",
                                    "UNSHOWN_DECISIONS")}
    out["CLOSED_CHOICES"] = {}
    for name, body in _blocks(root, "decisions").items():
        when = reach.when(body)
        only_ai = _says(body, "is_shown", ("is_ai", "yes")) or _says(body, "is_valid", ("is_ai", "yes"))
        if name in A.OPEN_DECISIONS:
            continue
        if name in BY_CHOICE:
            kind, lost = _choices(reach, body)
            out[kind].add(name)
            out["CLOSED_CHOICES"][name] = lost
        elif only_ai:
            out["STAY_CLOSED_DECISIONS"].add(name)
        elif when:
            out[_kind(when)].add(name)
        elif _says(body, "ai_potential", ("always", "no")):
            out["NEVER_DECISIONS"].add(name)
        elif _says(body, "is_shown", ("always", "no"), ("debug_only", "yes")):
            out["UNSHOWN_DECISIONS"].add(name)
    return out


def _asking(reach: P.Reach, neutral: frozenset) -> set:
    """The names that ask in the same moment, but by way of `neutral`."""
    found = {k for k, u in reach.of.items() if u["asks"]} - neutral
    while True:
        more = {k for k, u in reach.of.items() if k not in found and k not in neutral and not found.isdisjoint(u[P.NOW])}
        if not more:
            return found
        found |= more


def casus_belli(root: Path, reach: P.Reach) -> dict:
    groups = {g for g, b in _blocks(root, "casus_belli_groups").items() if ("can_only_start_via_script", "yes") in b} | {"debug"}
    terms, effects = _asking(reach, NEUTRAL_TERMS), _asking(reach, NEUTRAL_TERMS | NEUTRAL_EFFECTS)
    out: dict = {"UNREAD_CBS": set(), "SCRIPT_CBS": set()}
    by_hand = A.EASIER_CBS | A.PLAYER_TERM_CBS | set(A.OPEN_CBS)
    for name, body in _blocks(root, "casus_belli_types").items():
        if name in by_hand:
            continue
        if any(k == "group" and v in groups for k, v in body):
            out["SCRIPT_CBS"].add(name)
            continue
        for k, v in body:
            if re.search(r"^ai_|desc|name|icon", k) or not isinstance(v, list):
                continue
            u = P.uses(v)
            if u["asks"] or not u[P.NOW].isdisjoint(effects if k.startswith("on_") else terms):
                out["UNREAD_CBS"].add(name)
    return out


def lists(root: Path) -> dict:
    reach = P.Reach(root, F.parse)
    return {**decisions(root, reach), **casus_belli(root, reach)}


#: The bridge's tables of the same names: (header, table) of each list, UNREAD_CBS with the ones read (EASIER_CBS).
HEADERS = {"PLAYED_DECISIONS": ("played_acts.h", "kPlayedDecisions"), "LATER_DECISIONS": ("played_acts.h", "kLaterDecisions"),
           "UNREAD_CBS": ("script_templates.h", "kAiTermCbs"), "SCRIPT_CBS": ("script_templates.h", "kScriptOnlyCbs")}


def _in_header(header: str, table: str) -> set:
    text = (ROOT / "bridge" / "include" / header).read_text(encoding="utf-8")
    body = text[text.index(table + "[] = {"):]
    return set(re.findall(r'"(\w+)"', body[:body.index("};")]))


def differences(found: dict) -> list:
    out = []
    for name, want in found.items():
        have = getattr(A, name)
        if have != want:
            out.append(f"ai_terms.{name}: " + (f"{want}" if isinstance(want, dict) else
                                               f"missing {sorted(want - have)}, too many {sorted(have - want)}"))
        if name in HEADERS:
            want, have = want | (A.EASIER_CBS if name == "UNREAD_CBS" else set()), _in_header(*HEADERS[name])
            if have != want:
                out.append(f"{'/'.join(HEADERS[name])}: missing {sorted(want - have)}, too many {sorted(have - want)}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--game", required=True, type=Path)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if not (a.game / "common" / "decisions").is_dir():
        print(f"no game files at {a.game}")
        return 2
    found = lists(a.game)
    if a.check:
        bad = differences(found)
        print("\n".join(bad) or "every list agrees with the files: " + ", ".join(f"{k} {len(v)}" for k, v in found.items()))
        return 1 if bad else 0

    def wrap(words, width=118, indent=""):
        return textwrap.fill(" ".join(words), width, initial_indent=indent, subsequent_indent=indent, break_on_hyphens=False)
    for name, names in found.items():
        if isinstance(names, dict):
            print(f"{name} = " + repr({k: sorted(v) for k, v in names.items()}) + "\n")
            continue
        print(f'{name} = frozenset("""\n{wrap(sorted(names))}\n""".split())\n')
        if name in HEADERS:
            quoted = sorted(names | (A.EASIER_CBS if name == "UNREAD_CBS" else set()))
            print(f"// {HEADERS[name][0]} {HEADERS[name][1]}\n" + wrap([f'"{n}",' for n in quoted], 118, "    ") + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
