# Bridge actions

*generated when the release is built, from the server's tool registry and the bridge's dispatch table; do not edit*

The 161 IPC verbs a release build of the bridge dispatches, grouped as in `bridge/src/action_registry.inc`. These are not MCP tools: a model reaches the bridge only through the tools in [tools.md](tools.md). 6 more exist only in a debug build; see the last section.

## AI control

`toggle_all_ai`, `send_interaction`, `query_interaction_check`

## Intent Queue (AI evaluation hook)

`queue_intent`, `query_intents`, `query_intent_results`, `query_dispatch_result`, `cancel_intent`, `clear_intents`, `send_decision`, `set_lifestyle_focus`, `set_education_focus`, `set_council_task`, `construction_check`, `construct_building`, `declare_war`, `pre_validate_war`, `set_offgoal_veto`, `call_war_create_core`, `create_title`

## Pause / Speed

`pause_game`, `unpause_game`, `set_speed`, `quit_game`

## SDL Input Injection

`enter_observe_mode`

## AI Subsystem Control

`toggle_ai_subsystem`, `set_character_ai`

## Decision-budget governor

`report_usage`, `set_budget_config`, `get_budget_state`

## Bridge State Recovery

`get_bridge_state`, `who_holds_the_lock`, `get_offset_validation`

## Controlled Character Selection (Phase A)

`set_controlled_character`, `release_character`, `get_player_character`, `get_controlled_roster`

## Query Handlers (return JSON data)

`query_character`, `query_opinion`, `query_opinion_breakdown`, `query_imprisonment_reasons`, `query_realm`, `query_dejure_progress`, `query_succession`, `query_claims`, `query_de_jure`, `query_county_details`, `query_development_growth`, `query_county_neighbors`, `query_province_adjacency`, `query_map_graph`, `query_wars`, `get_active_wars`, `query_war_db_scan`, `query_war_score_breakdown`, `query_war_stance`, `set_war_stance_record_walk`, `query_war_declarations`, `query_war_history`, `query_scheme_inits`, `query_marriage_observations`, `query_council_tasks`, `query_council`, `query_fabricate_targets`, `query_create_title_cost`, `query_maa_check`, `query_factions`, `query_faction_threat`, `query_vassal_loyalty`, `query_schemes`, `query_incoming_schemes`, `query_scheme_types`, `query_armies`, `query_lifestyle`, `query_interaction`, `query_interaction_acceptance`, `query_trigger_result`, `query_trigger_slots`, `query_debug_flags`, `query_relations`, `query_hooks`, `query_available_cbs`, `query_valid_cbs`, `query_cb_validity_strict`, `query_cbs_for_target`, `query_cbs_for_targets`, `query_alliances`, `query_call_to_arms`, `query_diplomatic_range`, `query_cb_catalog`, `query_building_types`

## Phase-3 probes

`probe_interaction_cascade`, `probe_gate_4_slots`, `list_pending_interactions`, `tick_diff`, `list_interactions`, `list_decisions`, `list_valid_decisions`, `list_decisions_annotated`

## New observation tools

`get_tick_info`, `declare_save_identity`, `get_ai_personality`, `set_ai_personality`, `get_ai_evaluations`, `search_characters`, `query_heir_education`, `query_marriage_candidates`, `query_title_hierarchy`, `query_title_claimants`, `query_title_history`, `query_title_succession`, `query_title_succession_map`, `query_joinable_factions`, `faction_action`, `set_faction_demand_response`, `set_event_rule`, `query_event_rules`, `query_ai_budget`, `army_disband`, `army_move`, `army_raid`, `army_hold`, `set_ai_veto`, `query_ai_veto`, `unlock_perk`, `scheme_action`, `move_capital`, `set_obligation_level`, `appoint_councillor`, `maa_recruit`, `maa_station`, `maa_unstation`, `maa_disband`, `hire_mercenary`, `set_doctrine`, `script_action`, `query_script_log`, `set_character_faith`, `set_character_culture`, `set_title_law`, `query_hireable_mercenaries`, `query_maa_types`, `query_valid_war_targets`, `query_conquest_targets`, `query_cb_options`, `query_election_state`, `query_dynasty`, `query_levy_readiness`, `query_partition_preview`, `query_succession_simulation`, `query_trait_db`, `query_trait_compatibility`

## Law Queries & Actions

`query_realm_laws`, `query_law_groups`, `query_available_law_changes`, `change_realm_law`, `query_innovation_progress`, `query_fascination_progress`, `query_research_speed`

## Pause/Speed via event_handler (new protocol names)

`set_pause`

## Query dispatch (new tool schema names)

`query`

## Debug builds only

Compiled in only with `-DCK3_BRIDGE_DEBUG_VERBS=ON`. A release `.so` does not contain these verbs.

### Intent Queue (AI evaluation hook)

`set_cb_selector_override`

### SDL Input Injection

`inject_mouse_click`, `select_observe_default`

### RE Validation Endpoints

`memory_probe`, `resolve_global`, `query_asked_as_played`
