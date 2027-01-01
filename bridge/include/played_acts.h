// played_acts.h -- the acts whose own script asks whether their ruler is one the game's AI runs, and which the
// bridge carries out only while it can have him taken for a played one (asked_as_played.h). Without that (Windows,
// a hook missing) they are refused. ck3agent/server/ai_terms.py keeps the same lists; test_ai_terms.py compares them,
// test_played_reach.py finds them again in the game's files.
#pragma once
#include <string_view>

namespace bridge {
namespace played {

//: The question is asked while the decision is checked and carried out.
inline constexpr const char* kPlayedDecisions[] = {
    "accept_cannibalism_decision", "adopt_steppe_administration", "assimilate_local_traditions_decision",
    "assimilate_to_mandala_decision", "avenge_the_battle_of_nahrawan_decision", "avenge_the_battle_of_tours_decision",
    "become_guelph_ghibelline_leader_decision", "become_merchant_decision", "call_for_confederation_decision",
    "change_election_candidacy_status_decision", "change_guelph_ghibelline_phase_decision",
    "change_guelph_ghibelline_side_decision", "change_state_faith", "commission_icon_decision",
    "confederation_kingdom_decision", "convert_clan_to_feudalism_through_liege_decision",
    "convert_feudalism_to_clan_through_liege_decision", "convert_to_administrative_decision",
    "convert_to_confucianism", "convert_to_feudalism_from_republic_decision",
    "convert_to_feudalism_liege_converted_decision", "convert_to_taoism", "convert_whole_realm_to_feudalism_decision",
    "convert_whole_realm_to_feudalism_west_african_pagan_decision", "create_armenian_empire_decision",
    "create_cadet_branch_decision", "create_hof_decision", "create_holy_order_decision",
    "create_holy_order_monastic_decision", "create_outremer_empire_decision", "decision_restore_carantania",
    "defenders_of_highgod_decision", "destroy_the_magi_decision", "elevate_mann_and_the_isles_decision",
    "embrace_english_culture_decision", "embrace_heresy_decision", "empower_sicilian_parliament_decision",
    "enact_a_bull_decision", "encourage_confession_of_false_conversions_decision",
    "establish_bactrian_supremacy_decision", "exoticise_a_grand_hall_decision", "expand_the_steppe_decision",
    "expunge_latin_dominion_decision", "favor_dynastic_cycle_era_decision", "favor_movement_decision",
    "favored_movement_consults_heaven_decision", "favour_skilled_outsiders_decision",
    "forge_the_jomsvikings_decision", "form_brunei_empire_decision", "form_dai_viet_empire_decision",
    "form_majapahit_empire_decision", "form_portugal_decision", "form_ryukyu_empire_decision",
    "form_the_kingdom_of_aragon_decision", "formalise_the_daneland_decision", "foster_integration_decision",
    "found_capital_of_the_rus_decision", "found_empire_decision", "found_empire_of_beth_nahrain_decision",
    "found_kingdom_toledo_decision", "found_the_empire_of_hindustan_decision", "found_the_hanseatic_league_decision",
    "found_witch_coven_decision", "fp3_promote_persian_scripture_decision", "gdp_adopt_republic_government_decision",
    "gdp_adopt_republican_ways_decision", "gdp_proscription_approval_decree_decision",
    "gdp_republic_clear_great_plaza_decision", "gdp_republic_recruit_talent_decision",
    "gdp_repudiate_usurious_loan_decision", "gdp_restore_roman_republic_decision",
    "gdp_sponsor_merchant_company_decision", "gdp_venetian_supremacy_decision", "ghibelline_victory_decision",
    "go_fishing_decision", "guelph_victory_decision", "hasan_found_the_assassins",
    "house_head_consults_heaven_decision", "inherit_ancestral_trait_decision",
    "introduce_a_new_fashion_at_court_decision", "invite_religious_exiles_decision", "isolate_family_decision",
    "jewish_restore_high_priesthood_decision", "leave_lombard_league_decision", "legendary_pacifism_spread",
    "legitimize_latin_dominion_decision", "mandala_adopt_clan_government_decision", "mend_the_great_schism_decision",
    "merge_aquitaine_decision", "mpo_call_for_merchants_decision", "mpo_establish_paiza_system_decision",
    "negotiate_the_danelaw_integrate_duchies_decision", "pam_canonize_saint_decision",
    "pam_cause_great_schism_decision", "pam_choose_consecration_site_decision",
    "pam_convert_theocracy_to_feudal_decision", "pam_convert_to_theocracy_decision", "pam_decision_last_rites",
    "pam_establish_theocratic_dynasty_decision", "pam_evangelize_personal_tenet_decision",
    "pam_extract_relic_decision", "pam_invite_syncretic_exiles_decision", "pam_kowtow_to_pope_decision",
    "pam_levy_the_tithes_decision", "pam_mend_great_schism_decision", "pam_monastic_order_new_movement_decision",
    "pam_persecute_tenet_decision", "pam_renounce_papal_candidacy_decision", "pam_secure_pilgrim_routes_decision",
    "pam_seize_capital_clerical_region_decision", "pick_a_guelph_ghibelline_side_decision",
    "pure_land_shed_sin_decision", "push_heresy_as_state_faith", "recreate_byzantine_empire_decision",
    "recruit_from_nomadic_capital_decision", "renounce_antipope_decision", "restore_holy_roman_empire_decision",
    "retake_eastern_provinces_decision", "return_rome_decision", "secure_high_kingdom_north_sea_decision",
    "secure_iberian_foothold_decision", "seize_mandala_capital_decision", "set_de_jure_capital_decision",
    "settle_people_decision", "settle_the_steppe_decision", "situation_dynastic_cycle_claim_mandate_decision",
    "step_away_from_the_steppe_decision", "stewardship_oath_1_decision", "stewardship_oath_2_decision",
    "stress_loss_irritable_decision", "stress_loss_reclusive_decision", "struggle_iberia_ending_compromise_decision",
    "struggle_iberia_ending_conciliation_decision", "struggle_iberia_ending_hostility_decision",
    "struggle_persia_ending_assertion_decision", "struggle_persia_ending_foundation_decision",
    "struggle_persia_ending_rekindle_iran_decision", "summon_fair_courtiers_decision",
    "tgp_choose_career_path_decision", "tgp_command_family_to_take_exams_decision",
    "tgp_divine_reincarnation_decision", "tgp_japan_become_shogun_decision", "tgp_japan_emperor_restoration_decision",
    "tgp_japan_establish_house_fief_decision", "tgp_japan_establish_soryo_manor_decision",
    "tgp_japan_imperial_branch_decision", "tgp_korea_unify_goryeo_decision",
    "tgp_minister_recruit_courtiers_decision", "tgp_tea_ceremony_decision", "unify_burgundy_kingdom_decision",
    "unify_italian_empire_decision", "unify_region_decision", "unite_africa_decision", "unite_the_slavs_decision",
    "unite_the_western_slavs_decision", "unity_search_for_administrators_decision", "visit_genizah_decision",
    "zealous_missionary_prep_decision",
};
//: And again by events that come days later (chain_ready()).
inline constexpr const char* kLaterDecisions[] = {
    "abuse_charter_authority_decision", "accuse_krstjani_of_heresy_decision", "ask_western_help_decision",
    "author_book_decision", "benevolent_charter_authority_decision", "commit_suicide_decision",
    "consecrate_kingdom_decision", "create_cossack_kingdom_decision", "escape_from_prison_decision",
    "extort_subjects_decision", "favour_the_countryside_basques_decision", "fp3_embellish_capital_decision",
    "fp3_play_with_buzina_decision", "gather_provisions_decision", "golden_age_jewish_science_in_iberia_decision",
    "hold_triumph_decision", "invite_claimants_decision", "invite_knights_decision", "invite_merchants_decision",
    "knight_errant_decision", "mpo_abuse_authority_paiza_decision", "mpo_decision_introduce_heir",
    "mpo_gok_world_conquest_decision", "pet_dog_decision", "recruit_court_position_decision",
    "restore_carthage_decision", "seek_aid_of_the_spirits_decision", "spread_theravada_faith_decision",
    "stress_loss_athletic_decision", "stress_loss_flagellant_decision", "stress_loss_rakish_decision",
    "study_commander_trait_decision", "tgp_japan_restore_japanese_government_decision",
    "train_for_tournament_decision", "tribal_challenge_ruler_decision", "zealous_missionary_start_decision",
};

enum class Needs { Nothing, Played, PlayedLater };
inline Needs decision_needs(std::string_view name) {
    for (const char* n : kLaterDecisions)
        if (name == n) return Needs::PlayedLater;
    for (const char* n : kPlayedDecisions)
        if (name == n) return Needs::Played;
    return Needs::Nothing;
}

//: The choices of an open decision's list that stay closed: each starts a scheme, whose events the bridge does not follow.
inline constexpr struct { const char *decision, *choice; } kClosedChoices[] = {
    {"recruit_court_position_decision", "invite_a_linguist_self"},
    {"recruit_court_position_decision", "invite_a_linguist_liege"},
};
inline bool choice_closed(std::string_view decision, std::string_view choice) {
    for (const auto& c : kClosedChoices)
        if (decision == c.decision && choice == c.choice) return true;
    return false;
}

}  // namespace played
}  // namespace bridge
