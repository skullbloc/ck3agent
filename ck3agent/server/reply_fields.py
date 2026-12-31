"""The fields a reply of the bridge may carry, read by read: the one list, applied at the one door (parity_reads
`received`). A field of no entry is dropped and written to this server's log only.

Each entry says where a player sees its fields: a window of the game (gui/...), ID (a plain id, to name the thing in the
next call), OURS (how this toolkit or its bridge made the reading) or BEHIND (read by this server's own code and never
told). A name stands for the field at any depth of the reply. Whose reply it is, the seat's own ruler's or another's,
is settled after this (parity_reads.received).

test_reply_fields.py holds TABLE and LEFT_OUT together against what the bridge's source writes, both ways.
"""
from __future__ import annotations

import functools
import logging
import re
from typing import Any

log = logging.getLogger("ck3agent.reply_fields")

ID, OURS, BEHIND = "a plain id", "our own bookkeeping", "read by our own code, never told"
#: On any reply: the envelope, a refusal's words, how a name is told.
COMMON = frozenset((
    "action success error reason detail hint note status phase waited_ms retryable request_id tick game_date "
    "degraded fault_count actor_refused actor_rule actor_key_read actor_key_got name_key name_pending count "
    "truncated incomplete unread cut ").split())
#: The bridge's own state: no listing of the game's things, and with keys made at run time (a session's, a system's name).
STATE = ("get_bridge_state", "get_controlled_roster", "get_offset_validation", "get_player_character", "get_tick_info")
#: Fields whose own children are named by the game (a track, a lifestyle, an obligation, a policy, a purse of his AI, the
#: currencies of an interaction's price) or by the kinds of act a veto of ours stopped or let pass.
NAMED_CHILDREN = frozenset(("tracks", "lifestyle_xp", "contract", "policies", "buckets", "engine_cost", "dropped", "passed"))
#: Left out of every reply.
EVERYWHERE = {"fault_addr": "an address of the program"}

TABLE = {
    "construction_check": {
        "gui/window_county_view.gui": "buildable building construction_days district engine_reasons founds_district gold "
                                          "piety prestige price replaces_district rows slot",
        ID: "actor_id location_id province_id",
        OURS: "asked_all check text"},
    "get_active_wars": {
        "gui/window_war_overview.gui": "attackers cb_type defenders favored_side is_attacker name target_titles war_count war_score wars",
        ID: "attacker_id character_id defender_id war_id",
        OURS: "war_score_stale"},
    "get_ai_evaluations": {
        "gui/window_character.gui, gui/window_war_overview.gui and the sieges on the map":
            "active active_wars assault attackers battle battle_count battle_score besieger_side blocker boldness "
            "cb_family cb_type claim_count compassion culture culture_key defenders diplomacy direct_vassal_count domain_limit "
            "dominance dynasty_name energy eta_days faith faith_key favored_side fort_level fort_speed garrison gold greed "
            "held_title_count honor house_name imprisonment intrigue is_attacker landless learning legitimacy martial men "
            "men_in_battle men_moving military_max military_strength my_side name nearby_rulers next_event_days occupation personality "
            "piety power_ratio prestige primary_attacker primary_defender progress progress_needed_max progress_pct prowess rationality "
            "realm_size realm_tier relation score_breakdown siege_tier sieges skills sociability stewardship stress target_titles "
            "ticking ticking_score tier_needed vassal_limit vengefulness walls war_count war_score wars_as_attacker "
            "wars_as_defender zeal",
        ID: "besieger_army_id besieger_id character_id defender_id holding_title_id id siege_id war_id",
        OURS: "ai_controller ai_enabled nearby_ruler_count nearby_ruler_note progress_unread war_score_source"},
    "get_ai_personality": {
        "gui/window_character.gui (in words)":
            "boldness compassion dominance energy engine gold greed honor military_strength personality piety prestige rationality "
            "sociability vengefulness zeal",
        ID: "character_id",
        OURS: "lock_state locked world_epoch"},
    "list_decisions": {
        "the names the game knows": "decisions name",
        OURS: "hash"},
    "list_decisions_annotated": {
        "gui/window_decisions_detail.gui":
            "afford_ok available choice cost cost_ok current decisions failures gold name piety prestige shown valid",
        ID: "character_id",
        OURS:
            "as_played budget_ms considered cost_mapping_confidence cost_not_read eval_error eval_errors eval_skipped eval_wedged "
            "failure_key_faulted failure_key_faults failure_key_unwitnessed hash "
            "partial skip_origin unmatched valid_only"},
    "list_interactions": {
        "the names the game knows": "interactions name",
        OURS: "hash"},
    "list_valid_decisions": {
        "gui/window_decisions_detail.gui":
            "afford_ok available choice cost cost_ok current decisions failures gold name piety prestige shown valid",
        ID: "character_id",
        OURS:
            "as_played budget_ms considered cost_mapping_confidence cost_not_read eval_error eval_errors eval_skipped eval_wedged "
            "failure_key_faulted failure_key_faults failure_key_unwitnessed hash "
            "partial skip_origin unmatched valid_only"},
    "pre_validate_war": {
        "gui/interaction_declare_war.gui": "breaks condition conditions pass truce_end_date valid warns",
        ID: "actor_id id target_id"},
    "query_ai_budget": {
        "gui/hud.gui (his gold); the reserve do gold_reserve sets, and the check whether his AI has the gold an activity costs":
            "buckets buckets_sum_to_gold gold reserved_max war_chest_target",
        ID: "character_id"},
    "query_ai_veto": {
        "what this toolkit itself set or did":
            "activity_spare_keys bridge_posts_seen building_type_index call_ally_type_resolved call_in_types_resolved called_by class "
            "currency date decision_gold_cost decision_key decision_keys declare_war_type_resolved disabled_by_env dropped faction_post "
            "faction_type_index first gold interaction interactions interactions_cap interactions_overflow interactions_pairs_not_shown "
            "interactions_pairs_not_shown_exact interactions_truncated key laamp_hire_type_resolved last last_seq maa_posts_seen "
            "maa_type_index offered_by origin origin_agrees origin_disagreements passed piety prestige price priced records regiment "
            "renown ring_cap rulers site spare_title_ids target_scope_type unclassified_commands unclassified_overflow "
            "unclassified_pairs_not_shown unclassified_pairs_not_shown_exact unclassified_truncated unheld_and_uncounted unpriced_why vetoes what",
        ID:
            "ally_id character_id company_id faction_id laamp_id location_id recipient_id regiment_id spare_title_id target_id title_id "
            "war_id",
        OURS: "hook_installed seq",
        BEHIND: "vtable_rva"},
    "query_alliances": {
        "gui/window_character.gui GetDiplomacyItems":
            "alliance_count alliances spouse_allies spouse_ally_count is_spouse military_max military_strength own_military_max "
            "own_military_strength reason_count reasons through_char_1 through_char_2 total_allies total_ally_max total_ally_strength "
            "total_callable_max total_callable_strength",
        ID: "ally_id character_id"},
    "query_armies": {
        "gui/window_army.gui and the map":
            "armies army_count assault barony blocker destination_barony eta_days fort_level fort_speed garrison "
            "held_until in_combat is_barter_army is_retreating location_barony max_troop_count men men_in_battle men_moving next_event_days others "
            "others_counties others_total path_steps position progress progress_needed_max progress_pct raiding "
            "max_without_hires readiness_pct readiness_summary realm_troop_total regiment_count siege siege_tier sieging tier_needed "
            "total_current total_max transport_state troop_count walls",
        ID:
            "army_id character_id commander_id county_id destination_province_id location_province_id next_province_id owner_id "
            "province_id siege_id",
        OURS: "progress_unread"},
    "query_available_law_changes": {
        "gui/window_my_realm.gui": "current_law group_name groups level name options",
        ID: "character_id law_id"},
    "query_building_types": {
        "gui/window_county_view.gui (building list)": "building_types category construction_days founds_district level name next_level",
        OURS: "index total_in_db"},
    "query_call_to_arms": {
        "gui/window_war_overview.gui":
            "call_count called_by_ally calls is_offensive my_side offensive_call_count opponent_primary primary_attacker "
            "primary_defender war_name",
        ID: "character_id war_id"},
    "query_cb_validity_strict": {
        "gui/interaction_declare_war.gui":
            "already_at_war_opposing cb_name declarable declarable_count imprisoned in_alliance in_truce independent inner_invalid "
            "claims_on_target inner_valid inner_valid_count outer_reason pressed pressed_claim_on_target results",
        ID: "actor_id holder_id liege_id target_id title_id",
        OURS:
            "cb_enumeration_truncated cb_index cull_reason inner_status outer_status summary target_mode target_state"},
    "query_cbs_for_target": {
        "gui/interaction_declare_war.gui":
            "actor_resources affordable already_at_war_opposing cb_key cbs cost_piety cost_prestige declarable grants imprisoned "
            "claims_on_target in_alliance in_truce independent key offered piety pressed pressed_claim_on_target prestige requirements_unmet titles truce_end_date valid",
        ID: "attacker_id cb_title_id claimant_id holder_id id liege_id needs_cb_title_id target_id title_id",
        OURS:
            "cb_index claim_of_another cull_reason family inner_status notes outer_status scope target_mode target_state title_source "
            "truce_end_date_raw"},
    "query_cbs_for_targets": {
        "gui/interaction_declare_war.gui":
            "actor_resources affordable already_at_war_opposing cb_key cbs cost_piety cost_prestige declarable grants imprisoned "
            "claims_on_target in_alliance in_truce independent key offered piety pressed pressed_claim_on_target prestige requirements_unmet titles results truce_end_date valid",
        ID: "attacker_id cb_title_id claimant_id holder_id id liege_id needs_cb_title_id target_id target_ids title_id",
        OURS:
            "batched budget_ms busy_count cb_index claim_of_another cull_reason family inner_status notes ok_count outer_status partial "
            "scope target_mode target_state title_source truce_end_date_raw unprocessed_target_ids"},
    "query_character": {
        "gui/window_character.gui":
            "age alive armed_date betrothed birth_date boldness category children compassion culture culture_key diplomacy domain_size "
            "dominance dread dynasty_name ended_date energy faith faith_key gold greed has_realm health honor house_name "
            "income_breakdown intrigue is_ai is_education is_female is_genetic is_imprisoned is_incapacitating is_kin is_physical "
            "learning martial matrilineal merit military_strength monthly_change name opposite_opinion personality primary_spouse_unread "
            "piety played_line prestige primary_title_key primary_title_name prowess rationality realm_size relation ruler_tier "
            "same_dynasty same_house same_opinion since_date skills sociability spouses stewardship stress successions "
            "total_monthly traits vassal_count vengefulness zeal",
        ID:
            "carrying_title_id culture_id designated_heir_id dynasty_id faith_id father_id house_id id imprisoner_id liege_id "
            "line_character_id mother_id previous_character_id primary_title_id spouse_id start_character_id top_liege_id",
        OURS: "armed_this_read level_track_count pending_reason prestige_tail why"},
    "query_claims": {
        "gui/window_character.gui GetClaims":
            "already_at_war_opposing block_reason claim_count claims de_jure_claim_count de_jure_claims declarable holder_imprisoned "
            "in_own_realm "
            "holder_in_alliance holder_in_truce holder_independent holder_name implicit name pressed tier tier_name title_name type "
            "war_target_imprisoned war_target_independent",
        ID: "character_id duchy_id holder_id holder_liege_id title_id war_target_id"},
    "query_conquest_targets": {
        "gui/interaction_declare_war.gui, gui/window_county_view.gui":
            "adjacent already_at_war_opposing block_reason casus_belli conquerable_count conquerable_now county_key county_name "
            "de_jure_kingdom_key declare declare_options duchies duchy_count duchy_key duchy_name engine_valid_cbs expansion_count "
            "expansion_target held_by_ruler_count holder_name holder_top_liege_unresolved in_toward "
            "is_allied is_independent is_kin is_truced partially_held remaining_counties ruler_name target_count total_count toward "
            "toward_tier type",
        ID:
            "cb_title_id county_id de_jure_kingdom_id duchy_id holder_id holder_top_liege_id ruler_dynasty_id ruler_id target_id "
            "war_target_id toward_title_id",
        OURS:
            "conquerable_now_source not_asked duchies_scanned engine_checks_budget_ms engine_checks_done engine_checks_remaining "
            "engine_checks_stopped_by_budget engine_checks_truncated include_expansion max_engine_checks method remaining_count scope "
            "toward_count"},
    "query_council": {
        "gui/window_council.gui":
            "council councillor_count culture culture_key current_task diplomacy dynasty_name faith faith_key house_name intrigue "
            "learning martial name position_name prowess skills stewardship vacant vacant_count vacant_positions",
        ID: "character_id holder_id position_id",
        OURS: "method position_key"},
    "query_council_tasks": {
        "gui/window_council.gui":
            "assignments councillor_name councillor_name_key hook_assignments position_name progress ruler_name seats target_character_name target_character_name_key "
            "target_title_key task_name vacant",
        ID: "character_id councillor_id position_id ruler_id target_character_id target_province_id target_title_id",
        OURS: "current_tick flag frozen hook_installed live_read position_key position_type_ref target_title task_type_ref timestamp_ms"},
    "query_county_details": {
        "gui/window_county_view.gui":
            "barter_goods building building_slots_total building_slots_used buildings construction construction_days control counties "
            "building_places building_places_taken county_count culture culture_key days_left dev_progress_pct development "
            "district district_places district_places_taken districts holding_construction kind place faith faith_key gold holding_type holdings key "
            "legitimacy level matches_ruler matches_ruler_culture matches_ruler_faith name neighbor_avg_dev neighbor_count ordered_by "
            "piety prestige ruler_culture ruler_culture_key ruler_faith ruler_faith_key slot started terrain type",
        ID: "barony_title_id character_id culture_id de_jure_parent_id faith_id holder_id ruler_culture_id ruler_faith_id title_id"},
    "query_county_neighbors": {
        "the map, gui/window_county_view.gui":
            "border_counties border_counties_unheld border_county_count bordering_realm_count bordering_realms character_name culture "
            "culture_key dev_diff development name neighbor_count neighbors realm_county_count",
        ID: "character_id culture_id faith_id holder_id realm_ruler_id resolved_title_id ruler_id title_id",
        OURS: "border_counties_ruler_unresolved realm_ruler_unresolved resolved_from"},
    "query_create_title_cost": {
        "gui/window_title.gui": "affordable base_percent cost currency engine_reasons have held land need percent price title_key total "
                                "tributaries_count",
        ID: "actor_id player_character_id title_id",
        OURS: "check engine_valid known text"},
    "query_de_jure": {
        "gui/window_title.gui":
            "controlled_by_claimant de_jure_children de_jure_children_count de_jure_children_held de_jure_children_total "
            "de_jure_formation de_jure_parent_key de_jure_parents holder_name holder_name_key key name tier tier_name title title_key",
        ID: "claimant_id de_jure_parent_id holder_id resolved_title_id title_id",
        OURS: "de_jure_children_short hold_granularity threshold_confidence"},
    "query_dejure_progress": {
        "gui/window_title.gui": "counties fraction held title_key total you_control",
        ID: "character_id county_id holder_id title_id top_liege_id"},
    "query_development_growth": {
        "gui/window_county_view.gui": "counties county_count dev_progress_pct development key neighbor_avg_dev neighbor_count",
        ID: "character_id title_id"},
    "query_diplomatic_range": {
        "gui/interaction_menu_window.gui OutsideDiplomaticRange": "character_id_a character_id_b in_range"},
    "query_dispatch_result": {
        "what this toolkit itself set or did": "failed_check",
        ID: "actor_id dispatch_id target_id tick_id",
        OURS: "action_name age_ticks rejection_reason ttl_ticks"},
    "query_dynasty": {
        "gui/window_dynasty_house.gui, window_dynasty_legacy.gui":
            "head_character_name head_character_name_key houses_count legacies legacy_perks_count name perk_key prestige rank renown "
            "renown_accumulated track tracks",
        ID: "dynasty_id head_character_id",
        OURS: "head_valid"},
    "query_election_state": {
        "gui/window_title_election.gui":
            "candidate_count candidates election_state elector_count electors name succession_order tier title_key title_name "
            "total_score vote_count voter_name voter_name_key votes weight",
        ID: "candidate_id character_id holder_id title_id voter_id",
        OURS: "prediction"},
    "query_event_rules": {
        "what this toolkit itself set or did":
            "amount answer answered_by applied by_faction_demand covered currency date disabled_by_env else event gold key last_seq "
            "no_option_picks option option_index options picks piety prestige ring_cap rule rules seats wanted",
        ID: "character_id",
        OURS: "hook_installed index seq why"},
    "query_fabricate_targets": {
        "gui/window_council.gui (the map of a councillor's task)":
            "assignable assignable_count de_jure requested_seat seat_vacant targets task task_seat task_seats task_used title_key",
        ID: "actor_id holder_id player_character_id target_province_id title_id",
        OURS:
            "assignable_only attempted counties_considered counties_scanned counties_without_province eligible eligible_count relevance "
            "requested returned scan_truncated seat_warning skipped target_scope verdict"},
    "query_faction_threat": {
        "gui/window_factions.gui":
            "answered at_war by can_fire_ultimatum cooldown_active county_count date demand_cooldown_until demand_response "
            "demands_answered discontent discontent_threshold_pct event faction_count factions member_count options overridden "
            "power_pct_of_liege power_ratio power_threshold refuse_option refused special_character_name special_title_key type "
            "ultimatum "
            "ultimatum_active",
        ID: "character_id faction_id leader_id special_character_id special_title_id war_id",
        OURS: "seq",
        BEHIND: "ai_press_chance_pct ultimatum_progress_pct"},
    "query_factions": {
        "gui/window_factions.gui":
            "answered at_war by county_member_count county_members date demand_cooldown_until demand_response demands_answered "
            "discontent_pct discontent_threshold_pct event faction_count factions is_county_faction is_leader leader_name member_count "
            "members military_strength name options overridden power_ratio power_threshold refuse_option refused special_character_name "
            "special_title_key type ultimatum",
        ID: "character_id faction_id id leader_character_id special_character_id special_title_id target_character_id war_id",
        OURS: "member_rows seq",
        BEHIND: "ai_press_chance_pct"},
    "query_fascination_progress": {
        "gui/window_culture.gui":
            "bonus_fascination culture_key culture_name current_era eligible_fascinations era era_count era_index era_name eras "
            "fascination fascination_era fascination_progress_pct is_complete name progress_pct",
        ID: "culture_id"},
    "query_heir_education": {
        "gui/window_character.gui open_focus_button":
            "child_martial education_focus education_focus_is_education education_focus_skill guardian_learning guardian_martial",
        ID: "character_id guardian_id",
        OURS: "guardian_unresolved"},
    "query_hireable_mercenaries": {
        "gui/window_military.gui":
            "captain_name companies cost hired_by home_county_key home_county_name in_range maa_type men order regiments "
            "same_culture total_companies troops under_contract",
        ID: "actor_id captain_id company_id culture_id home_county_id",
        OURS: "cost_note label listed_before_cap"},
    "query_hooks": {
        "gui/window_intrigue.gui": "as_of_date direction expiry_date hook_count hooks is_perpetual is_strong usable_again_after",
        ID: "character_id other_id",
        OURS: "expiry_date_raw unread_relations"},
    "query_imprisonment_reasons": {
        "gui/interaction_menu_window.gui and the interaction's own window":
            "actor_is_liege has_imprisonment_reason modifier opinion_value reason_count reasons type",
        ID: "actor_id target_id"},
    "query_incoming_schemes": {
        "gui/window_intrigue.gui vbox_discovered_scheme_item":
            "agent_charges agent_slots agents agents_filled breaches category contribution contribution_type dangerous dangerous_count "
            "exposed exposed_date incoming_schemes is_basic is_frozen is_secret max_breaches max_progress name owner_name progress "
            "schemer_name schemes secrecy slot start_date success_chance success_chance_max target_name target_name_key target_type total_schemes type",
        ID: "character_id owner_id scheme_id schemer_id target_id",
        OURS: "invalidated target_ref unreadable"},
    "query_innovation_progress": {
        "gui/window_culture.gui":
            "category culture_key culture_name current_era era era_index era_name era_summary fascination_era fascination_era_name "
            "fascination_name innovation_count innovations is_bonus_fascination is_fascination is_fascination_era is_known known "
            "known_count name progress_pct total",
        ID: "culture_id"},
    "query_intent_results": {
        "what this toolkit itself set or did": "failed_check results send_options_applied send_options_requested",
        ID: "actor_id intent_id secondary_actor_id secondary_recipient_id target_id tick_id title_id",
        OURS: "action_name rejection_reason"},
    "query_intents": {
        "what this toolkit itself set or did": "completed executed interaction pending rejected type",
        ID: "actor_id target_id",
        OURS: "age_ticks rejection_reason ttl_ticks"},
    "query_interaction": {
        "gui/interaction_menu_window.gui and the interaction's own window": "valid would_accept",
        ID: "actor_id target_id",
        OURS: "deferred interaction_type wait_ms"},
    "query_interaction_acceptance": {
        "gui/interaction_menu_window.gui and the interaction's own window": "valid would_accept",
        ID: "actor_id target_id",
        OURS: "deferred interaction_type wait_ms"},
    "query_interaction_check": {
        "gui/interaction_menu_window.gui and the interaction's own window":
            "accept_score answer answer_text engine_cost engine_reason failed_check interaction refused_by result results sendable",
        ID: "actor_id secondary_actor_id secondary_recipient_id target_id title_id war_id",
        OURS: "interaction_type"},
    "query_joinable_factions": {
        "gui/window_factions.gui":
            "answered at_war by can_create can_join can_leave can_press_now date demand demand_cooldown_until demand_response "
            "demands_answered discontent discontent_threshold event faction_type faction_types factions independent is_county_faction "
            "is_leader is_member join leader_name leave liege_name member_count member_of_count options overridden refuse_option "
            "refused ultimatum war_if_refused who_presses",
        ID: "actor_id existing_faction_id faction_id leader_id liege_id war_id",
        OURS: "budget_ms partial seq unevaluated_faction_ids unevaluated_faction_types verdict_error",
        BEHIND: "ai_press_chance_pct"},
    "query_law_groups": {
        "the game's own rules, as its tooltips print them": "default_law groups member_count members name total_groups total_laws",
        ID: "group_id law_id"},
    "query_levy_readiness": {
        "gui/window_military.gui":
            "current host max military_current military_max military_max_without_hires "
            "quality_current quality_max readiness_pct regiment_count regiments stationed stationed_title strength_pct type",
        "gui/window_menatarms.gui (MenAtArmsView.GetFullStrengthText)": "est_days_to_full",
        ID: "character_id regiment_id stationed_title_id",
        OURS: "maint_gold_per_stack source"},
    "query_lifestyle": {
        "gui/window_character_lifestyle.gui":
            "current_focus focus_date_set focus_lifestyle lifestyle lifestyle_xp lifestyles next_perks perk perk_count perks points "
            "total_xp unlockable_now xp xp_per_point xp_to_next_point",
        OURS: "unknown unlock_check"},
    "query_maa_check": {
        "gui/window_military.gui": "game_reason maa_type recruitable rows",
        ID: "actor_id"},
    "query_maa_types": {
        "gui/window_military.gui":
            "affordable currency fielded_regiments gold government horde maa_type personal prestige price recruit_cost types "
            "upkeep_per_stack",
        ID: "actor_id",
        OURS: "price_basis regiment_refs regiments_unresolved"},
    "query_map_graph": {
        "the map": "hops",
        OURS: "node_count scope text"},
    "query_marriage_candidates": {
        "gui/interaction_marriage.gui":
            "age candidates court_of court_tier has_spouse is_female is_independent is_ruler kin_of_court kin_only "
            "likely_adult military name realm_size sex tier",
        ID: "actor_id id",
        OURS: "include_courtiers republics_not_skipped require_in_range returned sort sort_order"},
    "query_opinion": {
        "gui/shared/cooltip.gui": "opinion reverse_opinion",
        ID: "actor_id target_id"},
    "query_opinion_breakdown": {
        "gui/shared/cooltip.gui (the opinion's tooltip)":
            "active_modifiers base_value decaying end_date modifier modifier_count start_date total_opinion value",
        ID: "actor_id target_id"},
    "query_province_adjacency": {
        "the map":
            "adjacency_count adjacency_type border_provinces name neighbor_counties neighbor_county_count "
            "province_adjacencies type",
        ID: "county_id from_province_id holder_id title_id to_province_id"},
    "query_realm": {
        "gui/window_my_realm.gui, gui/window_character.gui":
            "domain_limit domain_size has_realm held_title_count income military_strength monthly name primary_title_key "
            "primary_title_name realm_size realm_total_counties realms ruler_tier title_tier vassal_count vassal_limit vassals "
            "war_count",
        ID: "capital_barony_id character_id id primary_title_id",
        OURS: "realm_total_counties_unresolved served"},
    "query_realm_laws": {
        "gui/window_my_realm.gui, gui/window_title.gui GetSuccessionDescription": "active_laws group_name law_count level max_level name",
        ID: "character_id group_id law_id"},
    "query_relations": {
        "gui/window_character.gui GetDiplomacyItems":
            "alliance_count alliances end_date reason_count reasons through_char_1 through_char_2 truce_count truce_on_him_count truces "
            "truces_on_him war_name",
        ID: "ally_id by_id character_id target_id",
        OURS: "end_date_raw hooks_note source"},
    "query_research_speed": {
        "gui/window_culture.gui": "culture_key culture_name",
        ID: "culture_id"},
    "query_scheme_inits": {
        "gui/window_intrigue.gui": "agent_count max_progress owner_name progress scheme_inits scheme_type secrecy target_name target_type",
        ID: "owner_id scheme_id",
        OURS: "current_tick hook_installed target_ref timestamp_ms"},
    "query_scheme_types": {
        "the game's own rules, as its tooltips print them":
            "category database_count is_basic is_secret max_breaches scheme scheme_types target_type"},
    "query_schemes": {
        "gui/window_intrigue.gui":
            "agent_charges agent_slots agents agents_filled breaches category contribution contribution_type dangerous dangerous_count "
            "exposed exposed_date incoming_schemes is_basic is_frozen is_secret max_breaches max_progress name owner_name progress "
            "schemer_name schemes secrecy slot start_date success_chance success_chance_max target_name target_name_key target_type total_schemes type",
        ID: "character_id owner_id scheme_id schemer_id target_id",
        OURS: "invalidated target_ref unreadable"},
    "query_script_log": {
        "the line of the letter this toolkit had sent":
            "cap class closed_since date debug_messages errors errors_unread fields guard info_messages kind last level lines list_complete "
            "log_restarted logs_found marks mod_enabled next_offset options outcome outcome_reason policies proposal_mod_enabled "
            "proposals script_log_channel state token war_name window_complete word",
        ID: "character_id"},
    "query_succession": {
        "gui/window_title.gui GetLineOfSuccession":
            "designated_heir_name designated_heir_name_key faith_requirement gender_law heir_count heirs name position primary_heir_name primary_heir_name_key primary_title_key "
            "primary_title_tier succession_order succession_stable tier title_division title_key title_name titles",
        ID: "character_id designated_heir_id dynasty_id primary_heir_dynasty_id primary_heir_id primary_id primary_title_id title_id",
        OURS: "heir_cache missing_children stale"},
    "query_succession_simulation": {
        "gui/window_my_realm.gui (succession)":
            "counties_held counties_total created_at_death elective heir_name heirs is_partition is_player_heir key "
            "line_not_partition_heirs may_be_created name partition partition_heirs partition_type player_heir "
            "primary_heir_minimum_share primary_title_tier settled single_heir succession_type succession_types tier title_count titles "
            "titles_created titles_kept titles_lost total_titles",
        ID: "character_id heir_id primary_title_id stored_line_heir_id title_id",
        OURS: "children_unread not_settled partition_heir_basis split_unread why"},
    "query_title_claimants": {
        "gui/window_title_claimants.gui":
            "alive already_at_war_opposing backable_by_attacker claimant_count claimants holder_imprisoned holder_in_alliance "
            "holder_in_truce holder_independent holder_name holder_name_key implicit in_attacker_court is_ruler name not_backable_reason pressed tier "
            "tier_name title_key title_name type war_target_imprisoned war_target_independent",
        ID: "attacker_id char_id holder_id holder_liege_id liege_id title_id war_target_id"},
    "query_title_hierarchy": {
        "gui/window_title.gui":
            "de_jure_parent_key held_title_count held_titles holder_name holder_name_key key name sub_title_count sub_titles tier tier_name title",
        ID: "character_id de_jure_parent_id holder_id title_id",
        OURS: "count_field index max_count raw_count"},
    "query_title_history": {
        "gui/window_title_history.gui": "char_name char_name_key current_holder_name current_holder_name_key date entries event_type title_key title_name",
        ID: "char_id current_holder_id title_id",
        OURS: "daycount emitted event_type_raw"},
    "query_title_succession": {
        "gui/window_title.gui GetLineOfSuccession":
            "current_holder_name current_holder_name_key gender_law heir_count heirs is_elective name position primary_heir_name primary_heir_name_key succession_order "
            "succession_stable tier title_division title_key title_laws title_name",
        ID:
            "character_id current_holder_id designated_heir_id dynasty_id holder_dynasty_id primary_heir_dynasty_id primary_heir_id "
            "primary_id title_id",
        OURS: "elective_hint heir_cache missing_children stale"},
    "query_title_succession_map": {
        "gui/window_my_realm.gui (succession)":
            "any_splits partition_rank primary_heir_name primary_heir_name_key primary_title_tier projected_heir_name projected_heir_name_key splits_away succession_law tier "
            "title_division title_key title_name titles",
        ID:
            "character_id primary_heir_dynasty_id primary_heir_id primary_id primary_title_id projected_heir_dynasty_id "
            "projected_heir_id title_id",
        OURS: "heir_cache heir_cache_stale missing_children stale"},
    "query_trait_compatibility": {
        "the trait's tooltip (TRAIT_COMPATIBILITY_LIKES)": "compatibilities target_trait_name trait_name value",
        ID: "target_trait_id trait_id"},
    "query_trait_db": {
        "the trait's tooltip":
            "category is_education is_genetic is_immortal is_incapacitating is_physical name opposite_opinion same_faith_opinion "
            "same_opinion trait_count traits",
        ID: "id",
        OURS: "level_track_count"},
    "query_trigger_result": {
        "gui/interaction_menu_window.gui and the interaction's own window": "name result results",
        ID: "actor_id target_id",
        OURS: "deferred interaction_type present slot wait_ms"},
    "query_valid_cbs": {
        "gui/interaction_declare_war.gui":
            "already_at_war_opposing cb_name declarable declarable_count imprisoned in_alliance in_truce independent "
            "claims_on_target pressed pressed_claim_on_target valid valid_cbs valid_count",
        ID: "actor_id holder_id liege_id target_id title_id",
        OURS:
            "cb_index classification cull_reason current_tick deferred elapsed_ms final_state partial_results service_duration_ms "
            "service_latency_ms service_tick submit_tick target_mode target_state ticks_observed total_checked wait_ms"},
    "query_valid_war_targets": {
        "gui/interaction_declare_war.gui":
            "actor_name already_at_war_opposing block_reason cb_type declarable declarable_count implicit is_kin pressed target_count "
            "target_government target_imprisoned target_in_alliance target_in_truce target_independent target_name targets tier "
            "tier_name title_key title_name",
        ID: "actor_id holder_id target_char_id target_liege_id title_id",
        OURS: "authority conquest_cbs_unmeasured conquest_holders_unresolved declarable_authoritative include_conquest_cbs"},
    "query_vassal_loyalty": {
        "gui/window_my_realm.gui (vassals)":
            "contract count_disloyal count_in_faction faction_type in_faction military_strength name opinion_of_me vassal_count vassals",
        ID: "faction_id id ruler_id"},
    "query_war_declarations": {
        "gui/window_war_overview.gui": "attacker_name cb_type declarations defender_name target_titles war_name",
        ID: "attacker_id claimant_id defender_id war_id",
        OURS: "atk_participants current_tick def_participants monitor_active timestamp_ms"},
    "query_war_history": {
        "gui/window_war_overview.gui": "cb_type end_date is_ended outcome start_date target_titles war_count war_name wars",
        ID: "attacker_id claimant_id defender_id war_id",
        OURS:
            "atk_participants current_tick def_participants end_date_raw end_date_unavailable hook_installed "
            "identifying_filter ledger_size outcome_code start_date_raw terminations_uncaptured timestamp_ms "
            "total_terminations_observed"},
    "query_war_score_breakdown": {
        "gui/window_war_overview.gui":
            "battle battle_atk battle_count battle_def battle_score breakdown breakdowns favored_side found imprisonment "
            "imprisonment_atk imprisonment_def imprisonment_score landless landless_atk landless_def landless_score occupation "
            "occupation_atk occupation_def occupation_score ticking ticking_atk ticking_def ticking_warscore total total_warscore",
        ID: "war_id",
        OURS: "cache_status cached_tick live total_warscore_source"},
    "query_war_stance": {
        "gui/window_war_overview.gui":
            "is_attacker occupation_score primary_attacker primary_defender ticking_warscore war_count war_name wars",
        ID: "character_id war_id",
        OURS:
            "ai_active_flag ai_ctrl_resolved ai_enabled ai_suspended occupation_source record_walk_enabled record_walk_ran "
            "records_matched records_scanned records_unresolved stance_db_resolved stance_known"},
    "query_wars": {
        "gui/window_war_overview.gui and the sieges on the map":
            "active assault attackers battle battle_count battle_score besieger_side blocker cb_family cb_type defenders eta_days "
            "favored_side fort_level fort_speed garrison imprisonment is_attacker landless men men_in_battle men_moving my_side name "
            "next_event_days occupation primary_attacker primary_defender progress progress_needed_max progress_pct score_breakdown "
            "siege_tier sieges target_titles ticking ticking_score tier_needed walls war_count war_score wars",
        ID: "besieger_army_id besieger_id character_id defender_id holding_title_id siege_id war_id",
        OURS: "progress_unread scope war_score_source"},
    "search_characters": {
        "gui/window_character_finder.gui, gui/window_character.gui":
            "age characters court_of diplomacy dynasty_name female gold government held_title_count intrigue is_ai is_dead is_female "
            "is_independent is_ruler learning martial military name prowess realm_counties realm_size skills stewardship tier traits",
        ID: "id",
        OURS: "filter returned sort sort_order"},
    "query_incoming_schemes, discovered": {
        "gui/window_intrigue.gui vbox_discovered_scheme_item (never who runs it)":
            "scheme_id type category is_secret exposed exposed_date dangerous success_chance success_chance_max secrecy "
            "incoming_schemes schemes dangerous_count",
        OURS: "character_id current_tick"},
}

#: What the bridge writes and does not pass: {read: {why: its fields}}.
LEFT_OUT = {
    "get_ai_evaluations": {
        "no window measures it": "capital_distance",
        "no window has it: the program's own raw value beside one it words": "score_hook_reject"},
    "list_decisions_annotated": {
        "how the game's AI decides": "ai_potential"},
    "list_valid_decisions": {
        "how the game's AI decides": "ai_potential"},
    "query_building_types": {
        "no window has it: the script's own text or its database's numbers": "enable_trigger source_file"},
    "query_cb_validity_strict": {
        "no window has it: the program's own raw value beside one it words": "eval_us option_capacity_hits",
        "how the bridge ran the read, and the names of casus belli no one is shown":
            "candidates_post_outer disabled_cb_names disabled_count enabled_count gates_evaluated gates_unchecked outer_filter_dropped "
            "total_cbs"},
    "query_character": {
        "no window has it: the script's own text or its database's numbers": "flags inherit_chance"},
    "query_council_tasks": {
        "it counts what the seat has not been told of": "total_recorded"},
    "query_county_details": {
        "no window has it: the program's own raw value beside one it words": "time_factor progress_per_day"},
    "query_development_growth": {
        "no window gives the rate as such": "estimated_neighbor_spread"},
    "query_diplomatic_range": {
        "no window measures it": "distance distance_squared threshold capital_a capital_b x y barony_id province_id"},
    "query_event_rules": {
        "how the game's AI decides": "ai_pick"},
    "query_faction_threat": {
        "how the game's AI decides": "ai_would_have",
        "the bridge's own grade, no reading of the game's": "threat_level critical_threats high_threats"},
    "query_factions": {
        "no window has it: the program's own raw value beside one it words": "disabled",
        "how the game's AI decides": "ai_would_have"},
    "query_fascination_progress": {
        "no window has it: the script's own text or its database's numbers": "db_index"},
    "query_heir_education": {
        "no window has it: the program's own raw value beside one it words": "projected_education_rank"},
    "query_hireable_mercenaries": {
        "no window measures it": "distance_px hire_range_px"},
    "query_hooks": {
        "it counts what the seat has not been told of": "backing_secret_ref"},
    "query_innovation_progress": {
        "no window has it: the script's own text or its database's numbers": "db_index exposure_count current_count"},
    "query_intents": {
        "it counts what the seat has not been told of": "pending_count"},
    "query_joinable_factions": {
        "how the game's AI decides": "ai_would_have"},
    "query_marriage_candidates": {
        "no window measures it": "distance",
        "it counts what the seat has not been told of": "scanned matched skipped_betrothed skipped_republics"},
    "query_map_graph": {
        "no window measures it": "dist_units"},
    "query_province_adjacency": {
        "no window measures it": "distance min_distance"},
    "query_relations": {
        "no window has it: the program's own raw value beside one it words": "result_code"},
    "query_research_speed": {
        "no window gives the rate as such":
            "global_spread_multiplier global_fascination_multiplier"},
    "query_scheme_inits": {
        "no window gives the rate as such": "success_base success_growth success_max",
        "it counts what the seat has not been told of": "total_recorded"},
    "query_succession": {
        "a word on our own certainty that reads low for any title with one heir": "heir_note primary_heir_confidence",
        "no window has it: the program's own raw value beside one it words": "succession_raw rank_order traversal_order"},
    "query_title_succession": {
        "a word on our own certainty that reads low for any title with one heir": "heir_note primary_heir_confidence"},
    "query_trait_db": {
        "no window has it: the script's own text or its database's numbers":
            "ruler_designer_cost both_parent_chance inherit_chance good_genetic enables_inbred child_inherit_sex parent_inherit_sex "
            "minimum_age maximum_age category_id disables_combat flags"},
    "query_trigger_result": {
        "no window has it: the script's own text or its database's numbers": "offset loc_key"},
    "query_valid_cbs": {
        "no window has it: the program's own raw value beside one it words": "eval_us diagnostic"},
    "query_war_declarations": {
        "no window has it: the program's own raw value beside one it words": "cb_type_index",
        "it counts what the seat has not been told of": "active_war_count known_wars total_recorded"},
    "query_war_score_breakdown": {
        "no window has it: the program's own raw value beside one it words": "score_hook_reject"},
    "query_war_stance": {
        "how the game's AI decides": "advice stance stuck will_siege"},
    "query_wars": {
        "no window has it: the program's own raw value beside one it words": "score_hook_reject"},
    "search_characters": {
        "it counts what the seat has not been told of": "scanned matched"},
    "query_incoming_schemes, discovered": {
        "the list of discovered schemes does not show it":
            "agent_charges agent_slots agents agents_filled breaches contribution contribution_type invalidated is_basic is_frozen "
            "max_breaches max_progress name owner_id owner_name progress schemer_id schemer_name slot start_date target_id target_name "
            "target_ref target_type total_schemes unreadable"},
}

_READ = re.compile(r"(?:query|get|list|search)_\w+")


@functools.lru_cache(maxsize=None)
def allowed(action: str) -> frozenset:
    return COMMON | frozenset(" ".join(TABLE.get(action, {}).values()).split())


def told(fields: dict) -> frozenset:
    """The names in {why: "names, a space between"}."""
    return frozenset(" ".join(fields.values()).split())


def cut(action: str, reply: Any) -> Any:
    """The reply with the fields `action` may carry. An act's answer (no read) passes; a read without an entry keeps COMMON."""
    if action in STATE or (action not in TABLE and not _READ.fullmatch(action)):
        return reply
    may, gone = allowed(action), set()

    def walk(v: Any, named: bool = False) -> Any:
        if isinstance(v, list):
            return [walk(x) for x in v]
        if not isinstance(v, dict):
            return v
        if not named:
            gone.update(k for k in v if k not in may)
        return {k: walk(x, k in NAMED_CHILDREN) for k, x in v.items() if named or k in may}
    out = walk(reply)
    new = gone - told(LEFT_OUT.get(action, {})) - set(EVERYWHERE)
    if new:
        log.warning("%s: fields of no entry dropped: %s", action, ", ".join(sorted(map(str, new))))
    return out


def not_told(v: Any) -> Any:
    """A tool's reply without the fields only our own code reads."""
    if isinstance(v, list):
        return [not_told(x) for x in v]
    return {k: not_told(x) for k, x in v.items() if k not in _BEHIND} if isinstance(v, dict) else v


_BEHIND = frozenset(" ".join(e.get(BEHIND, "") for e in TABLE.values()).split())
