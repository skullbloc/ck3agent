"""Acts whose terms the game's files make easier for a ruler its AI runs than for a player.

The seat's ruler is one the game's AI runs (`is_ai = yes`), so a condition written for players only is passed over for him
and a price cut for AI rulers is his. An act where that makes the difference is closed here, or goes out only while the bridge
has the game take him for a played ruler (the PLAYED and LATER lists): the seat gets no yes a player would not get. An act whose terms are the same or harder for such a ruler stays open. Every decision and every casus belli
of the game (game_facts.FACTS_FOR) whose terms, or what follows from it, read `is_ai` is on one of these lists. The lists
marked "generated" are printed by scripts/gen_ai_term_lists.py from the game's files; the others are read by hand.
test_ai_terms.py finds them all again in the files and reds on one that is on none.
"""
from __future__ import annotations

import re
from typing import Any

import reopened

#: common/decisions: those whose terms the files make easier for an AI ruler, or whose effect or its events ask who runs
#: him (CLOSED_DECISIONS below), by what the bridge can do about it (generated: played_reach.py sorts them). With the
#: switch CK3_BRIDGE_PLAYED_ACTS (reopened.py) the bridge has the game take
#: him for a played ruler while it checks the decision and carries it out, and that settles these. Where it cannot (Windows,
#: or its hook missing) it refuses them itself (played_acts.h keeps the same two lists).
PLAYED_DECISIONS = frozenset("""
accept_cannibalism_decision adopt_steppe_administration assimilate_local_traditions_decision
assimilate_to_mandala_decision avenge_the_battle_of_nahrawan_decision avenge_the_battle_of_tours_decision
become_guelph_ghibelline_leader_decision become_merchant_decision call_for_confederation_decision
change_election_candidacy_status_decision change_guelph_ghibelline_phase_decision
change_guelph_ghibelline_side_decision change_state_faith commission_icon_decision confederation_kingdom_decision
convert_clan_to_feudalism_through_liege_decision convert_feudalism_to_clan_through_liege_decision
convert_to_administrative_decision convert_to_confucianism convert_to_feudalism_from_republic_decision
convert_to_feudalism_liege_converted_decision convert_to_taoism convert_whole_realm_to_feudalism_decision
convert_whole_realm_to_feudalism_west_african_pagan_decision create_armenian_empire_decision
create_cadet_branch_decision create_hof_decision create_holy_order_decision create_holy_order_monastic_decision
create_outremer_empire_decision decision_restore_carantania defenders_of_highgod_decision destroy_the_magi_decision
elevate_mann_and_the_isles_decision embrace_english_culture_decision embrace_heresy_decision
empower_sicilian_parliament_decision enact_a_bull_decision encourage_confession_of_false_conversions_decision
establish_bactrian_supremacy_decision exoticise_a_grand_hall_decision expand_the_steppe_decision
expunge_latin_dominion_decision favor_dynastic_cycle_era_decision favor_movement_decision
favored_movement_consults_heaven_decision favour_skilled_outsiders_decision forge_the_jomsvikings_decision
form_brunei_empire_decision form_dai_viet_empire_decision form_majapahit_empire_decision form_portugal_decision
form_ryukyu_empire_decision form_the_kingdom_of_aragon_decision formalise_the_daneland_decision
foster_integration_decision found_capital_of_the_rus_decision found_empire_decision
found_empire_of_beth_nahrain_decision found_kingdom_toledo_decision found_the_empire_of_hindustan_decision
found_the_hanseatic_league_decision found_witch_coven_decision fp3_promote_persian_scripture_decision
gdp_adopt_republic_government_decision gdp_adopt_republican_ways_decision gdp_proscription_approval_decree_decision
gdp_republic_clear_great_plaza_decision gdp_republic_recruit_talent_decision gdp_repudiate_usurious_loan_decision
gdp_restore_roman_republic_decision gdp_sponsor_merchant_company_decision gdp_venetian_supremacy_decision
ghibelline_victory_decision go_fishing_decision guelph_victory_decision hasan_found_the_assassins
house_head_consults_heaven_decision inherit_ancestral_trait_decision introduce_a_new_fashion_at_court_decision
invite_religious_exiles_decision isolate_family_decision jewish_restore_high_priesthood_decision
leave_lombard_league_decision legendary_pacifism_spread legitimize_latin_dominion_decision
mandala_adopt_clan_government_decision mend_the_great_schism_decision merge_aquitaine_decision
mpo_call_for_merchants_decision mpo_establish_paiza_system_decision negotiate_the_danelaw_integrate_duchies_decision
pam_canonize_saint_decision pam_cause_great_schism_decision pam_choose_consecration_site_decision
pam_convert_theocracy_to_feudal_decision pam_convert_to_theocracy_decision pam_decision_last_rites
pam_establish_theocratic_dynasty_decision pam_evangelize_personal_tenet_decision pam_extract_relic_decision
pam_invite_syncretic_exiles_decision pam_kowtow_to_pope_decision pam_levy_the_tithes_decision
pam_mend_great_schism_decision pam_monastic_order_new_movement_decision pam_persecute_tenet_decision
pam_renounce_papal_candidacy_decision pam_secure_pilgrim_routes_decision pam_seize_capital_clerical_region_decision
pick_a_guelph_ghibelline_side_decision pure_land_shed_sin_decision push_heresy_as_state_faith
recreate_byzantine_empire_decision recruit_from_nomadic_capital_decision renounce_antipope_decision
restore_holy_roman_empire_decision retake_eastern_provinces_decision return_rome_decision
secure_high_kingdom_north_sea_decision secure_iberian_foothold_decision seize_mandala_capital_decision
set_de_jure_capital_decision settle_people_decision settle_the_steppe_decision
situation_dynastic_cycle_claim_mandate_decision step_away_from_the_steppe_decision stewardship_oath_1_decision
stewardship_oath_2_decision stress_loss_irritable_decision stress_loss_reclusive_decision
struggle_iberia_ending_compromise_decision struggle_iberia_ending_conciliation_decision
struggle_iberia_ending_hostility_decision struggle_persia_ending_assertion_decision
struggle_persia_ending_foundation_decision struggle_persia_ending_rekindle_iran_decision
summon_fair_courtiers_decision tgp_choose_career_path_decision tgp_command_family_to_take_exams_decision
tgp_divine_reincarnation_decision tgp_japan_become_shogun_decision tgp_japan_emperor_restoration_decision
tgp_japan_establish_house_fief_decision tgp_japan_establish_soryo_manor_decision tgp_japan_imperial_branch_decision
tgp_korea_unify_goryeo_decision tgp_minister_recruit_courtiers_decision tgp_tea_ceremony_decision
unify_burgundy_kingdom_decision unify_italian_empire_decision unify_region_decision unite_africa_decision
unite_the_slavs_decision unite_the_western_slavs_decision unity_search_for_administrators_decision
visit_genizah_decision zealous_missionary_prep_decision
""".split())
#: These set off events that come days later and ask it again: the bridge has them answered as played too, in a second way.
LATER_DECISIONS = frozenset("""
abuse_charter_authority_decision accuse_krstjani_of_heresy_decision ask_western_help_decision author_book_decision
benevolent_charter_authority_decision commit_suicide_decision consecrate_kingdom_decision
create_cossack_kingdom_decision escape_from_prison_decision extort_subjects_decision
favour_the_countryside_basques_decision fp3_embellish_capital_decision fp3_play_with_buzina_decision
gather_provisions_decision golden_age_jewish_science_in_iberia_decision hold_triumph_decision
invite_claimants_decision invite_knights_decision invite_merchants_decision knight_errant_decision
mpo_abuse_authority_paiza_decision mpo_decision_introduce_heir mpo_gok_world_conquest_decision pet_dog_decision
recruit_court_position_decision restore_carthage_decision seek_aid_of_the_spirits_decision
spread_theravada_faith_decision stress_loss_athletic_decision stress_loss_flagellant_decision
stress_loss_rakish_decision study_commander_trait_decision tgp_japan_restore_japanese_government_decision
train_for_tournament_decision tribal_challenge_ruler_decision zealous_missionary_start_decision
""".split())
#: These start what the bridge does not follow (a war, a scheme, a story, an interaction, an on_action put off), move the
#: player to another ruler, or are the game's own AI's only (ai_enshrine_artifact_decision). They stay closed (generated).
STAY_CLOSED_DECISIONS = frozenset("""
admin_confirmation_decision adopt_a_kennel_dog adopt_puppy_decision ai_enshrine_artifact_decision
ai_movement_petition_change_laws_decision ai_remove_capital_household_decision ai_remove_capital_villages_decision
ai_remove_enshrined_artifact_decision become_conqueror_decision become_landless_adventurer_decision
borrow_from_holy_order_decision council_of_toledo_decision craft_artifact_decision declare_antipope_decision
declare_yourself_antipope_decision diarch_attempt_to_overthrow_liege dismantle_byz_pretender_decision
dismantle_holy_pretender_decision dismantle_papacy_decision easteregg_thea_claim_breda evangelize_the_slavs_decision
form_lombard_league_decision gdp_improve_trade_capacity_decision gdp_improve_trade_competitiveness_decision
gdp_improve_trade_expertise_decision gdp_oust_from_trade_post_decision gdp_overthrow_government_decision
gdp_renounce_noble_family_title_decision gdp_republic_city_stroll_decision gdp_send_trade_envoys_decision
gdp_visit_holding_decision hasan_ignite_the_flames hold_court_decision hold_mystical_communion_decision
jester_entertainment_decision launch_undirected_great_holy_war_decision movement_petition_change_laws_decision
movement_petition_decision mpo_become_greatest_of_khans_decision nomad_higher_tier_title_decision
pam_prepare_holy_myron_decision pam_proclaim_crusade_age_tenet_decision pam_study_scripture_decision
pay_homage_decision petition_antipope_decision petition_ceremonial_liege_decision petition_head_of_faith_decision
petition_liege_decision pick_crusade_target_decision pledge_loyalty_to_liege_decision
prepare_greek_fire_dromons_decision pursue_conquerors_mantle_decision renounce_noble_family_title_decision
restore_roman_empire_decision restore_roman_empire_holy_decision restore_roman_empire_italian_decision
rites_of_passage_decision seek_trade_opportunity_decision separatist_uprising_decision
situation_dynastic_cycle_choose_movement_decision tgp_china_study_confucian_classics_decision
tgp_japan_assert_regional_dominion_government_decision tgp_japan_become_a_monk_decision tgp_japan_emperor_war_decision
tgp_japan_establish_soryo_administration_decision treasure_hunting_contract_decision treasure_map_contract_decision
tribute_mission_decision_carolingian tribute_mission_decision_china tribute_mission_decision_dar_al_islam
tribute_mission_decision_eastern_roman_empire tribute_mission_decision_india
tribute_mission_decision_kingdom_of_heaven tribute_mission_decision_mandala tribute_mission_decision_roman_empire
tribute_mission_decision_roman_republic unity_educate_youth_in_madrasas_decision
unity_establish_futuwaa_lodges_decision visit_local_settlement_decision
""".split())
#: All of them: closed to the seat while the switch is off.
CLOSED_DECISIONS = PLAYED_DECISIONS | LATER_DECISIONS | STAY_CLOSED_DECISIONS
#: The choices of an open decision's list that stay closed for the same reason (each starts a scheme).
CLOSED_CHOICES = {"recruit_court_position_decision": frozenset(("invite_a_linguist_self", "invite_a_linguist_liege"))}
#: Read, and open: the branch asks more of an AI ruler, or is about someone else.
OPEN_DECISIONS = {
    "isolate_capital_decision": "asks an epidemic near of an AI ruler: harder",
    "convert_to_local_culture_decision": "an AI ruler may convert once in his life: harder",
    "submit_to_the_great_khan_decision": "a player may also from one realm further off: harder",
    "adopt_special_succession_decision": "bars some AI rulers who hold England: harder",
    "found_duchy_decision": "one game rule keeps it to players: the same or harder",
    "expand_duchy_decision": "one game rule keeps it to players: the same or harder",
    "establish_silk_production_decision": "a player may also when not the head of his house: harder",
    "visit_local_shrine_decision": "ten years later for one AI ruler: harder",
    "visit_silk_road_market_decision": "asks a situation of an AI ruler: harder",
    "return_to_the_steppe_decision": "of vassals",
    "sale_of_titles_decision": "a player may get one event more afterwards", "commission_epic_decision": "of who may write it",
    "found_kingdom_decision": "of messages and an achievement",
    "blend_traditions_decision": "an AI ruler also waits on the game's rule for new hybrid cultures: harder",
}

#: common/decisions whose ai_potential is `always = no`: the seat's take runs that check, so it can never pass,
#: and which ask nothing about who runs him (generated; found_university_decision is also shown to nobody).
NEVER_DECISIONS = frozenset("""
abandon_celibacy_decision abandon_holy_site_decision become_nomadic_decision
convert_to_feudalism_from_administrative_decision create_bunga_mas_decision demote_holy_site_decision
embrace_celibacy_decision end_investments_minor_decision found_salon_decision found_university_decision
gain_weight_decision invite_poets_decision launch_a_legendary_adventure launch_hungarian_migration_decision
lose_weight_decision lunatic_building_decision order_mass_eviction_decision revive_magyar_paganism_decision
seek_ancestral_guidance_decision stop_gain_weight_decision stop_lose_weight_decision
tgp_claim_the_mantle_of_maitreya_decision tgp_refuse_appointments_decision tgp_resume_appointments_decision
tgp_suggest_budget_change_decision
""".split())
#: common/decisions the game shows to no one in play (is_shown: `always = no` or `debug_only = yes`): no player takes them (generated).
UNSHOWN_DECISIONS = frozenset("""
add_to_steppe_decision adjust_confederation_cohesion_decision become_leading_house_of_the_confederation_decision
change_all_house_relations_decision chinese_concubines_decision clear_our_confederations_leading_house_decision
establish_the_electorate_of_saxony_decision remove_from_steppe_decision start_test_select_character
start_test_select_kingdom start_test_select_rite start_test_select_tenet wild_goose_chase_decision
""".split())
#: Every decision the seat cannot take in any game: the count a declaration gives.
SHUT_DECISIONS = CLOSED_DECISIONS | NEVER_DECISIONS | UNSHOWN_DECISIONS

#: common/casus_belli_types: read, and only the game's AI starts them, or they are cheaper or freer for it.
EASIER_CBS = frozenset("""
fp1_scandi_adventurer_conquest mongol_realm_invasion_war fp3_seljuk_invasion_cb fp3_zanj_rebellion_war
fp1_varangian_adventurer_conquest legendary_adventure imperial_expedition_cb mpo_nomad_invasion_cb mpo_nomad_duchy_invasion_cb
mpo_gok_onslaught_cb reclaim_relic_artifact_war ep3_laamp_adventurer_county_invasion
ep3_laamp_adventurer_duchy_invasion ep3_laamp_adventurer_kingdom_invasion ep3_laamp_adventurer_empire_invasion
""".split())
#: Those that ask who runs a ruler, and were not read closely enough to say what it changes (generated).
UNREAD_CBS = frozenset("""
pam_challenge_hof_cb reinstate_guelph_ghibelline_ruler_cb
""".split())
#: Never declared here (the bridge's list, script_templates.h kAiTermCbs, refuses the same).
CLOSED_CBS = EASIER_CBS | UNREAD_CBS
#: Of those, the ones cheaper or freer at the declaration only. With CK3_BRIDGE_PLAYED_ACTS the bridge has the game judge and
#: charge the declaration as a played ruler's, and refuses these where it cannot (kPlayedCbs).
PLAYED_CBS = frozenset("""
fp1_varangian_adventurer_conquest legendary_adventure imperial_expedition_cb reclaim_relic_artifact_war
ep3_laamp_adventurer_county_invasion ep3_laamp_adventurer_duchy_invasion ep3_laamp_adventurer_kingdom_invasion
ep3_laamp_adventurer_empire_invasion
""".split())
#: Started by an event, a decision or a revolt only, never declared: their group says can_only_start_via_script
#: (common/casus_belli_groups), or is the game's debug one (generated; the bridge's list, kScriptOnlyCbs, refuses the same).
SCRIPT_CBS = frozenset("""
azariqa_rebellion_cb burgher_war ceremonial_claimant_faction_war claimant_faction_war crusading_claim_cb
debug_artifact_war debug_war depose_war diarch_vassalisation_cb domination_cb ep3_hasan_assassin_war
ep3_laamp_apprehend_adventurer_cb fp3_turkic_invasion_cb imperial_policy_faction_war independence_faction_war
influence_war_cb japan_refused_ritsuryo_cb liberty_faction_war migration_cb mpo_great_war_of_defiance_cb
nation_fracturing_faction_war nomadic_war norman_conquest_cb norwegian_invasion_cb peasant_war populist_war
raiktor_claim_cb raiktor_conquest_cb refused_liege_demand_war remove_regent_cb replace_ceremonial_regent_faction_war
restore_ceremonial_liege_faction_war sons_of_lothbrok_invasion_cb undirected_great_holy_war
""".split())
#: Declared with the player's further condition asked beside the game's (script_templates.h kPlayerTerms).
#: BORDER_CBS: those that ask a player that the defender's realm borders his (dissolve_empire_war: a player below an emperor).
BORDER_CBS = frozenset(("vassalization_cb", "tribal_subjugation_cb", "excommunication_war", "flowery_war_cb", "dissolve_empire_war"))
PLAYER_TERM_CBS = BORDER_CBS | {"claim_cb", "make_tributary_cb", "mandala_plunder_cb", "mandala_raze_capital_structure_cb"}
#: Read, and open: what they ask of an AI attacker and not of a player, or whom else they ask about.
_COUNTIES = "asks an AI attacker that the defender hold several counties of the title: harder"
_VASSALS = "of his obedient vassals, whom the war takes along when the game's AI runs them"
_LOSER = "of the one attacked"
OPEN_CBS = {
    **dict.fromkeys(("duchy_conquest_cb", "individual_duchy_de_jure_cb", "invasion_war", "clan_invasion_war", "religious_war",
                     "major_religious_war"), _COUNTIES),
    "directed_great_holy_war": "asks more hostile counties of an AI attacker, and a wait: harder",
    "artifact_war": "an AI attacker takes only a fine artifact he can use: harder",
    "fp3_install_loyalist_cb": "asks an AI attacker to like the caliph: harder",
    "mythical_ancestor_war": "only a player may declare it: the game refuses him",
    "ep3_roman_empire_border_war": "only a player may declare it: the game refuses him",
    "greek_anarchy_cb": "asks a neighbouring county of an AI attacker: harder",
    "de_jure_cb_nomadic": "asks a kingdom of an AI attacker: harder",
    "sovereignty_cb": "asks a kingdom of an AI attacker: harder",
    "claim_the_mandate_cb": "not for an AI ruler in the Mongols' story: harder",
    "chinese_consolidation_cb": "asks more of an AI attacker: harder; a story it gives him only steers the game's AI",
    "eradicate_house_cb": "asks a feud of an AI attacker, a quarrel of a player: harder",
    "expansion_cb": "a governor the AI runs waits before the next: harder",
    "duchy_expansion_cb": "a governor the AI runs waits before the next: harder",
    "pam_humiliation_cb": "asks little zeal of an AI attacker, and not his own head of faith: harder",
    "humiliation_cb": _VASSALS, "retaliation_cb": _VASSALS,
    "japan_install_bloc_member_cb": "of the head of his bloc's leading house",
    "mongol_invasion_war": _LOSER, "pax_romana_invasion_war": _LOSER, "seize_realm_county_cb": _LOSER,
    "seize_realm_duchy_cb": _LOSER, "seize_realm_kingdom_cb": _LOSER,
}

#: Why a ruler the game made a conqueror declares no war here (script_templates.h declare_guard; the price:
#: common/script_values/99_casus_belli_values.txt)
CONQUEROR_NOTE = ("you are a conqueror of the game's: a war costs one its AI runs, as yours is, nothing, and a player its full "
                  "price, so this toolkit declares no war for you")

#: The peace screen's victory of the attacker (character_interactions/00_war.txt): a conqueror yields at any war score to an
#: attacker the game's AI plays who is half again as strong, and to a player only at 100.
VICTORY = "end_war_attacker_victory_interaction"
VICTORY_NOTE = ("your war score against this conqueror is below 100: the game would let a ruler its AI runs, as yours is, win "
                "now on terms a player does not have, so this toolkit does not send the demand. Nothing was sent")
VICTORY_UNREAD = ("the game did not answer whether this enemy would yield to you on terms a player does not have, so the demand is "
                  "not sent; ask again. Nothing was sent")
#: Interactions his vassals accept from a conqueror or the great khan when the game's AI runs him, and judge for themselves
#: from a player (00_revoke_title_interaction.txt, 00_prison_interactions.txt: ai_accept).
STANDING_ACTS = frozenset(("revoke_title_interaction", "imprison_interaction"))
STANDING_NOTE = ("to a conqueror or great khan its AI runs, as yours is, the game gives this nearly always, and to a player not: "
                 "this toolkit does not send it. Nothing was sent")
STANDING_UNREAD = ("the game did not answer whether your ruler gets this on terms a player does not have, so it is not sent; ask "
                   "again. Nothing was sent")
#: The marriage window's promise of a grand wedding: paid at once by an AI ruler, at an average price, and by a player when he
#: holds it (00_marriage_interactions.txt on_send).
PROMISE = "grand_wedding_promise"
PROMISE_NOTE = ("a grand wedding is not promised here: the game takes its price at once from a ruler its AI runs, as yours is, and "
                "from a player when he holds it. Leave the option out. Nothing was sent")
#: Marrying a lowborn himself costs a player legitimacy by his title's tier, every time; an AI ruler a flat small loss, and
#: nothing more for ten years (00_marriage_interaction_effects.txt).
LOWBORN_NOTE = ("your ruler does not marry a character of no house here: the game takes far less legitimacy for it from a ruler "
                "its AI runs, as yours is, than from a player. Nothing was sent")
LOWBORN_UNREAD = ("whether the one your ruler would marry has a house did not read, so it is not sent (to one of no house the game "
                  "gives a ruler its AI runs, as yours is, easier terms); ask again. Nothing was sent")
DECISION_NOTE = ("this toolkit does not take {name}: the game's own file gives a ruler its AI runs, as yours is, other terms for it "
                 "than a player's (a condition left out, a lower price, or another result), or was not read closely enough here to "
                 "say that it does not. Nothing was sent")
NEVER_NOTE = ("{name} is not open to you in this game, now or later: the game's own file never lets a ruler its AI runs, as "
              "yours is, take it. Nothing was sent")
UNSHOWN_NOTE = "{name} is not open to anyone: the game's own file shows it to no player. Nothing was sent"
CHOICE_NOTE = ("this toolkit does not send {choice} of {name}: what follows from it differs for a ruler the game's AI runs. "
               "Nothing was sent")
UNREAD_CB_NOTE = ("this toolkit does not declare {name}: the game's own file asks in it who runs a ruler, and it was not read closely "
                  "enough here to say that yours, whom its AI runs, gets no other terms than a player. Nothing was sent")
CB_NOTE = ("this toolkit does not declare {name}: the game's own file keeps it for rulers its AI runs, or makes it cheaper or freer "
           "for them than for a player. Nothing was sent")
SCRIPT_CB_NOTE = ("{name} is never declared: only an event, a decision or a revolt of the game's starts it. Nothing was sent")


#: A call to war sent TO the ruler, dropped before he answers it. A player answers, and pays for a refusal (00_alliance.txt
#: on_decline: prestige, the ally's opinion for ten or twenty-five years, a blood brother lost).
CALL_IN_NOTE = ("a call to war sent to your ruler is not dropped here: a player must answer it, and pays in prestige and opinion when "
                "he refuses. His AI answers it. Nothing was sent; op=clear still takes such a veto away")
#: The mod's standing policies, each looser than the game's window (redesign.CLOSED_POLICIES says how).
POLICY_NOTE = "a standing policy is not switched on here: the mod asks less than the game's own window does of a player. Nothing was sent"
#: Accepting whatever marriage is offered would take one for the ruler himself on LOWBORN_NOTE's easier terms.
MARRIAGE_POLICY_NOTE = ("marriage offers have no standing `accept` here: one for your ruler himself with a character of no house costs a ruler "
                        "the game's AI runs, as yours is, far less than a player. Answer each with answer_proposal. Nothing was sent")


def _key(v: Any) -> str:
    return str(v or "").strip().lower()


def name_hash(name: str) -> int:
    """The number the game looks a name up by (MurmurHash3 x86_32, seed 0), as the bridge computes it."""
    m, b, h = 0xFFFFFFFF, name.encode("utf-8", "replace").split(b"\0")[0], 0

    def rot(x, r):
        return ((x << r) | (x >> (32 - r))) & m

    def mix(k):
        return rot(k * 0xCC9E2D51 & m, 15) * 0x1B873593 & m
    n = len(b) // 4 * 4
    for i in range(0, n, 4):
        h = (rot(h ^ mix(int.from_bytes(b[i:i + 4], "little")), 13) * 5 + 0xE6546B64) & m
    h ^= (mix(int.from_bytes(b[n:], "little")) if b[n:] else 0) ^ len(b)
    h = (h ^ h >> 16) * 0x85EBCA6B & m
    h = (h ^ h >> 13) * 0xC2B2AE35 & m
    return h ^ h >> 16


#: The bridge finds a decision by this number alone, so a made-up name with a closed one's number is that decision.
_CLOSED_NUMBERS = {name_hash(d): d for d in SHUT_DECISIONS}


def closed_decision(name: Any, choice: Any = None) -> str:
    """What to say of a decision, or with the switch on of one choice of its list, closed here, else "". Another spelling the
    game would look up as one is one."""
    if isinstance(name, str) and not re.fullmatch(r"\w{0,120}", name.strip(), re.A):
        return f"{name[:60]!r} is not the name of a decision. Nothing was sent"
    key = _key(name)
    acts = reopened.on(reopened.ACTS)
    if acts and _key(choice) in CLOSED_CHOICES.get(key, ()):
        return CHOICE_NOTE.format(name=key, choice=_key(choice))
    shut = key if key in SHUT_DECISIONS else \
        _CLOSED_NUMBERS.get(name_hash(str(name or ""))) or _CLOSED_NUMBERS.get(name_hash(key))
    if not shut or acts and shut in CLOSED_DECISIONS - STAY_CLOSED_DECISIONS:
        return ""
    return (DECISION_NOTE if shut in CLOSED_DECISIONS else NEVER_NOTE if shut in NEVER_DECISIONS else UNSHOWN_NOTE).format(name=key)


def closed_cb(name: Any) -> str:
    if _key(name) in PLAYED_CBS and reopened.on(reopened.ACTS):
        return ""
    return CB_NOTE.format(name=_key(name)) if _key(name) in EASIER_CBS else \
        UNREAD_CB_NOTE.format(name=_key(name)) if _key(name) in UNREAD_CBS else \
        SCRIPT_CB_NOTE.format(name=_key(name)) if _key(name) in SCRIPT_CBS else ""


def closed_option(options: Any) -> bool:
    """Whether a send names the option closed here, as a list, a JSON list or a comma-separated string."""
    return PROMISE in str(options or "").lower()


def closed_act(action: str, params: Any) -> str:
    """The same for a bridge call that would act (a read of a decision or a casus belli sends nothing and stays)."""
    if action.startswith(("query_", "get_", "list_", "search_")) or not isinstance(params, dict):
        return ""
    if action == "set_ai_veto" and _key(params.get("what")) == "call_in" and _key(params.get("op")) != "clear":
        return CALL_IN_NOTE
    if action == "script_action" and _key(params.get("template")) == "set_policy":
        return POLICY_NOTE
    if action == "script_action" and _key(params.get("template")) == "proposal_policy" and \
            (_key(params.get("class")), _key(params.get("answer"))) == ("marriage", "accept"):
        return MARRIAGE_POLICY_NOTE
    return closed_decision(params.get("decision_type"), params.get("option")) or \
        closed_decision(params.get("decision"), params.get("option")) or \
        next((n for n in map(closed_cb, (params.get("cb"), params.get("casus_belli"), params.get("cb_name"))) if n), "")


#: Titles whose can_create (common/landed_titles) asks a ruler the game's AI plays for more than a player: what it asks of his
#: culture's heritage or his culture, or, where no read here settles it, the words alone.
AI_CREATE = {
    "k_ireland": ("heritage_goidelic", "a culture of Goidelic heritage"),
    **{k: ("heritage_brythonic", "a culture of Brythonic heritage") for k in ("k_wales", "k_cornwall", "k_brittany")},
    **{k: ("heritage_balto_finnic", "a culture of Balto-Finnic heritage") for k in ("k_sapmi", "k_finland", "k_esthonia")},
    "k_andalusia": ("heritage_arabic", "a culture of Arabic heritage"),
    "k_siam": ("heritage_tai", "a culture of Tai heritage"),
    "k_frisia": (("frisian", "dutch"), "the Frisian or Dutch culture"),
    "k_pomerania": (("pommeranian",), "the Pomeranian culture"),
    **{k: (None, "a Christian faith") for k in ("k_cyprus", "k_italy", "k_romagna", "k_castille", "k_aragon", "k_navarra", "k_asturias",
                                                "k_leon", "k_spanish_galicia", "k_portugal")},
    **{k: (None, "Islam and a culture of Austronesian heritage") for k in ("e_brunei", "k_brunei")},
    "k_east_francia": (None, "that there is no Holy Roman Empire"),
    "k_aquitaine": (None, "that he does not hold the Kingdom of France"),
}


def creation_rule(title: Any, ruler: Any, who: str = "your ruler") -> Any:
    """{rule, met} of what creating `title` asks of this ruler and of no player; None when it asks nothing more, or it is met.
    `met` None: it did not read, and says so. A culture made in play is in no file, so its heritage is not read."""
    rule = AI_CREATE.get(str(title or ""))
    if rule is None:
        return None
    asks, words = rule
    key = ruler.get("culture_key") if isinstance(ruler, dict) else None
    met = None
    if asks is not None and isinstance(key, str) and key:
        if isinstance(asks, tuple):
            met = key in asks
        else:
            import event_prices  # noqa: PLC0415
            h = (event_prices.culture_pillars(key) or {}).get("heritage")
            met = None if h is None else h == asks
    if met is True:
        return None
    return {"rule": f"{title} asks {who} for {words} when he creates it; a player is not asked", "met": met,
            **({"unread": "whether he meets it"} if met is None else {"culture": key})}
