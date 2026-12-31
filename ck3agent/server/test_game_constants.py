"""The constants of the game's defines that the bridge or the server has typed out: each one here with its define, its
value and where it is typed, compared with the source always and with the installed game's file where there is one.

A constant that is read from the game's files as it is used (event_prices.title_cost_base, title_or_tier) is not typed and
not here; numbers out of the script files are held by the tests of the rules they belong to (test_empire_land_rule,
test_ally_join_and_loss_price).
"""
from __future__ import annotations

import importlib
import re
from pathlib import Path

import pytest

import seat_events

REPO = Path(__file__).resolve().parents[2]

#: (the define's section and name, its value, where it is typed: a server module's name and what is taken of it, or a header
#: of the bridge and its constant)
CONSTANTS = (
    ("NArmy.REGIMENT_MONTHLY_MAA_REINFORCE_SPEED", 0.1, "game_defines.h", ("kMaaReinforcePercentPerMonth", lambda v: v / 100)),
    ("NMercenary.HIRE_RANGE", 500, "game_defines.h", ("kMercenaryHireRange", float)),
    ("NMercenary.HIRE_RANGE_SAME_CULTURE", 1500, "game_defines.h", ("kMercenaryHireRangeSameCulture", float)),
    ("MAA_PRESTIGE_BUY_COST_MULT", 2, "maa_currency.h", ("kPrestigeBuyCostMult", float)),
    ("BASE_DEFENDER_MORALE", 100, "siege_view.h", ("kBaseDefenderMorale", float)),
    ("DEFENDER_MORALE_PER_FORT_LEVEL", 75, "siege_view.h", ("kMoralePerFortLevel", float)),
    ("BASE_DAILY_MORALE_LOSS", 1, "siege_view.h", ("kBaseDaily", float)),
    ("MIN_DAILY_MORALE_LOSS", 0.5, "siege_view.h", ("kMinDaily", float)),
    ("DAILY_MORALE_LOSS_FROM_RELATIVE_ATTACKER_MEN", 0.01, "siege_view.h", ("kPerMenStack", float)),
    ("RELATIVE_ATTACKER_MEN_STACK_SIZE", 200, "siege_view.h", ("kMenStack", float)),
    ("SIEGE_FORT_THRESHOLD_IMPACT", 0.7, "siege_view.h", ("kTierImpact", float)),
    ("SIEGE_FORT_THRESHOLDS", (4, 6, 11, 16, 31), "siege_view.h", ("kFortThresholds", tuple)),
    ("NArmy.GOLD_COST_PER_SOLDIER", 0.003, "news", lambda m: m.GOLD_COST_PER_SOLDIER),
    ("NArmy.REGIMENT_MAA_CAP_BY_TIER", (0, 1, 2, 3, 4, 5, 6), "maa_rules", lambda m: m.CAP_BY_TIER),
    ("MAA_PRESTIGE_LOW_COST_MULT", 0.7, "redesign", lambda m: m.MAA_PRESTIGE_UPKEEP_MULT),
    ("NMercenary.ALLOWED_DEBT_MONTHS", 24, "redesign", lambda m: m.MERC_DEBT_MONTHS),
    ("NMercenary.LEVY_COST_PER_100_SOLDIERS", 12, "redesign", lambda m: m.MERC_LEVY_PER_100),
    ("FOCUS_ADULT_COOLDOWN_MONTHS", 60, "redesign", lambda m: m.FOCUS_COOLDOWN_MONTHS),
    ("FEMALE_FERTILITY_MULTIPLIER_LIMITS", (45, 40, 35, 30, 25), "redesign",
     lambda m: (m.MARRIAGE_NO_CHILDREN_AGE, 40, 35, 30, 25)),
    ("CREATE_TITLE_PRESTIGE_GAIN", (0, 0, 0, 300, 400, 500, 600), "news",
     lambda m: (0, 0, 0, *(m.CREATE_TITLE_PRESTIGE[k] for k in ("d_", "k_", "e_", "h_")))),
    *(("MALE_ADULT_AGE", 16, mod, lambda m: m.ADULT_AGE) for mod in ("news", "pushed_warnings", "succession_reads", "law_line_reads")),
    *(("FEMALE_ADULT_AGE", 16, mod, lambda m: m.ADULT_AGE) for mod in ("news", "pushed_warnings", "succession_reads", "law_line_reads")),
    ("MALE_ADULT_AGE", 16, "redesign", lambda m: m.ADULT),
    ("STRESS_PER_LEVEL", 100, "ruler_health", lambda m: m.STRESS_PER_LEVEL),
    ("MAX_STRESS_LEVEL", 3, "ruler_health", lambda m: m.MAX_STRESS_LEVEL),
    ("PARTITION_SCORE_PER_OWN_COUNTY", 2, "partition_model", lambda m: m.SCORE_PER_OWN_COUNTY),
    ("PARTITION_SCORE_PER_OTHER_COUNTY", 1, "partition_model", lambda m: m.SCORE_PER_OTHER_COUNTY),
    ("DISCONTENT_THRESHOLD", 100, "faction_letters", lambda m: m.DISCONTENT_THRESHOLD),
    ("MINIMUM_VALUE_FOR_PERSONALITY_DESCRIPTION", 25, "parity_reads", lambda m: m.WORD_MIN),
    ("STRONG_VALUE_FOR_PERSONALITY_DESCRIPTION", 75, "parity_reads", lambda m: m.WORD_STRONG),
    ("MAX_HEIRS_IN_LINE_OF_SUCCESSION_TOOLTIP", 5, "parity_reads", lambda m: m.LINE_SHOWN),
    ("HEALTH_STATE_LEVELS_VALUES", (0, 1, 3, 5, 7), "parity_reads", lambda m: tuple(x for x, _ in m.HEALTH_WORDS)),
    ("HEALTH_VALUE_FORMAT_THRESHOLDS", (-6, -4.5, -3, -1, -0.75, -0.5, -0.25, 0, 0.09, 0.25, 0.5, 0.75, 1, 2), "parity_reads",
     lambda m: tuple(x for x, _ in m.HEALTH_CHANGE_WORDS)),
)
IDS = [f"{name}@{where}" for name, _, where, _ in CONSTANTS]


def _numbers(text: str):
    got = tuple(float(x) for x in re.findall(r"(?<![\w.])-?\d+(?:\.\d+)?", text))
    return got if len(got) != 1 else got[0]


def _typed(where: str, take):
    if not where.endswith(".h"):
        return take(importlib.import_module(where))
    name, shape = take
    src = (REPO / "bridge" / "include" / where).read_text(encoding="utf-8")
    hits = re.findall(rf"constexpr [\w:]+\s+{name}(?:\[\d+\])?\s*=\s*([^;]+);", src)
    assert len(hits) == 1, f"{where}: {name} is written {len(hits)} times"
    return shape(_numbers(hits[0]))


def define(text: str, name: str):
    """A define's number, or its list's numbers; of the section it names. None: the file has none."""
    section, _, key = name.rpartition(".")
    text = re.sub(r"#[^\n]*", "", text)
    if section:
        m = re.search(rf"^{section}\s*=\s*\{{(.*?)^\}}", text, re.S | re.M)
        text = m.group(1) if m else ""
    hits = re.findall(rf"^\s*{key}\s*=\s*(\{{[^{{}}]*\}}|-?[\d.]+)", text, re.M)
    return _numbers(hits[0]) if len(hits) == 1 else None


@pytest.mark.parametrize("name,value,where,take", CONSTANTS, ids=IDS)
def test_typed_as_the_table_says(name, value, where, take):
    assert _typed(where, take) == pytest.approx(value)


@pytest.mark.parametrize("name,value,where,take", CONSTANTS, ids=IDS)
def test_the_table_is_the_installed_games(name, value, where, take):
    root = seat_events.game_dir()
    p = root / "common" / "defines" / "00_defines.txt" if root else None
    if p is None or not p.is_file():
        pytest.skip("no installed game")
    assert define(p.read_text(encoding="utf-8-sig", errors="replace"), name) == pytest.approx(value)


#: Numbers of the game's script values, typed the same way: (file of common/script_values, name, value, module, what of it)
SCRIPT_VALUES = (
    ("00_law_values.txt", "change_succession_law_prestige_base", 500, "redesign", lambda m: m.SUCCESSION_LAW_PRESTIGE),
    ("99_court_chaplain_values.txt", "court_chaplain_fabricate_claim_base", 3, "news", lambda m: m.FABRICATION_BASE_RATE),
)


@pytest.mark.parametrize("file,name,value,where,take", SCRIPT_VALUES, ids=[r[1] for r in SCRIPT_VALUES])
def test_a_script_value_is_the_installed_games(file, name, value, where, take):
    assert _typed(where, take) == pytest.approx(value)
    root = seat_events.game_dir()
    p = root / "common" / "script_values" / file if root else None
    if p is None or not p.is_file():
        pytest.skip("no installed game")
    text = re.sub(r"#[^\n]*", "", p.read_text(encoding="utf-8-sig", errors="replace"))
    m = re.search(rf"^{name}\s*=\s*(?:\{{\s*(?:add|value)\s*=\s*)?(-?[\d.]+)", text, re.M)
    assert m and float(m.group(1)) == pytest.approx(value)


def test_the_reader_of_defines():
    text = "NA = {\n\tX = 0.03 # 5\n\tL = {\n\t\t4\n\t\t6 # not 7\n\t}\n}\nNB = {\n\tX = 3\n\t#Y = 1\n}\n"
    assert define(text, "NA.X") == 0.03 and define(text, "NB.X") == 3 and define(text, "L") == (4, 6)
    assert define(text, "X") is None and define(text, "Y") is None       # two of the name, or a comment, is no reading


def test_no_reply_reckons_with_a_rate_of_its_own():
    """The rate levies come back at has no field, and the 15% the bridge once typed is gone."""
    src = (REPO / "bridge" / "src" / "query_handlers.cpp").read_text(encoding="utf-8")
    assert "reinforcement_rate" not in src and "days_to_full(" in src
