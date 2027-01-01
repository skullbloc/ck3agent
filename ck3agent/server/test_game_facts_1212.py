"""What the server states of the game's rules, held against the game's files.

Each test looks a fact up in the files (CK3_GAME_DIR, set by conftest.py to the version of game_facts.FACTS_FOR) and compares
it with the constant, table or sentence the server gives; none repeats the number alone. It holds what no other test holds.
"""
from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path

import pytest

import activities as A
import army_orders as AO
import buildings_read as BR
import cb_labels as CL
import declare_gates as DG
import diarchy as DI
import event_prices as EP
import faction_letters as FL
import faction_threshold as FT
import heir_dynasty as HD
import law_line_reads as LL
import law_reach as LR
import news as N
import order_effects as OE
import partition_forecast as PF
import redesign as R
import ruler_health as RH
import seat_events as SE
import truces as T

GAME = Path(os.environ.get("CK3_GAME_DIR") or "/nonexistent")
pytestmark = pytest.mark.skipif(not (GAME / "common").is_dir(), reason="no game files")


# ── reading the files ───────────────────────────────────────────────────────────

@lru_cache(None)
def blocks(folder: str) -> dict:
    """Every top-level block or value of a folder below the game's root: {name: parsed}; the later of two of one name."""
    out: dict = {}
    for f in sorted((GAME / folder).rglob("*.txt")):
        for k, v in FL._parsed(f):
            if isinstance(k, str) and k:
                out[k] = v
    return out


def flat(v) -> str:
    """A parsed block as one line of words with single spaces."""
    if not isinstance(v, list):
        return str(v)
    return "{ " + " ".join(f"{k} = {flat(x)}" if k else flat(x) for k, x in v) + " }"


@lru_cache(None)
def text(folder: str, name: str) -> str:
    v = blocks(folder).get(name)
    assert v is not None, f"no {name} in {folder}"
    return flat(v)


SV, FX, TR, CB, INT = ("common/script_values", "common/scripted_effects", "common/scripted_triggers", "common/casus_belli_types",
                       "common/character_interactions")


def number(name: str) -> float:
    """A script value that is a plain number."""
    v = blocks(SV)[name]
    v = v[0][1] if isinstance(v, list) and len(v) == 1 and v[0][0] == "value" else v
    assert isinstance(v, str), (name, flat(v))
    return float(v)


@lru_cache(None)
def raw(rel: str) -> str:
    return re.sub(r"#[^\n]*", "", (GAME / rel).read_text(encoding="utf-8-sig", errors="replace"))


def define(name: str, section: str = "") -> str:
    t = raw("common/defines/00_defines.txt")
    if section:
        t = re.search(rf"^{section}\s*=\s*\{{(.*?)^\}}", t, re.S | re.M).group(1)
    m = re.findall(rf"^\s*{name}\s*=\s*(\{{[^{{}}]*\}}|-?[\d.]+)", t, re.M)
    assert len(m) == 1, (name, m)
    return m[0]


def said(sentence: str, *parts: str) -> None:
    for p in parts:
        assert p in sentence, (p, sentence)


# ── activities, armies, mercenaries ─────────────────────────────────────────────

def test_an_activitys_least_price():
    t = text(SV, "standard_activity_base_gold_cost")
    assert f"value = {A.BASE_GOLD} " in t and "multiply = standard_activity_base_cost_scale_value" in t
    era = text(SV, "activity_cost_scale_by_era")
    steps = [float(x) for x in re.findall(r"add = ([\d.]+)", era)]
    assert min(steps) == A.FIRST_ERA and max(steps) == A.FIRST_ERA * 2.5, era
    said(A.base_price(3, "feudal_government")["basis"], "one and a half times", "twice", "two and a half")


def test_an_armys_upkeep():
    m = re.search(r"^@high_maint_mult = ([\d.]+)", raw("common/script_values/00_men_at_arms_values.txt"), re.M)
    said(N.ARMY_UPKEEP_BASIS, f"men-at-arms cost {m.group(1)}x", f"{float(define('GOLD_COST_PER_SOLDIER')):g} gold a man")


def test_what_a_way_over_the_sea_costs():
    said(AO.EMBARK_RULE, f"{define('EMBARK_GOLD_COST_PER_HUNDRED')} for every 100 men",
         f"{float(define('GOLD_COST_MAINTENANCE_MULT')) * 100:g}% dearer", f"after {define('ATTRITION_AFTER_DAYS')} days")


def test_a_mercenary_hire():
    assert float(define("MAA_COST_RATIO", "NMercenary")) == R.MERC_MAA_RATIO and float(define("REALM_SIZE_MULT", "NMercenary")) == R.MERC_REALM_MULT
    assert define("MERCENARY_BASE_LIMIT") == "1"
    said(R.MERC_PRICE_NOTE, "one company at a time", f"in debt by less than {define('ALLOWED_DEBT_MONTHS', 'NMercenary')} months")
    mods = blocks("common/modifiers")
    for tier, name in ((2, "count_modifier"), (3, "duke_modifier"), (4, "king_modifier"), (5, "emperor_modifier"),
                       (6, "hegemon_modifier")):
        assert float(dict(mods[name]).get("mercenary_hire_cost_mult", 0)) == R.MERC_RANK_MULT[tier], name
    eras = blocks("common/culture/eras")
    for e in ("culture_era_high_medieval", "culture_era_late_medieval"):
        assert f"mercenary_hire_cost_mult = {R.MERC_ERA_UP:g}" in flat(eras[e]), e
    assert f"year = {R.MERC_LATE_ERA}" in flat(eras["culture_era_late_medieval"])


# ── claims, wars, truces ────────────────────────────────────────────────────────

def test_a_claim_wars_price():
    t = text(SV, "claim_cb_prestige_cost")
    for tier, price in DG.CB_COST_TABLE["claim_cb"]["by_tier"].items():
        quarter = price * (1 - DG.CB_COST_TABLE["claim_cb"]["pressed_factor"])
        assert (f"tier = tier_{tier} }} add = {{ value = {price} if = {{ limit = {{ scope:attacker = {{ has_strong_claim_on = prev }} }} "
                f"add = -{quarter:g} }}") in t, tier
    x = {k: v for k, v, _why in DG.CLAIM_COST_FACTORS}
    for key, desc in (("defender_child", "CB_COST_DEFENDER_IS_CHILD"), ("attacker_child", "CB_COST_ATTACKER_IS_CHILD"),
                      ("same_dynasty", "CB_COST_SAME_DYNASTY"), ("different_faith", "CB_COST_DIFFERENT_FAITH")):
        assert re.search(rf"value = {x[key]:g} desc = \"?{desc}\b", t), key
    assert N.CHILD_CLAIM_X == x["attacker_child"]
    lower = re.search(r"scope:attacker\.primary_title\.tier > scope:defender\.primary_title\.tier \} multiply = \{ value = ([\d.]+)", t)
    assert float(lower.group(1)) == x["defender_lower_tier"]
    for doctrine, by in DG.GENDER_DOCTRINE_X.items():
        assert doctrine == "none" or (f"doctrine_gender_{doctrine}" in t and {0.75, 1.25} == set(by.values()))


def test_the_rest_of_a_claim_wars_formula_is_named():
    core = text(SV, "common_cb_prestige_cost_multiplier_core") + text(SV, "common_cb_cost_multiplier_core")
    words = " ".join(DG.CLAIM_COST_UNREAD)
    for innovation in ("chronicle_writing", "land_grants", "rightful_ownership"):
        assert re.search(rf"innovation_{innovation} [^=]*\}}.*?add = -0\.1 ", core) and innovation in words
    assert re.search(r"government_is_tribal \} \} multiply = \{ value = 0\.5 ", core) and "a tribal ruler's half price" in words
    said(words, f"a republic as the target (x{1 + number('gdp_attacking_republic_cb_cost_value'):g})")
    legit = text(SV, "claim_cb_cost_multiplier_legitimacy")
    for flag, x in DG.LEGITIMACY_FLAG_X.items():
        assert re.search(rf"has_legitimacy_flag = {flag}_claim_cb_cost \}} multiply = \{{ value = {x:g} ", legit), flag


def test_breaking_a_truce():
    t = text(FX, "on_declared_war")
    loss, level = number("break_truce_prestige_loss"), number("break_truce_prestige_level_loss")
    assert (T.BREAK_PRICE["prestige"], T.BREAK_PRICE["prestige_level"]) == (loss, level)
    said(T.TRUCE_RULE, f"costs {-loss:g} prestige and a prestige level", f"{-loss:g} prestige more in")
    assert re.search(r"NOT = \{ has_perk = flexible_truces_perk \}.*?add_prestige = break_truce_prestige_loss", t)
    assert re.search(r"binding_oaths_harsh_break_penalties.*?add_prestige = break_truce_prestige_loss", t)
    assert re.search(r"tenet_peace_of_god_excommunication_truce.*?add_excommunication_actual_effect = yes", t)
    assert re.search(r"tenet_peace_of_god_same_faith_war_piety_penalty.*?add_piety = medium_piety_loss", t)
    assert "subtract = medium_piety_value" in text(SV, "medium_piety_loss") and f"costs {number('medium_piety_value'):g} piety" in OE.DECLARING[1](3)
    m = flat(blocks("common/modifiers")["broke_truce"])
    opinion = re.search(r"general_opinion = (-?\d+)", m).group(1)
    years = re.search(r"modifier = broke_truce years = (\d+)", t).group(1)
    assert T.BREAK_PRICE["opinion"] == f"{opinion} general opinion for {years} years"


def test_what_the_casus_belli_labels_ask():
    """cb_labels.LABELS `requires`: each innovation, perk, faith or level it names is what the file asks."""
    for cb, (scope, _grants, requires) in CL.LABELS.items():
        body = text(CB, cb)
        for inn in re.findall(r"innovation_\w+", " ".join(requires)):
            assert f"has_innovation = {inn}" in body, (cb, inn)
        if scope in ("county", "duchy") and cb not in ("ducal_conquest_cb",):
            assert f"target_title_tier = {scope}" in body or f"tier = tier_{scope}" in body, (cb, scope)
    assert "has_perk = ducal_conquest_perk" in text(CB, "ducal_conquest_cb")
    said(" ".join(CL.LABELS["duchy_conquest_cb"][2]), "prestige level 3")
    assert "LEVEL = 3" in text(CB, "duchy_conquest_cb")
    said(" ".join(CL.LABELS["minor_religious_war"][2]), "piety level 2")
    assert "LEVEL = 2" in text(CB, "minor_religious_war")
    for cb, (perk, *_rest) in CL.PERK_GATED.items():
        assert f"has_perk = {perk}" in text(CB, cb), cb


def test_what_closes_every_declaration():
    """The notes, the guard words and the activity line: raised armies, debt and an activity close a declaration."""
    t = text(TR, "allows_declaring_war_against_target_trigger")
    for part in ("has_raised_armies = no", "is_in_debt = no", "is_in_activity = no", "is_imprisoned = no", "is_incapable = no"):
        assert part in t, part
    assert "allows_declaring_war_against_target_trigger" in text(INT, "declare_war_interaction")
    said(A.IN_ACTIVITY_BLOCKS, "it blocks declaring war")


def test_the_size_vassalization_takes():
    assert number("vassalize_default_size") == PF.VASSALIZE_DEFAULT_SIZE
    assert number("vassalize_growth_per_innovation") == PF.VASSALIZE_GROWTH_PER_INNOVATION
    t = text(SV, "vassalization_size_limit")
    assert sorted(re.findall(r"has_innovation = (\w+)", t)) == sorted(PF.VASSALIZE_SIZE_INNOVATIONS)


# ── titles, laws ────────────────────────────────────────────────────────────────

def test_the_land_a_title_needs():
    t = text(SV, "create_title_counties_percentage")
    low, high = t.split("tier > = tier_empire")
    for part, tiers, words in ((low, (3, 4), "15, 20 or 25"), (high, (5, 6), "5, 10 or 15")):
        base = float(re.search(r"add = \{ value = ([\d.]+) desc = \"?CREATE_TITLE_PERCENTAGE_BASE", part).group(1))
        for tier in tiers:
            _strict, num, den = R.GAME_DEJURE_SHARE[tier]
            assert num / den == base, tier
        off = [round(-float(x) * 100) for x in re.findall(r"value = (-0\.\d+)", part)]
        assert f"{off[0]}, {off[1]} or {off[2]}" == words
    said(R.MINT_DEJURE_RULE, "15, 20 or 25 points less", "for an empire 5, 10 or 15")


def laws_carrying(flag: str) -> set:
    """Every realm law that carries a flag: by its own block, or in a cumulative group from a lower level's."""
    groups, laws, out = blocks("common/law_groups"), blocks("common/laws"), set()
    level: dict = {}
    for name, body in laws.items():
        if not isinstance(body, list) or not any(k == "law_group_type" for k, _ in body):
            continue
        group = dict(body)["law_group_type"]
        own = ("flag", flag) in body or ("flag", f'"{flag}"') in body
        if "cumulative = yes" in flat(groups.get(group, [])):
            level[group] = level.get(group, False) or own
            own = level[group]
        if own:
            out.add(name)
    return out


def test_the_laws_that_open_an_heir_and_a_revocation():
    assert laws_carrying("can_designate_heirs") == set(R.DESIGNATE_HEIR_LAWS)
    got = laws_carrying("title_revocation_allowed")
    assert got == {x for x in R.REVOKE_TITLE_LAWS if x not in R.ADMINISTRATIVE_REALM_LAWS or x in got}
    assert "government_has_mechanic = administrative" in text(INT, "revoke_title_interaction")


def test_the_laws_of_succession():
    laws = blocks("common/laws")
    trig = blocks(TR)
    for law, row in LR.SUCC_LAWS.items():
        assert law in laws, law
        if row["innovation"]:
            seen, todo = "", [flat(laws[law])]
            while todo:                                          # through the triggers it calls
                t = todo.pop()
                seen += t
                todo += [flat(trig[n]) for n in set(re.findall(r"(\w+_trigger) = yes", t))
                         if n in trig and flat(trig[n]) not in seen and n.startswith("can_")]
            assert f"has_innovation = {row['innovation']}" in seen, law
    def level_with(group, flag):
        return min(int(n.rsplit("_", 1)[1]) for n in laws if re.fullmatch(rf"{group}_\d", n) and f"flag = {flag}" in flat(laws[n]).replace('"', ""))
    can = {"partition": "can_change_partition_succession_laws", "succession": "can_change_succession_laws"}
    for (gov, what), (group, level) in LR.PASS_LEVEL.items():
        levels = [level_with(group, f) for f in ({can[what], can["succession"]} if gov == "feudal" and what == "succession"
                                                 else {can["succession"]} if gov == "tribal" else {can[what]})]
        assert min(levels) == level, (gov, what)
    known = (f"{'|'.join(map(re.escape, LR.OTHER_GOVERNMENT_LAWS))}")
    for name, body in laws.items():                              # a law only another government holds is never taken for a feudal one
        if isinstance(body, list) and "law_group_type" in dict(body) and re.match(known, name):
            assert name not in LR.SUCC_LAWS, name


def test_what_crown_authority_costs():
    t = text(SV, "increase_crown_authority_prestige_cost")
    assert number("increase_crown_authority_prestige_base") == EP.CROWN_AUTHORITY_BASE and "increase_crown_authority_prestige_base" in t
    s = text(SV, "subrealm_size_modifier")
    assert f"every_sub_realm_county = {{ add = {EP.CROWN_AUTHORITY_PER_COUNTY} }}" in s and f"max = {EP.CROWN_AUTHORITY_REALM_MAX} " in s
    assert t.count("multiply = learning_law_cost_modifier") == 2
    assert text(SV, "learning_law_cost_modifier") == (f"{{ value = 0 subtract = learning add = {EP.LAW_LEARNING_PIVOT} "
                                                      f"divide = {EP.LAW_LEARNING_DIV} min = {EP.LAW_LEARNING_FLOOR} }}")
    laws = blocks("common/laws")
    import faction_war_read as FW
    for level, inn in FW.CA_INNOVATION.items():
        law = flat(laws[f"crown_authority_{level}"])
        names = set(re.findall(r"(\w+_trigger) = yes", law))
        law += "".join(flat(blocks(TR)[n]) for n in names if n in blocks(TR))
        assert inn in law, level
    years = re.search(r"^@crown_authority_cooldown_years\s*=\s*(\d+)", raw("common/laws/00_realm_laws.txt"), re.M).group(1)
    assert FW.CA_COOLDOWN.startswith(f"{years} years")


def test_what_naming_an_heir_costs():
    assert number("designate_heir_cost") == R.DESIGNATE_HEIR_PRESTIGE_COST
    assert number("designate_heir_admin_prestige_cost") == R.DESIGNATE_HEIR_ADMIN_PRESTIGE_COST
    assert number("designate_heir_admin_influence_cost") == R.DESIGNATE_HEIR_ADMIN_INFLUENCE_COST


# ── heirs, marriage, vows ───────────────────────────────────────────────────────

def test_the_traits_that_close_a_line_and_a_marriage():
    traits = blocks("common/traits")
    bars = {k for k, v in traits.items() if isinstance(v, list) and any(a == "inheritance_blocker" for a, _ in v)}
    assert bars == set(LL.INHERITANCE_BLOCKING_TRAITS)
    assert {k for k, v in traits.items() if isinstance(v, list) and ("flag", "can_not_marry") in v} == set(R.CAN_NOT_MARRY_TRAITS)


def test_who_may_ask_for_vows():
    t = text(INT, "take_vows_interaction")
    assert re.search(r"is_shown = \{ scope:puppet_or_actor \? = \{ faith \? = \{ religious_head \? = scope:puppet_or_actor NOT = \{ any_faith_holy_order", t)
    assert "pam_oblate_patron_modifier } } multiply = 0.5" in text(SV, "ask_to_take_vows_piety_cost")
    price = text(SV, "ask_to_take_vows_piety_cost")
    assert "medium_piety_value" in price and "major_piety_value" in price
    assert number("medium_piety_value") + number("major_piety_value") == PF.VOWS_PIETY_CHILD
    said(PF.VOWS_SOURCE, f"piety {PF.VOWS_PIETY_CHILD} for your child", "only for the head of your own faith")
    said(" ".join(map(str, HD.LEVERS_OTHER_DYNASTY)), f"{PF.VOWS_PIETY_CHILD} piety")
    assert "take_monastic_vows_interaction" in blocks(INT)


def test_what_disinheriting_a_landed_child_adds():
    cost = flat(dict(blocks(INT)["disinherit_interaction"])["cost"])
    landed = r"is_landed_or_landless_administrative_or_theocratic = yes \} \} add = "
    assert re.search(r"prestige = \{ value = \{ add = medium_prestige_value .*?" + landed + "massive_prestige_value", cost)
    assert re.search(r"renown = .*?medium_dynasty_prestige_value .*?" + landed + r"scope:puppet_or_actor\.dynasty\.major_dynasty_prestige_value", cost)
    assert R.DISINHERIT_LANDED["prestige"] == number("medium_prestige_value") + number("massive_prestige_value")
    said(R.GRANT_PRICE_NOTE, f"+{number('massive_prestige_value'):g} prestige", "+150 renown x the era factor")


def test_a_divorce_and_a_sway():
    said(R.DIVORCE_RULE, f"{number('divorce_cost'):g} ")
    sway = text("common/schemes", "sway")
    assert (f"limit = {{ is_ai = yes }} scope:target = {{ OR = {{ opinion = {{ target = scope:owner value < = {R.SWAY_OPINION_MAX} }} "
            "AND = { is_vassal_of = scope:owner is_a_faction_member = yes }") in sway
    said(R.SWAY_AI_RULE, f"opinion of him is {R.SWAY_OPINION_MAX} or lower")


def test_the_wait_after_a_scheme():
    schemes = blocks("common/schemes")
    for kind, wait in R.SCHEME_COOLDOWNS.items():
        body = dict(schemes[kind])
        got = body.get("cooldown")
        assert (wait is None) == (got is None), kind
        if wait:
            n, unit = wait.split()
            assert flat(got) == f"{{ {unit} = {n} }}", kind


def test_the_focus_the_physician_and_stress():
    f = text("common/focuses", RH.MEDICINE_FOCUS)
    assert f"health = {RH.MEDICINE_HEALTH}" in f and "learning = 1" in f
    p = text("common/court_positions/types", "court_physician_court_position")
    assert tuple(int(x) for x in re.findall(r"epidemic_resistance = (\d+)", p.split("scaling_employer_modifiers")[1])[:5]) == \
        RH.PHYSICIAN_EPIDEMIC_RESISTANCE
    traits = blocks("common/traits")
    assert {k for k, v in traits.items() if isinstance(v, list) and ("category", "health") in v} == set(RH.HEALTH_TRAITS)
    d = blocks("common/decisions")
    assert {k for k in d if k.startswith("stress_loss_") and k.endswith("_decision")} == set(RH.STRESS_DECISIONS)
    for name, trait in RH.STRESS_DECISIONS.items():
        t = flat(d[name])
        assert f"has_trait = {trait}" in t and f"cooldown = {{ days = {RH.STRESS_DECISION_COOLDOWN_DAYS} }}" in t, name


# ── the Church ──────────────────────────────────────────────────────────────────

def test_the_head_of_faiths_gold():
    t = text(SV, "hof_ask_for_gold_request_value")
    assert "max = hof_ask_for_gold_cleric_capacity_value min = medium_gold_min_value" in t
    assert "value = monthly_character_income multiply = major_income_multiplier_value" in text(SV, "head_of_faith_gold_value")
    assert text(SV, "hof_ask_for_gold_cleric_capacity_value").endswith("multiply = 0.5 }")
    assert (R.HOF_GOLD_MONTHS, R.HOF_GOLD_MIN) == (number("major_income_multiplier_value"), number("medium_gold_min_value"))
    said(N.HOF_GOLD_BASIS, f"{R.HOF_GOLD_MONTHS} months of the asker's income", f"at least {R.HOF_GOLD_MIN}, at most 375, 500, 750 or 1500", "at most half of what he holds")
    assert number("major_piety_value") == R.HOF_GOLD_PIETY == N.HOF_GOLD_PIETY_LOSS
    assert "max = major_gold_max_value }" in text(SV, "head_of_faith_gold_value")
    cap = text(SV, "major_gold_max_value")
    by_era = [float(x) for x in re.findall(r"multiply = ([\d.]+)", cap)]          # late, high, early medieval, else tribal
    assert tuple(sorted(number("major_gold_max_value_static") * m for m in by_era)) == N.HOF_GOLD_CAPS, by_era
    assert R.hof_gold_lever({"monthly_income": 60.0, "piety": 300})["gold"] == 375
    assert R.hof_gold_lever({"monthly_income": 60.0, "piety": 300})["gold_in_a_later_era"] == 720
    assert "gold_in_a_later_era" not in R.hof_gold_lever({"monthly_income": 7.0, "piety": 300})


def test_what_keeps_a_ruler_from_declaring_as_busy_is_the_game_s_own_question():
    h = (Path(__file__).resolve().parents[2] / "bridge/include/script_templates.h").read_text()
    why = h[h.index("kDeclareWhy[] = {"):]
    assert '#ifdef CK3_TARGET_1_21_2\n    {"IN_ACTIVITY", "is_in_activity = yes"},' in why
    t = " ".join(re.sub(r"#.*", "", (GAME / "common/scripted_triggers/00_war_and_peace_triggers.txt").read_text(encoding="utf-8-sig")).split())
    assert "is_in_activity = no" in t


# ── factions, regents, buildings, modifiers ─────────────────────────────────────

def test_a_factions_threshold():
    t = text("common/scripted_modifiers", "dynamic_power_threshold_scripted_modifier")
    offs = {-int(x) for x in re.findall(r"add = (-\d+)", t)}
    assert {FT.AT_WAR, FT.OVER_ITS_OWN, FT.PRESENT} <= offs, offs
    f = blocks("common/factions")
    for kind in FT.LOWERED_BY:
        body = flat(dict(f[kind])["power_threshold"])
        assert f"add = {FT.HARD_RULE_ADDS} faction_target = {{ has_perk = {FT.HARD_RULE_PERK} }}" in body, kind
        assert set(re.findall(r"FACTION_TYPE\d = (\w+)", body)) == set(FT.LOWERED_BY[kind]), kind
    assert set(FL.WANTS) <= set(f)


def test_the_regency_interactions():
    i = blocks(INT)
    for name in DI.DEBUG_ONLY:
        assert "debug_only = yes" in flat(i[name]), name
    types = "".join(flat(v) for v in blocks("common/diarchies/diarchy_types").values())
    for name in DI.DISMISS:
        assert name in i and f"end_interaction = {name}" in types, name
    for gift in DI.PARTING_GIFTS:
        assert f"flag = {gift}" in flat(i[DI.DISMISS_ENTRENCHED]), gift


def test_the_backdrops_that_are_no_buildings():
    assert {k for k, v in blocks("common/buildings").items() if isinstance(v, list) and ("is_graphical_background", "yes") in v} == \
        set(BR.BACKDROPS)


def test_what_a_vow_of_poverty_costs():
    m = blocks("common/modifiers")
    for name, (decision, words) in R.INCOME_MODIFIERS.items():
        x = float(dict(m[name])["monthly_income_mult"])
        assert words == f"monthly income {x * 100:g}%" and decision in blocks("common/decisions")


def test_the_years_that_scale_an_events_gold():
    t = text(SV, "major_gold_max_value")
    xs = sorted(float(x) for x in re.findall(r"multiply = ([\d.]+)", t))
    said(EP.GOLD_VALUE_UNREAD, f"x{xs[0]:g} to x{xs[-1]:g}")


def test_the_effects_that_move_gold():
    """Every effect an event names that adds, takes or pays gold or a treasury's is one the option reader knows."""
    seen = set()
    for f in (GAME / "events").rglob("*.txt"):
        seen |= set(re.findall(r"\b((?:add|pay|remove)_(?:\w+_)?(?:gold|treasury)(?:_or_gold|_to_gold|_to_treasury)?) = ",
                               f.read_text(encoding="utf-8-sig", errors="replace")))
    assert "add_gold" in seen and seen <= EP.GOLD_EFFECTS, seen - EP.GOLD_EFFECTS


def test_what_a_regent_and_a_court_type_change():
    held = {k for k, v in blocks(INT).items() if isinstance(v, list) and "cannot_take_overt_hostile_actions_against_diarch.tt" in flat(v)}
    for word in re.findall(r"[a-z_]+(?=,| and the other)", DI.BLOCKS.split("(")[0]):
        assert any(k.startswith(word) for k in held), (word, held)
    for name, body in blocks("common/court_types").items():
        if isinstance(body, list) and "cost" in dict(body):
            assert SE.court_type_price(name)["prestige"] == float(re.search(r"prestige = \{ add = (\d+)", flat(body)).group(1)), name


# ── the names ───────────────────────────────────────────────────────────────────

#: words of the toolkit's own that are shaped like the game's
OWN_WORDS = frozenset("""
asks_perk cannot_afford_decision closed_cb closed_decision closed_interaction do_send_interaction do_unlock_perk hidden_decision
if_by_the_decision innovation_count innovation_known innovation_progress is_direct_dispatch_interaction keys_only_with_set_decision
keys_would_narrow_every_decision maybe_not_tribal_government missing_actor_target_or_interaction not_tribal_government other_government
precheck_by_cb query_interaction rank_modifier ready_to_declare_by_cb realm_cb send_decision send_interaction take_decision
target_government title_required_for_cb unknown_decision unlock_perk your_government
""".split())
#: names no reply states: an effect of the script that no file uses now, and words that action_selector, personality_nudge and the
#: agent's dry run match on, which the game never had
UNUSED = frozenset("""
add_realm_modifier abdicate_interaction rest_interaction stop_scheme_interaction take_vow_interaction murder_interaction hold_feast_decision
""".split())
NAME = re.compile(r"\b(?:[a-z][a-z0-9_]*_(?:perk|interaction|decision|cb|modifier|government|succession_law)|"
                  r"(?:innovation|doctrine|tenet)_[a-z0-9_]+)\b")


@lru_cache(None)
def every_word() -> frozenset:
    out: set = set()
    for d in ("common", "events"):
        for f in (GAME / d).rglob("*.txt"):
            out |= set(re.findall(r"[A-Za-z_]\w*", f.read_text(encoding="utf-8-sig", errors="replace")))
    return frozenset(out)


def test_every_name_of_the_games_that_the_server_types_is_in_its_files():
    here = Path(__file__).resolve().parent
    bad: dict = {}
    for f in [*here.glob("*.py"), here / "notes.json", here / "order_effects.json"]:
        if f.name.startswith("test_") or f.name in ("conftest.py", "ai_terms.py"):
            continue
        for w in set(NAME.findall(f.read_text(encoding="utf-8"))) - OWN_WORDS - UNUSED - every_word():
            bad.setdefault(w, []).append(f.name)
    assert not bad, bad
